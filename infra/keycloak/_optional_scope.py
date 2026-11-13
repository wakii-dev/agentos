"""_optional_scope.py — ONE reconcile for an OPTIONAL client scope on the runtime clients.

Shared by the ops CLIs that opt the tenant runtime identity (``agentos-runtime-<chain>``)
into a narrow capability with a client-credentials ``scope=`` request — never by default:

* ``provision-mcp-external-scope.py`` — ``agentos-mcp-external-gateway`` (+ audience mapper;
  spec mcp-external-gateway R-4, TD-2083);
* ``provision-kb-replay-scope.py`` — ``kb-regression-replay`` (no mapper: the API admits the
  scope NAME in the token's ``scope`` claim; spec kb-learning-loop R-3).

Desired state per :class:`OptionalScope`:

1. the client scope (openid-connect, ``include.in.token.scope=true`` so its name lands in the
   ``scope`` claim, not on the consent screen) with exactly its ``mappers``;
2. attached OPTIONAL to every runtime client. Found among a client's DEFAULT scopes ⇒ FAIL
   (fix by hand) — like ``provision_ain_realm.py`` this never removes anything;
3. verified with Keycloak's own example-token evaluation of each runtime client's service
   account: :attr:`OptionalScope.present` holds WITH the scope and not WITHOUT it.

Why not ``agentos-realm.template.json``: a realm import that lists ``clientScopes`` replaces
Keycloak's built-in scopes (``roles`` ⇒ no ``realm_access.roles`` ⇒ every RBAC rule breaks).

Targets: a remote realm (``--url`` / ``KC_URL``; master-admin creds via env
``KC_ADMIN_USER``/``KC_ADMIN_PASS`` or stdin — never on the CLI, never printed; default realm
ain-dev, any other needs ``--allow-realm <same>``) or an in-cluster Keycloak (no URL: port-forward
+ the cluster's admin Secret, allowlisted sandbox only — ``eks-agentos-dev``, which runs no
Keycloak today, so use ``--url`` with the CI realm there). GET/POST/PUT only.
"""
from __future__ import annotations

import argparse
import copy
import dataclasses
import importlib.util
import pathlib
import sys
import urllib.parse
from typing import Callable

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))  # sibling modules of the ops CLIs

import _ain_realm_desired as desired_state  # noqa: E402
import provision_ain_realm as ain  # noqa: E402

RUNTIME_CLIENTS = tuple(f"agentos-runtime-{c}" for c in ain.CHAINS)
KIND_REALM = "agentos"
BANNED = ("agentops", "master")
SCOPE_ATTRIBUTES = {"include.in.token.scope": "true", "display.on.consent.screen": "false"}


def token_audiences(token: dict) -> set:
    aud = token.get("aud") or []
    return {aud} if isinstance(aud, str) else set(aud)


def token_scopes(token: dict) -> set:
    return set(str(token.get("scope") or "").split())


@dataclasses.dataclass(frozen=True)
class OptionalScope:
    name: str
    description: str
    mappers: tuple[dict, ...]
    #: what the example token must show WITH the scope (and must not WITHOUT it)
    present: Callable[[dict], bool]
    #: label of that evidence in the verify lines (e.g. ``audience X``)
    evidence: str
    #: renders the observed claim for a verify / FAIL line
    observed: Callable[[dict], list]

    def desired_scope(self) -> dict:
        return {"name": self.name, "protocol": "openid-connect",
                "description": self.description, "attributes": dict(SCOPE_ATTRIBUTES)}


def _find_scope(kc, spec: OptionalScope) -> dict | None:
    return next((s for s in (kc.get("/client-scopes") or []) if s.get("name") == spec.name),
                None)


def reconcile_scope(kc, spec: OptionalScope) -> str | None:
    """The scope + its mappers; returns the scope id (``None`` while only planned)."""
    what = "client scope %s" % spec.name
    scope = _find_scope(kc, spec)
    want = spec.desired_scope()
    if scope is None:
        kc.create("/client-scopes", want, what)
        scope = None if kc.dry else _find_scope(kc, spec)
        if scope is None and not kc.dry:
            kc.fail(what, "not readable after create")
    else:
        attrs = scope.get("attributes") or {}
        drift = sorted(k for k, v in want["attributes"].items() if attrs.get(k) != v)
        if scope.get("protocol") != want["protocol"]:
            drift.insert(0, "protocol")
        if drift:
            kc.update("/client-scopes/%s" % scope["id"],
                      dict(scope, protocol=want["protocol"],
                           attributes={**attrs, **want["attributes"]}),
                      what, ", ".join(drift))
        else:
            kc.report("=", what)
    sid = scope["id"] if scope else None
    if spec.mappers:
        desired_state.reconcile_mappers(kc, sid, what, copy.deepcopy(list(spec.mappers)),
                                        owner="/client-scopes")
    return sid


def reconcile_clients(kc, spec: OptionalScope, sid: str | None) -> None:
    """OPTIONAL on every runtime client; DEFAULT is refused (never auto-removed)."""
    for client_id in RUNTIME_CLIENTS:
        what = "optional scope %s on %s" % (spec.name, client_id)
        client = kc.find_client(client_id)
        if client is None:
            kc.fail(what, "client %s missing — run provision_ain_realm.py first" % client_id)
            continue
        base = "/clients/%s" % client["id"]
        default = {s.get("name") for s in (kc.get(base + "/default-client-scopes") or [])}
        if spec.name in default:
            kc.fail(what, "attached as DEFAULT — every token would carry it; "
                          "detach it from Default by hand (this provisioner never removes)")
            continue
        optional = {s.get("name") for s in (kc.get(base + "/optional-client-scopes") or [])}
        if spec.name in optional:
            kc.report("=", what)
        elif sid is None:
            kc.report("+", what)              # the scope itself is only planned
        else:
            kc.attach("%s/optional-client-scopes/%s" % (base, sid), what)


