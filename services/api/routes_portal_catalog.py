"""Portal catalog + runtime session-read — non-interactive session-system routes.

Split out of routes_sessions.py (code-health 400-LOC guardrail). Holds the portal
catalog CRUD (R-04) and the service-principal runtime session-read endpoint
(R-03/R-09) — neither is part of a user's interactive session lifecycle. Shared
helpers (_get_store/_get_vault/_vault_tenant) are imported from routes_sessions.
"""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, current_principal, require_permission, require_service_principal
from .config import settings
from .errors import canonical_errors, workflow_problem
from .routes_sessions import _get_store, _get_vault, _vault_tenant
from ..runtime.session_probe_policy import InvalidSessionPolicy, validate_success_pattern
from ..runtime.session_vault_catalog import PortalConflict, normalize_source_system

router = APIRouter(tags=["sessions"])


# ── Portal catalog (R-04 / spec portal-catalog-self-service) ────────────────

class PortalBody(BaseModel):
    # source_system is OPTIONAL (spec R-8): add-new omits it and the server DERIVES the
    # slug from the login host. A caller that DOES send it takes the legacy upsert path
    # (edit-by-slug / seed) — out of the self-service add scope but preserved.
    source_system: str | None = None
    display_name: str
    login_url: str
    success_pattern: str | None = None
    # Optional per-portal entity set (e.g. CQT → ["HNI","HCM","DAG"]). Omitted ⇒
    # leave the existing set untouched (new portals default to none — no entity gate).
    entities: list[str] | None = None


# ── host canonicalization + slug derivation (spec R-4/R-8) ──────────────────

def _canonical_host(login_url: str) -> str:
    """Canonical host used for BOTH dedup and slug derivation. Lowercased, leading
    dots stripped, and the ``www.`` prefix ONLY removed (every other subdomain is a
    distinct portal — ``hcm.x.vn`` ≠ ``x.vn``). Empty when the URL has no host."""
    try:
        host = (urlparse(login_url.strip()).hostname or "").lower().strip(".")
    except (ValueError, AttributeError):
        host = ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _derive_slug(host: str, *, taken: dict[str, str]) -> str:
    """Derive a collision-safe ``source_system`` slug from a canonical host (spec R-8).

    Base = non-alnum runs → ``_``. Because the base transform is LOSSY (``a.b.vn`` and
    ``a-b.vn`` both → ``a_b_vn``), if the base slug is already taken by a row whose host
    is DIFFERENT, a short deterministic host hash is appended so the slug stays 1:1 with
    the host (Cách A). ``taken`` maps existing slug → its canonical host."""
    base = re.sub(r"[^a-z0-9]+", "_", host).strip("_") or "portal"
    owner_host = taken.get(base)
    if owner_host is None or owner_host == host:
        return base
    suffix = hashlib.sha1(host.encode("utf-8")).hexdigest()[:6]
    return f"{base}_{suffix}"


def _require_catalog_admin(p: Principal, source_system: str) -> None:
    """Gate the EDIT-by-slug path on ``portal_catalog.admin``.

    Add-new is insert-only and therefore safe to leave open; editing an EXISTING row is
    not, and the two share this endpoint. ``upsert_portal`` runs
    ``ON CONFLICT DO UPDATE SET login_url=…, success_pattern=…``, and those two columns
    are not ordinary config:

    * ``login_url`` is the probe TARGET for every session whose provenance is ``catalog``
      (``session_identity`` falls back to it when the session carries no target);
    * ``success_pattern`` is the oracle that decides ALIVE. ``validate_success_pattern``
      only checks that the regex COMPILES — ``"."`` is accepted and matches every URL, so
      one edit would make every session on that portal read alive regardless of its real
      state, turning the fail-closed run gate fail-OPEN.

    Leaving that reachable by any authenticated user also contradicts the repo's own
    guardrail (CLAUDE.md §4.1: "Auth default → deny", "Config default → fail-safe"). The
    add-new default stays open on purpose; only the overwrite is raised to admin.

    Decided through the ONE evaluator (``authorize``) so the DB-override matrix and the
    fail-safe-DENY behaviour are identical to ``require_permission``.
    """
    from .authz_evaluator import authorize

    if authorize(p, "portal_catalog.admin").allow:
        return
    raise workflow_problem(
        "PERMISSION_DENIED", scope="session", resource_id=source_system,
        detail="Bạn không có quyền sửa cổng đăng nhập đã có.",
        detail_en="You do not have permission to edit an existing login portal.",
        resolution=(
            "Bỏ trường mã cổng để đăng ký cổng MỚI, hoặc liên hệ quản trị viên nếu "
            "cần sửa cổng đang có."
        ),
        resolution_en=(
            "Omit the portal code to register a NEW portal, or contact an administrator "
            "to change an existing one."
        ),
    )


