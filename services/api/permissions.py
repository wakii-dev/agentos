"""RBAC permission registry (config-sot P4, §3D — RBAC matrix).

The ~20 scattered per-endpoint role-group tuples (``_READ_ROLES`` /
``_WRITE_ROLES`` / ``_ADMIN_ROLES`` / ``_BUILDER_ROLES`` / ``_MCP_ROLES`` /
``_INBOX_*`` / ``_SSE_*`` …) are cataloged here as named PERMISSIONS. Each
permission has a CODE-DEFINED default role set (the exact tuple that was
previously hardcoded at the endpoint) plus a human label.

This registry is the SINGLE place where permission→default-roles lives. It is:

  * the **code-default fallback** — ``rbac_permissions_store.get_roles`` returns
    this tuple whenever the DB override is missing / the DB is unavailable /
    a read errors (fail-safe DENY: never broader than the code default), and
  * the **seed source** — ``migrations/rbac_permissions`` seeds the DB matrix
    from these defaults so, with the seed in place, every endpoint gates EXACTLY
    the same roles as before (behaviour parity).

SECURITY INVARIANTS (the matrix only ADDS the ability to override — it never
weakens these):

  * Role IDENTITIES stay in code (``auth.VALID_ROLES``). The matrix maps a
    permission → a SUBSET of VALID_ROLES; it can never invent a role.
  * Every default role here MUST be a member of ``VALID_ROLES`` — asserted at
    import time (``_assert_defaults_valid``) so a typo fails the API boot rather
    than silently locking an endpoint out in prod.
  * ADMIN-CLASS permissions (``admin_floor=True``) keep ``platform.admin`` as an
    un-removable floor: the store refuses any write that would orphan admin
    access. An admin must never be able to lock all admins out.

NOTE: this module must stay import-safe (no DB, no settings beyond the auth role
set) — it is imported by ``auth.require_permission`` at decorator-construction
time and by the migration seed.
"""
from __future__ import annotations

from dataclasses import dataclass

from ._lifecycle_permissions import lifecycle_permissions
from ._device_permissions import device_permissions
from ._people_permissions import people_permissions
from ._skill_permissions import skill_permissions
from ._workforce_permissions import workforce_permissions
from .auth import IMPLICIT_ROLES, TENANT_MEMBER_ROLE, VALID_ROLES
from .legacy_role_map import LEGACY_ROLE_MAP

