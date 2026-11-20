#!/usr/bin/env python3
"""device_e2e.py — one real machine, simulated in code, against the real cluster.

Spec `docs/specs/v3-device-execution.html` O-1/O-3/O-4/O-5/O-6, run as the
handoff `docs/_handoff/v3-device-be-done.md` §7 describes. This is E2E **1**: no
browser, but nothing else is faked —

* a **real** Keycloak login (password grant, realm `agentos`), so the token is
  one the API verifies against JWKS; `AGENTOS_DEV_AUTH` stays `0`;
* the **real ingress** `https://agentos.test:8443` for every HTTP call and for
  the `wss://…/edge/connect` channel, so the ingress rewrite, the WebSocket
  timeouts and the TLS hop are all exercised;
* a **real** Ed25519 device key — the pairing proof and the channel challenge are
  signed with it, and the private half exists only inside this process;
* the **real** Temporal worker running `edge_dispatch`, the real `edge_jobs`
  outbox, and a **real** presigned `PUT` to MinIO.

What is simulated is exactly one thing: the Cowork host's own behaviour (read a
file from a granted folder, upload it, report). That is what E2E **2**
(`device_browser_e2e`) covers with a real browser instead.

Why a script and not a pytest case: the harness is PG-only and in-process
(`TestClient`), which bypasses the ingress, the gateway and Temporal — exactly
the layers this is meant to prove (rules §5.8). The exit code is the gate.

USAGE
    python3 scripts/e2e/device_e2e.py            # all scenarios
    python3 scripts/e2e/device_e2e.py --only O-3
    python3 scripts/e2e/device_e2e.py --keep     # leave the device linked

Every row this creates is prefixed `e2e-dev-` so the two sibling agents sharing
this cluster can tell them apart; nothing belonging to another prefix is touched.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import ssl
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Any

import httpx
import websockets
from websockets.exceptions import InvalidStatus, WebSocketException
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import device_e2e_policy as policy
import e2e_target as T

# ── The sandbox, and the guards that keep this off AgentOps v2 ───────────────

# Target, host mapping and accounts: ONE resolver (`e2e_target`, spec dev-env-eks T-5);
# the target is the dev EKS env (the kind sandbox was removed, GitLab #1588).
INGRESS_HOST = T.HOST
#: Where the socket goes (`e2e_target`, spec e2e-public-dial): the public host on
#: E2E_DIAL=public, the local ingress port-forward on 127.0.0.1 on E2E_DIAL=nginx.
INGRESS_PORT = T.dial_port("https")
BASE = T.ORIGIN
#: Where the socket actually goes: the public origin (E2E_DIAL=public), or the
#: `curl --connect-to <host>:443:127.0.0.1:<dial>` equivalent (E2E_DIAL=nginx) — keep
#: `Host: <public host>` so the ingress routes on it exactly as it would for a browser.
DIAL = T.DIAL
API = f"{DIAL}/api"
REALM = "agentos"
CLIENT_ID = "agentos-web"
#: The realm login name behind a demo persona (`e2e_target.username`): what a lane logs in
#: with, links a machine as and asserts on — never the demo literal (they differ on EKS).
user = T.username
#: ``OWNER`` / ``OTHER`` (the lane's two realm logins) resolve on FIRST USE through the module
#: ``__getattr__`` below, not at import: importing this lib (pytest collection of the lane
#: tests) must not need the accounts file — a missing file still fails loud the moment a lane
#: asks for a login (#1603: an import-time SystemExit made `pytest services/tests` run 0 tests).
_PERSONA_ENV = {"OWNER": ("E2E_DEVICE_USER", "finance.lead"),
                "OTHER": ("E2E_DEVICE_OTHER", "admin.platform")}


def __getattr__(name: str) -> str:
    if name in _PERSONA_ENV:
        var, default = _PERSONA_ENV[name]
        value = user(os.environ.get(var, default))  # guardrail-ignore: standalone E2E CLI, runs outside the app (no Settings import) — TD-0366
        globals()[name] = value  # resolve once
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


PREFIX = "e2e-dev-"
WORKFLOW_ID = "wf_device_sample"

#: v2 is live on this machine. Any target naming it is a hard stop.
_FORBIDDEN = "agentops"


def _assert_sandbox() -> None:
    T.assert_sandbox()


def _ssl_context() -> ssl.SSLContext:
    """The sandbox ingress certificate is not publicly trusted — verification off for the
    sandbox dial only (`e2e_target.insecure_tls`, the `kb_golden_run` carve-out)."""
    return T.insecure_tls()


def _client() -> httpx.Client:
    """An HTTP client that resolves `agentos.test:8443` to the local ingress.

    Mirrors `curl --resolve`: the Host header stays `agentos.test` (the ingress
    routes on it) while the connection goes to loopback.
    """
    return httpx.Client(
        base_url=API,
        verify=_ssl_context(),
        timeout=60.0,
        headers={"Host": INGRESS_HOST},
    )


# ── Reporting ────────────────────────────────────────────────────────────────

GREEN, RED, YELLOW, DIM, RESET = "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[0m"


@dataclass
class Outcome:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class Report:
    rows: list[Outcome] = field(default_factory=list)

    def record(self, name: str, ok: bool, detail: str = "") -> bool:
        self.rows.append(Outcome(name, ok, detail))
        mark = f"{GREEN}PASS{RESET}" if ok else f"{RED}FAIL{RESET}"
        print(f"  [{mark}] {name}" + (f" {DIM}— {detail}{RESET}" if detail else ""))
        return ok

    @property
    def failed(self) -> list[Outcome]:
        return [r for r in self.rows if not r.ok]


def step(title: str) -> None:
    print(f"\n{YELLOW}── {title}{RESET}")


# ── Real identity ────────────────────────────────────────────────────────────

def login(persona: str) -> str:
    """A real token for demo persona ``persona`` (`e2e_target.token_request`: the CI realm).
    No dev-auth anywhere."""
    url, form, headers, verify = T.token_request(persona)
    with httpx.Client(verify=True if verify else _ssl_context(), timeout=30.0) as http:
        answer = http.post(url, data=form, headers=headers)
    if answer.status_code != 200:
        raise SystemExit(
            f"Keycloak refused {persona} ({form['username']}): {answer.status_code} "
            f"{answer.text[:300]}\n"
            f"check the persona in E2E_PASSWORD_FILE")
    return str(answer.json()["access_token"])


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Host": INGRESS_HOST}


class Session:
    """A real login that stays valid for the whole run.

    Keycloak's access tokens are short-lived (five minutes by default) and the
    full scenario set takes longer than that — waiting for Temporal, for the
    outbox and for presence adds up. Minting once at startup therefore fails
    late and confusingly (`invalid token: Signature has expired` on the last
    scenario, which is exactly what happened before this existed), so the token
    is re-minted on demand instead.

    Re-login rather than refresh_token: the password grant is already how this
    script authenticates, and a refresh adds a second code path to get wrong for
    no benefit here.
    """

    #: Re-mint this long before the token actually expires, so a call that is
    #: made now and answered a few seconds later is still inside the window.
    SKEW_SECONDS = 60

    def __init__(self, persona: str) -> None:
        self._persona = persona
        #: The realm login name (lanes assert on it, never on the demo literal).
        self.username = T.username(persona)
        self._token = ""
        self._expires_at = 0.0

    @property
    def token(self) -> str:
        if time.time() >= self._expires_at:
            self._token = login(self._persona)
            # `expires_in` is in the token response; decoding the JWT would work
            # too but needs no extra parsing to be correct here.
            self._expires_at = time.time() + _token_lifetime(self._token) \
                - self.SKEW_SECONDS
        return self._token

    @property
    def headers(self) -> dict[str, str]:
        return bearer(self.token)


def _token_lifetime(token: str) -> float:
    """Seconds until this JWT's `exp`, or a conservative default."""
    try:
        payload = token.split(".")[1]
        padded = payload + "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded))
        return max(float(claims["exp"]) - time.time(), 30.0)
    except Exception:  # noqa: BLE001 — an unreadable token just re-mints sooner
        return 120.0


