"""Who may SEE a decided approval and a failed-run row (spec
``approvals-rejected-block-failed-runs`` R-6 / D-4, T-3).

Two levels:

* offline — the pure rule of ``services/api/_approval_scope.py`` with the three seams
  (``_allowed`` = the RBAC matrix at its code defaults, ``_pairs`` = ``virtual_assignments``
  of the viewer's roles, ``fetch_rows`` = the run → domain read) answered by a ``World``;
* PostgreSQL — the real run → ``workflows.domain`` statement and the ``_visible_rows``
  pipeline (tenant isolation → cross-tenant merge → pending rule / decided rule).

Red when reverted:
  * decided rows sent through ``only_assigned`` again          → test_scope_rows_*, test_visible_rows_*
  * the ``approvals.view_domain`` permission not required      → test_view_domain_permission_*
  * the lead / auditor rank not required                       → test_a_granted_permission_without_*
  * an unknown domain treated as "every domain"                → test_unknown_domain_*
  * ``decided_by`` ignored                                     → test_anyone_sees_what_they_decided
  * ``can_release`` opened to the auditor                      → test_can_release_matrix
  * an empty email matching an empty ``monitor_email``         → test_failed_run_visible_matrix
  * ``approvals.failed_runs.act`` not required                 → test_can_act_matrix
"""
from __future__ import annotations

import pytest

from services.api import _approval_scope as sc
from services.api import _approval_visibility as vis
from services.api.auth import Principal
from services.api.legacy_role_map import virtual_assignments
from services.api.permissions import PERMISSIONS

TENANT = "fptshop"
OTHER_TENANT = "long_chau"


def _p(username="u.test", *roles, email="", kind="human", tenant=TENANT) -> Principal:
    return Principal(username=username, email=email, name="", roles=list(roles), groups=[],
                     kind=kind, tenant_id=tenant)


ADMIN = _p("ops", "platform.admin")
LEAD = _p("lead.ams", "ams.lead")
AUDITOR = _p("audit.ams", "ams.auditor")
OPERATOR = _p("op.ams", "ams.operator")
APPROVER = _p("appr.ams", "ams.approver")
FIN_LEAD = _p("lead.fin", "finance.tax_lead")
NOBODY = _p("nobody", "finance.approver")


class World:
    """The three seams of ``_approval_scope``, answered from data."""

    def __init__(self, monkeypatch, run_domains: dict[str, str] | None):
        """``run_domains=None`` keeps the REAL run → domain statement (PostgreSQL tests)."""
        self.run_domains = run_domains or {}
        self.sql: list[list[str]] = []        # run ids of every domain read
        self.asked: list[str] = []            # permission keys asked of the matrix
        self.matrix: dict[str, tuple[str, ...]] = {}  # per-key role override (the matrix)
        if run_domains is not None:
            monkeypatch.setattr(sc, "fetch_rows", self._fetch_rows)
        monkeypatch.setattr(sc, "_allowed", self._allowed)
        monkeypatch.setattr(sc, "_pairs", lambda p: virtual_assignments(list(p.roles)))
        # a process with no domain column and no loadable definition: domain unknown
        monkeypatch.setattr(vis, "_definition_for", lambda store, run_id: {})

    def _fetch_rows(self, store, sql, params):
        ids = list(params["run_ids"])
        self.sql.append(ids)
        return [{"run_id": r, "domain": self.run_domains[r]} for r in ids if r in self.run_domains]

    def _allowed(self, p, key):
        self.asked.append(key)
        return p.has_any(list(self.matrix.get(key, PERMISSIONS[key].default_roles)))


@pytest.fixture
def world(monkeypatch):
    return World(monkeypatch, {"r_ams": "ams", "r_fin": "finance", "r_none": ""})


def _row(approval_id, status, run_id, decided_by=None) -> dict:
    return {"approval_id": approval_id, "status": status, "run_id": run_id,
            "decided_by": decided_by}


DECIDED = [
    _row("ams_approved", "approved", "r_ams", "alice"),
    _row("ams_rejected", "rejected", "r_ams", "bob"),
    _row("ams_cancelled", "cancelled", "r_ams", "system:run_ended"),
    _row("fin_rejected", "rejected", "r_fin", "carol"),
    _row("blank_rejected", "rejected", "r_none", "dave"),
]


def _ids(rows) -> list[str]:
    return [r["approval_id"] for r in rows]


# ── the permission registry ──────────────────────────────────────────────────

