"""O-7 — every PUBLISHED process has an owning digital worker.

Spec: ``docs/specs/v3-teach-byot.html`` O-7, proof *"workflows.worker_id IS NULL = 0
cho quy trình published"*. Model (ADR-0058): a digital worker owns N processes, a
process has exactly ONE owner (``workflows.worker_id``). Everything that asks "whose
work is this?" — the workforce profile, the run-permission function (O-3/O-4), the
approval routing, the org chart — reads that column, so a published process with a
NULL owner is invisible to all of them.

Where the NULL owners come from (verified, not guessed)
======================================================
``ai/builtin_usecase_teams.py`` seeds teams with
``INSERT INTO workflows (… status) VALUES (…, 'published', 'seed', …)`` and NO
``worker_id`` column in its list, and ``routes_teams_activate.py`` never sets one
either. So the ownerless rows are a *writer* gap, not corrupt data — which is why
this module has two halves:

* :func:`backfill` — converge the rows that already exist. It stays registered (not
  a one-shot script) precisely BECAUSE the seed path still writes ownerless rows on
  every boot: the backfill re-converges them idempotently, and once a row has an
  owner it is never touched again.
* :func:`missing_owner_reason` — the fail-loud gate for the user-facing
  publish/activate path, so NEW processes cannot be published ownerless in the first
  place.

Why not a CHECK constraint (``status='published' ⇒ worker_id IS NOT NULL``)
--------------------------------------------------------------------------
It would be the strongest guarantee and it was rejected on evidence: the seed path
above writes published rows with no owner, so the constraint would fail the SEED at
boot — i.e. break every fresh cluster — and seeding is not in this spec's scope. The
gate covers the human path; the backfill covers the machine path.

The mapping is GENERIC (rules.md §0 invariant 3 — no per-case owner table)
=========================================================================
Owner resolution walks from the STRONGEST available signal to the weakest, and every
step is pure data (tenant / org unit / domain), never a hardcoded workflow name:

1. **Same org unit** — a worker in the workflow's own ``org_unit_id``. The workflow
   already names the unit that does this work; that unit's worker is its owner.
2. **Same domain** — a worker whose org unit has the workflow's ``domain``
   (``org_units.domain``, "governing vertical"). NOTE: ``workers`` itself has no
   ``domain`` column (checked), so the domain of a worker IS its unit's domain —
   this join is the only honest reading of "nhân viên số cùng tenant có domain khớp".
3. **The tenant's "Chưa phân công" worker** — created on demand. An explicit,
   visible placeholder beats both alternatives: leaving NULL (invisible everywhere)
   or guessing an unrelated worker (silent-wrong ownership that an audit would read
   as a real assignment).

Candidate ordering is fully deterministic — ``active`` only, then the worker that
already owns the most processes (the de-facto owner of that area), then ``created_at``,
then ``worker_id`` — so two runs of this migration on the same data produce the same
assignment, and a test can assert the choice.
"""
from __future__ import annotations

import hashlib
import logging

from ..tenant_stamp import HO_TENANT, require_tenant

logger = logging.getLogger("agentos.runtime.migrations.workflow_owner_backfill")

#: Display name of the per-tenant placeholder owner. Carries the tenant because the
#: persona index used to be GLOBAL (``uq_workers_display_name_ci``); it is per tenant
#: since OQ-1b (``uq_workers_tenant_display_name_ci``). Kept so existing rows keep
#: their name.
#: Must satisfy the persona naming rule (``workers.registry._validate_display_name``:
#: "An " + 1..MAX_WORDS (6) capitalised words) or the registry silently skips the row.
UNASSIGNED_NAME_PREFIX = "An Chờ Giao"

UNASSIGNED_DESCRIPTION = (
    "Chủ tạm thời cho quy trình chưa phân công (O-7). Hãy chuyển quy trình sang "
    "nhân viên số phụ trách thật rồi tắt nhân viên số này."
)

#: ``workers.display_name`` is VARCHAR(128); keep room for the prefix + separator.
_MAX_TENANT_IN_NAME = 128 - len(UNASSIGNED_NAME_PREFIX) - 4


def unassigned_worker_id(tenant_id: str) -> str:
    """Deterministic id of a tenant's placeholder owner.

    Derived (not random) so the backfill is idempotent across runs and so a test can
    predict it. Keeps the repo's ``'wk_' + hex`` id shape.
    """
    digest = hashlib.sha1(f"unassigned:{tenant_id}".encode()).hexdigest()  # noqa: S324
    return f"wk_{digest[:14]}"