# ── The machine ──────────────────────────────────────────────────────────────

def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


@dataclass
class Machine:
    """A workstation: its key, its credential, and the channel it dials.

    The private key never leaves this object, which is the whole point of the
    design under test — the server only ever sees the public half and a
    signature.
    """

    display_name: str
    key: Ed25519PrivateKey = field(default_factory=Ed25519PrivateKey.generate)
    device_id: str = ""
    credential: str = ""
    gateway_url: str = ""
    pack: dict | None = None
    socket: Any = None
    seq: int = 0
    #: ``DeviceEnrollResponse.server_signing_pubkey`` — pinned at enrolment; the pack
    #: and every write approval reference must verify against it (R-13).
    server_pubkey: str = ""
    #: Why the last offered pack was refused (``None`` = a pack is held).
    pack_error: str | None = None
    #: Jobs admitted in confirm mode, and those whose reference verified here.
    confirm_jobs: dict = field(default_factory=dict)
    confirmed: set = field(default_factory=set)
    #: Optional lane-owned gate run on every leased job BEFORE the host's enforcer:
    #: ``await accept_job(job)`` falsy ⇒ the job is not this lane's (e.g. a queued
    #: leftover of an interrupted earlier run) and is skipped, never processed. The
    #: hook settles it itself (``device_e2e_runs.RunLedger.accept``). ``None`` keeps
    #: the old take-whatever-is-leased behaviour for lanes that have not opted in.
    accept_job: Any = None

    @property
    def pubkey(self) -> str:
        from cryptography.hazmat.primitives.serialization import (
            Encoding, PublicFormat,
        )

        return b64u(self.key.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw))

    # ── O-1: link ────────────────────────────────────────────────────────────

    def link(self, http: httpx.Client, session: "Session", *, username: str,
             requested_caps: list[str] | None = None) -> dict:
        """The real two-step link: pairing invitation, then enrolment.

        `requested_caps` matters for O-3: enrolling without naming anything
        grants only `DEFAULT_CAPABILITIES` (`replay_web`, `record_web`), and the
        sample pack's `file_read` step needs `file.read` — filesystem access is
        an explicit opt-in, never implied (`devices/capabilities.py`).
        """
        invitation: dict[str, Any] = {"display_name": self.display_name}
        if requested_caps is not None:
            invitation["requested_caps"] = requested_caps
        created = http.post("/devices/pairings", headers=session.headers,
                            json=invitation)
        created.raise_for_status()
        deep_link = created.json()["deep_link"]
        code = urllib.parse.unquote(deep_link.split("code=", 1)[1])

        # The proof binds the pairing token to the person redeeming it, so a
        # leaked link cannot register somebody else's key.
        payload = f"{code}{username}".encode("utf-8")
        enrolled = http.post("/devices/enroll", headers=session.headers, json={
            "pairing_token": code,
            "pubkey_ed25519": self.pubkey,
            "os_info": {"os": "linux", "arch": "x86_64",
                        "app_version": "e2e-dev"},
            "proof": b64u(self.key.sign(payload)),
        })
        enrolled.raise_for_status()
        body = enrolled.json()
        self.device_id = body["device_id"]
        self.credential = body["device_credential"]
        self.gateway_url = body["gateway_url"]
        self.server_pubkey = str(body.get("server_signing_pubkey") or "")
        return body

    def hold_pack(self, pack: Any) -> None:
        """Hold an offered pack only if it verifies (``policy.rs``); a refused one
        leaves NO pack, so every job degrades ``policy_invalid`` — never the old pack
        silently kept, never an unverified one trusted."""
        self.pack_error = policy.verify_pack(pack, public_key_b64=self.server_pubkey,
                                             device_id=self.device_id)
        self.pack = pack if self.pack_error is None else None
        if self.pack_error:
            print(f"    {RED}(host refused the policy pack: {self.pack_error}){RESET}")

    # ── O-1: the channel ─────────────────────────────────────────────────────

    async def connect(self) -> dict:
        """Dial the gateway through the ingress and complete the handshake.

        `challenge` → sign `nonce || lease_hint` with the enrolled key → `auth`
        → `hello` carrying the signed policy pack. Exactly the sequence
        `services/edge-gateway/tests/edge_connect.rs` pins.

        `device_id` travels as a **query parameter** and the credential as the
        `Authorization` header — `app.rs::edge_connect` reads
        `Query<ConnectParams>` and `channel.rs:193` refuses a credential whose
        `device_id` claim does not match it, before the upgrade.

        The URI keeps the real hostname so the `Host` header and the TLS SNI are
        what the ingress sees from a browser; only the TCP hop is redirected, by
        handing `websockets` a socket already connected to the resolver's dial
        (`T.DIAL_HOST`: the public host, or loopback on E2E_DIAL=nginx). (Overriding
        `Host` through `additional_headers` instead sends it **twice** and nginx
        answers `400` before the gateway ever sees the request — which is what
        happened on the first attempt here.)
        """
        import socket as _socket

        joiner = "&" if "?" in self.gateway_url else "?"
        url = (f"{self.gateway_url}{joiner}"
               f"device_id={urllib.parse.quote(self.device_id)}")
        sock = _socket.create_connection((T.DIAL_HOST, INGRESS_PORT), timeout=30)
        sock.settimeout(None)
        self.socket = await websockets.connect(
            url,
            ssl=_ssl_context(),
            server_hostname=INGRESS_HOST,
            sock=sock,
            additional_headers={"Authorization": f"Bearer {self.credential}"},
            open_timeout=30,
            ping_interval=20,
        )
        challenge = await self.expect("challenge")
        nonce = challenge["nonce"]
        hint = challenge.get("lease_hint") or ""
        await self.send({"v": 1, "t": "auth",
                         "sig": b64u(self.key.sign(f"{nonce}{hint}".encode()))})
        hello = await self.expect("hello")
        self.hold_pack(hello.get("policy_pack"))
        return hello

    async def send(self, frame: dict) -> None:
        await self.socket.send(json.dumps(frame))

    async def expect(self, kind: str, *, timeout: float = 30.0) -> dict:
        """The next frame of this kind, skipping keepalives."""
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"no {kind!r} frame within {timeout}s")
            raw = await asyncio.wait_for(self.socket.recv(), timeout=left)
            frame = json.loads(raw)
            if frame.get("t") == "policy_pack" and kind != "policy_pack":
                self.hold_pack(frame.get("policy_pack"))
                continue
            if frame.get("t") == kind == "job" and self.accept_job is not None \
                    and not await self.accept_job(frame["job"]):
                continue
            if frame.get("t") == kind == "job" and not await self._admit(frame["job"]):
                continue
            if frame.get("t") == kind:
                return frame
            if frame.get("t") in {"ping", "pong"}:
                continue
            if frame.get("t") == "revoke":
                raise RuntimeError(f"revoked while waiting for {kind}: {frame}")
            # Any other frame is a protocol surprise worth seeing.
            print(f"    {DIM}(frame {frame.get('t')!r} while waiting "
                  f"for {kind!r}){RESET}")

    async def _admit(self, job: dict) -> bool:
        """The host's enforcer (``enforcer.rs::decide``) on every job it leases. A
        denied job is reported degraded with the named reason HERE and never reaches
        the lane; a confirm-mode job is remembered so it cannot be reported succeeded
        without a reference that verified on this machine (``report_job``)."""
        decision = policy.decide(self.pack, job)
        if decision.verdict == "deny":
            print(f"    {YELLOW}(host denied job {job.get('job_id')}: "
                  f"{decision.reason}){RESET}")
            await report_job(self, job, status="degraded", degrade_reason=decision.reason)
            return False
        if decision.verdict == "confirm":
            self.confirm_jobs[job["job_id"]] = decision.confirm
        return True

    async def expect_approval(self, job_id: str, *, timeout: float) -> dict:
        """The ``approval_result`` of THIS job (results of other jobs are skipped)."""
        deadline = time.monotonic() + timeout
        while True:
            frame = await self.expect("approval_result",
                                      timeout=max(deadline - time.monotonic(), 0.01))
            if frame.get("job_id") == job_id:
                return frame

    async def close(self) -> None:
        if self.socket is not None:
            await self.socket.close()
            self.socket = None