def reconcile(kc, spec: OptionalScope) -> None:
    reconcile_clients(kc, spec, reconcile_scope(kc, spec))


def _example_token(kc, uuid: str, user_id: str, scope: str) -> dict:
    return kc.get("/clients/%s/evaluate-scopes/generate-example-access-token?scope=%s"
                  "&userId=%s" % (uuid, urllib.parse.quote(scope), user_id)) or {}


def verify_tokens(kc, spec: OptionalScope) -> None:
    """Keycloak's own example token: evidence WITH the scope, absent WITHOUT it."""
    for client_id in RUNTIME_CLIENTS:
        what = "%s of %s" % (spec.evidence, client_id)
        client = kc.find_client(client_id)
        user = client and kc.get("/clients/%s/service-account-user" % client["id"])
        if not (client and user):
            kc.fail(what, "client or its service account missing")
            continue
        with_scope = _example_token(kc, client["id"], user["id"], "openid " + spec.name)
        without = _example_token(kc, client["id"], user["id"], "openid")
        if not spec.present(with_scope):
            kc.fail(what, "not added by scope %s (%s)" % (spec.name, spec.observed(with_scope)))
        elif spec.present(without):
            kc.fail(what, "a DEFAULT token carries it — must be opt-in only")
        else:
            print("  verified %s: with scope %s, default %s"
                  % (client_id, spec.observed(with_scope), spec.observed(without)))


def run(kc, apply: bool, spec: OptionalScope) -> int:
    """Plan or apply; on apply re-plan (all ``= ok``) + verify. Returns the exit code."""
    print("== %s %s on realm '%s' ==" % ("APPLY" if apply else "PLAN", spec.name, kc.realm))
    reconcile(kc, spec)
    c = kc.counts
    print("summary: %d create, %d update, %d ok, %d failed"
          % (c["+"], c["~"], c["="], len(kc.failures)))
    if kc.failures:
        return 1
    if not apply:
        if c["+"] + c["~"] == 0:
            verify_tokens(kc, spec)           # read-only evidence once nothing is pending
        return 1 if kc.failures else 0
    check = ain.KC(kc.base, kc.realm, kc.token, dry=True, quiet=True, renew=kc.renew)
    reconcile(check, spec)
    pending = check.counts["+"] + check.counts["~"]
    if pending or check.failures:
        print("VERIFY FAIL: %d item(s) still differ after apply; failures=%s"
              % (pending, check.failures))
        return 1
    verify_tokens(check, spec)
    if check.failures:
        for line in check.failures:
            print("! FAIL   " + line)
        return 1
    print("verify OK — all %d item(s) = ok" % check.counts["="])
    return 0


def guard_realm(realm: str, allow: str, remote: bool) -> None:
    if any(b in realm.lower() for b in BANNED):
        sys.exit("refusing realm %r" % realm)
    if remote and realm != ain.DEFAULT_REALM and allow != realm:
        sys.exit("refusing realm %r: only %r by default — pass --allow-realm %s to target it "
                 "explicitly" % (realm, ain.DEFAULT_REALM, realm))


def _kind_module():
    spec = importlib.util.spec_from_file_location("_kc_cowork", _HERE / "provision-rai-cowork.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # the sandbox guard, port-forward and admin token (one copy)
    return mod


def parse_args(description: str, argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--url", default=ain._env("KC_URL"),
                    help="Keycloak base URL (env KC_URL); omit for an in-cluster Keycloak")
    ap.add_argument("--realm", default="", help="default: ain-dev (remote) / agentos (in-cluster)")
    ap.add_argument("--allow-realm", default="",
                    help="required (same value) for a remote realm other than ain-dev")
    ap.add_argument("--context", default="eks-agentos-dev", help="in-cluster mode only")
    ap.add_argument("--namespace", default="agentos-infra", help="in-cluster mode only")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--plan", "--dry-run", dest="plan", action="store_true",
                      help="GET only (the default)")
    mode.add_argument("--apply", action="store_true", help="write, re-plan, verify")
    return ap.parse_args(argv)


def main(spec: OptionalScope, description: str, argv=None) -> int:
    a = parse_args(description, argv)
    remote = bool(a.url)
    realm = a.realm or (ain.DEFAULT_REALM if remote else KIND_REALM)
    guard_realm(realm, a.allow_realm, remote)
    if remote:
        kc = ain.KC(a.url, realm, ain.get_token(a.url), dry=not a.apply,
                    renew=lambda: ain.get_token(a.url))
        return run(kc, a.apply, spec)
    kind = _kind_module()
    kind.assert_target_sandbox(a.context, a.namespace, realm)
    forward = kind.PortForward(a.context, a.namespace, 0)
    try:
        forward.__enter__()
        forward.wait_ready(realm)

        def token() -> str:
            return kind.admin_token(forward.base, a.context, a.namespace)
        kc = ain.KC(forward.base, realm, token(), dry=not a.apply, renew=token)
        return run(kc, a.apply, spec)
    finally:
        forward.__exit__()