def test_the_two_permissions_are_registered_with_the_decided_defaults():
    view = PERMISSIONS["approvals.view_domain"]
    act = PERMISSIONS["approvals.failed_runs.act"]
    assert view.default_roles == ("ams.lead", "ams.auditor")
    assert act.default_roles == ("ams.lead", "ams.operator", "ams.approver")
    for perm in (view, act):
        assert "platform.admin" not in perm.default_roles  # admin is handled in code
        assert not perm.admin_floor and not perm.open_to_all  # editable on /admin/rbac


# ── decided approvals (R-6 a / b / c) ────────────────────────────────────────

@pytest.mark.parametrize("viewer,expected", [
    (ADMIN, ["ams_approved", "ams_rejected", "ams_cancelled", "fin_rejected",
             "blank_rejected"]),
    (LEAD, ["ams_approved", "ams_rejected", "ams_cancelled"]),
    (AUDITOR, ["ams_approved", "ams_rejected", "ams_cancelled"]),
    (OPERATOR, []),
    (APPROVER, []),
    (FIN_LEAD, []),
    (NOBODY, []),
], ids=lambda v: v.username if isinstance(v, Principal) else None)
def test_decided_rows_by_viewer(world, viewer, expected):
    assert _ids(sc.scope_decided(object(), viewer, DECIDED)) == expected


def test_anyone_sees_what_they_decided(world):
    alice = _p("alice", "finance.approver")
    assert _ids(sc.scope_decided(object(), alice, DECIDED)) == ["ams_approved"]
    # an AMS lead keeps the rows of their domain AND a row they decided elsewhere
    me = _p("lead.ams", "ams.lead")
    rows = [*DECIDED, _row("mine_fin", "approved", "r_fin", "lead.ams")]
    assert _ids(sc.scope_decided(object(), me, rows)) == [
        "ams_approved", "ams_rejected", "ams_cancelled", "mine_fin"]


def test_a_blank_subject_never_matches_a_blank_decided_by(world):
    ghost = _p("", "finance.approver")
    rows = [_row("system_row", "cancelled", "r_ams", None), _row("blank", "approved", "r_ams", "")]
    assert sc.scope_decided(object(), ghost, rows) == []


def test_unknown_domain_is_hidden_from_a_lead_but_not_from_admin_or_decider(world):
    rows = [_row("r1", "rejected", "r_none", "dave"), _row("r2", "rejected", "r_missing", "dave")]
    assert sc.scope_decided(object(), LEAD, rows) == []  # red if "" counted as any domain
    assert _ids(sc.scope_decided(object(), ADMIN, rows)) == ["r1", "r2"]
    assert _ids(sc.scope_decided(object(), _p("dave", "ams.operator"), rows)) == ["r1", "r2"]


def test_view_domain_permission_is_required(world):
    world.matrix["approvals.view_domain"] = ("finance.approver",)  # the matrix took it off
    assert sc.scope_decided(object(), LEAD, DECIDED) == []  # red if the permission is skipped
    # NOBODY now holds the permission but is lead / auditor of no domain
    assert sc.scope_decided(object(), NOBODY, DECIDED) == []


def test_a_granted_permission_without_a_lead_or_auditor_rank_reads_nothing(world):
    world.matrix["approvals.view_domain"] = ("ams.operator", "ams.approver")
    assert sc.scope_decided(object(), OPERATOR, DECIDED) == []
    assert sc.scope_decided(object(), APPROVER, DECIDED) == []


def test_the_matrix_can_widen_the_permission_to_another_domains_lead(world):
    world.matrix["approvals.view_domain"] = ("ams.lead", "finance.tax_lead")
    assert _ids(sc.scope_decided(object(), FIN_LEAD, DECIDED)) == ["fin_rejected"]
    assert "fin_rejected" not in _ids(sc.scope_decided(object(), LEAD, DECIDED))


def test_domain_names_compare_case_insensitively(monkeypatch):
    world = World(monkeypatch, {"r_up": "AMS"})
    assert _ids(sc.scope_decided(object(), LEAD, [_row("a", "approved", "r_up", "x")])) == ["a"]


def test_a_service_principal_sees_no_domain(world):
    svc = _p("svc", "ams.lead", kind="service")
    assert sc.scope_decided(object(), svc, DECIDED) == []
    assert sc.view_domains(svc) == frozenset() and sc.lead_domains(svc) == frozenset()