# ── The gateway's refusal before the upgrade ─────────────────────────────────

@dataclass(frozen=True)
class Refusal:
    """What `services/edge-gateway/src/app.rs::refusal_response` answers instead of
    upgrading: a problem with the TOKEN — missing, invalid, superseded, or minted for
    another ``device_id`` (`channel/mod.rs::authorize`, ``CredentialDeviceMismatch``) —
    is ``401 unauthorized`` with no ``X-Edge-Refusal``; a problem with THIS machine is
    ``403 forbidden`` whose ``X-Edge-Refusal`` names it (``revoked|not_owner|unknown``)."""

    status: int
    reason: str | None
    body: str


TOKEN_REFUSAL = Refusal(401, None, "unauthorized")


def machine_refusal(reason: str) -> Refusal:
    return Refusal(403, reason, "forbidden")


async def expect_refusal(machine: Machine, expected: Refusal) -> tuple[bool, str]:
    """Dial ``machine`` and pass only on the gateway's own pre-upgrade ``expected`` answer.

    Not being connected is NOT the pass condition: a transport error (connection
    refused/reset, timeout, TLS) means the gateway never answered, and another HTTP
    answer (a 404/502 from the ingress, the other kind of refusal) is not this one —
    both are a FAIL carrying their cause. A channel that opens is closed and a FAIL.
    """
    try:
        await machine.connect()
    except InvalidStatus as exc:
        got = Refusal(exc.response.status_code, exc.response.headers.get("X-Edge-Refusal"),
                      exc.response.body.decode("utf-8", "replace").strip())
        return got == expected, f"HTTP {got.status} X-Edge-Refusal={got.reason} {got.body!r}"
    except (OSError, WebSocketException) as exc:
        return False, f"gateway never answered: {type(exc).__name__}: {exc}"
    await machine.close()
    return False, "channel opened"