# Canonical finance read group (metrics / diagnosis / goals / inbox read / sse run
# share this exact 5-role set — kept as one constant so the catalog can't drift).
_FINANCE_READ = (
    "finance.tax_lead", "finance.operator", "finance.approver",
    "finance.auditor", "platform.admin",
)
# Owner-gated write (tax lead + admin only) — metrics/diagnosis/goals write.
_FINANCE_OWNER_WRITE = ("finance.tax_lead", "platform.admin")
# Authoring roles (workflow builders) + admin — builder publish / v3 assist.
_BUILDER_GROUP = ("workflow.publish", "builder.finance", "builder.tax", "platform.admin")
# MCP / worker-type propose authoring group (builders + tax lead + operator + admin).
_AUTHORING_GROUP = (
    "builder.finance", "builder.tax", "finance.tax_lead",
    "finance.operator", "platform.admin",
)
# KB content roles (v2 port, spec kb-v2-port R-12 / AD-S0-1): HR owns the KB, so the
# three HR role identities (already in ``auth.VALID_ROLES``) hold ``kb.admin`` and
# ``kb.faq.edit`` by CODE default, not only through the ``kb_quality_wave2`` converge
# row. Who may decide at a given approval stage is the stage's ``role`` column (data,
# ``knowledge.faq_approval``); this key only opens the FAQ surface.
# + the two department-agnostic levels of spec kb-doc-faq-lifecycle (D-3): kb.author /
# kb.lead decide the 2-level chain of EVERY department, so they hold the same KB rights.
_KB_HR_GROUP = ("hr.operator", "hr.lead", "hr.approver", "kb.author", "kb.lead")
_KB_AUTHORING_GROUP = _AUTHORING_GROUP + _KB_HR_GROUP
# Reviewer group (approver + admin) — worker-type review / domain-pack review.
_REVIEWER_GROUP = ("finance.approver", "platform.admin")
# Inbox write (tax lead + operator + approver + admin — NOT auditor).
_INBOX_WRITE = ("finance.tax_lead", "finance.operator", "finance.approver", "platform.admin")
# Policy read (tax lead + approver + auditor + admin — NOT operator).
_POLICY_READ = ("finance.tax_lead", "finance.approver", "finance.auditor", "platform.admin")
# SSE approvals stream (approver + tax lead + admin).
_SSE_APPROVALS = ("finance.approver", "finance.tax_lead", "platform.admin")
# Cross-domain run initiation (tax_lead + operator + approver + admin; NOT auditor).
# The per-domain role union is still enforced inside the orchestrator (defence in
# depth) — this gate only controls who may INITIATE a cross-domain run.
_CROSS_DOMAIN_INITIATE = ("finance.tax_lead", "finance.operator", "finance.approver", "platform.admin")
# Worker-type LIST = dedup(propose ∪ review), preserving discovery order. Computed
# the same way the router did (``dict.fromkeys``) so the seed is byte-identical.
_WORKER_TYPE_LIST = tuple(dict.fromkeys((*_AUTHORING_GROUP, *_REVIEWER_GROUP)))
# Recording library (capture/replay portal flows) — OPEN to any authenticated user,
# aligned with the team-creation workflow it is a STEP of. teams.list + the
# analyze/propose/refine/activate flow are all open to any signed-in user, and
# recording is the "Dạy worker (ghi lại thao tác)" step of that same self-service
# flow — gating it narrower than the workflow that contains it broke the flow for
# every non-tax-lead team-builder (403 → silent "Đã dừng" in the studio). The old
# ("finance.tax_lead", "platform.admin") tuple was a LEGACY finance-only default,
# NOT a security boundary: credential safety comes from per-user ownership + tenant
# fail-closed (a user only records their OWN session in their OWN tenant; a
# cross-tenant read → 403), not this role gate. Uses _ALL_ROLES (declared below,
# identical to teams.list); an admin can still narrow it via the RBAC matrix
# without a redeploy.
# Tax-recon upload preview (CQT/BI dry-run) — tax lead + operator + admin.
_UPLOADS_PREVIEW = ("finance.tax_lead", "finance.operator", "platform.admin")
# Legacy audit read — auditor + tax lead + admin.
_AUDIT_READ = ("finance.auditor", "finance.tax_lead", "platform.admin")
# Legacy approvals-inbox read (app.py /inbox; distinct from routes_inbox /inbox/tasks
# which uses inbox.read) — approver + tax lead + admin.
_APPROVALS_INBOX_READ = ("finance.approver", "finance.tax_lead", "platform.admin")
# Approval decisions (approver + admin) — app.py POST /approvals/{id}/decide.
_APPROVALS_DECIDE = ("finance.approver", "platform.admin")
# Human corrections affect durable outputs and therefore share the narrow
# approver/admin default while remaining independently configurable in RBAC.
_RUNS_RESOLVE_UNVERIFIED = _APPROVALS_DECIDE
# Run trigger (tax lead + operator + admin) — routes_runs POST /runs.
# hr.operator / hr.lead start HR processes (HR-16, HR-12…) themselves (#2708); the
# worker roster (`workers.membership.may_run`) still narrows WHICH workflows they run.
_RUNS_TRIGGER = ("finance.tax_lead", "finance.operator", "hr.operator", "hr.lead",
                 "platform.admin")
