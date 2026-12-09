"""ams-w7-mail-send T-1 (R-4): pack-table column type ``account_list``.

Red when reverted: an ``account_list`` cell holds company account names only (no ``@``,
lowercase ``[a-z0-9._-]``, ≤ MAX_ARRAY_ITEMS) and is the ONLY type exempt from the
person-like rule; every other type still refuses an e-mail.
"""
from __future__ import annotations

import pytest

from services.runtime.workforce_seed.pack_tables import MAX_ARRAY_ITEMS, table_problems
from services.tests.test_s1e_pack_tables_admin import (  # noqa: F401 — shared fixtures
    _TABLE, _TENANT, _URL, _hdr, client, seeded,
)


def _table(cell, kind="account_list"):
    return {"tables": [{"name": "w7_mail_to", "version": "1.0.0",
                        "columns": [{"name": "case", "type": "string"},
                                    {"name": "to", "type": kind}],
                        "rows": [{"case": "sr", "to": cell}]}]}


@pytest.mark.parametrize("cell", [["abc", "nguyen.van-a_1"], [], ["a" * 64],
                                  ["x"] * MAX_ARRAY_ITEMS])
def test_valid_account_lists_pass(cell):
    assert table_problems(_table(cell)) == []


@pytest.mark.parametrize("cell", [
    ["abc@fpt.com"], ["Abc"], ["ab c"], [""], ["a" * 65],
    ["x"] * (MAX_ARRAY_ITEMS + 1), ["abc", 3], [None], "abc", {"a": "b"},
])
def test_invalid_account_lists_are_refused(cell):
    problems = table_problems(_table(cell))
    assert problems and "account names" in problems[0]


@pytest.mark.parametrize(("kind", "cell"), [("string", "abc@fpt.com"),
                                            ("array", ["abc@fpt.com"])])
def test_other_types_still_refuse_emails(kind, cell):
    assert any("person" in p for p in table_problems(_table(cell, kind)))


def test_api_refuses_an_account_list_shaped_cell_in_a_string_column(client, seeded):  # noqa: F811
    resp = client.post(f"{_URL}/{_TABLE}/versions", headers=_hdr(),
                       json={"tenant_id": _TENANT, "base_version": "1.0.0",
                             "rows": [{"pl": "PL1.1", "team": "abc@fpt.com"}]})
    assert resp.status_code == 422, resp.text