# ── The work a Cowork host would do ──────────────────────────────────────────

#: The S3 host of **this** cluster. On E2E_DIAL=nginx the upload is dialled at loopback
#: (`T.dial_url`) with the hostname preserved — mandatory, not merely tidy: SigV4 signs the
#: `host` header (`X-Amz-SignedHeaders=content-type;host`), so rewriting it would invalidate
#: the signature. On E2E_DIAL=public the presigned URL is used as is.
S3_HOST = f"s3.{T.HOST}"


def upload(job: dict, body: bytes) -> dict:
    """PUT the bytes to the presigned URL and build the `result_ref`.

    This is the contract the server holds the report to: the key is the one the
    server minted (`artifacts.verify_result_ref` refuses any other), the digest
    is lower-case hex, and `Content-Type` must match what was signed.

    The URL's host is **asserted to belong to v3** before anything is sent. The
    guard outlived its original cause and is kept deliberately: the code default
    for `s3_external_url` used to be v2's `http://s3.agentops.test`, v2 owns port
    80 on this machine, and the worker's chart did not set the variable — so an
    unpatched cluster handed every machine an upload URL pointing at the *other*
    system's object store. AD-2 fixed both halves (empty code default + the key
    in `agentos-{api,worker}` values), so this now guards the fix rather than the
    bug: a chart that loses the key again fails loudly here instead of uploading
    a tenant artifact to another cluster.
    """
    grant = job["payload"]["upload"]
    parsed = urllib.parse.urlsplit(grant["url"])
    hostname = parsed.hostname or ""
    if _FORBIDDEN in hostname:
        raise RuntimeError(
            f"presigned upload names the v2 object store ({hostname}); "
            f"the worker needs AGENTOS_S3_EXTERNAL_URL — see the handoff IR")
    # Dial loopback, keep the signed Host — `netloc`, not `hostname`, because
    # SigV4 signs the authority INCLUDING the port when the URL carries one
    # (AD-2 puts the kind ingress hostPort in the external URL). Sending the
    # bare hostname here would be an invisible signature mismatch: the request
    # would arrive and MinIO would answer 403 SignatureDoesNotMatch.
    # Where it goes = the resolver (`T.dial_url`): the URL itself on E2E_DIAL=public; on
    # nginx loopback, the port following the scheme (https → ingress TLS forward, http → :80).
    dialled = T.dial_url(grant["url"])
    headers = {**grant.get("headers", {}), "Host": parsed.netloc}
    with httpx.Client(verify=_ssl_context(), timeout=60.0) as http:
        answer = http.put(dialled, content=body, headers=headers)
    answer.raise_for_status()
    return {"object_key": grant["object_key"],
            "sha256": hashlib.sha256(body).hexdigest(),
            "bytes": len(body)}