# Run audit export (auditor + admin) — routes_runs_views GET /runs/{id}/audit.
_RUNS_AUDIT_EXPORT = ("finance.auditor", "platform.admin")
# Raw accounting datasets are intentionally NOT an admin-class capability. Platform
# operators administer the service, but do not thereby gain access to finance data.
_DATASETS_RAW_READ = ("finance.tax_lead", "finance.operator", "finance.auditor")
# Platform-admin-only group (the admin-class permissions).
_ADMIN_ONLY = ("platform.admin",)
# All valid roles — the code-default FALLBACK for permissions open to any
# authenticated user (marked ``open_to_all=True``). These resolve DYNAMICALLY to
# the CURRENT ``VALID_ROLES`` at request time (``rbac_permissions_store.get_roles``
# short-circuits them, ignoring any DB row) — so a newly added domain role is
# allowed automatically with no DB edit / redeploy. ``_ALL_ROLES`` is retained
# only as the import-time fallback snapshot (keeps ``_assert_defaults_valid`` +
# the fail-safe DENY path honest). See spec ``docs/specs/rbac-open-to-all-drift.html``.
# NOTE (OQ-1 = Cách A): open-to-all is NOT narrowable via the RBAC admin UI — the
# resolver ignores the matrix row for these; restricting one is a deliberate code
# change (flip ``open_to_all`` off + set an explicit role set).
# IMPLICIT roles (``tenant.member``, spec v3-identity-access-layer D-2) are EXCLUDED:
# "any app role" must never widen to "any tenant member" by accident — a baseline
# permission names the implicit role EXPLICITLY (see ``_BASELINE_ROLES``).
_ALL_ROLES = tuple(sorted(VALID_ROLES - IMPLICIT_ROLES))
# Baseline-member permissions (R-1, B decision OQ-1 = kb.read + intent.route +
# intent.confirm): every app role AND the server-derived ``tenant.member``. Data in
# the matrix like any other default — an admin may narrow/widen it on /admin/rbac.
_BASELINE_ROLES = (*_ALL_ROLES, TENANT_MEMBER_ROLE)
# Domain leads (spec platform-feedback AD-34): DERIVED from the legacy role map —
# every valid role whose skill_type is ``lead`` — never a hand list, so a new
# domain pack's lead role gets ``feedback.view_domain`` without touching this file.
_DOMAIN_LEAD_ROLES = tuple(role for role, pair in LEGACY_ROLE_MAP.items()
                           if pair is not None and pair[1] == "lead" and role in VALID_ROLES)


@dataclass(frozen=True)
class Permission:
    """A named permission: its code-default role set + a human label.

    ``admin_floor`` marks an admin-class permission whose role set MUST always
    keep ``platform.admin`` (the store enforces this on write — an admin can
    never be orphaned out of admin access).

    ``open_to_all`` marks a permission open to ANY authenticated principal that
    holds at least one valid app role. Its allowed set resolves DYNAMICALLY to the
    current ``VALID_ROLES`` (the resolver ignores the DB matrix row) so adding a
    new domain role never drifts it out of date. ``default_roles`` MUST still be
    ``_ALL_ROLES`` (the fallback snapshot) for these."""

    key: str
    default_roles: tuple[str, ...]
    label: str
    admin_floor: bool = False
    open_to_all: bool = False


# ── The catalog ───────────────────────────────────────────────────────────────
# Every tuple migrated from a router is listed here. The key is stable (it is the
# DB primary key + the literal passed to ``require_permission(...)``); the
# default_roles reproduce the previous hardcoded tuple EXACTLY (parity).

