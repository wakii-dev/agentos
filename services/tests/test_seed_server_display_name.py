"""A pack silent on a server's ``display_name`` keeps the shared row's name (#1567).

The ``mcp_servers`` row is SHARED by every worker of the tenant that calls the server; the
seed already merges ``allow_tools`` / ``transport`` / ``credential_system`` instead of
letting the last pack win. ``display_name`` was still ``EXCLUDED.display_name`` — a pack
naming only ``server_key`` (the factory lane's pack, any v2 pack) blanked it, and every
owner-credential refusal then named the system by its key ("chưa có kết nối
jira-confluence") until another seed renamed it back. Real PostgreSQL; the shipped leave
pack is the template (synthetic data).
"""
from __future__ import annotations

import copy

from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_lib_support import TENANT, fetch, store  # noqa: F401 — fixture
from services.tests._legacy_leave_pack import legacy_leave_pack


def _pack() -> dict:
    return copy.deepcopy(legacy_leave_pack())


def _name(store, key: str = "inside") -> str:  # noqa: F811 — pytest fixture arg
    rows = fetch(store, "SELECT display_name FROM mcp_servers "
                        "WHERE tenant_id = %s AND server_key = %s", (TENANT, key))
    return rows[0]["display_name"]


def test_pack_without_display_name_keeps_the_rows_name(store):  # noqa: F811
    seed_worker_pack(store, _pack())
    assert _name(store) == "Inside (mock)"
    silent = _pack()
    for server in silent["mcp_servers"]:
        server.pop("display_name", None)
    seed_worker_pack(store, silent)
    assert _name(store) == "Inside (mock)"


def test_pack_that_names_the_server_still_renames_it(store):  # noqa: F811
    seed_worker_pack(store, _pack())
    renamed = _pack()
    renamed["mcp_servers"][0]["display_name"] = "Inside (HR)"
    seed_worker_pack(store, renamed)
    assert _name(store) == "Inside (HR)"


def test_new_row_from_a_silent_pack_is_empty_not_invented(store):  # noqa: F811
    silent = _pack()
    for server in silent["mcp_servers"]:
        server.pop("display_name", None)
    seed_worker_pack(store, silent)
    assert _name(store) == ""