def unassigned_worker_name(tenant_id: str) -> str:
    """Globally-unique display name for a tenant's placeholder owner."""
    # One capitalised word from the tenant id (fptshop → Fptshop, long_chau → Longchau)
    # keeps the name inside the persona rule while staying unique per tenant.
    word = "".join(ch for ch in (tenant_id or "") if ch.isalnum())[:_MAX_TENANT_IN_NAME]
    word = (word or "Chung").capitalize()
    # TD-0541: a digit-leading tenant ("123shop") capitalises to "123shop", which the
    # persona rule rejects (each word must start with a capital letter). Prefix a
    # letter so the word starts with one, then validate through THE registry name
    # check — fail loud here instead of the registry skipping the row later.
    if not word[0].isupper():
        word = "T" + word
    name = f"{UNASSIGNED_NAME_PREFIX} {word}"
    from services.runtime.workers.persona_name import validate_persona_name as _validate_display_name

    return _validate_display_name(name)


def missing_owner_reason(workflow: dict) -> str | None:
    """Vietnamese refusal reason when a workflow may NOT be published, else ``None``.

    The fail-loud half of O-7: publishing/activating is exactly the moment a process
    becomes real for other people, so it is the moment an owner stops being optional.
    Returns a message (never a bool) so the caller can hand it straight to the user —
    a "publish failed" with no stated cause is how a gate becomes a mystery.

    Pure function: no DB, no I/O, so both publish routes and the tests can call it
    with a plain row dict.
    """
    if not isinstance(workflow, dict):
        return None
    if str(workflow.get("worker_id") or "").strip():
        return None
    return ("Quy trình chưa có nhân viên số phụ trách. Hãy chọn một nhân viên số làm "
            "chủ quy trình (hồ sơ nhân viên số → quy trình phụ trách) rồi kích hoạt "
            "lại — mọi quy trình đã kích hoạt phải có chủ để giao việc, phân quyền "
            "chạy và định tuyến phê duyệt.")


# ── Backfill ────────────────────────────────────────────────────────────────

# A workflow with no tenant (``workflows.tenant_id`` is nullable) is owned by the head
# office (TD-1207): its placeholder owner must never be a blank-tenant worker.
_UNOWNED_SQL = """
    SELECT id, COALESCE(NULLIF(tenant_id, ''), %s) AS tenant_id,
           COALESCE(domain, '') AS domain,
           org_unit_id
    FROM workflows
    WHERE status = 'published' AND worker_id IS NULL
    ORDER BY id
"""

# "Most processes already owned" uses a LEFT JOIN count so a worker that owns nothing
# still ranks (as 0) instead of dropping out of the candidate set.
_CANDIDATE_BY_UNIT_SQL = """
    SELECT w.worker_id
    FROM workers w
    LEFT JOIN workflows f ON f.worker_id = w.worker_id
    WHERE COALESCE(w.tenant_id, '') = %s AND w.org_unit_id = %s AND w.status = 'active'
    GROUP BY w.worker_id, w.created_at
    ORDER BY COUNT(f.id) DESC, w.created_at, w.worker_id
    LIMIT 1
"""

_CANDIDATE_BY_DOMAIN_SQL = """
    SELECT w.worker_id
    FROM workers w
    JOIN org_units o ON o.id = w.org_unit_id
    LEFT JOIN workflows f ON f.worker_id = w.worker_id
    WHERE COALESCE(w.tenant_id, '') = %s AND o.domain = %s AND w.status = 'active'
    GROUP BY w.worker_id, w.created_at
    ORDER BY COUNT(f.id) DESC, w.created_at, w.worker_id
    LIMIT 1
"""


def _scalar(cur, sql: str, params: tuple) -> str | None:
    cur.execute(sql, params)
    row = cur.fetchone()
    if row is None:
        return None
    return (dict(row).get("worker_id") if isinstance(row, dict) else row[0]) or None


