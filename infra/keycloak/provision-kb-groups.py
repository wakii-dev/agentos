#!/usr/bin/env python3
"""provision-kb-groups.py — KB authorization groups ``kb/<department>/<author|lead>``.

ADR-0097 / spec kb-doc-faq-lifecycle T-12. AgentOS holds NO authorization data: who is
Cấp 1 (``author``) / Cấp 2 (``lead``) of which department is read from the token
(``services/runtime/knowledge/kb_claims.py``; contract
``docs/integrations/kb-authorization-claims.md``). Where the company IAM does not push
those groups (kind, ain-dev), this idempotent Admin-REST upsert creates them in Keycloak.
Desired state:

1. groups ``/kb/<department>/<level>`` for every ``--group`` and every ``--assign``
   (department = ``kb_category.owner_department_slug``, English kebab-case);
2. a FULL-PATH ``groups`` token mapper on every human client (``agentos-bff``,
   ``rai-cowork`` — ``_chain_groups.HUMAN_CLIENTS`` / ``CHAIN_GROUPS_MAPPER``; a v2-style
   equivalent counts);
3. each ``--assign <username>=kb/<department>/<level>`` user joined to that group.

NEVER removes (no DELETE: a stale membership is reported, the identity admin removes it).
Plan (GET only) is the default; ``--apply`` writes, re-plans (must be all ``= ok``).

Two targets, one reconcile (the ``provision_ain_realm.KC`` reporter):

* **remote realm** (``--url`` / ``KC_URL``; ain-dev): master-admin credentials from env
  ``KC_ADMIN_USER``/``KC_ADMIN_PASS`` or stdin ``user\\npass`` — never on the CLI, never
  printed. Realm defaults to ain-dev; any other realm also needs ``--allow-realm <same>``.
  No default assignments — pass ``--assign`` explicitly for each test user.
* **in-cluster Keycloak** (no URL): port-forward into the allowlisted sandbox context (the
  guard of ``provision-rai-cowork.py``; ``eks-agentos-dev``, which runs no Keycloak today —
  use the remote mode with the CI realm there). Without ``--assign`` it applies
  :data:`KIND_PRESET` (the seed users of ``infra/keycloak/realm-export.json``).

    KC_URL=https://<keycloak> python3 provision-kb-groups.py \\
        --assign hr.operator=kb/hr/author --assign hr.lead=kb/hr/lead  < creds   # plan
    KC_URL=https://<keycloak> python3 provision-kb-groups.py --apply --assign ...  < creds
    python3 provision-kb-groups.py --apply                     # in-cluster, realm agentos

Exit 1 on any failure.
"""
from __future__ import annotations

import argparse
import importlib.util
import pathlib
import re
import sys
import urllib.parse

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))  # sibling modules of the ops CLIs

import _ain_realm_desired as desired_state  # noqa: E402
import provision_ain_realm as ain  # noqa: E402
from _chain_groups import CHAIN_GROUPS_MAPPER, HUMAN_CLIENTS  # noqa: E402

ROOT = "kb"
LEVELS = ("author", "lead")
#: Same shape as ``kb_category.owner_department_slug`` (``DEPARTMENT_SLUG_PATTERN``).
_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
KIND_REALM = "agentos"
BANNED = ("agentops", "master")
#: kind seed users → their KB group (the HR 2-level chain + one more department for the
#: cross-department refusal test). Kept consistent with ``scripts/seed_db.py``
#: ``KB_DEMO_DEPARTMENT_CATEGORIES`` (category → owner department).
KIND_PRESET = (("hr.operator", "kb/hr/author"), ("hr.lead", "kb/hr/lead"),
               ("finance.lead", "kb/finance-accounting/lead"))


def parse_group(value: str) -> tuple[str, str]:
    """``kb/<department>/<level>`` (leading ``/`` optional) → ``(department, level)``."""
    parts = value.strip().removeprefix("/").split("/")
    if len(parts) != 3 or parts[0] != ROOT or not _SLUG.match(parts[1]) \
            or parts[2] not in LEVELS:
        raise ValueError("group %r is not kb/<department>/<author|lead> (department = "
                         "English kebab-case)" % value)
    return parts[1], parts[2]


def parse_assign(value: str) -> tuple[str, tuple[str, str]]:
    user, sep, group = value.partition("=")
    if not sep or not user.strip():
        raise ValueError("--assign must be <username>=kb/<department>/<level>, got %r" % value)
    return user.strip(), parse_group(group)


def _child(kc, parent_id: str | None, name: str, path: str) -> dict | None:
    if parent_id is None:
        hits = kc.get("/groups?search=%s&max=500" % urllib.parse.quote(name)) or []
    else:
        hits = kc.get("/groups/%s/children?max=500" % parent_id) or []
    return next((g for g in hits if g.get("name") == name and g.get("path") == path), None)


_PLANNED = "<planned>"


