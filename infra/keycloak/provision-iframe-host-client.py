#!/usr/bin/env python3
"""provision-iframe-host-client.py — let a web host's Keycloak client call the AgentOS API.

Spec ``docs/specs/kb-chat-mobile-embed.html`` §3d, R-14, AD-27, AD-28, task T-15 (#2849). A
web page that frames ``/embed-kb-chat.html`` hands the page its OWN access token of the AgentOS
realm (``ain-dev`` / ``ain-prod``). The API only accepts a token with ``aud`` ``agentos-api``
and a tenant group, so the host's client must emit the same human login claims as
``agentos-bff``. This script adds them — and that set of configured clients IS the allowlist
(AD-27): a client not run through here gets no ``agentos-api`` audience, so the API answers 401.

What it does, per ``--client <client_id>`` (repeatable), with the same transport, realm guard,
credentials and ``+ create`` / ``= ok`` reporter as ``provision_ain_realm.py``:

1. reads the client by ``clientId``. Missing ⇒ FAIL. The client belongs to the web host's team
   (public client, standard flow + PKCE, its redirect URIs / web origins): this script never
   creates it and never changes its settings, roles, default scopes or exchange permissions
   (AD-28);
2. for each human login mapper of ``agentos-bff`` (``_ain_realm_desired.human_mappers``:
   ``chain-groups`` tenant, ``identity-provider``, ``agentos-api-audience``, ``departments``):
   absent ⇒ POST (``--apply``) / reported ``+`` (``--plan``); present with the same
   ``protocolMapper`` and every desired config value ⇒ ``= ok``; present but different ⇒ FAIL,
   never overwritten (the host team may rely on it — a human decides). "Present" = same name,
   or (no such name) a mapper of the same type emitting the same claim / audience — so a
   hand-made equivalent is not doubled (two mappers for one claim overwrite each other).
   Config keys Keycloak or the host added beyond the desired ones are ignored.

``--apply`` runs the GET-only pass first and REFUSES before any write when it has a failure
(a missing client, a conflicting mapper), then writes, then verifies with a fresh GET-only pass
(fail-closed). Only GET and POST are sent; nothing is updated or removed.

The list of configured clients lives in the command line (and the handoff / issue), not in
code: adding a web host = running this script with one more ``--client`` after review.

CREDENTIALS: master admin from env ``KC_ADMIN_USER`` / ``KC_ADMIN_PASS`` or stdin
("user\\npass") — ``provision_ain_realm.get_token`` (never on the CLI, never printed).

API REFERENCES (Keycloak 24.0.5 — the CI server version), Admin REST API:
``GET /admin/realms/{realm}/clients?clientId=`` and
``GET|POST /admin/realms/{realm}/clients/{id}/protocol-mappers/models``
(``ProtocolMapperRepresentation``). https://www.keycloak.org/docs-api/24.0.5/rest-api/index.html

USAGE:
  python3 infra/keycloak/provision-iframe-host-client.py --client <id>     # offline desired state
  KC_URL=https://<keycloak> python3 infra/keycloak/provision-iframe-host-client.py --client <id> --plan
  KC_URL=https://<keycloak> python3 infra/keycloak/provision-iframe-host-client.py --client <id> --apply
  # prod: --realm ain-prod --allow-realm ain-prod
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request

import _ain_realm_desired as desired_state
import provision_ain_realm as ain

#: Same reason as ``provision-embed-client.py``: Cloudflare in front of the company Keycloak
#: answers 403 "error code: 1010" to the default ``Python-urllib/x`` User-Agent.
USER_AGENT = "agentos-keycloak-provisioner/1.0"


def _install_user_agent() -> None:
    opener = urllib.request.build_opener()
    opener.addheaders = [("User-Agent", USER_AGENT)]
    urllib.request.install_opener(opener)


def host_mappers() -> list[dict]:
    """The human login mappers of ``agentos-bff``, copied (the shared state stays intact)."""
    return [dict(m, config=dict(m.get("config") or {})) for m in desired_state.human_mappers()]


def plan(client_ids: tuple) -> dict:
    """Offline desired state (no Keycloak, no creds)."""
    return {
        "clients": {cid: {"must_exist": True, "settings": "unchanged (owned by the web host)",
                          "mappers_added_if_absent": [m["name"] for m in host_mappers()]}
                    for cid in client_ids},
        "never": ["create a client", "change client settings / roles / scopes",
                  "overwrite or remove a mapper"],
    }


def mapper_conflict(have: dict, want: dict) -> str:
    """Why an existing mapper cannot stand for ``want`` ('' = it can)."""
    if have.get("protocolMapper") != want["protocolMapper"]:
        return "is a %s mapper, want %s" % (have.get("protocolMapper"), want["protocolMapper"])
    cfg = have.get("config") or {}
    drift = sorted(k for k, v in want["config"].items() if str(cfg.get(k)) != str(v))
    if drift:
        return "config differs on %s" % ", ".join(
            "%s (have %r, want %r)" % (k, cfg.get(k), want["config"][k]) for k in drift)
    return ""


def _find_mapper(have: list[dict], want: dict) -> dict | None:
    by_name = next((m for m in have if m.get("name") == want["name"]), None)
    if by_name is not None:
        return by_name
    key = desired_state._mapper_key(want)
    return next((m for m in have if desired_state._mapper_key(m) == key), None)


# ── Keycloak calls ───────────────────────────────────────────────────────────

def ensure_client(kc: ain.KC, cid: str) -> None:
    """Add the absent login mappers to ONE existing client; never touch anything else."""
    client = kc.find_client(cid)
    if client is None:
        kc.fail("client %s" % cid, "not found in realm %s — the web host team creates it "
                "(this script never creates a client)" % kc.realm)
        return
    kc.report("=", "client %s exists (settings left as they are)" % cid)
    path = "/clients/%s/protocol-mappers/models" % client["id"]
    have = kc.get(path) or []
    for want in host_mappers():
        what = "mapper %s on %s" % (want["name"], cid)
        cur = _find_mapper(have, want)
        if cur is None:
            kc.create(path, want, what)
            continue
        why = mapper_conflict(cur, want)
        label = "" if cur.get("name") == want["name"] else " (as %s)" % cur.get("name")
        if why:
            kc.fail(what + label, why + " — not overwritten; align it by hand or rename it")
        else:
            kc.report("=", what + label)


def ensure(kc: ain.KC, client_ids: tuple) -> None:
    for cid in client_ids:
        ensure_client(kc, cid)


def verify(kc: ain.KC, client_ids: tuple) -> None:
    """Fail-CLOSED post-apply gate: a fresh GET-only pass must find nothing to do."""
    check = ain.KC(kc.base, kc.realm, kc.token, dry=True, quiet=True, renew=kc.renew)
    ensure(check, client_ids)
    pending = check.counts["+"] + check.counts["~"]
    if pending or check.failures:
        sys.exit("VERIFY FAIL: %d item(s) still differ after apply; failures=%s — re-run --plan"
                 % (pending, check.failures))
    print("verify OK — all %d item(s) = ok" % check.counts["="])


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--realm", default=ain._env("KC_REALM", ain.DEFAULT_REALM))
    ap.add_argument("--allow-realm", default="",
                    help="required (same value) for any realm other than %s" % ain.DEFAULT_REALM)
    ap.add_argument("--url", default=ain._env("KC_URL"), help="Keycloak base URL (env KC_URL)")
    ap.add_argument("--client", action="append", required=True, metavar="CLIENT_ID",
                    help="clientId of an EXISTING web-host client (repeatable)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--plan", "--check", "--dry-run", dest="plan", action="store_true",
                      help="connect, GET only, print + create / = ok / ! FAIL per item")
    mode.add_argument("--apply", action="store_true", help="write (POST only), then verify")
    return ap.parse_args(argv)


def main(argv=None) -> None:
    a = parse_args(argv)
    client_ids = tuple(dict.fromkeys(c.strip() for c in a.client))
    if not all(client_ids):
        sys.exit("--client must not be empty")
    if a.realm != ain.DEFAULT_REALM and a.allow_realm != a.realm:
        sys.exit("refusing realm %r: only %r by default — pass --allow-realm %s to target it"
                 % (a.realm, ain.DEFAULT_REALM, a.realm))
    if not (a.plan or a.apply):
        print(json.dumps(plan(client_ids), indent=2, ensure_ascii=False))
        print("\n(use --plan or --apply with --url/KC_URL to act)")
        return
    if not a.url:
        sys.exit("--url or KC_URL required for --plan/--apply")
    _install_user_agent()
    renew = lambda: ain.get_token(a.url)   # noqa: E731
    kc = ain.KC(a.url, a.realm, ain.get_token(a.url), dry=not a.apply, renew=renew)
    print("== %s web-host client(s) %s on realm '%s' @ %s =="
          % ("APPLY" if a.apply else "PLAN", ", ".join(client_ids), a.realm, a.url))
    if a.apply:
        pre = ain.KC(kc.base, kc.realm, kc.token, dry=True, quiet=True, renew=renew)
        ensure(pre, client_ids)
        if pre.failures:
            sys.exit("REFUSING --apply (nothing written): " + "; ".join(pre.failures))
        kc.token = pre.token   # renewed by the pre-pass if it outlived the admin token
    ensure(kc, client_ids)
    c = kc.counts
    print("summary: %d create, %d update, %d ok, %d failed"
          % (c["+"], c["~"], c["="], len(kc.failures)))
    if kc.failures:
        sys.exit(1)
    if a.apply:
        verify(kc, client_ids)


if __name__ == "__main__":
    main()
