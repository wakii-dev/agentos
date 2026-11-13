"""teach_recorded_api.py — cluster-side helpers of the ``teach_recorded`` lane.

Everything here talks to the REAL cluster (ingress, Keycloak tokens, Postgres through
``kubectl exec``, pods) — the only things simulated are the person's machine
(``teach_recorded_host``) and the web systems (``mock_sites``). Helpers:

* :class:`Stream` — one SSE subscriber (``/teach/{id}/events`` or ``/runs/{id}/events``)
  in a background thread, recording ``(t, event, data)``; a door header per subscriber, so
  "Portal" and "Cowork" are two independent connections like the two real clients.
* :func:`tenant_config` — set / restore one ``tenant_config`` key through the product's
  own write door (``tenant_config_store.set_value`` ⇒ cache invalidated on every replica),
  run inside the api pod: the lane's lead-time / narrative / channel switches are DATA.
* :func:`fptchat` — the in-cluster FPT Chat stub (messages / reset), from the worker pod.
* :func:`secret_hits` — how often each sign-in secret appears in a full data dump of the
  cluster DB, and in the api / worker / gateway logs (post-lane scan, compared to the
  count before the lane — never printed).
* :func:`metric_names` — the ``agentos_*`` series present on the api + worker ``/metrics``.
"""
from __future__ import annotations

import json
import subprocess
import threading
import time
from typing import Any, Callable

import httpx

import device_e2e_lib as L

CTX = ["kubectl", "--context", L.T.KCTX]


