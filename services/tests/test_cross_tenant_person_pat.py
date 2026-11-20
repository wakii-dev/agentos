"""spec cross-tenant-person-pat — the parts that need no database.

R-1 body parsing + tenant order, R-5 a person wait inside ``for_each`` propagates (not an
item failure), R-6 the sentence names the real cause. The PG-backed group writes
(register / rotate / revoke across tenants) are covered by the PG suite on EKS.
"""
from __future__ import annotations

import asyncio

import pytest


# ── R-1: body + order ────────────────────────────────────────────────────────

def test_ordered_tenants_puts_home_first_once():
    from services.runtime.tools.mcp_credentials_group import ordered_tenants

    assert ordered_tenants("fptshop", ["long_chau", "fptshop", " ", "long_chau", "ho"]) == [
        "fptshop", "long_chau", "ho"]


def test_tenants_field_absent_or_empty_is_the_ordinary_path():
    from services.api._mcp_credentials_group import tenants_field

    assert tenants_field({"secret": "x"}) is None
    assert tenants_field({"tenants": []}) is None


def test_tenants_field_naming_another_tenant_is_refused_without_echo():
    """spec cross-tenant-staff R-13: only the home lead decides where a person works — a
    registration that names other tenants is a 422 pointing at Nhân sự của phòng, and the
    problem never echoes the body (it carries the PAT)."""
    from services.api._mcp_credentials_group import tenants_field
    from services.api.errors import AppException

    with pytest.raises(AppException) as exc:
        tenants_field({"tenants": ["long_chau"], "secret": "pat-SECRET-1234"})
    assert exc.value.definition.status == 422 and "Nhân sự của phòng" in exc.value.safe_detail
    assert "pat-SECRET-1234" not in repr(exc.value.__dict__)


@pytest.mark.parametrize("raw", ["long_chau", [1], [""], ["t"] * 21])
def test_tenants_field_malformed_is_refused_without_echo(raw):
    from services.api._mcp_credentials_group import tenants_field
    from services.api.errors import AppException

    with pytest.raises(AppException) as exc:
        tenants_field({"tenants": raw, "secret": "pat-SECRET-1234"})
    assert "pat-SECRET-1234" not in repr(exc.value.__dict__)


# ── R-5: a person wait is not an item failure ───────────────────────────────

class AwaitingLoginError(Exception):
    """Same type NAME the engine matches across the Temporal boundary."""


def _step():
    return {"id": "s06c", "type": "mcp_call",
            "for_each": {"over": "${rows}", "as": "row", "on_item_error": "fail"}}


def test_for_each_propagates_a_person_wait_instead_of_failing_the_item():
    from services.runtime.session_resume import is_awaiting_login_failure
    from services.runtime.step_for_each import run_items

    async def child(_c, _scope):
        raise AwaitingLoginError("Anh/chị x chưa đăng ký PAT Jira")

    with pytest.raises(AwaitingLoginError):
        asyncio.run(run_items(_step(), {"rows": [{"k": 1}]}, lambda v, _s: [{"k": 1}], child,
                              is_awaiting_login_failure))


def test_for_each_without_propagate_keeps_the_old_item_failure():
    from services.runtime.step_for_each import ForEachError, run_items

    async def child(_c, _scope):
        raise AwaitingLoginError("x")

    with pytest.raises(ForEachError):
        asyncio.run(run_items(_step(), {}, lambda v, _s: [{"k": 1}], child))


def test_for_each_other_errors_are_still_item_failures():
    from services.runtime.session_resume import is_awaiting_login_failure
    from services.runtime.step_for_each import ForEachError, run_items

    async def child(_c, _scope):
        raise RuntimeError("boom")

    with pytest.raises(ForEachError):
        asyncio.run(run_items(_step(), {}, lambda v, _s: [{"k": 1}], child,
                              is_awaiting_login_failure))


# ── R-6: the sentence names the cause ───────────────────────────────────────

class _Cur:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *_a):
        pass

    def fetchall(self):
        return self.rows


class _Tx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Conn:
    def __init__(self, rows):
        self.rows = rows

    def transaction(self):
        return _Tx()

    def cursor(self):
        return _Cur(self.rows)


AUTO = "mcp-auto-comment-consent-v1"


def _reason(rows):
    from services.runtime.tools.mcp_person_pat_reason import missing_reason

    return missing_reason(_Conn(rows), tenant_id="long_chau", person="ngannn10",
                          server_key="jira", system="jira", label="Jira", consent=AUTO,
                          fallback="FALLBACK")


