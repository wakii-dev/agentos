"""Tenant-group helpers shared by the LOCAL Keycloak provisioning scripts (TD-0628).

A HUMAN token's tenant comes ONLY from membership of exactly one ``/chains/<tenant>``
group (``services/api/auth_claims.py::_derive_chain``); the ``chain`` user attribute is
no longer trusted for humans. So every seeded human must sit in exactly one chain group,
and the human-facing clients must emit the ``groups`` claim with FULL paths.

ONE definition of the group-membership mapper (``CHAIN_GROUPS_MAPPER``) — the realm
template carries the same shape for a fresh import; ``seed-local-users.py`` and
``provision-rai-cowork.py`` reconcile a LIVE realm from this constant.
"""

CHAINS_PARENT = "chains"
#: Human-facing clients whose tokens must carry the ``/chains/<x>`` group path:
#: the Portal login client (``agentos-bff``) and Cowork (``rai-cowork``). The legacy
#: ``agentos-web`` is no longer a managed client (spec prod-readiness R-10) — a prod realm
#: has none, so requiring it here made ``provision-kb-groups.py`` fail there.
HUMAN_CLIENTS = ("agentos-bff", "rai-cowork")
CHAIN_GROUPS_MAPPER = {
    "name": "chain-groups",
    "protocol": "openid-connect",
    "protocolMapper": "oidc-group-membership-mapper",
    "config": {
        "claim.name": "groups",
        "full.path": "true",
        "access.token.claim": "true",
        "id.token.claim": "true",
        "userinfo.token.claim": "true",
    },
}


def chain_of(spec: dict, fail) -> str:
    """The ONE tenant a seed user belongs to: its single-valued ``chain`` attribute.
    Absent or multi-valued ⇒ fail loud (the account would 403 ``NO_TENANT``)."""
    values = [str(v).strip() for v in (spec.get("attributes") or {}).get("chain") or []]
    values = [v for v in values if v]
    if len(values) != 1:
        fail("user %r must carry exactly one `chain` attribute, got %r"
             % (spec.get("username"), values))
    return values[0]


def ensure_chain_groups(kc, realm: str, chains, apply: bool, log, fail) -> dict:
    """``/chains`` + one child per tenant (create-if-missing). Returns ``{tenant: id}``."""
    base = "/admin/realms/%s/groups" % realm
    parent = next((g for g in (kc.get(base + "?search=%s&max=500" % CHAINS_PARENT) or [])
                   if g.get("name") == CHAINS_PARENT and g.get("path") == "/" + CHAINS_PARENT),
                  None)
    if parent is None:
        if not apply:
            log("  dry/add group /%s + %s" % (CHAINS_PARENT, ", ".join(sorted(chains))))
            return {}
        kc.req("POST", base, {"name": CHAINS_PARENT})
        parent = next(g for g in kc.get(base + "?search=%s&max=500" % CHAINS_PARENT)
                      if g.get("path") == "/" + CHAINS_PARENT)
        log("  add    group /%s" % CHAINS_PARENT)
    kids_path = "%s/%s/children?max=500" % (base, parent["id"])
    have = {g["name"]: g["id"] for g in (kc.get(kids_path) or [])}
    for chain in sorted(set(chains) - set(have)):
        if apply:
            kc.req("POST", "%s/%s/children" % (base, parent["id"]), {"name": chain})
        log("  %s group /%s/%s" % ("add   " if apply else "dry/add", CHAINS_PARENT, chain))
    if apply:
        have = {g["name"]: g["id"] for g in (kc.get(kids_path) or [])}
        missing = sorted(set(chains) - set(have))
        if missing:
            fail("chain group(s) %s not readable after create" % missing)
    return have


def sync_user_chain(kc, realm: str, uid: str, chain: str, chain_ids: dict) -> None:
    """Exactly one ``/chains/*`` membership: join ``chain``, leave every other one."""
    prefix = "/%s/" % CHAINS_PARENT
    for g in kc.get("/admin/realms/%s/users/%s/groups" % (realm, uid)) or []:
        if (g.get("path") or "").startswith(prefix) and g.get("path") != prefix + chain:
            kc.req("DELETE", "/admin/realms/%s/users/%s/groups/%s" % (realm, uid, g["id"]))
    kc.req("PUT", "/admin/realms/%s/users/%s/groups/%s" % (realm, uid, chain_ids[chain]), {})


def user_chain_paths(kc, realm: str, uid: str) -> list:
    prefix = "/%s/" % CHAINS_PARENT
    return sorted(g.get("path") for g in (kc.get("/admin/realms/%s/users/%s/groups"
                                                  % (realm, uid)) or [])
                  if (g.get("path") or "").startswith(prefix))


def ensure_groups_mapper(kc, realm: str, client_ids, apply: bool, log) -> list:
    """Add ``CHAIN_GROUPS_MAPPER`` to each human client that lacks a full-path ``groups``
    mapper. Returns the clients still missing it (absent client ⇒ reported, not created)."""
    missing = []
    for client_id in client_ids:
        hits = [c for c in (kc.get("/admin/realms/%s/clients?clientId=%s" % (realm, client_id))
                            or []) if c.get("clientId") == client_id]
        if not hits:
            missing.append(client_id)
            continue
        path = "/admin/realms/%s/clients/%s/protocol-mappers/models" % (realm, hits[0]["id"])
        if any(_is_full_path_groups(m) for m in (kc.get(path) or [])):
            continue
        if apply:
            kc.req("POST", path, CHAIN_GROUPS_MAPPER)
        log("  %s mapper %s on %s" % ("add" if apply else "dry/add",
                                      CHAIN_GROUPS_MAPPER["name"], client_id))
        if apply and not any(_is_full_path_groups(m) for m in (kc.get(path) or [])):
            missing.append(client_id)
    return missing


def _is_full_path_groups(mapper: dict) -> bool:
    cfg = mapper.get("config") or {}
    return (mapper.get("protocolMapper") == "oidc-group-membership-mapper"
            and cfg.get("claim.name") == "groups" and cfg.get("full.path") == "true"
            and cfg.get("access.token.claim") == "true")