def test_the_domain_of_the_batch_is_read_once_and_only_when_needed(world):
    sc.scope_decided(object(), LEAD, DECIDED)
    assert world.sql == [["r_ams", "r_fin", "r_none"]]  # one statement, distinct runs, in order
    world.sql.clear()
    sc.scope_decided(object(), ADMIN, DECIDED)  # admin: no read at all
    sc.scope_decided(object(), NOBODY, DECIDED)  # no view domain: no read
    sc.scope_decided(object(), _p("alice", "ams.lead"), [DECIDED[0]])  # decided it themselves
    assert world.sql == []


class _RunStore:
    """Only ``get_run``: what the pinned-definition fallback (``auto_run_failure.run_domain``)
    asks of the store before it loads the run's definition."""

    def get_run(self, run_id):
        return {"run_id": run_id, "workflow_id": "wf_blank"}


def test_a_process_without_a_domain_column_falls_back_to_its_definition(monkeypatch):
    """The fallback is the run's PINNED definition, through the one helper the failed-run rows
    use too (review P3-1)."""
    from services.runtime.workflow_versions import runtime_load

    world = World(monkeypatch, {"r_blank": ""})
    asked: list[tuple] = []

    def _pinned(store, workflow_id, *, run_id):
        asked.append((workflow_id, run_id))
        return {"domain": " Ams "}, "pinned"

    monkeypatch.setattr(runtime_load, "definition_for_activity", _pinned)
    rows = [_row("a", "rejected", "r_blank", "x")]
    assert _ids(sc.scope_decided(_RunStore(), LEAD, rows)) == ["a"]
    assert sc.scope_decided(_RunStore(), FIN_LEAD, rows) == []
    assert world.sql  # the column was asked first
    assert asked[0] == ("wf_blank", "r_blank")


def test_an_unreadable_definition_hides_only_its_own_row(monkeypatch):
    from services.runtime.workflow_versions import runtime_load

    world = World(monkeypatch, {"r_blank": "", "r_ams": "ams"})

    def _boom(store, workflow_id, *, run_id):
        raise RuntimeError("definition gone")

    monkeypatch.setattr(runtime_load, "definition_for_activity", _boom)
    rows = [_row("bad", "rejected", "r_blank", "x"), _row("ok", "rejected", "r_ams", "x")]
    assert _ids(sc.scope_decided(_RunStore(), LEAD, rows)) == ["ok"]  # no 500, fail-closed
    assert world.sql


# ── the split: pending keeps its rule, everything else is scoped ─────────────

def test_scope_rows_sends_only_pending_rows_through_the_old_rule_and_keeps_order(world):
    rows = [DECIDED[3], _row("p1", "pending", "r_ams"), DECIDED[0], _row("p2", "pending", "r_fin"),
            DECIDED[1]]
    seen: list[list[str]] = []

    def pending_rule(pending):
        seen.append(_ids(pending))
        return [{**r, "can_decide": False} for r in pending if r["approval_id"] == "p2"]

    out = sc.scope_rows(object(), LEAD, rows, pending_rule)
    assert seen == [["p1", "p2"]]  # decided rows never reach the pending rule
    assert _ids(out) == ["ams_approved", "p2", "ams_rejected"]  # original order
    assert out[1]["can_decide"] is False  # the pending rule's own output, not the input row


def test_the_pending_tab_is_exactly_the_old_rule(world):
    pending = [_row("p1", "pending", "r_ams"), _row("p2", "pending", "r_fin")]
    old = [{**pending[1], "can_decide": False}]
    for viewer in (ADMIN, LEAD, AUDITOR, NOBODY):
        assert sc.scope_rows(object(), viewer, pending, lambda rows: old) == old
    assert world.sql == []  # nothing decided: no domain read


def test_the_pending_rule_is_not_called_without_pending_rows(world):
    called = []
    out = sc.scope_rows(object(), LEAD, DECIDED,
                        lambda rows: called.append(rows) or rows)
    assert called == [] and _ids(out) == ["ams_approved", "ams_rejected", "ams_cancelled"]


# ── who may open a scan block ────────────────────────────────────────────────

@pytest.mark.parametrize("viewer,domain,expected", [
    (ADMIN, "ams", True),
    (ADMIN, "", True),
    (LEAD, "ams", True),
    (LEAD, "AMS", True),
    (LEAD, "finance", False),         # a lead of another domain
    (LEAD, "", False),                # unknown domain
    (AUDITOR, "ams", False),          # the auditor reads, never releases
    (OPERATOR, "ams", False),
    (NOBODY, "ams", False),
    (_p("bob", "finance.approver"), "finance", True),  # the person who rejected it
], ids=lambda v: v.username if isinstance(v, Principal) else (str(v) or "blank"))
def test_can_release_matrix(world, viewer, domain, expected):
    rejected = _row("a1", "rejected", "r_ams", "bob")
    assert sc.can_release(viewer, rejected, domain) is expected