def _row(tenant, status="active", expired=False, consent=AUTO):
    return {"tenant_id": tenant, "status": status, "expired": expired,
            "consent_text_version": consent}


def test_reason_pat_in_another_tenant_names_both_tenants():
    msg = _reason([_row("fptshop")])
    assert "fptshop" in msg and "long_chau" in msg and "Nhân sự của phòng" in msg
    assert "tick" not in msg  # cross-tenant-staff R-7/R-13: the lead grants, no self-tick


def test_reason_missing_consent_here():
    msg = _reason([_row("long_chau", consent="mcp-personal-pat-consent-v1")])
    assert "ghi tự động" in msg and "long_chau" not in msg.split("đơn vị")[0]


def test_reason_expired_or_revoked_here():
    assert "hết hạn" in _reason([_row("long_chau", status="revoked")])
    assert "hết hạn" in _reason([_row("long_chau", expired=True)])


def test_reason_nothing_known_is_the_generic_sentence():
    assert _reason([]) == "FALLBACK"


def test_reason_lookup_failure_degrades_to_the_generic_sentence():
    from services.runtime.tools.mcp_person_pat_reason import missing_reason

    class Broken(_Conn):
        def cursor(self):
            raise RuntimeError("row security")

    assert missing_reason(Broken([]), tenant_id="t", person="p", server_key="jira",
                          system="jira", label="Jira", consent=None,
                          fallback="FALLBACK") == "FALLBACK"


# ── R-8..R-10 (#1973): a person who works in another tenant as a named approver ──

def _spec(value="khaidd3"):
    return {"expr": "${monitor}", "value": value}


def test_assignee_in_another_home_tenant_is_refused_without_working_there():
    from services.runtime.approval_assignee import ApproverMissing, resolve_assignee

    with pytest.raises(ApproverMissing):
        resolve_assignee(run_tenant="long_chau", role=None, spec=_spec(),
                         lookup=lambda u: ({"ams.approver"}, "fptshop"),
                         subject=lambda r: r, works_in=lambda s, t: False)


def test_assignee_who_works_in_the_run_tenant_is_assigned():
    from services.runtime.approval_assignee import resolve_assignee

    seen = []
    who = resolve_assignee(run_tenant="long_chau", role=None, spec=_spec(),
                           lookup=lambda u: ({"ams.approver"}, "fptshop"),
                           subject=lambda r: r,
                           works_in=lambda s, t: seen.append((s, t)) or True)
    assert who == "khaidd3" and seen == [("khaidd3", "long_chau")]


class _Store:
    def __init__(self, tenants, rows_by_tenant, runs):
        self.tenants, self.rows, self.runs = tenants, rows_by_tenant, runs

    def _conn(self):
        store = self

        class C:
            def __enter__(self):
                return _Conn([{"target_tenant": t} for t in store.tenants])

            def __exit__(self, *a):
                return False
        return C()

    def list_approvals(self, status=None, tenant_id=None):
        return list(self.rows.get(tenant_id, []))

    def get_run(self, run_id):
        return self.runs.get(run_id)


class _P:
    is_admin = False
    username = "khaidd3"


def test_list_adds_only_rows_assigned_by_name_in_tenants_worked_in():
    from services.api import _approval_cross_tenant as xt

    store = _Store(["long_chau"], {"long_chau": [
        {"approval_id": "a1", "assigned_sub": "khaidd3"},
        {"approval_id": "a2", "assigned_sub": None},          # role-based: never
        {"approval_id": "a3", "assigned_sub": "someone"}]}, {})
    extra = xt.assigned_elsewhere(store, _P(), status="pending", home="fptshop")
    assert [r["approval_id"] for r in extra] == ["a1"]
    assert [r["approval_id"] for r in xt.merge([{"approval_id": "a1"}], extra)] == ["a1"]


def test_decide_gate_skips_tenant_check_only_for_own_row_in_a_worked_tenant():
    from services.api import _approval_cross_tenant as xt

    store = _Store(["long_chau"], {}, {"r1": {"tenant_id": "long_chau"},
                                       "r2": {"tenant_id": "frt"}})
    own = {"run_id": "r1", "assigned_sub": "khaidd3"}
    assert xt.decides_elsewhere(store, own, _P(), home="fptshop") is True
    assert xt.decides_elsewhere(store, {**own, "assigned_sub": "x"}, _P(), home="fptshop") is False
    assert xt.decides_elsewhere(store, {"run_id": "r2", "assigned_sub": "khaidd3"}, _P(),
                                home="fptshop") is False  # not a tenant they work in


