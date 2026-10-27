"""Desired state of the AgentOS v3 clients in the shared ``ain-*`` realm + the generic
reconcile steps used by ``provision_ain_realm.py`` (spec v3-identity-access-layer R-2 /
D-5, closes TD-0634).

Every step reports ONE line per item through the ``KC`` reporter of the CLI:
``+ create`` (absent), ``~ update`` (present, drifted) or ``= ok`` (matches). Only GET /
POST / PUT are ever sent; nothing is removed (redirect URIs, scopes and mappers are
additive — an object someone added by hand is left alone).

SHAPE SOURCES (one copy each, the same ones kind runs on):
* ``agentos-bff`` client + its mappers ← ``agentos-realm.template.json`` (the shape
  SoT ``provision-bff-client.py`` already reconciles kind from).
* ``rai-cowork`` client + its client scopes ← ``provision-rai-cowork.py::desired_client``
  / ``WANTED_*_SCOPES``.
* ``agentos-api`` client roles ← ``services.api.auth.VALID_ROLES − IMPLICIT_ROLES`` (the
  implicit ``tenant.member`` is server-derived, never a Keycloak role).
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from _client_scopes import resolve_scopes, sync_client_scopes

_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parents[1]
TEMPLATE = _HERE / "agentos-realm.template.json"

API_CLIENT = "agentos-api"
BFF_CLIENT = "agentos-bff"
COWORK_CLIENT = "rai-cowork"
#: Mappers every human login client needs (template names). ``chain-groups`` = tenant
#: (TD-0628, full path); ``identity-provider`` = ``/auth/me.identity_provider``;
#: ``agentos-api-audience`` = API ``verify_aud``; ``departments`` = KB scope hint
#: (ADR-0054). The ``chain`` attribute mapper is NOT needed: humans' tenant is group-only.
HUMAN_MAPPER_NAMES = ("chain-groups", "identity-provider", "agentos-api-audience",
                      "departments")
#: Client scopes the BFF login needs (``roles`` ⇒ ``resource_access``; ``basic`` ⇒ ``sub``).
BFF_DEFAULT_SCOPES = ("basic", "profile", "email", "roles")
#: Keycloak stores these attributes as one ``##``-joined list — compared as a set.
_LIST_ATTRIBUTES = frozenset({"post.logout.redirect.uris"})
#: Client members never diffed: identity / cosmetic / handled by a sub-resource.
_NOT_DIFFED = frozenset({"clientId", "name", "description", "protocolMappers"})


def app_roles() -> list[str]:
    """``agentos-api`` client roles = ``VALID_ROLES − IMPLICIT_ROLES`` (single source).
    Import failure propagates — no hand-copied fallback list."""
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    from services.api.auth import IMPLICIT_ROLES, VALID_ROLES

    return sorted(VALID_ROLES - IMPLICIT_ROLES)


def normalize_origin(raw: str) -> str:
    """``<scheme>://<host[:port]>`` of the Portal; anything else is refused."""
    parts = urlsplit((raw or "").strip())
    if (parts.scheme not in ("https", "http") or not parts.netloc
            or parts.path not in ("", "/") or parts.query or parts.fragment):
        raise ValueError("web origin must be scheme://host[:port], got %r" % raw)
    return "%s://%s" % (parts.scheme, parts.netloc)


def _template_client(client_id: str, origin: str) -> dict:
    raw = TEMPLATE.read_text(encoding="utf-8").replace("${WEB_ORIGIN}", origin)
    hits = [c for c in json.loads(raw)["clients"] if c.get("clientId") == client_id]
    if len(hits) != 1:
        raise ValueError("%s must define exactly one %s client" % (TEMPLATE.name, client_id))
    return hits[0]


def human_mappers() -> list[dict]:
    have = {m["name"]: m for m in _template_client(BFF_CLIENT, "")["protocolMappers"]}
    missing = [n for n in HUMAN_MAPPER_NAMES if n not in have]
    if missing:
        raise ValueError("%s %s lacks mapper(s) %s" % (TEMPLATE.name, BFF_CLIENT, missing))
    return [have[n] for n in HUMAN_MAPPER_NAMES]