_PERMISSION_LIST: tuple[Permission, ...] = (
    # routes_metrics.py
    Permission("metrics.read", _FINANCE_READ, "Đọc value-metrics"),
    Permission("metrics.write", _FINANCE_OWNER_WRITE, "Sửa ROI assumptions (value-metrics)"),
    # routes_diagnosis.py
    Permission("diagnosis.read", _FINANCE_READ, "Đọc chẩn đoán bottleneck"),
    Permission("diagnosis.write", _FINANCE_OWNER_WRITE, "Refresh snapshot chẩn đoán"),
    # routes_goals.py
    Permission("goals.read", _FINANCE_READ, "Đọc mục tiêu (goals)"),
    Permission("goals.write", _FINANCE_OWNER_WRITE, "Sửa mục tiêu (goals)"),
    # routes_inbox.py
    Permission("inbox.read", _FINANCE_READ, "Đọc hộp thư công việc"),
    Permission("inbox.write", _INBOX_WRITE, "Tạo/sửa/claim/hoàn tất công việc"),
    # routes_mcp.py
    Permission("mcp.invoke", _AUTHORING_GROUP, "Gọi MCP (catalog + rpc)"),
    # routes_mcp_servers.py (spec mcp-enablement R-2/R-12)
    Permission("mcp.admin", _ADMIN_ONLY, "Quản trị kết nối hệ thống (MCP)", admin_floor=True),
    # routes_mcp_credentials.py (mcp-enabler T-7, R-6/R-7/R-11): registering YOUR OWN PAT
    # and binding it to YOUR OWN skill usages is self-service — the boundary is row
    # ownership + tenant in runtime/tools/mcp_credentials, not this role tuple. Seeing and
    # revoking someone else's credential is admin-class.
    Permission("mcp.credential.manage", _ALL_ROLES, "Kết nối của tôi (credential MCP của chủ sở hữu)",
               open_to_all=True),
    Permission("mcp.credential.admin", _ADMIN_ONLY, "Xem + thu hồi credential MCP của chuỗi",
               admin_floor=True),
    # routes_admin_auto_approval.py (spec approval-policy-admin R-1): the auto-approval
    # policy of every approval step, cross-tenant — the admin is accountable (AD-5).
    Permission("auto_approval.admin", _ADMIN_ONLY, "Quản trị tự duyệt bước duyệt",
               admin_floor=True),
    # routes_admin_notify_bots.py (spec hr-07b R-23): a tenant's named FPT Chat bot tokens.
    Permission("notify.bot.admin", _ADMIN_ONLY, "Quản trị bot FChat của tenant",
               admin_floor=True),
    # routes_builder.py
    Permission("builder.publish", _BUILDER_GROUP, "Publish / dry-run workflow draft"),
    # routes_builder_v3.py
    Permission("builder_v3.assist", _BUILDER_GROUP, "Trợ lý builder v3 (explain/validate/suggest)"),
    # routes_skill_type_proposals.py
    Permission("skill_type.propose", _AUTHORING_GROUP, "Đề xuất worker-type"),
    Permission("skill_type.review", _REVIEWER_GROUP, "Duyệt/từ chối worker-type"),
    Permission("skill_type.list", _WORKER_TYPE_LIST, "Liệt kê đề xuất worker-type"),
    # routes_domain_pack_review.py
    Permission("domain_pack.review", _REVIEWER_GROUP, "Duyệt domain-pack"),
    # routes_runs_cross_domain.py
    Permission("cross_domain.run", _CROSS_DOMAIN_INITIATE, "Khởi chạy run cross-domain"),
    # app.py — policy read + SSE streams
    Permission("policy.read", _POLICY_READ, "Đọc policy + quyết định policy"),
    Permission("sse.run", _FINANCE_READ, "SSE: sự kiện run"),
    Permission("sse.approvals", _SSE_APPROVALS, "SSE: luồng phê duyệt"),
    # routes_teams.py
    Permission("teams.list", _ALL_ROLES, "Liệt kê AI team drafts (owner-scoped)", open_to_all=True),
    # routes_recording*.py — capture/replay portal flows (recording studio + library)
    Permission("recording.manage", _ALL_ROLES, "Ghi/quản lý phiên ghi (recording library)", open_to_all=True),
    # services/runtime/policy.py SessionVaultPolicy — human access to CAPTURED portal
    # sessions (credential blobs). Ownership is the PRIMARY control (a human only ever
    # reads their OWN session; cross-user requires platform.admin — enforced in
    # SessionVault.get); these role sets are the coarse secondary gate, now routed
    # THROUGH THE MATRIX (was a hardcoded ACTION_ROLES dict in policy.py — a 2nd legacy
    # finance-only gate). read + test_run are OPEN to any authenticated role: recording
    # capture (recording.manage) and its test-run/review are ONE self-service workflow,
    # so the vault gate must not be narrower than the flow that contains it. The run-time
    # actions stay finance-scoped: fetch_invoice (real fetch) is invoked by the worker
    # runtime via the service path (which skips this human gate) and resubmit is an
    # approval action.
    Permission("session_vault.read", _ALL_ROLES, "Đọc session đã lưu (owner-scoped)", open_to_all=True),
    Permission("session_vault.test_run", _ALL_ROLES, "Chạy thử recording bằng session đã lưu (owner-scoped)", open_to_all=True),
    Permission("session_vault.fetch_invoice", _UPLOADS_PREVIEW, "Fetch dữ liệu bằng session (run-time)"),
    Permission("session_vault.resubmit", _APPROVALS_DECIDE, "Resubmit bằng session (approval action)"),
    # app.py — tax-recon upload preview + legacy audit/approvals-inbox reads
    Permission("uploads.create", _ALL_ROLES, "Tải tệp vào tenant/phiên sở hữu", open_to_all=True),
    Permission("uploads.preview", _UPLOADS_PREVIEW, "Xem trước upload đối soát (CQT/BI)"),
    Permission("audit.read", _AUDIT_READ, "Đọc nhật ký audit"),
    Permission("approvals.inbox_read", _APPROVALS_INBOX_READ, "Đọc hộp thư phê duyệt (legacy)"),
    # ── role-parameterization P1: the ~20 former inline role-decorator sites fold
    # into the matrix (one evaluator door — MR-K lesson). Every default tuple
    # reproduces the previous hardcoded decorator EXACTLY (behaviour parity).
    # app.py POST /approvals/{approval_id}/decide
    Permission("approvals.decide", _APPROVALS_DECIDE, "Quyết định phê duyệt (approve/reject)"),
    # routes_tasks.py (3 endpoints — task orchestration)
    Permission("tasks.manage", _FINANCE_OWNER_WRITE, "Tạo/cập nhật/xoá human task"),
    # routes_sessions.py (5 endpoints — recording session lifecycle)
    Permission("sessions.manage", _FINANCE_OWNER_WRITE, "Quản lý phiên ghi (sessions)"),
    # routes_sessions.py service-authorize (POST+DELETE) — owner delegates a login
    # session to a fetch worker for UNATTENDED scheduled/Autopilot reuse. High-trust,
    # kept NARROW (tax_lead + admin = the prior inline role gate) but now matrix-
    # backed so it is DB-overridable + auditable like every other gate — completes the
    # role-parameterization P1 migration (the last 2 inline role-gate sites). The
    # endpoint additionally enforces session OWNERSHIP (or admin) in the handler.
    Permission("sessions.service_authorize", _FINANCE_OWNER_WRITE, "Uỷ quyền session cho tái dùng tự động (unattended)"),
    # routes_sessions.py DELETE (admin-only wipe)
    Permission("sessions.admin", _ADMIN_ONLY, "Xoá/quản trị phiên ghi", admin_floor=True),
    # routes_workflows.py (3 endpoints — activate/version management)
    Permission("workflows.manage", _FINANCE_OWNER_WRITE, "Quản lý/kích hoạt workflow"),
    # routes_runs.py POST /runs (trigger)
    Permission("runs.trigger", _RUNS_TRIGGER, "Khởi chạy run"),
    # routes_runs.py cancel/retry (2 endpoints)
    Permission("runs.manage", _FINANCE_OWNER_WRITE, "Huỷ/chạy lại run"),
    # routes_runs_views.py contributions + worker-work reads
    Permission("runs.read_details", _FINANCE_READ, "Đọc chi tiết run (contributions/worker-work)"),
    Permission("runs.resolve_unverified", _RUNS_RESOLVE_UNVERIFIED, "Xác minh và áp dụng correction cho run"),
    # routes_runs_views.py GET /runs/{id}/audit (AuditExport)
    Permission("runs.audit_export", _RUNS_AUDIT_EXPORT, "Xuất audit-trail của run"),
    # routes_dataset.py — tenant-scoped accounting dataset catalog/read capability.
    Permission("datasets.raw_read", _DATASETS_RAW_READ, "Đọc dataset kế toán đã che PII"),
    # routes_portal_catalog.py (admin mutation)
    Permission("portal_catalog.admin", _ADMIN_ONLY, "Quản trị portal catalog", admin_floor=True),
    # routes_onboarding.py (3 admin endpoints)
    Permission("onboarding.admin", _ADMIN_ONLY, "Quản trị onboarding LLM", admin_floor=True),
    # Admin-class permissions (platform.admin floor — never orphan admin).
    Permission("admin_flags.manage", _ADMIN_ONLY, "Quản lý admin-flags", admin_floor=True),
    Permission("tenants.admin", _ADMIN_ONLY, "Quản trị tenant", admin_floor=True),
    Permission("domains.admin", _ADMIN_ONLY, "Quản trị domain / governance", admin_floor=True),
    Permission("workers.admin", _ADMIN_ONLY, "Quản trị worker roster", admin_floor=True),
    Permission("rbac.admin", _ADMIN_ONLY, "Quản trị ma trận RBAC", admin_floor=True),
    # sot-closeout A1 (§3 Part A + §5): admin gates for the newly DB-backed catalogs.
    Permission("departments.admin", _ADMIN_ONLY, "Quản trị phòng ban", admin_floor=True),
    Permission("tools.admin", _ADMIN_ONLY, "Quản trị metadata công cụ", admin_floor=True),
    Permission("skill_types.admin", _ADMIN_ONLY, "Quản trị metadata skill_type", admin_floor=True),
    Permission("capabilities.admin", _ADMIN_ONLY, "Quản trị catalog capability", admin_floor=True),
    # ── KB policy chatbot (spec kb-policy-chatbot D-10, T-6) ──────────────────
    # kb.read = every authenticated employee: asking "how many annual-leave days
    # do I get" is not a finance capability, and the content gate is the KB's own
    # two axes (audience in SQL + applicability), not this role tuple. Uses
    # _BASELINE_ROLES (every app role + the implicit tenant.member, spec
    # v3-identity-access-layer R-1) and is NOT open_to_all, so it stays matrix-
    # overridable without a redeploy.
    Permission("kb.read", _BASELINE_ROLES, "Hỏi đáp quy trình/quy định + xem hội thoại của mình"),
    # kb.admin = the authoring group (document lifecycle, audience, applicability
    # scopes, unanswered backlog). Deliberately NOT admin_floor: KB curation is a
    # business-owner job, so a tenant may hand it to builders/tax-lead without
    # granting platform admin.
    Permission("kb.admin", _KB_AUTHORING_GROUP, "Quản trị kho văn bản KB (tài liệu, phạm vi, backlog)"),
    # kb.faq.edit = sửa/thêm/gỡ FAQ đã sinh tự động (R-28, ADR-0055 §6b). Mặc định
    # BẰNG kb.admin (cùng _AUTHORING_GROUP) theo B 2026-10-08, nhưng là key RIÊNG để
    # một tenant mở thêm cho đầu mối phòng ban qua ma trận RBAC mà KHÔNG phải trao
    # luôn quyền nạp/gỡ văn bản. Cũng không admin_floor: đây là việc nghiệp vụ.
    Permission("kb.faq.edit", _KB_AUTHORING_GROUP, "Sửa/thêm/gỡ FAQ của kho văn bản KB"),
    # kb.config = CẤU HÌNH vòng đời KB (spec kb-doc-faq-lifecycle, review pass 1 decision 1):
    # chuỗi duyệt (kb_approval_stage), mã lý do huỷ, ngưỡng §11.3, thiết lập vòng đời và
    # phòng ban sở hữu danh mục. Tách khỏi kb.admin vì kb.author / kb.lead giữ kb.admin để
    # nạp + quyết trong chuỗi — để họ sửa chuỗi thì Cấp 1 tự nắn được đường duyệt của mình.
    # platform.admin only + admin-floor (quản trị nền tảng, D-15: admin chỉ xem + cấu hình).
    Permission("kb.config", _ADMIN_ONLY,
               "Cấu hình vòng đời kho văn bản (chuỗi duyệt, mã lý do, ngưỡng, SLA)",
               admin_floor=True),
    # ── Content-safety guard (spec llm-guardrails T-9, R-2/R-10) ──────────────
    # guard.admin = platform.admin only (admin-floor): the content-safety POLICY
    # (which topics are blocked) + the decision audit are platform governance, in
    # the same class as tenants.admin / domains.admin / rbac.admin. A tenant may
    # still widen it via the RBAC matrix, but platform.admin can never be orphaned
    # off it (the admin-floor guard the store enforces on write).
    Permission("guard.admin", _ADMIN_ONLY,
               "Quản trị an toàn nội dung (chính sách guard + sự kiện)",
               admin_floor=True),
    # ── v3 chặng 1 wave 1 — the three slices' rows land HERE, in the ONE registry ──
    # Each slice DECLARES its rows as data in a sibling module and this is the only
    # place that registers them (no import-time mutation of PERMISSIONS: a sibling
    # that did that made two callers see different dicts — see _workforce_permissions).
    #
    # workers.* (T-2, handoff workforce-be IR-W1) — digital-employee roster.
    # read/write are open_to_all: seeing (or creating) YOUR OWN digital employee is
    # not a finance capability. The real boundary is the row-level visibility
    # predicate (runtime/workers/roster_store._scope_sql) + the ownership check in
    # the handler. workers.publish is the narrow gate for SHARING one beyond
    # yourself (department / tenant / head-office visibility).
    *workforce_permissions(Permission, _ALL_ROLES),
    # skill.* (T-27, handoff skills IR-S3) — teaching a skill is self-service;
    # skill.publish_wide needs an approver, skill.unarchive is admin-floor.
    *skill_permissions(Permission, _ALL_ROLES),
    # workflow.* / issue.* (T-28 · T-29, handoff lifecycle IR-L1) — composing your
    # OWN process is self-service; publish_wide needs an approver, transfer_any +
    # unarchive are admin-floor.
    *lifecycle_permissions(Permission, _ALL_ROLES),
    # Máy đã liên kết (spec v3-device-execution O-1/O-6, ADR-0066 §2).
    *device_permissions(Permission, _ALL_ROLES),
    # people.cross_tenant.manage (spec cross-tenant-staff R-1): lead roles + admin.
    *people_permissions(Permission),
    # ── Intent gateway (T-15, handoff intent IR-2) ────────────────────────────
    # Same audience + posture as kb.read, which these two currently borrow: asking a
    # digital employee to do your job in chat is not a finance capability. _BASELINE_ROLES
    # (incl. tenant.member, R-1) WITHOUT open_to_all (exactly as the IR specifies), so a tenant can still narrow
    # routing through the matrix without touching the KB gate.
    Permission("intent.route", _BASELINE_ROLES, "Giao việc cho nhân viên số qua hội thoại"),
    Permission("intent.confirm", _BASELINE_ROLES, "Xác nhận ý định của lượt hội thoại"),
    # ── Báo lỗi & góp ý (spec platform-feedback R-13, AD-4/AD-5) ─────────────
    # submit = every signed-in person incl. tenant.member (like kb.read), NOT
    # open_to_all; triage = the AI team: admin-class humans; service principals
    # refused in phase 1 (AD-5).
    Permission("feedback.submit", _BASELINE_ROLES,
               "Gửi báo lỗi / góp ý và theo dõi báo cáo của mình"),
    Permission("feedback.triage", _ADMIN_ONLY, "Phân loại và trả lời báo lỗi / góp ý (team AI)",
               admin_floor=True),
    # view_domain (1c, R-19): a domain lead reads (only) the reports of their domain's
    # reporters in their tenant. Not admin-class; editable on /admin/rbac.
    Permission("feedback.view_domain", _DOMAIN_LEAD_ROLES,
               "Xem báo lỗi / góp ý của mảng mình (lead)"),
    # view_all (R-24, B 2026-11-17 "ams lead là thấy toàn bộ lỗi"): read-only over EVERY
    # report (all domains, all tenants) — no reply, status or export. Editable on /admin/rbac.
    Permission("feedback.view_all", ("ams.lead",),
               "Xem mọi báo lỗi / góp ý (chỉ xem)"),
    # ── Đăng ký Oshin số (spec work-intake R-1, OQ-2) ─────────────────────────
    # submit = every signed-in person incl. tenant.member (like feedback.submit);
    # manage = admin + every lead role DERIVED from LEGACY_ROLE_MAP (same source as
    # feedback.view_domain — a new lead role gets it without touching this file),
    # admin-class; service principals refused at the route. view_all = read-only
    # manage screen, admin by default, editable on /admin/rbac.
    Permission("work_intake.submit", _BASELINE_ROLES, "Đăng ký việc cho Oshin số"),
    Permission("work_intake.manage", ("platform.admin", *_DOMAIN_LEAD_ROLES),
               "Quản lý, duyệt và xuất phiếu đăng ký Oshin số", admin_floor=True),
    Permission("work_intake.view_all", _ADMIN_ONLY,
               "Xem mọi phiếu đăng ký Oshin số (chỉ xem)"),
    # ── Phiếu đã quyết + lượt chạy lỗi (spec approvals-rejected-block-failed-runs R-6/D-4) ──
    # view_domain: read the decided approvals + failed-run rows of the domains the caller leads
    # or audits (rank from authz_evaluator.principal_pairs, domain of the run's process).
    # act: re-run / mark handled a failed-run row the caller can see (admin always may).
    # Neither is admin-class; both editable on /admin/rbac.
    Permission("approvals.view_domain", ("ams.lead", "ams.auditor"),
               "Xem phiếu đã quyết và lượt chạy lỗi của mảng mình"),
    Permission("approvals.failed_runs.act", ("ams.lead", "ams.operator", "ams.approver"),
               "Chạy lại / đánh dấu đã xử lý lượt chạy lỗi của ticket"),
    # ── Tổng quan ticket theo phòng ban (spec insights-ticket-dashboard §Design 1b) ──
    # view_domain: the dashboard of the departments the caller LEADS (rank from
    # authz_evaluator.principal_pairs) + platform.admin (every department). Lead roles are
    # DERIVED from LEGACY_ROLE_MAP like feedback.view_domain, so a new department's lead gets
    # it without touching this file. Not admin-class; editable on /admin/rbac.
    Permission("insights.view_domain", ("platform.admin", *_DOMAIN_LEAD_ROLES),
               "Xem tổng quan ticket của phòng mình (lead)"),
)

