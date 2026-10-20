"""Client-scope helpers shared by the Keycloak provisioning scripts.

Keycloak IGNORES `defaultClientScopes` / `optionalClientScopes` on a client PUT: the
update answers 204 and nothing changes. Scopes are attached through the client's own
sub-resources (`PUT .../clients/{id}/default-client-scopes/{scopeId}`), so a provision
that only PUTs the client reports "update" while leaving the scopes as they were —
the silent drift that left `rai-cowork` without `basic` (no `sub` in the token).
"""


def resolve_scopes(kc, realm: str, wanted: tuple, log) -> list:
    """Keeps only scopes the realm actually has, reporting what it skipped.

    `openid` is an OIDC protocol scope rather than a Keycloak client scope, so a
    literal read of the plan would make the whole call fail; filtering turns that
    into a visible note instead of a broken provision.
    """
    available = {s.get("name") for s in (kc.get("/admin/realms/%s/client-scopes" % realm) or [])}
    kept = [name for name in wanted if name in available]
    skipped = [name for name in wanted if name not in available]
    if skipped:
        log("note: realm %s has no client scope(s) %s — skipped (not an error; "
            "`openid` is a protocol scope, not a client scope)" % (realm, ", ".join(skipped)))
    return kept


def sync_client_scopes(kc, realm: str, uuid: str, kind: str, wanted: list, apply: bool, log):
    """Attaches every scope in `wanted` to the client's `kind` ("default"/"optional") list.

    Additive only: a scope someone attached by hand is left alone (removing one can
    break a live login). Returns the names still missing, so `verify` can fail loud.
    """
    path = "/admin/realms/%s/clients/%s/%s-client-scopes" % (realm, uuid, kind)
    have = {s.get("name") for s in (kc.get(path) or [])}
    ids = {s.get("name"): s.get("id")
           for s in (kc.get("/admin/realms/%s/client-scopes" % realm) or [])}
    for name in wanted:
        if name in have:
            continue
        if apply:
            kc.req("PUT", "%s/%s" % (path, ids[name]))
        log("  %s %s scope %s" % ("attach" if apply else "dry/attach", kind, name))
    after = {s.get("name") for s in (kc.get(path) or [])} if apply else have
    return [name for name in wanted if name not in after]