def _cowork_module():
    spec = importlib.util.spec_from_file_location("_kc_cowork", _HERE / "provision-rai-cowork.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def v3_clients(origin: str) -> list[dict]:
    """``[{client, mappers, scopes}]`` for the v3 login clients.

    ``fullScopeAllowed=True`` on both: kind runs with Keycloak's default (the template
    does not override it) and that is what lets the user's ``agentos-api`` client roles
    reach ``resource_access`` — the alternative (scope-mapping every role) would have to
    be re-synced each time ``VALID_ROLES`` grows.
    """
    bff = {k: v for k, v in _template_client(BFF_CLIENT, origin).items()
           if k != "protocolMappers"}
    bff["fullScopeAllowed"] = True
    cowork = _cowork_module()
    rai = dict(cowork.desired_client(), fullScopeAllowed=True)
    mappers = human_mappers()
    return [
        {"client": bff, "mappers": mappers, "scopes": {"default": BFF_DEFAULT_SCOPES}},
        {"client": rai, "mappers": mappers,
         "scopes": {"default": tuple(cowork.WANTED_DEFAULT_SCOPES),
                    "optional": tuple(cowork.WANTED_OPTIONAL_SCOPES)}},
    ]


# ── Generic reconcile steps ──────────────────────────────────────────────────

def _split(value) -> set:
    return {v for v in str(value or "").split("##") if v}


def client_changes(existing: dict, desired: dict) -> tuple[list[str], dict]:
    """(human-readable drift, PUT body). Lists/list-attributes are unioned, never
    shrunk; the body carries neither ``secret`` nor ``protocolMappers``."""
    changes: list[str] = []
    body = {k: v for k, v in existing.items() if k not in ("secret", "protocolMappers")}
    for key, want in desired.items():
        if key in _NOT_DIFFED:
            continue
        have = existing.get(key)
        if key == "attributes":
            attrs = dict(have or {})
            for name, value in want.items():
                if name in _LIST_ATTRIBUTES:
                    if not _split(value) <= _split(attrs.get(name)):
                        attrs[name] = "##".join(sorted(_split(attrs.get(name)) | _split(value)))
                        changes.append("attributes.%s += %s" % (name, value))
                elif str(attrs.get(name)) != str(value):
                    changes.append("attributes.%s: %r -> %r" % (name, attrs.get(name), value))
                    attrs[name] = value
            body["attributes"] = attrs
        elif isinstance(want, list):
            missing = [v for v in want if v not in (have or [])]
            if missing:
                changes.append("%s += %s" % (key, missing))
                body[key] = list(have or []) + missing
        elif have != want:
            changes.append("%s: %r -> %r" % (key, have, want))
            body[key] = want
    return changes, body


def _mapper_key(mapper: dict) -> tuple:
    cfg = mapper.get("config") or {}
    return (mapper.get("protocolMapper"),
            cfg.get("claim.name") or cfg.get("included.client.audience"))


def reconcile_mappers(kc, uuid: str | None, client_id: str, mappers: list[dict],
                      owner: str = "/clients") -> None:
    """Match by name, else by (type, claim/audience) so a hand-made equivalent (e.g. a
    v2 ``groups`` mapper) counts as present; drifted config is merged, never replaced.
    ``owner`` = ``/clients`` or ``/client-scopes`` (same protocol-mapper sub-resource)."""
    if uuid is None:   # client itself is only planned
        for want in mappers:
            kc.report("+", "mapper %s on %s" % (want["name"], client_id))
        return
    path = "%s/%s/protocol-mappers/models" % (owner, uuid)
    have = kc.get(path) or []
    for want in mappers:
        what = "mapper %s on %s" % (want["name"], client_id)
        cur = next((m for m in have if m.get("name") == want["name"]), None)
        if cur is not None and cur.get("protocolMapper") != want["protocolMapper"]:
            kc.fail(what, "name taken by a %s mapper" % cur.get("protocolMapper"))
            continue
        cur = cur or next((m for m in have if _mapper_key(m) == _mapper_key(want)), None)
        if cur is None:
            kc.create(path, want, what)
            continue
        cfg = cur.get("config") or {}
        drift = sorted(k for k, v in want["config"].items() if str(cfg.get(k)) != str(v))
        if drift:
            kc.update("%s/%s" % (path, cur["id"]), dict(cur, config={**cfg, **want["config"]}),
                      what, "config " + ", ".join(drift))
        else:
            kc.report("=", what + ("" if cur.get("name") == want["name"]
                                   else " (as %s)" % cur.get("name")))


def reconcile_scopes(kc, uuid: str | None, client_id: str, scopes: dict) -> None:
    """Attach scopes through the client's sub-resource (a client PUT ignores them —
    see ``_client_scopes``). Scopes the realm lacks are reported and skipped."""
    for kind, wanted in scopes.items():
        names = resolve_scopes(kc, kc.realm, wanted, kc.note)
        missing = (names if uuid is None else
                   sync_client_scopes(kc, kc.realm, uuid, kind, names, False, kc.note_quiet))
        for name in names:
            what = "%s scope %s on %s" % (kind, name, client_id)
            kc.report("+" if name in missing else "=", what)
        if missing and uuid is not None and not kc.dry:
            left = sync_client_scopes(kc, kc.realm, uuid, kind, names, True, kc.note_quiet)
            for name in left:
                kc.fail("%s scope %s on %s" % (kind, name, client_id), "still not attached")


def reconcile_client(kc, spec: dict) -> None:
    """Create-or-update one client, then its mappers and scopes."""
    desired = spec["client"]
    cid = desired["clientId"]
    existing = kc.find_client(cid)
    if existing is None:
        kc.create("/clients", dict(desired, enabled=desired.get("enabled", True)),
                  "client %s" % cid)
        existing = None if kc.dry else kc.find_client(cid)
        if existing is None and not kc.dry:
            kc.fail("client %s" % cid, "not readable after create")
            return
    else:
        changes, body = client_changes(existing, desired)
        if changes:
            kc.update("/clients/%s" % existing["id"], body, "client %s" % cid,
                      "; ".join(changes))
        else:
            kc.report("=", "client %s" % cid)
    uuid = existing["id"] if existing else None
    reconcile_mappers(kc, uuid, cid, spec["mappers"])
    reconcile_scopes(kc, uuid, cid, spec["scopes"])