def ensure_unassigned_worker(cur, tenant_id: str) -> str:
    """Return the tenant's placeholder owner id, creating the worker if needed.

    Fail-loud: if the row can be neither found nor created, raise — a backfill that
    swallowed this would leave the FK update to fail later with a far less obvious
    message, or (worse) silently skip the workflow and keep the NULL owner it was
    supposed to remove.
    """
    tenant_id = require_tenant(tenant_id, what="O-7 placeholder owner")
    worker_id = unassigned_worker_id(tenant_id)
    existing = _scalar(cur, "SELECT worker_id FROM workers WHERE worker_id = %s",
                       (worker_id,))
    if existing:
        return existing
    name = unassigned_worker_name(tenant_id)
    # ON CONFLICT with NO target: the row can collide on the primary key (a racing
    # boot) OR on uq_workers_tenant_display_name_ci (a human already owns that name), and
    # both mean "somebody else has it" — resolved by the lookups below.
    cur.execute(
        "INSERT INTO workers (worker_id, tenant_id, display_name, description, "
        "visibility, status, owner_role) "
        "VALUES (%s, %s, %s, %s, 'tenant', 'active', '') ON CONFLICT DO NOTHING",
        (worker_id, tenant_id, name, UNASSIGNED_DESCRIPTION),
    )
    resolved = _scalar(cur, "SELECT worker_id FROM workers WHERE worker_id = %s",
                       (worker_id,))
    if resolved:
        return resolved
    # The name was taken by a row with a different id — that row IS this tenant's
    # placeholder bucket (same name, same purpose), so adopt it rather than minting a
    # second one under a slightly different name.
    adopted = _scalar(
        cur,
        "SELECT worker_id FROM workers WHERE LOWER(display_name) = LOWER(%s) "
        "AND COALESCE(tenant_id, '') = %s ORDER BY created_at, worker_id LIMIT 1",
        (name, tenant_id),
    )
    if adopted:
        return adopted
    raise RuntimeError(
        f"O-7 backfill: could not create or find the placeholder owner for tenant "
        f"{tenant_id!r} (display name {name!r} is taken by another tenant)")


def resolve_owner(cur, *, tenant_id: str, domain: str, org_unit_id: str | None) -> tuple[str, str]:
    """Pick the owning worker for one process. Returns ``(worker_id, how)``.

    ``how`` ∈ ``{"org_unit", "domain", "unassigned"}`` — recorded so the backfill's
    summary (and its test) can prove WHICH rule fired rather than just that a column
    got filled.
    """
    if org_unit_id:
        by_unit = _scalar(cur, _CANDIDATE_BY_UNIT_SQL, (tenant_id, org_unit_id))
        if by_unit:
            return by_unit, "org_unit"
    if domain:
        by_domain = _scalar(cur, _CANDIDATE_BY_DOMAIN_SQL, (tenant_id, domain))
        if by_domain:
            return by_domain, "domain"
    return ensure_unassigned_worker(cur, tenant_id), "unassigned"


def backfill(conn) -> dict[str, int]:
    """Give every PUBLISHED, ownerless process an owner. Idempotent.

    Returns a per-rule summary (``{"org_unit": n, "domain": n, "unassigned": n,
    "total": n}``) so the caller — and the test — can assert both the count and the
    reason. A second call on converged data returns all zeros, because the SELECT
    only sees ``worker_id IS NULL`` rows.

    The UPDATE re-checks ``worker_id IS NULL`` so a concurrent assignment (a human
    picking the real owner while this runs) always WINS over the backfill's guess.
    """
    summary = {"org_unit": 0, "domain": 0, "unassigned": 0, "total": 0}
    with conn.cursor() as cur:
        cur.execute(_UNOWNED_SQL, (HO_TENANT,))
        # The migrate entry point hands a plain psycopg connection (tuple rows) while the
        # store's connections use dict rows — read the columns by name either way.
        names = [col.name for col in cur.description]
        rows = [dict(r) if isinstance(r, dict) else dict(zip(names, r))
                for r in cur.fetchall()]
        for row in rows:
            worker_id, how = resolve_owner(
                cur, tenant_id=row["tenant_id"], domain=row["domain"],
                org_unit_id=row.get("org_unit_id"))
            cur.execute(
                "UPDATE workflows SET worker_id = %s, updated_at = NOW() "
                "WHERE id = %s AND worker_id IS NULL",
                (worker_id, row["id"]),
            )
            if cur.rowcount:
                summary[how] += 1
                summary["total"] += 1
                logger.info("O-7 backfill: workflow %s → worker %s (via %s)",
                            row["id"], worker_id, how)
    conn.commit()
    if summary["total"]:
        logger.info("O-7 backfill assigned %d published workflow(s): %s",
                    summary["total"], summary)
    return summary


def apply_postgres(conn) -> None:
    """Registry entry point: run the owner backfill. Idempotent, no DDL."""
    backfill(conn)


__all__ = [
    "UNASSIGNED_DESCRIPTION",
    "UNASSIGNED_NAME_PREFIX",
    "apply_postgres",
    "backfill",
    "ensure_unassigned_worker",
    "missing_owner_reason",
    "resolve_owner",
    "unassigned_worker_id",
    "unassigned_worker_name",
]