def ensure_group(kc, department: str, level: str, known: dict) -> str | None:
    """``/kb/<department>/<level>`` (create-if-missing, top-down); its id, ``None`` while
    only planned. ``known`` caches ``path -> id`` so each group is reported once."""
    parent_id = None
    path = ""
    for name in (ROOT, department, level):
        path += "/" + name
        what = "group " + path
        if path in known:
            parent_id = known[path]
            continue
        group = None if parent_id == _PLANNED else _child(kc, parent_id, name, path)
        if group is not None:
            kc.report("=", what)
        elif parent_id == _PLANNED:
            kc.report("+", what)
        else:
            owner = "/groups" if parent_id is None else "/groups/%s/children" % parent_id
            kc.create(owner, {"name": name}, what)
            group = None if kc.dry else _child(kc, parent_id, name, path)
            if group is None and not kc.dry:
                kc.fail(what, "not readable after create")
                return None
        parent_id = known[path] = group["id"] if group else _PLANNED
    return None if parent_id == _PLANNED else parent_id


def ensure_mappers(kc) -> None:
    for client_id in HUMAN_CLIENTS:
        client = kc.find_client(client_id)
        if client is None:
            kc.fail("groups mapper on %s" % client_id, "client missing")
            continue
        desired_state.reconcile_mappers(kc, client["id"], client_id, [CHAIN_GROUPS_MAPPER])


def ensure_member(kc, username: str, path: str, group_id: str | None) -> None:
    what = "member %s of %s" % (username, path)
    users = [u for u in (kc.get("/users?username=%s&exact=true"
                                % urllib.parse.quote(username)) or [])
             if u.get("username") == username]
    if not users:
        kc.fail(what, "user not found in realm %s" % kc.realm)
        return
    joined = {g.get("path") for g in (kc.get("/users/%s/groups?max=1000" % users[0]["id"])
                                      or [])}
    if path in joined:
        kc.report("=", what)
    elif group_id is None:
        kc.report("+", what)                         # the group itself is only planned
    else:
        kc.attach("/users/%s/groups/%s" % (users[0]["id"], group_id), what)


def reconcile(kc, groups: list[tuple[str, str]], assigns: list[tuple[str, tuple[str, str]]]):
    ensure_mappers(kc)
    ids, known = {}, {}
    for dept, level in sorted(set(groups) | {g for _, g in assigns}):
        ids[(dept, level)] = ensure_group(kc, dept, level, known)
    for user, (dept, level) in assigns:
        ensure_member(kc, user, "/%s/%s/%s" % (ROOT, dept, level), ids.get((dept, level)))


def run(kc, apply: bool, groups, assigns) -> int:
    print("== %s KB groups on realm '%s' ==" % ("APPLY" if apply else "PLAN", kc.realm))
    reconcile(kc, groups, assigns)
    c = kc.counts
    print("summary: %d create, %d update, %d ok, %d failed"
          % (c["+"], c["~"], c["="], len(kc.failures)))
    if kc.failures or not apply:
        return 1 if kc.failures else 0
    check = ain.KC(kc.base, kc.realm, kc.token, dry=True, quiet=True, renew=kc.renew)
    reconcile(check, groups, assigns)
    pending = check.counts["+"] + check.counts["~"]
    if pending or check.failures:
        print("VERIFY FAIL: %d item(s) still differ after apply; failures=%s"
              % (pending, check.failures))
        return 1
    print("verify OK — all %d item(s) = ok" % check.counts["="])
    return 0


def _guard_realm(realm: str, allow: str, remote: bool) -> None:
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


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default=ain._env("KC_URL"),
                    help="Keycloak base URL (env KC_URL); omit for an in-cluster Keycloak")
    ap.add_argument("--realm", default="", help="default: ain-dev (remote) / agentos (in-cluster)")
    ap.add_argument("--allow-realm", default="",
                    help="required (same value) for a remote realm other than ain-dev")
    ap.add_argument("--group", action="append", default=[],
                    help="kb/<department>/<author|lead> to create (repeatable)")
    ap.add_argument("--assign", action="append", default=[],
                    help="<username>=kb/<department>/<level> (repeatable); kind default: preset")
    ap.add_argument("--context", default="eks-agentos-dev", help="in-cluster mode only")
    ap.add_argument("--namespace", default="agentos-infra", help="in-cluster mode only")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--plan", "--dry-run", dest="plan", action="store_true",
                      help="GET only (the default)")
    mode.add_argument("--apply", action="store_true", help="write, re-plan, verify")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    a = parse_args(argv)
    remote = bool(a.url)
    realm = a.realm or (ain.DEFAULT_REALM if remote else KIND_REALM)
    _guard_realm(realm, a.allow_realm, remote)
    try:
        groups = [parse_group(g) for g in a.group]
        raw = a.assign or ([] if remote else ["%s=%s" % pair for pair in KIND_PRESET])
        assigns = [parse_assign(v) for v in raw]
    except ValueError as exc:
        sys.exit(str(exc))
    if not groups and not assigns:
        sys.exit("nothing to do: pass --group and/or --assign")
    if remote:
        kc = ain.KC(a.url, realm, ain.get_token(a.url), dry=not a.apply,
                    renew=lambda: ain.get_token(a.url))
        return run(kc, a.apply, groups, assigns)
    kind = _kind_module()
    kind.assert_target_sandbox(a.context, a.namespace, realm)
    forward = kind.PortForward(a.context, a.namespace, 0)
    try:
        forward.__enter__()
        forward.wait_ready(realm)

        def token() -> str:
            return kind.admin_token(forward.base, a.context, a.namespace)
        kc = ain.KC(forward.base, realm, token(), dry=not a.apply, renew=token)
        return run(kc, a.apply, groups, assigns)
    finally:
        forward.__exit__()


if __name__ == "__main__":
    sys.exit(main())