# Public registry: key → Permission. The authoritative code-default + seed source.
PERMISSIONS: dict[str, Permission] = {p.key: p for p in _PERMISSION_LIST}

# The admin floor role. Admin-class permissions may never drop this role (it is
# the un-removable floor that keeps platform admins from locking themselves out).
ADMIN_FLOOR_ROLE = "platform.admin"


def default_roles(permission_key: str) -> tuple[str, ...]:
    """The code-default role tuple for a permission. Raises KeyError on an unknown
    key (callers validate the key against ``PERMISSIONS`` at construction time)."""
    return PERMISSIONS[permission_key].default_roles


def is_admin_floor(permission_key: str) -> bool:
    """Whether the permission is admin-class (``platform.admin`` is an un-removable
    floor). Unknown keys are NOT admin-class (the caller will have already rejected
    them)."""
    perm = PERMISSIONS.get(permission_key)
    return bool(perm and perm.admin_floor)


def is_open_to_all(permission_key: str) -> bool:
    """Whether the permission is open to ANY authenticated principal holding a valid
    role. ``rbac_permissions_store.get_roles`` short-circuits these to the current
    ``VALID_ROLES`` (ignoring the DB matrix row) so they never drift. Unknown keys
    are NOT open-to-all (the caller validates the key at construction time)."""
    perm = PERMISSIONS.get(permission_key)
    return bool(perm and perm.open_to_all)