async def report_job(machine: Machine, job: dict, **changes: Any) -> None:
    """Send a job report on the channel, as the host does."""
    if changes.get("status") == "succeeded" and job.get("job_id") in machine.confirm_jobs \
            and job["job_id"] not in machine.confirmed:
        raise RuntimeError(f"host refuses to submit {job['job_id']}: a confirm-mode job "
                           "needs a reference that verified on this machine (R-13)")
    machine.seq += 1
    body = {**job, **changes}
    await machine.send({"v": 1, "t": "job", "seq": machine.seq, "job": body})


async def step_test(http: httpx.Client, session: "Session", machine: Machine, *,
                    teach_session_id: str, step_key: str, recording_id: str,
                    sample: dict | None = None, body_for: Any = None,
                    timeout: float = 120.0) -> dict:
    """"Chạy thử bước này" on this simulated host: ``POST /devices/test-replays``, serve
    its ``replay_test`` job (``body_for(job)`` = the downloaded bytes; ``None`` = a write
    recording stopped before its submit, no file), poll the verdict. Activate refuses a
    machine step without a fresh passing test of its current recording (TD-1925), so a
    lane that activates one runs this first, as the person does in the Portal."""
    created = http.post("/devices/test-replays", headers=session.headers, json={
        "teach_session_id": teach_session_id, "step_key": step_key,
        "recording_id": recording_id, "device_id": machine.device_id,
        "sample": sample or {}})
    if created.status_code >= 400:
        raise RuntimeError(f"test replay {step_key}: HTTP {created.status_code} "
                           f"{created.text[:300]}")
    test_id = created.json()["test_replay_id"]
    job = None
    while job is None:   # the wire names a runless job's test replay as its run_id
        frame = (await machine.expect("job", timeout=timeout))["job"]
        job = frame if frame.get("run_id") == test_id else None
    ref = upload(job, body_for(job)) if body_for is not None else None
    await report_job(machine, job, status="succeeded", **({"result_ref": ref} if ref else {}))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = http.get(f"/devices/test-replays/{test_id}", headers=session.headers)
        view.raise_for_status()
        data = view.json()
        if data.get("verdict") not in (None, "pending"):
            return data
        await asyncio.sleep(1)
    raise TimeoutError(f"test replay {test_id} still pending after {timeout}s")