def kexec(target: str, script: str, *args: str, container: str | None = None,
          timeout: int = 120) -> str:
    """``python -c script args…`` inside ``deploy/<target>`` (ns agentos)."""
    cmd = [*CTX, "exec", f"deploy/{target}", "-n", "agentos"]
    if container:
        cmd += ["-c", container]
    out = subprocess.run([*cmd, "--", "python", "-c", script, *args], capture_output=True,
                         text=True, timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(f"kexec {target}: {out.stderr.strip()[-600:]}")
    return out.stdout.strip()


_TENANT_CONFIG = """
import sys, json
from services.api.app import get_store
from services.runtime.tenant_config_store import get_value, set_value
store = get_store(); tenant, key, value = sys.argv[1], sys.argv[2], sys.argv[3]
before = get_value(store, tenant, key)
if value != "__read__":
    set_value(store, tenant, key, value)
print(json.dumps({"before": before}))
"""


def tenant_config(tenant: str, key: str, value: str | None) -> str | None:
    """Set ``key`` (``None`` = read only; ``""`` = unset) and return the previous value."""
    raw = kexec("agentos-api", _TENANT_CONFIG, tenant, key,
                "__read__" if value is None else value, container="api")
    return json.loads(raw.splitlines()[-1])["before"]


_HTTP = ("import sys, urllib.request\n"
         "req = urllib.request.Request(sys.argv[1], data=None if sys.argv[2] == 'GET' "
         "else b'{}', method=sys.argv[2], headers={'Content-Type': 'application/json'})\n"
         "print(urllib.request.urlopen(req, timeout=10).read().decode())\n")


def fptchat(path: str, method: str = "GET") -> dict:
    """The FPT Chat stub's control route, from the worker pod (ClusterIP only)."""
    url = f"http://fptchat-stub.agentos.svc.cluster.local:8000{path}"
    return json.loads(kexec("agentos-worker", _HTTP, url, method, container="worker"))


def _mock_pod_shape() -> tuple[str, dict]:
    """``(image, placement)`` of the running ``deploy/mcp-mock`` (install-all.sh step 10d):
    the stub runs on that same image (ECR, built in-cluster) and node placement — the
    manifest only carries the ``mcp-mock:dev`` / ``Never`` placeholders. Fails loud when
    the mocks are not deployed."""
    raw = subprocess.run([*CTX, "-n", "agentos", "get", "deploy/mcp-mock", "-o", "json"],
                         capture_output=True, text=True, check=True).stdout
    pod = json.loads(raw)["spec"]["template"]["spec"]
    placement = {k: pod[k] for k in ("nodeSelector", "tolerations") if pod.get(k)}
    return pod["containers"][0]["image"], placement


def ensure_fptchat_stub(repo: str) -> None:
    """Idempotent apply of the stub (ConfigMap from the script + Deployment/Service)."""
    src = f"{repo}/scripts/e2e/mock_sites/fptchat_stub.py"
    cm = subprocess.run([*CTX, "-n", "agentos", "create", "configmap", "fptchat-stub-src",
                         f"--from-file=fptchat_stub.py={src}", "--dry-run=client", "-o",
                         "yaml"], capture_output=True, text=True, check=True).stdout
    subprocess.run([*CTX, "apply", "-f", "-"], input=cm, capture_output=True, text=True,
                   check=True)
    image, placement = _mock_pod_shape()
    with open(f"{repo}/scripts/e2e/mock_sites/fptchat_stub.yaml", encoding="utf-8") as fh:
        manifest = (fh.read().replace("image: mcp-mock:dev", f"image: {image}")
                    .replace("imagePullPolicy: Never", "imagePullPolicy: IfNotPresent"))
    subprocess.run([*CTX, "apply", "-f", "-"], input=manifest, capture_output=True, text=True,
                   check=True)
    if placement:
        subprocess.run([*CTX, "-n", "agentos", "patch", "deploy/fptchat-stub", "--type",
                        "merge", "-p", json.dumps({"spec": {"template": {"spec": placement}}})],
                       capture_output=True, text=True, check=True)
    subprocess.run([*CTX, "-n", "agentos", "rollout", "status", "deploy/fptchat-stub",
                    "--timeout=120s"], capture_output=True, text=True, check=True)


def metric_names() -> set[str]:
    """Series names on the api (``:8000`` — the ingress refuses ``/api/metrics``) and the
    worker (``:9100``), read from inside each pod."""
    names: set[str] = set()
    text = kexec("agentos-api", _HTTP, "http://127.0.0.1:8000/metrics", "GET",
                 container="api", timeout=60)
    worker = kexec("agentos-worker", _HTTP, "http://127.0.0.1:9100/metrics", "GET",
                   container="worker", timeout=60)
    for line in (text + "\n" + worker).splitlines():
        if line and not line.startswith("#"):
            names.add(line.split("{", 1)[0].split(" ", 1)[0])
    return names


def secret_hits(secrets: list[str], since_s: int) -> dict[str, int]:
    """Occurrences of every secret: DB data dump + pod logs of the last ``since_s``.
    Returns ``{"db": n, "logs": n}`` (totals over all secrets; values never printed)."""
    import shlex

    patterns = " ".join(f"-e {shlex.quote(s)}" for s in secrets)
    dump = subprocess.run(
        L.T.pg_exec("sh", "-c", "pg_dump -U agentos -d agentos --data-only "
                    f"| grep -c -F {patterns}; true"),
        capture_output=True, text=True, timeout=600)
    db = int((dump.stdout.strip().splitlines() or ["0"])[-1] or 0)
    logs = 0
    for target in ("agentos-api", "agentos-worker", "agentos-edge-gateway",
                   "agentos-bff"):
        out = subprocess.run([*CTX, "logs", "-n", "agentos", f"deploy/{target}",
                              "--all-containers", f"--since={since_s}s"],
                             capture_output=True, text=True, timeout=120)
        logs += sum(out.stdout.count(s) for s in secrets)
    return {"db": db, "logs": logs}


class Stream:
    """One SSE subscriber in a thread. ``frames`` = ``[(t, event, data)]``."""

    def __init__(self, path: str, session: L.Session, *, door: str, last_id: str = "0") -> None:
        self.path, self.session, self.door = path, session, door
        self.frames: list[tuple[float, str, Any]] = []
        self._stop = threading.Event()
        self._last = last_id
        self.error: str | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                headers = {**self.session.headers, "X-AgentOS-Door": self.door,
                           "Accept": "text/event-stream", "Last-Event-ID": self._last}
                with L._client() as http, http.stream("GET", self.path, headers=headers,
                                                      timeout=httpx.Timeout(10, read=40)) as r:
                    if r.status_code != 200:
                        self.error = f"HTTP {r.status_code}"
                        time.sleep(1)
                        continue
                    event, data = "message", []
                    for line in r.iter_lines():
                        if self._stop.is_set():
                            return
                        if line.startswith("id:"):
                            self._last = line[3:].strip()
                        elif line.startswith("event:"):
                            event = line[6:].strip()
                        elif line.startswith("data:"):
                            data.append(line[5:].strip())
                        elif line == "" and data:
                            raw = "\n".join(data)
                            try:
                                parsed: Any = json.loads(raw)
                            except ValueError:
                                parsed = raw
                            # The run stream wraps its frames: {"event": kind, "data": {...}}.
                            if isinstance(parsed, dict) and set(parsed) >= {"event", "data"}:
                                event, parsed = str(parsed["event"]), parsed["data"]
                            self.frames.append((time.time(), event, parsed))
                            event, data = "message", []
            except (httpx.HTTPError, OSError) as exc:
                self.error = type(exc).__name__
                time.sleep(0.5)

    def wait(self, predicate: Callable[[str, Any], bool], *, timeout: float,
             after: float = 0.0) -> tuple[float, str, Any] | None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            for frame in list(self.frames):
                if frame[0] >= after and predicate(frame[1], frame[2]):
                    return frame
            time.sleep(0.05)
        return None

    def close(self) -> None:
        self._stop.set()