def _grant_row(status="active"):
    return {"id": "xts_1", "tenant_id": "fptshop", "person_sub": "k",
            "target_tenant": "long_chau", "status": status, "dept_key": "ams",
            "source": "lead", "granted_by": "lead1", "granted_at": None,
            "revoked_by": None, "revoked_at": None, "revoke_note": None}


def test_works_in_reads_the_lead_grant_not_the_group_pat():
    """spec cross-tenant-staff R-9: "works in" = a LIVE lead grant (one source of truth);
    a self-ticked group PAT alone no longer counts, and a revoked grant does not either."""
    from services.runtime.tools.mcp_credentials_group import work_tenants, works_in_tenant

    assert works_in_tenant(_Conn([_grant_row()]), sub="k", tenant_id="long_chau")
    assert not works_in_tenant(_Conn([_grant_row("revoked")]), sub="k", tenant_id="long_chau")
    assert not works_in_tenant(_Conn([]), sub="k", tenant_id="long_chau")
    assert not works_in_tenant(_Conn([_grant_row()]), sub="k", tenant_id="")
    assert work_tenants(_Conn([{"target_tenant": "long_chau"}]), sub="k") == ["long_chau"]
    assert work_tenants(_Conn([{"target_tenant": "long_chau"}]), sub=" ") == []


def test_merged_rows_are_newest_first_like_the_store_order():
    """#1976: cards from a tenant one works in were appended AFTER all home cards, so a
    fresh card sat below weeks-old ones and looked missing."""
    from services.api import _approval_cross_tenant as xt

    home = [{"approval_id": "h1", "created_at": "2026-11-07T10:00:00+00:00"},
            {"approval_id": "h2", "created_at": "2026-11-03T08:00:00+00:00"}]
    extra = [{"approval_id": "x1", "created_at": "2026-11-10T08:21:00+00:00"}]
    assert [r["approval_id"] for r in xt.merge(home, extra)] == ["x1", "h1", "h2"]
    assert xt.merge(home, []) is home  # nothing added ⇒ the store order untouched


def test_list_adds_rows_whose_worker_names_the_caller_as_approver(monkeypatch):
    """#1982: khaidd3 (home fptshop, works in long_chau) is the assigned approver of the
    long_chau worker — its unassigned cards show; a role-only card of another worker not."""
    from services.api import _approval_cross_tenant as xt

    monkeypatch.setattr(xt, "named_approver_run_ids",
                        lambda store, p, ids: {i for i in ids if i == "r_named"})
    store = _Store(["long_chau"], {"long_chau": [
        {"approval_id": "a1", "run_id": "r_named", "assigned_sub": None},
        {"approval_id": "a2", "run_id": "r_role_only", "assigned_sub": None},
        {"approval_id": "a3", "run_id": "r_named", "assigned_sub": "someone"}]},
        {"r_named": {"tenant_id": "long_chau"}, "r_role_only": {"tenant_id": "long_chau"}})
    extra = xt.assigned_elsewhere(store, _P(), status="pending", home="fptshop")
    assert [r["approval_id"] for r in extra] == ["a1"]
    assert xt.decides_elsewhere(store, extra[0], _P(), home="fptshop") is True
    assert xt.decides_elsewhere(store, {"run_id": "r_role_only", "assigned_sub": None}, _P(),
                                home="fptshop") is False
    assert xt.decides_elsewhere(store, {"run_id": "r_named", "assigned_sub": "someone"}, _P(),
                                home="fptshop") is False


def test_named_approver_run_ids_is_strict_user_match(monkeypatch):
    from services.api import _approval_cross_tenant as xt
    from services.runtime.workers import membership

    monkeypatch.setattr(membership, "fetch_rows", lambda t, sql, params: [
        {"run_id": "r1", "worker_id": "w_named"}, {"run_id": "r2", "worker_id": "w_none"},
        {"run_id": "r3", "worker_id": "w_unit"}, {"run_id": "r4", "worker_id": ""}])
    approvers = {"w_named": ({"member_kind": "user", "member_ref": "khaidd3"},),
                 "w_none": (),
                 "w_unit": ({"member_kind": "org_unit", "member_ref": "khaidd3"},)}
    monkeypatch.setattr(membership, "approvers_for", lambda t, wid: approvers[wid])
    got = xt.named_approver_run_ids(None, _P(), ["r1", "r2", "r3", "r4"])
    assert got == {"r1"}  # no approvers / org-unit / no worker never widen cross-tenant