def _assert_defaults_valid() -> None:
    """Fail-on-import if any default role is not in ``VALID_ROLES`` or if an admin-floor permission's
    default set is missing ``platform.admin``. A typo here could silently lock an
    endpoint out (a role string that never matches) — so it crashes the boot
    instead, the same fail-on-boot posture as the role catalog."""
    bad: list[str] = []
    all_roles = _ALL_ROLES
    for perm in _PERMISSION_LIST:
        unknown = [r for r in perm.default_roles if r not in VALID_ROLES]
        if unknown:
            bad.append(f"{perm.key}: unknown role(s) {unknown}")
        if not perm.default_roles:
            bad.append(f"{perm.key}: empty default_roles (would deny everyone)")
        if perm.admin_floor and ADMIN_FLOOR_ROLE not in perm.default_roles:
            bad.append(f"{perm.key}: admin-floor permission missing {ADMIN_FLOOR_ROLE!r}")
        implicit = sorted(set(perm.default_roles) & IMPLICIT_ROLES)
        if perm.admin_floor and implicit:
            bad.append(f"{perm.key}: admin-floor permission must not grant implicit "
                       f"role(s) {implicit}")
        # Open-to-all permissions resolve dynamically to VALID_ROLES; their fallback
        # default MUST be the full _ALL_ROLES snapshot so the import-time fallback +
        # fail-safe DENY path stay honest (and an open-to-all perm can't also be an
        # admin-floor / narrowed one by mistake).
        if perm.open_to_all:
            if tuple(perm.default_roles) != all_roles:
                bad.append(f"{perm.key}: open_to_all requires default_roles == _ALL_ROLES")
            if perm.admin_floor:
                bad.append(f"{perm.key}: open_to_all cannot also be admin_floor")
    if bad:
        raise ValueError(
            "rbac permissions registry invalid (must be ⊆ VALID_ROLES, non-empty, "
            f"admin-floor keeps {ADMIN_FLOOR_ROLE!r}): " + "; ".join(bad)
        )


_assert_defaults_valid()