def test_can_release_uses_the_batch_leads_without_asking_the_matrix(world):
    rejected = _row("a1", "rejected", "r_ams", "bob")
    assert sc.can_release(LEAD, rejected, "ams", leads=frozenset({"ams"})) is True
    assert sc.can_release(LEAD, rejected, "ams", leads=frozenset()) is False
    assert world.asked == []


# ── failed-run rows ──────────────────────────────────────────────────────────

def _failure(domain="ams", monitor_email=None) -> dict:
    return {"id": 1, "domain": domain, "monitor_email": monitor_email}


@pytest.mark.parametrize("viewer,row,expected", [
    (ADMIN, _failure(domain=""), True),
    (LEAD, _failure(), True),
    (AUDITOR, _failure(), True),
    (LEAD, _failure(domain="finance"), False),
    (LEAD, _failure(domain=""), False),
    (OPERATOR, _failure(), True),     # approval-ux-wave-3 C-2: no Monitor ⇒ the whole domain sees
    (OPERATOR, _failure(monitor_email="x@frt.vn"), False),  # …but a row with a Monitor stays his
    (NOBODY, _failure(), False),
    (_p("m", "finance.approver", email="Monitor@Frt.vn"), _failure(monitor_email="monitor@frt.vn"), True),
    (_p("m", "finance.approver", email=" monitor@frt.vn "), _failure(monitor_email="MONITOR@FRT.VN"), True),
    (_p("m", "finance.approver", email="monitor@frt.vn"), _failure(monitor_email="other@frt.vn"), False),
    (_p("m", "finance.approver", email="monitor@frt.vn"), _failure(monitor_email=None), False),
    (_p("m", "finance.approver", email=""), _failure(monitor_email=""), False),  # blank ≠ blank
    (_p("m", "finance.approver", email=""), _failure(monitor_email=None), False),
    (_p("svc", kind="service", email="monitor@frt.vn"), _failure(monitor_email="monitor@frt.vn"), False),
], ids=str)
def test_failed_run_visible_matrix(world, viewer, row, expected):
    assert sc.failed_run_visible(viewer, row) is expected


def test_failed_run_visible_reuses_the_batch_domains(world):
    domains = sc.view_domains(LEAD)
    asked = len(world.asked)
    assert all(sc.failed_run_visible(LEAD, _failure(), domains=domains) for _ in range(5))
    assert len(world.asked) == asked  # no matrix call per row


def test_can_act_matrix(world):
    monitor_op = _p("m1", "ams.operator", email="m@frt.vn")      # operator + the ticket's Monitor
    monitor_plain = _p("m2", "finance.approver", email="m@frt.vn")  # Monitor, no act permission
    mine = _failure(monitor_email="m@frt.vn")
    assert sc.can_act(ADMIN, _failure(domain="")) is True        # admin always may
    assert sc.can_act(LEAD, _failure()) is True                  # sees (domain) + holds act
    assert sc.can_act(AUDITOR, _failure()) is False              # sees, no act permission
    assert sc.can_act(OPERATOR, _failure()) is False             # holds act, does not see the row
    assert sc.can_act(monitor_op, mine) is True                  # sees as Monitor + holds act
    assert sc.can_act(monitor_plain, mine) is False              # sees as Monitor, no permission
    assert sc.can_act(LEAD, _failure(domain="finance")) is False


def test_can_act_follows_the_matrix(world):
    world.matrix["approvals.failed_runs.act"] = ("ams.auditor",)
    assert sc.can_act(AUDITOR, _failure()) is True
    assert sc.can_act(LEAD, _failure()) is False
    assert sc.can_act(ADMIN, _failure()) is True  # still admin


# ── PostgreSQL: the real statement + the real pipeline ───────────────────────

