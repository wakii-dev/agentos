"""Factory S2b — the three generic definitions the HR pilot lacked, trialled + published.

* ``ref_table_read`` (library-table 1.3.0) — an object-store ref → a table (``read_ref``);
* ``interval_continuity`` (library-table 1.3.0) — continuous / gap list per key;
* ``document_text_extract`` (library-text 1.2.0) — attachment refs → text with anchors.

HR is an HO shared service ⇒ both tenants. Lifecycle (PG): install as the maintainer →
maintainer CLI ``trial`` (each definition on its shipped contract case, through the binder +
interpreter a workflow uses) → ``tested`` → publish, same ``definition_hash`` per tenant.
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.skills.versioning import definition_hash, gate_signature
from services.runtime.workforce_seed import load_pack, seed_worker_pack
from services.runtime.workforce_seed.skill_library import library_row_id, resolve_step

TENANTS = ("fptshop", "long_chau")
MAINTAINER = "maint.sub-s2b-defs"
S2B_DEFS = {"library-table": ("ref_table_read", "interval_continuity"),
            "library-text": ("document_text_extract",)}
S2B_IDS = tuple(i for ids in S2B_DEFS.values() for i in ids)
KEYS = {"ref_table_read": "fetch:đọc bảng từ tệp tham chiếu",
        "interval_continuity": "transform:kiểm tra khoảng ngày liên tục",
        "document_text_extract": "extractor:đọc chữ từ tệp đính kèm"}
KINDS = {"ref_table_read": ("fetch", "read_ref"),
         "interval_continuity": ("transform", "interval_continuity"),
         "document_text_extract": ("fetch", "read_ref")}


def entry(skill_id: str) -> dict:
    pack_id = next(p for p, ids in S2B_DEFS.items() if skill_id in ids)
    return next(e for e in load_pack(pack_id)["skills"] if e["skill_id"] == skill_id)


def test_pack_versions_moved_forward_and_stay_ho_shared():
    # Wave L (WL-gen) bumped both again for alias patch versions (1.0.1); S2b entries unchanged
    # 1.6.0: entry_by_name (R-21); 1.7.0: entry_link_ids (access-request R-6)
    # 1.8.0: column_derive@1.1.0 (hr-12 R-17); 1.9.0: uploaded_table_intake@1.1.0 (hr-12 R-20)
    # 1.10.0: comment_staleness (#1751); 1.11.0: table_totals (ams-inc-08-1-aegis T-11)
    # 1.12.0: comment_staleness@1.1.0 test_stale_hours (ams-w1-03-monitor-pat-auto R-9)
    # 1.13.0: path_template_lookup (ams-log-trace-worker T-2b)
    # 1.14.0: prior_run_table (#1851, ams-log-trace-worker R-14)
    # 1.16.0: table_sort (hr-16-work-assignment-decision T-3)
    # 1.17.0: table_group_summary (hr-16-work-assignment-decision T-7)
    # 1.18.0: comment_staleness@1.2.0 drops ack keyword "confirm" (TADS-66752)
    # 1.19.0: comment_staleness@1.3.0 = ack_stops_reminder (#1995; 1.1.0/1.2.0 restored)
    # 1.20.0: comment_staleness@1.4.0 = skip_awaiting_requester (ams-inc-03-1-aegis R-5, T-3)
    # 1.21.0: uploaded_table_intake@1.2.0 pair key + max_rows + drop_blank_rows (hr-07a R-15)
    # 1.22.0: comment_staleness@1.4.1 optional inputs (ams-inc-03-1-aegis R-20)
    # 1.23.0: table_unnest + keyed table_sort/table_group_summary@1.0.1 (ams-inc-08-1-aegis T-27)
    # 1.24.0: plan_time_slices@1.0.0 (ams-log-trace-multi-chain T-9)
    # 1.25.0: plan_time_slices@1.0.0 (ams-log-trace-multi-chain T-9 / R-19)
    # 1.26.0: comment_staleness@1.5.0 = remind_once_per_day (#2106, W1-03 R-9)
    # 1.27.0: table_row_window@1.1.0 (INC-15.1, #2297)
    # 1.28.0: table_group_summary@1.1.0 one row per person (HR-16, #2343)
    # 1.29.0: portal_session_read@1.0.0 (HR-07b T-9)
    # 1.30.0: table_lookup@1.1.0 + target_readiness (#2559)
    # 1.31.0: ref_table_header@1.0.0 + read_ref content_kind header (#2613)
    # 1.32.0: file_password_check@1.0.0 + op file_protection (#2763)
    # 1.33.0: write_ref@1.0.0 + op write_ref (#2830)
    assert load_pack("library-table")["pack_version"] == "1.35.0"  # 1.35.0: clock_now + start_date_stamp (#3343); 1.34.0: ref_table_header@1.1.0 sample_rows (#3342)
    assert load_pack("library-text")["pack_version"] == "1.4.0"  # #2570: text_draft@1.1.0
    for pack_id in S2B_DEFS:
        assert load_pack(pack_id)["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS)}


@pytest.mark.parametrize("skill_id", S2B_IDS)
def test_each_definition_is_generic_keyed_and_in_its_op_family(skill_id):
    from services.runtime.skill_types import op_family

    e = entry(skill_id)
    assert e["spec"]["provenance"]["library_key"] == KEYS[skill_id]
    assert (e["status"], e["credential"], e["delegation_level"]) == ("published", "none", "L0")
    assert "owner" not in e and not {"hr", "bhxh", "payroll"} & set(skill_id.split("_"))
    skill_type, kind = KINDS[skill_id]
    assert e["spec"]["skill_type"] == skill_type
    assert [op["kind"] for op in e["spec"]["operations"]] == [kind]
    assert kind in op_family(skill_type)


@pytest.mark.parametrize("skill_id", S2B_IDS)
def test_each_definition_passes_its_contract_case(skill_id):
    import tools.mcp_mock as mock

    e = entry(skill_id)
    assert trial(mock, e) == gate_signature(e["spec"])


def test_the_case_trial_is_a_real_gate():
    """A wrong gap length, a lost anchor fail the trial; a column the file lacks fails loud."""
    from services.runtime.operation_errors import OperationError

    for skill_id, mutate, error in (
        ("ref_table_read", lambda c: c["params"].update(columns=["ma_nv", "luong_co_ban"]),
         OperationError),
        ("interval_continuity",
         lambda c: c["expect"]["continuity"][1]["gaps"][0].update(days=4), ContractTrialError),
        ("document_text_extract",
         lambda c: c["expect"]["document"]["metadata"]["anchors"][0].update(source="ocr"),
         ContractTrialError),
    ):
        case = copy.deepcopy(case_for(entry(skill_id)))
        mutate(case)
        with pytest.raises(error):
            case_trial(entry(skill_id), case)


def test_a_trial_reads_only_the_case_objects_never_the_store():
    case = copy.deepcopy(case_for(entry("ref_table_read")))
    case["objects"] = {}
    with pytest.raises(Exception, match="Trial"):
        case_trial(entry("ref_table_read"), case)


# ── table_totals (library-table 1.11.0, spec ams-inc-08-1-aegis T-11, AD-16) ──


def _table_totals() -> dict:
    return next(e for e in load_pack("library-table")["skills"]
                if (e["skill_id"], e["version"]) == ("table_totals", "1.0.0"))


def test_table_totals_is_one_generic_whole_table_aggregate():
    """"Tổng của bảng": ONE aggregate op over the whole table (``group_by: []`` ⇒ one row),
    the totals are the usage's data; generic (no use-case word), keyed, L0, no model."""
    from services.runtime.skill_types import op_family

    e = _table_totals()
    assert (e["status"], e["credential"], e["delegation_level"]) == ("published", "none", "L0")
    assert e["spec"]["provenance"]["library_key"] == "transform:tổng của bảng"
    assert e["spec"]["skill_type"] == "transform"
    (op,) = e["spec"]["operations"]
    assert op["kind"] == "aggregate" and op["kind"] in op_family("transform")
    assert op["params"] == {"group_by": [], "aggregations": "${aggregations}"}
    assert [p["name"] for p in e["parameters"]] == ["aggregations"]
    assert [o["name"] for o in e["spec"]["outputs"]] == ["totals"]
    assert not {"order", "payment", "ams", "ict"} & set(e["skill_id"].split("_"))


