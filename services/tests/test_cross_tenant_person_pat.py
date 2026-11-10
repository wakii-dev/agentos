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


def test_tenants_field_absent_is_the_ordinary_path():
    from services.api._mcp_credentials_group import tenants_field

    assert tenants_field({"secret": "x"}) is None
    assert tenants_field({"tenants": [" long_chau "]}) == ["long_chau"]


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
    assert "fptshop" in msg and "long_chau" in msg and "tick thêm" in msg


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