def _seed_workflow(store, workflow_id: str, domain: str) -> None:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status, domain) VALUES (?, ?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", (workflow_id, "n", "published", domain))


def _seed_approval(store, workflow_id: str, tenant: str, *, decided: str | None = None,
                   status: str = "approved", cancel: bool = False) -> tuple[str, str]:
    run_id = store.create_run(workflow_id, "1", {"chain": tenant}, workspace="/tmp/ws",
                              initiator="seed")
    approval_id = store.create_approval(run_id, "s1", "finance.approver", {"summary": "x"})
    if decided:
        store.decide_approval(approval_id, status, decided_by=decided)
    if cancel:
        store.set_run_status(run_id, "awaiting_approval")
        store.set_run_status(run_id, "cancelled")  # closes the pending approval (#2111)
    return run_id, approval_id


def test_domains_of_runs_reads_workflows_domain_in_one_statement(pg_store):
    _seed_workflow(pg_store, "wf_scope_ams", "ams")
    _seed_workflow(pg_store, "wf_scope_fin", "Finance")
    r_ams, _ = _seed_approval(pg_store, "wf_scope_ams", TENANT)
    r_fin, _ = _seed_approval(pg_store, "wf_scope_fin", TENANT)
    got = sc.domains_of_runs(pg_store, [r_ams, r_fin, r_ams, "", None, "run_missing"])
    assert got["run_missing"] == ""
    assert {got[r_ams], got[r_fin]} == {"ams", "finance"}  # lower-cased
    assert set(got) == {r_ams, r_fin, "run_missing"}
    assert sc.domains_of_runs(pg_store, []) == {}


@pytest.fixture
def seeded(pg_store, monkeypatch):
    """TENANT: AMS approved/rejected/cancelled/pending + a finance rejected; the other tenant
    has an AMS rejected a TENANT lead must never reach."""
    from services.api import routes_approvals

    monkeypatch.setattr(routes_approvals, "_get_store", lambda: pg_store)
    World(monkeypatch, None)  # role-driven matrix + pairs; the run → domain read stays REAL
    for wf, dom in (("wf_scope_ams", "ams"), ("wf_scope_fin", "finance")):
        _seed_workflow(pg_store, wf, dom)
    return {
        "ams_approved": _seed_approval(pg_store, "wf_scope_ams", TENANT, decided="alice")[1],
        "ams_rejected": _seed_approval(pg_store, "wf_scope_ams", TENANT, decided="bob",
                                       status="rejected")[1],
        "ams_cancelled": _seed_approval(pg_store, "wf_scope_ams", TENANT, cancel=True)[1],
        "ams_pending": _seed_approval(pg_store, "wf_scope_ams", TENANT)[1],
        "fin_rejected": _seed_approval(pg_store, "wf_scope_fin", TENANT, decided="carol",
                                       status="rejected")[1],
        "other_tenant": _seed_approval(pg_store, "wf_scope_ams", OTHER_TENANT, decided="zed",
                                       status="rejected")[1],
    }


def _visible(store, viewer, status=None) -> set[str]:
    from services.api import routes_approvals

    return {r["approval_id"] for r in routes_approvals._visible_rows(store, viewer, status)}


def _named(seeded, *names) -> set[str]:
    return {seeded[n] for n in names}


def test_visible_rows_scope_decided_rows_by_domain_inside_the_tenant(pg_store, seeded):
    assert _visible(pg_store, LEAD) == _named(
        seeded, "ams_approved", "ams_rejected", "ams_cancelled", "ams_pending")
    assert _visible(pg_store, AUDITOR) == _named(
        seeded, "ams_approved", "ams_rejected", "ams_cancelled", "ams_pending")
    assert _visible(pg_store, LEAD, "rejected") == _named(seeded, "ams_rejected")
    assert _visible(pg_store, LEAD, "cancelled") == _named(seeded, "ams_cancelled")
    # never another tenant's row, and never another domain's
    assert seeded["other_tenant"] not in _visible(pg_store, LEAD)
    assert seeded["fin_rejected"] not in _visible(pg_store, LEAD)


def test_visible_rows_for_people_without_a_domain_view(pg_store, seeded):
    # pending rows keep the old rule (role-based inbox: visible), decided ones are scoped
    assert _visible(pg_store, OPERATOR) == _named(seeded, "ams_pending")
    assert _visible(pg_store, _p("alice", "finance.approver")) == _named(
        seeded, "ams_approved", "ams_pending")
    assert _visible(pg_store, OPERATOR, "rejected") == set()


def test_visible_rows_for_admin_cover_every_tenant(pg_store, seeded):
    assert _visible(pg_store, ADMIN) == set(seeded.values())


def test_the_pending_tab_is_unchanged_for_every_viewer(pg_store, seeded):
    from services.api import routes_approvals

    for viewer in (ADMIN, LEAD, AUDITOR, OPERATOR, NOBODY):
        tenant = None if viewer.is_admin else TENANT
        old = routes_approvals._only_assigned(
            pg_store.list_approvals(status="pending", tenant_id=tenant), viewer)
        assert routes_approvals._visible_rows(pg_store, viewer, "pending") == old, viewer.username