def test_table_totals_passes_its_case_and_never_reads_a_null_as_zero():
    """The contract case sums a column with a null (the null is skipped, not 0) and counts
    the known cells; a case expecting the null as a value fails the trial."""
    import tools.mcp_mock as mock

    e = _table_totals()
    assert trial(mock, e) == gate_signature(e["spec"])
    case = copy.deepcopy(case_for(e))
    assert any(r["owing"] is None for r in case["inputs"]["rows"])
    case["expect"]["totals"][0]["owing_known"] = 3  # the null counted as a value
    with pytest.raises(ContractTrialError):
        case_trial(e, case)


# ── install → maintainer CLI trial → mark_tested → publish, both tenants (PG) ──


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    return pg_store


def _rows(store) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(
            conn, "SELECT s.id, s.status, s.visibility, s.owner_sub, v.version, "
                  "v.definition_hash, cv.version AS current "
                  "FROM skills s JOIN skill_versions v ON v.skill_id = s.id "
                  "LEFT JOIN skill_versions cv ON cv.id = s.current_version_id "
                  "WHERE s.id = ANY(%s) ORDER BY s.id",
            ([library_row_id(i, t) for i in S2B_IDS for t in TENANTS],))]


def test_s2b_definitions_are_trialled_and_published_in_both_tenants(db):
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    for pack_id in S2B_DEFS:
        seed_worker_pack(db, pack_id, owner_sub=MAINTAINER)
    assert {r["status"] for r in _rows(db)} == {"draft"}
    for pack_id in S2B_DEFS:
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub", MAINTAINER]) == 0
    assert {r["status"] for r in _rows(db)} == {"tested"}
    for pack_id in S2B_DEFS:
        seed_worker_pack(db, pack_id, maintainer_sub=MAINTAINER)
    rows = _rows(db)
    assert len(rows) == len(S2B_IDS) * len(TENANTS)
    assert {(r["status"], r["visibility"], r["owner_sub"], r["version"], r["current"])
            for r in rows} == {("published", "ho", MAINTAINER, "1.0.0", "1.0.0")}
    by_id: dict[str, set] = {}
    for r in rows:
        by_id.setdefault(r["id"].rsplit(".", 1)[0], set()).add(r["definition_hash"])
    assert by_id == {i: {definition_hash(entry(i)["spec"])} for i in S2B_IDS}
    with db._conn() as conn:
        step, ref, status = resolve_step(db, conn, {
            "id": "use", "type": "ai_generated", "depends_on": [],
            "skill_ref": {"skill_id": "ref_table_read", "version": "1.0.0"},
            "params": {"columns": ["ma_nv"]}, "inputs": {"ref": "${rows_ref}"}}, "long_chau")
    assert status == "published" and ref["ref"] == "ref_table_read@1.0.0"
    assert step["config"]["skill_spec"]["operations"][0]["params"]["max_rows"] == 50000