# ── Server-side observation (read-only SQL through kubectl) ──────────────────

def sql(query: str) -> str:
    """One read-only query against the cluster's Postgres.

    Through `kubectl exec` rather than a port-forward so this script needs no
    second process, and against the `agentos` cluster only — the context is
    pinned and the guard above refuses anything naming v2. **Port 5433 (v2's
    forward) is never used.**
    """
    import subprocess

    out = subprocess.run(
        T.pg_exec("psql", "-U", "agentos", "-d", "agentos", "-t", "-A", "-c", query),
        capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"sql failed: {out.stderr.strip()}")
    return out.stdout.strip()


def wait_for(predicate, *, timeout: float, what: str, interval: float = 1.0):
    """Poll until `predicate()` is truthy. Returns its value, or raises."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise TimeoutError(f"timed out after {timeout}s waiting for {what} "
                       f"(last={last!r})")


async def wait_for_async(predicate, *, timeout: float, what: str, interval: float = 1.0):
    """`wait_for` for a driver that holds a device channel open.

    The simulated host must stay alive the way the real Cowork host does: a job or
    a wait never blocks its connection (``apps/cowork/src-tauri/src/channel.rs``,
    A1/M2). A synchronous ``wait_for`` freezes the event loop, so the socket's
    keepalive pings stop; past the gateway's 60 s silence window the channel is
    closed under the lane (#1567 — device_recon C, once the cluster's run took
    longer than 60 s). Here every probe runs in a worker thread and every pause is
    an ``asyncio.sleep``, so the loop keeps serving the socket throughout."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = await asyncio.to_thread(predicate)
        if last:
            return last
        await asyncio.sleep(interval)
    raise TimeoutError(f"timed out after {timeout}s waiting for {what} "
                       f"(last={last!r})")