def _require_portal_add(p: Principal = Depends(current_principal)) -> Principal:
    """Gate the add-portal write (spec R-9). Role comes from ``settings.portal_add_role``
    (ENV ``AGENTOS_PORTAL_ADD_ROLE``); EMPTY = any authenticated user (auth-default-allow,
    intentional — catalog is non-secret config + every write is audited)."""
    role = (getattr(settings, "portal_add_role", "") or "").strip()
    if role and not p.has_any([role]):
        raise workflow_problem(
            "PERMISSION_DENIED", scope="session",
            detail="Bạn không có quyền thêm hệ thống đăng nhập.",
            detail_en="You do not have permission to add a login portal.",
            resolution="Liên hệ quản trị viên để được cấp quyền.",
            resolution_en="Contact an administrator to be granted this permission.",
        )
    return p


@router.get("/portal-catalog")
async def list_portal_catalog(p: Principal = Depends(current_principal)) -> list[dict]:
    # Scoped to the caller's tenant (TD-0140): the catalog is per-tenant, so a
    # cross-tenant row must not even be listed, let alone selectable.
    return _get_vault().list_portals(tenant_id=_vault_tenant(p))


def _validate_success_pattern(raw: str | None, *, resource_id: str) -> str | None:
    """Shared success_pattern validation (R-6). None/empty stays legal (portal has no
    marker yet → probe reports ``unknown``, a resolvable state); a non-empty but
    uncompilable regex is REJECTED at write time so it never silently degrades probes."""
    if raw is None:
        return None
    try:
        return validate_success_pattern(raw)
    except InvalidSessionPolicy as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=f"Mẫu nhận diện đăng nhập thành công không hợp lệ: {exc}",
            detail_en=f"The login success pattern is invalid: {exc}",
            resolution=(
                "Nhập biểu thức chính quy hợp lệ, hoặc bỏ hẳn trường này nếu cổng "
                "chưa có dấu hiệu đăng nhập thành công."
            ),
            resolution_en=(
                "Provide a valid regular expression, or omit the field entirely if "
                "the portal has no success marker yet."
            ),
            scope="session", resource_id=resource_id, field="success_pattern",
        ) from exc


def _field_error(field: str, *, detail: str, detail_en: str):
    """Canonical 422 for a single bad/missing field (spec cleanup — was a raw
    HTTPException with an ad-hoc ``{error, fields}`` body). Emits problem+json so the
    FE surfaces it through the same canonical path as every other error."""
    return workflow_problem(
        "VALIDATION_ERROR", scope="session", field=field,
        detail=detail, detail_en=detail_en,
        resolution="Kiểm tra lại giá trị của trường này rồi thử lại.",
        resolution_en="Check this field's value and try again.",
    )