# ── contract_trial checks the answer with the hub's own validator (#1810 F-3) ──


class _BrokenSchemaMock:
    """The real mock, but its tool promises a field the answer never carries."""

    def __init__(self, mock, server: str, tool: str):
        self._mock, self._server, self._tool = mock, server, tool

    def __getattr__(self, name):
        return getattr(self._mock, name)

    def load_fixture(self, server):
        fixture = copy.deepcopy(self._mock.load_fixture(server))
        if server == self._server:
            for t in fixture["tools"]:
                if t["name"] == self._tool:
                    schema = t["output_schema"]
                    schema.setdefault("properties", {})["zz_never_served"] = {"type": "string"}
                    schema["required"] = [*schema.get("required", []), "zz_never_served"]
        return fixture


def _mcp_entry() -> dict:
    return next(e for e in load_pack("library-outbound-fsell")["skills"] if e.get("mcp_server"))


def test_contract_trial_rejects_an_answer_breaking_output_schema():
    import tools.mcp_mock as mock

    e = _mcp_entry()
    assert trial(mock, e) == gate_signature(e["spec"])  # green on the real mock
    with pytest.raises(ContractTrialError, match="breaks output_schema"):
        trial(_BrokenSchemaMock(mock, e["mcp_server"], e["tools"][0]), e)


def test_contract_trial_follows_the_hub_validator_not_a_second_path(monkeypatch):
    """Red if contract_trial validates with ``jsonschema`` itself instead of the hub's
    ``_validate``: a patched hub validator must change the trial's verdict."""
    import tools.mcp_mock as mock

    from services.runtime.tools import mcp_client_hub

    def refuse(payload, schema, *, what):
        raise mcp_client_hub.McpCallError(f"{what}: hub says no", reason="schema")

    monkeypatch.setattr(mcp_client_hub, "_validate", refuse)
    with pytest.raises(ContractTrialError, match="breaks output_schema.*hub says no"):
        trial(mock, _mcp_entry())