def start_run(http: httpx.Client, session: "Session", *, file_name: str) -> str:
    answer = http.post("/runs", headers=session.headers, json={
        "workflow_id": WORKFLOW_ID,
        "inputs": {"file_name": file_name, "period_label": f"{PREFIX}ky"},
    })
    if answer.status_code not in (200, 201, 202):
        raise SystemExit(f"POST /runs refused: {answer.status_code} {answer.text}")
    body = answer.json()
    return str(body.get("run_id") or body.get("id"))


def job_row(run_id: str, field_list: str = "status,degrade_reason,device_id") -> dict:
    raw = sql(f"SELECT {field_list} FROM edge_jobs WHERE run_id = "
              f"'{run_id}' ORDER BY created_at DESC LIMIT 1")
    if not raw:
        return {}
    return dict(zip(field_list.split(","), raw.split("|")))


def run_status(run_id: str) -> str:
    """The shift's status. The key column is `run_id`, not `id`."""
    return sql(f"SELECT status FROM runs WHERE run_id = '{run_id}'")


# ── O-8: the fleet's reconnect rule, read from the client that owns it ───────

#: Where the one implementation of the reconnect delay lives. Parsed rather than
#: copied, the way `native_bridge.rs` reads the Python step schema: a second
#: spelling of the rule would drift, and the authority on it is the Rust unit
#: test `edge::tests::a_fleet_reconnecting_after_one_restart_does_not_come_back_in_the_same_second`.
_EDGE_SOURCE = "apps/cowork/src-tauri/src/edge.rs"


def backoff_window() -> tuple[float, float]:
    """`(base, max)` seconds of the Cowork reconnect delay, from its source.

    The host waits `min(base * 2**attempt, max)` and then subtracts up to 25% of
    jitter, so a fleet dropped by one API restart comes back spread over the top
    quarter of the window instead of in the same second. This returns the window
    so a scenario can assert the spread it should see without hard-coding either
    number here.
    """
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[2]
    source = (root / _EDGE_SOURCE).read_text(encoding="utf-8")
    found = {}
    for name in ("BACKOFF_BASE", "BACKOFF_MAX"):
        match = re.search(
            rf"pub const {name}: Duration = Duration::from_secs\((\d+)\)", source)
        if not match:
            raise SystemExit(
                f"{_EDGE_SOURCE} no longer declares {name} — the reconnect rule "
                f"moved, so this scenario is measuring nothing")
        found[name] = float(match.group(1))
    return found["BACKOFF_BASE"], found["BACKOFF_MAX"]


def jittered_wait(attempt: int) -> float:
    """One machine's wait before its next dial, by the rule in `edge.rs`.

    Deliberately a *simulation of the client* and nothing more: this script does
    not run the Cowork binary (that is E2E 2), so the scenario proves the fleet
    behaviour of the rule and the server's tolerance of it — the rule itself is
    pinned by the Rust test named above.
    """
    import random

    base, ceiling = backoff_window()
    exponential = min(base * (2 ** min(attempt, 16)), ceiling)
    return exponential - random.uniform(0, exponential / 4)


def restart_core_api() -> None:
    """Restart the API deployment and wait for it, as a real cycle would.

    The target's context is pinned (`e2e_target.KCTX`), like `sql`: this never touches v2.
    """
    import subprocess

    for args in (
        ["rollout", "restart", "deployment/agentos-api"],
        ["rollout", "status", "deployment/agentos-api", "--timeout=180s"],
    ):
        out = subprocess.run(
            ["kubectl", "--context", T.KCTX, "-n", "agentos", *args],
            capture_output=True, text=True, timeout=240)
        if out.returncode != 0:
            raise RuntimeError(f"kubectl {args[0]} failed: {out.stderr.strip()}")