@router.post("/portal-catalog")
@canonical_errors("VALIDATION_ERROR", "PORTAL_HOST_CONFLICT", "PERMISSION_DENIED")
async def upsert_portal_catalog(
    body: PortalBody, p: Principal = Depends(_require_portal_add),
) -> dict:
    """Add a portal to the catalog (spec portal-catalog-self-service).

    Two paths, discriminated by whether the caller sends ``source_system``:

    * **add-new** (``source_system`` omitted) — INSERT-ONLY (R-4/R-10). The server
      canonicalizes the login host, derives a collision-safe slug (R-8), REJECTS a host
      already owned by another portal with ``409 PORTAL_HOST_CONFLICT`` (never
      overwrites), and relies on the DB PK to fail-loud on the check-then-insert race.
    * **edit-by-slug** (``source_system`` sent) — legacy upsert, kept for seed/idempotent
      callers; outside the self-service add scope.

    The catalog is where the SERVER-resolved probe policy comes from — ``session_identity``
    reads ``success_pattern`` here for every ``catalog``-provenance session — so an
    uncompilable regex is rejected at write time (empty stays legal = "no marker yet").
    """
    display_name = body.display_name.strip()
    login_url = body.login_url.strip()
    if not login_url:
        raise _field_error("login_url", detail="Địa chỉ đăng nhập là bắt buộc.",
                           detail_en="The login address is required.")
    # R-6: login_url must be a valid https URL (was: only non-empty checked).
    host = _canonical_host(login_url)
    parsed = urlparse(login_url)
    if parsed.scheme != "https" or not host:
        raise _field_error("login_url", detail="Địa chỉ đăng nhập phải là URL https hợp lệ.",
                           detail_en="The login address must be a valid https URL.")

    explicit_ss = normalize_source_system(body.source_system)  # TD-0078: canonical slug

    # ── edit-by-slug (legacy upsert) — caller supplied source_system ──────────
    if explicit_ss:
        _require_catalog_admin(p, explicit_ss)
        success_pattern = _validate_success_pattern(body.success_pattern, resource_id=explicit_ss)
        _get_vault().upsert_portal(
            explicit_ss, tenant_id=_vault_tenant(p),
            display_name=display_name or explicit_ss,
            login_url=login_url, success_pattern=success_pattern,
            created_by=p.username, entities=body.entities,
        )
        _get_store().audit(actor=p.username, event_type="portal_catalog.upsert",
                           payload={"source_system": explicit_ss, "login_url": login_url})
        return {"ok": True, "source_system": explicit_ss}

    # ── add-new (insert-only) — derive slug from host, reject dup host ────────
    if not display_name:
        raise _field_error("display_name", detail="Tên hệ thống là bắt buộc.",
                           detail_en="The system name is required.")
    success_pattern = _validate_success_pattern(body.success_pattern, resource_id=host)

    vault = _get_vault()
    tid = _vault_tenant(p)
    existing = vault.list_portals(tenant_id=tid)
    # host → display_name and slug → host maps over the current catalog.
    by_host: dict[str, dict] = {}
    slug_hosts: dict[str, str] = {}
    for row in existing:
        rhost = _canonical_host(row.get("login_url") or "")
        if rhost:
            by_host.setdefault(rhost, row)
            slug_hosts.setdefault(row.get("source_system") or "", rhost)
    conflict = by_host.get(host)
    if conflict is not None:
        name = conflict.get("display_name") or conflict.get("source_system") or host
        raise workflow_problem(
            "PORTAL_HOST_CONFLICT", scope="session", resource_id=host,
            detail=f"Địa chỉ đăng nhập này đã được đăng ký với tên “{name}”.",
            detail_en=f"This login address is already registered as “{name}”.",
            resolution="Chọn cổng đã có trong danh sách, hoặc dùng địa chỉ đăng nhập khác.",
            resolution_en="Pick the existing portal from the list, or use a different login address.",
            extensions={"conflict_source_system": conflict.get("source_system"),
                        "conflict_display_name": name},
        )

    slug = _derive_slug(host, taken=slug_hosts)
    try:
        vault.insert_portal(
            slug, tenant_id=tid, display_name=display_name, login_url=login_url,
            success_pattern=success_pattern, created_by=p.username,
            entities=body.entities if body.entities is not None else [],
        )
    except PortalConflict:
        # The PK caught a writer that landed between the scan and the INSERT. Two very
        # different situations reach here and only one is a real conflict:
        #
        #   * the SAME host raced us → the portal genuinely exists now → 409 is right;
        #   * a DIFFERENT host whose name collapses to the same base slug raced us
        #     (``a.b.vn`` and ``a-b.vn`` both → ``a_b_vn``) → this is a slug collision,
        #     exactly what ``_derive_slug``'s hash suffix exists to resolve. Reporting
        #     "already registered" there would be wrong AND dead-end the user, since
        #     their host is still unregistered.
        #
        # Re-read the catalog to tell them apart, then retry ONCE with the suffixed slug.
        # Bounded: the suffix is a deterministic host hash, so a second conflict means
        # the same host really is taken.
        after = {_canonical_host(r.get("login_url") or ""): r
                 for r in vault.list_portals(tenant_id=tid)}
        winner = after.get(host)
        if winner is None:
            retry_slug = _derive_slug(host, taken={slug: "__taken_by_another_host__"})
            try:
                vault.insert_portal(
                    retry_slug, tenant_id=tid, display_name=display_name, login_url=login_url,
                    success_pattern=success_pattern, created_by=p.username,
                    entities=body.entities if body.entities is not None else [],
                )
            except PortalConflict as exc2:
                raise workflow_problem(
                    "PORTAL_HOST_CONFLICT", scope="session", resource_id=host,
                    detail="Cổng đăng nhập này vừa được người khác đăng ký. Vui lòng tải lại danh sách.",
                    detail_en="This login portal was just registered by someone else. Please reload the list.",
                    resolution="Tải lại danh sách hệ thống rồi chọn cổng đã có.",
                    resolution_en="Reload the portal list and pick the existing entry.",
                    extensions={"conflict_source_system": exc2.source_system},
                ) from exc2
            _get_store().audit(actor=p.username, event_type="portal_catalog.upsert",
                               payload={"source_system": retry_slug, "login_url": login_url})
            return {"ok": True, "source_system": retry_slug}
        exc = PortalConflict(winner.get("source_system") or slug)
        raise workflow_problem(
            "PORTAL_HOST_CONFLICT", scope="session", resource_id=host,
            detail="Cổng đăng nhập này vừa được người khác đăng ký. Vui lòng tải lại danh sách.",
            detail_en="This login portal was just registered by someone else. Please reload the list.",
            resolution="Tải lại danh sách hệ thống rồi chọn cổng đã có.",
            resolution_en="Reload the portal list and pick the existing entry.",
            extensions={"conflict_source_system": exc.source_system},
        ) from exc
    _get_store().audit(actor=p.username, event_type="portal_catalog.upsert",
                       payload={"source_system": slug, "login_url": login_url})
    return {"ok": True, "source_system": slug}


@router.delete("/portal-catalog/{source_system}")
async def delete_portal_catalog(
    source_system: str, p: Principal = Depends(require_permission("portal_catalog.admin")),
) -> dict:
    """Delete a portal — admin only (destructive)."""
    _get_vault().delete_portal(normalize_source_system(source_system),  # TD-0078
                               tenant_id=_vault_tenant(p))
    _get_store().audit(actor=p.username, event_type="portal_catalog.delete",
                       payload={"source_system": source_system})
    return {"ok": True}


# ── Runtime session read (R-03/R-09) — service principal only ───────────────

class RuntimeSessionReadBody(BaseModel):
    worker_id: str
    #: WHO the run acts for (initiator / schedule creator). BYOT O-5 gate is the vault.
    on_behalf_of: str | None = None


@router.post("/runtime/sessions/{session_key}/storage-state")
async def runtime_read_session(
    session_key: str, body: RuntimeSessionReadBody,
    p: Principal = Depends(require_service_principal),
) -> dict:
    """Return a bound session's storage_state to the worker runtime.

    Auth (per-chain service principal, Stage 3I): a runtime token from
    ``agentos-runtime-<chain>`` only. Three gates, all enforced:
      1. TENANT — the token's ``chain`` claim must match the session's tenant
         (``vault.get`` denies cross-tenant; a chain-less token is rejected here).
      2. BINDING — the session must be bound to the requested ``worker_id``.
      3. RUNNER (BYOT O-5) — for a person's login session, ``on_behalf_of`` must be
         that person: the binding is global to a fetch worker, so 1+2 alone would
         let person B's run replay person A's portal session.

    Note: the runtime clients carry a ``chain`` claim but no per-worker
    (``worker_id``) claim, so the body ``worker_id`` is trusted and the
    session↔worker binding + tenant scope are the authority. The
    ``p.worker_id``-vs-body guard below is defense-in-depth for a future
    per-worker-scoped token.
    """
    worker_id = (body.worker_id or "").strip()
    if not worker_id:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"worker_id": "required"}})
    # If the token is scoped to a specific worker, the body cannot widen it.
    if p.worker_id and p.worker_id != worker_id:
        raise HTTPException(403, {"error": "SESSION_FORBIDDEN",
                                  "message": "token worker_id does not match requested worker_id"})
    # Stage 3I: the runtime token must be tenant-scoped (per-chain service client
    # carrying a `chain` claim). Reject a tenant-less runtime token so a global
    # fetch worker cannot be used to read a session outside the token's chain.
    if not p.tenant_id:
        raise HTTPException(403, {"error": "SESSION_FORBIDDEN",
                                  "message": "runtime token has no chain/tenant claim"})
    vault = _get_vault()
    try:
        blob = vault.get(
            session_key, actor=p.username, roles=p.roles,
            task_id=worker_id, action="read",
            caller_kind="service", caller_worker_id=worker_id,
            tenant_id=p.tenant_id,
            on_behalf_of=(body.on_behalf_of or "").strip() or None,
        )
    except PermissionError as exc:
        from services.runtime.session_runner_gate import awaiting_login_detail
        from services.runtime.session_vault import RUNNER_NOT_OWNER_REASON

        if str(exc) == RUNNER_NOT_OWNER_REASON:
            # BYOT O-5: do NOT fall back to the bound session — report the refusal
            # with the code + portal the person must log in to, so the run surfaces
            # a resolvable "awaiting_login" step instead of acting as someone else.
            raise HTTPException(403, awaiting_login_detail(
                vault, session_key, p.tenant_id, str(exc)))
        raise HTTPException(403, {"error": "SESSION_FORBIDDEN", "message": str(exc)})
    if not blob:
        raise HTTPException(404, {"error": "SESSION_NOT_FOUND"})
    from services.runtime.session_vault import decode_session_blob
    payload = decode_session_blob(blob)
    if not payload:  # blob was non-empty (checked above) → corrupt
        raise HTTPException(500, {"error": "SESSION_CORRUPT"})
    src = payload.get("storage_state") if isinstance(payload.get("storage_state"), dict) else payload
    cookies = src.get("cookies") if isinstance(src.get("cookies"), list) else []
    origins = src.get("origins") if isinstance(src.get("origins"), list) else []
    # `storage_state` — clean {cookies,origins} for browser replay (new workers).
    # `session` — full decrypted payload (cookies + jwt + sessionStorage) for the
    # tax-reconciliation clients (CqtClient/BI/e-invoice) that need more than
    # cookies. Both go only to the authenticated service principal.
    return {
        "storage_state": {"cookies": cookies, "origins": origins},
        "session": payload,
    }
