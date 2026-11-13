"""Tests for the constrained intake EXTRACTOR (spec teams-new-intake-mapping-layer).

Covers, per the task brief (Lane A2 / R-01):
  * MOCK fills a schema-valid IntakeSchema (no API key needed — CI parity).
  * DETERMINISM — the same input yields the same shape (same input → same output).
  * EXTRACT-ONLY — never emits skills / edges / a graph (the R-01 invariant).
  * FAIL-LOUD — a schema-invalid LLM tool_input is REJECTED.
  * RETRY-ON-MISMATCH — a first invalid tool_input then a valid one succeeds.
  * R-08 — the redaction mask is POLICY-driven: an open policy leaves a real
    account number / join key INTACT (no «NAME_n» sentinel reaches the intake).

All deterministic, no network. The live LLM is faked with a stub LLMService so the
retry/validation control-flow is exercised without an API key.
"""
from __future__ import annotations

import copy
from typing import Any

import pytest

from services.runtime.ai import intake_extractor
from services.runtime.ai.intake_extractor import extract_intake
from services.runtime.ai.intake_schema import (
    INTAKE_SCHEMA,
    SCHEDULE_MODES,
    TRANSFORM_OPS,
    example,
    validate_intake,
)


def _example_intake() -> dict[str, Any]:
    """Fresh deepcopy of the golden IntakeSchema fixture (safe to mutate)."""
    return copy.deepcopy(example())

# Intake fields are EXACTLY these — any other top-level key would smell like a graph.
_INTAKE_KEYS = {"goal", "sources", "sessions", "transforms", "output", "schedule"}
# Keys that would betray graph/skill composition (R-01 forbids them at authoring).
_GRAPH_KEYS = {
    "skills", "edges", "nodes", "graph", "workflow", "steps", "dag",
    "team", "plan", "operations", "pipeline", "spec",
}

_DOC_TAX = (
    "Đối soát hóa đơn giữa cổng BI (đăng nhập một lần) và file CQT người dùng "
    "tải lên. Ghép theo số + ký hiệu hóa đơn, nhóm tổng tiền theo ngày, tính "
    "chênh lệch và lọc các dòng khác 0. Xuất báo cáo Excel hàng tháng."
)


# ── Helpers ──────────────────────────────────────────────────────────────────


def _assert_no_graph(intake: dict[str, Any]) -> None:
    """The extractor result must be an IntakeSchema, never a composed graph."""
    assert set(intake) <= _INTAKE_KEYS | {"$schema"}, (
        f"intake leaked non-schema keys: {set(intake) - _INTAKE_KEYS}"
    )
    assert not (set(intake) & _GRAPH_KEYS), "intake emitted graph/skill keys (R-01 violation)"
    # And not nested under any source/transform either.
    for src in intake.get("sources", []):
        assert not (set(src) & _GRAPH_KEYS)
    for tr in intake.get("transforms", []):
        assert tr.get("op") in TRANSFORM_OPS, "transform must use an intake verb, not an op-graph"
        assert not (set(tr) & _GRAPH_KEYS)


# ── Fake LLMService for the live-path tests ──────────────────────────────────


class _StubResponse:
    def __init__(self, tool_input: Any) -> None:
        self.tool_input = tool_input
        self.text = ""


class _StubLLM:
    """Returns a queue of tool_inputs, one per complete_with_tool call."""

    def __init__(self, tool_inputs: list[Any]) -> None:
        self._queue = list(tool_inputs)
        self.calls = 0
        self.requests: list[dict[str, Any]] = []

    def complete_with_tool(self, **kwargs: Any) -> _StubResponse:
        self.calls += 1
        self.requests.append(kwargs)
        payload = self._queue.pop(0) if self._queue else None
        return _StubResponse(payload)


# ── MOCK path (CI parity, no key) ────────────────────────────────────────────


def test_mock_fills_schema_valid_intake():
    res = extract_intake(_DOC_TAX, tenant_id="fptshop", mock=True)
    assert res["ok"] is True
    intake = res["data"]["intake"]
    assert validate_intake(intake) == []
    _assert_no_graph(intake)


def test_mock_empty_text_is_still_schema_valid():
    res = extract_intake("", tenant_id="fptshop", mock=True)
    assert res["ok"] is True
    assert validate_intake(res["data"]["intake"]) == []


@pytest.mark.parametrize("doc", [
    _DOC_TAX,
    "Tải file Excel rồi nhóm tổng theo ngày, xuất báo cáo.",
    "Crawl giá sản phẩm trên website đối thủ và so sánh.",
    "Nhận dữ liệu qua email, lọc, gửi báo cáo hàng tuần.",
    "",
])
def test_mock_is_deterministic_same_input_same_shape(doc):
    a = extract_intake(doc, tenant_id="t", mock=True)
    b = extract_intake(doc, tenant_id="t", mock=True)
    assert a["data"]["intake"] == b["data"]["intake"]
    assert validate_intake(a["data"]["intake"]) == []


def test_mock_extracts_portal_session_and_cron_from_tax_doc():
    intake = extract_intake(_DOC_TAX, tenant_id="t", mock=True)["data"]["intake"]
    kinds = {s["kind"] for s in intake["sources"]}
    assert "portal" in kinds
    # a portal that needs login MUST appear in sessions (R-04 gate dependency)
    assert any(s["portal"] for s in intake["sessions"])
    # "hàng tháng" → cron monthly
    assert intake["schedule"]["mode"] == "cron"
    assert intake["schedule"]["cron"].strip()
    assert intake["schedule"]["mode"] in SCHEDULE_MODES


def test_mock_output_source_role_is_output_not_input():
    intake = extract_intake(_DOC_TAX, tenant_id="t", mock=True)["data"]["intake"]
    outputs = [s for s in intake["sources"] if s["role"] == "output"]
    assert outputs, "mock must mark the produced deliverable role=output"
    assert intake["output"], "mock must populate the output[] deliverable"


def test_mock_never_emits_a_graph():
    intake = extract_intake(_DOC_TAX, tenant_id="t", mock=True)["data"]["intake"]
    _assert_no_graph(intake)


# ── Portal-download must NOT be double-modelled as a separate file input ──────────
#
# Root-cause regression: a portal/cổng/login source that DOWNLOADS/EXPORTS a file
# (báo cáo/CSV/Excel/export/tải) is ONE portal input — the downloaded file is the
# portal's OWN fetch output, NOT an independent user upload. Emitting a second
# kind=file role=input for that download left an unused input and the builder
# refused with "2 input sources but no join". These pin the corrected behaviour.

_DOC_PORTAL_DOWNLOAD = (
    "Mỗi sáng đăng nhập cổng nhà cung cấp để tải báo cáo giá hàng (CSV), "
    "lọc giá > 100, xuất Excel."
)


def test_mock_portal_download_is_one_portal_input_not_a_file_input():
    """A portal that downloads a CSV → exactly ONE input source (the portal); the
    downloaded CSV is the portal's own fetch output, NEVER a separate file input."""
    intake = extract_intake(_DOC_PORTAL_DOWNLOAD, tenant_id="t", mock=True)["data"]["intake"]
    inputs = [s for s in intake["sources"] if s["role"] == "input"]
    assert len(inputs) == 1, f"portal-download must be ONE input, got {[s['kind'] for s in inputs]}"
    assert inputs[0]["kind"] == "portal", "the single input must be the portal, not a file"
    # No kind=file INPUT for the portal's own download (the double-model bug).
    assert not [s for s in inputs if s["kind"] == "file"], "portal download must not spawn a file input"
    # The OUTPUT deliverable is unchanged: a produced kind=file role=output remains.
    outputs = [s for s in intake["sources"] if s["role"] == "output"]
    assert outputs and outputs[0]["kind"] == "file", "output deliverable unchanged"
    assert validate_intake(intake) == []
    _assert_no_graph(intake)


def test_mock_standalone_two_file_upload_keeps_both_file_inputs():
    """Guard the INVERSE: a genuine 'đối soát 2 file tải lên' (two USER-uploaded
    files, no portal) must STILL yield a file input — the suppression only applies
    to a portal's own download, never to a real standalone upload."""
    doc = "Đối soát 2 file tải lên: ghép theo số HĐ rồi tính chênh lệch, xuất Excel."
    intake = extract_intake(doc, tenant_id="t", mock=True)["data"]["intake"]
    inputs = [s for s in intake["sources"] if s["role"] == "input"]
    assert any(s["kind"] == "file" for s in inputs), "standalone upload must keep its file input"
    assert not any(s["kind"] == "portal" for s in inputs), "no portal was described"
    assert validate_intake(intake) == []


def test_mock_portal_with_explicit_user_upload_keeps_both_inputs():
    """A portal AND an explicitly USER-uploaded file (the _DOC_TAX shape: 'file CQT
    người dùng tải lên') are TWO legitimate inputs — the upload cue keeps the file
    input even though a portal is present. Suppression is for the portal's OWN
    download only, not for a separate upload that happens alongside a portal."""
    intake = extract_intake(_DOC_TAX, tenant_id="t", mock=True)["data"]["intake"]
    input_kinds = {s["kind"] for s in intake["sources"] if s["role"] == "input"}
    assert "portal" in input_kinds and "file" in input_kinds, (
        "explicit user upload + portal must keep both inputs"
    )


# ── đối-soát transform extraction (ISSUE B — non-empty, ordered, generalized) ──
#
# The live LLM left ALEPAY's BRD with transforms=[] because the reconcile prose is
# complex; the mock must DECOMPOSE a đối-soát doc into the implied verb sequence so
# CI exercises a non-empty chain. These tests pin: non-empty for a đối-soát doc,
# the canonical join→derive→filter shape for the cited "gộp 2 nguồn → tính chênh
# lệch → lọc" sentence, schema still valid, and R-01 (no graph) intact.

# Short, generic đối-soát sentence the brief cites verbatim — NOT the long pilot
# doc, to prove the pattern is generalized, not over-fit to one BRD.
_DOC_DOISOAT_SHORT = "Gộp 2 nguồn theo số HĐ rồi tính chênh lệch và lọc dòng lệch."


def _ops(intake: dict[str, Any]) -> list[str]:
    return [t["op"] for t in intake["transforms"]]


def test_mock_doisoat_doc_yields_nonempty_transform_sequence():
    """A đối-soát-style doc must produce a non-empty, schema-valid, graph-free
    transform sequence — never transforms=[] (the ALEPAY miss)."""
    intake = extract_intake(_DOC_DOISOAT_SHORT, tenant_id="t", mock=True)["data"]["intake"]
    assert intake["transforms"], "đối-soát doc must imply transforms, not []"
    assert all(t["op"] in TRANSFORM_OPS for t in intake["transforms"])
    assert validate_intake(intake) == []      # schema still validates
    _assert_no_graph(intake)                   # R-01 invariant intact


def test_mock_doisoat_short_doc_is_join_derive_filter():
    """'gộp 2 nguồn theo số HĐ → tính chênh lệch → lọc dòng lệch' → the canonical
    [join, derive, filter] đối-soát chain (combine-on-key, compute, keep-different).
    'gộp ... theo <khóa>' is a JOIN, NOT a group-by aggregate."""
    intake = extract_intake(_DOC_DOISOAT_SHORT, tenant_id="t", mock=True)["data"]["intake"]
    assert _ops(intake) == ["join", "derive", "filter"]


def test_mock_full_doisoat_doc_chain_is_ordered_and_not_redundant():
    """The full pilot đối-soát doc yields the ordered combine→aggregate→compute→
    filter chain [join, group, derive, filter] — and does NOT also stack a
    standalone `reconcile` on top of the derive+filter decomposition (the two are
    mutually-exclusive ways to express the same comparison)."""
    intake = extract_intake(_DOC_TAX, tenant_id="t", mock=True)["data"]["intake"]
    ops = _ops(intake)
    assert ops == ["join", "group", "derive", "filter"]
    assert "reconcile" not in ops, "reconcile must not stack on derive+filter"
    # Ordering invariant: combine before compute before filter.
    assert ops.index("join") < ops.index("derive") < ops.index("filter")


def test_mock_reconcile_used_when_no_derive_filter_decomposition():
    """A đối-soát doc that does NOT spell out compute-then-filter falls back to a
    keyed `reconcile` step — proving reconcile is chosen INSTEAD OF derive+filter,
    not that derive+filter is the only path."""
    doc = "Đối soát số liệu giữa hai nguồn theo mã đơn, liệt kê các khác biệt."
    intake = extract_intake(doc, tenant_id="t", mock=True)["data"]["intake"]
    ops = _ops(intake)
    assert "reconcile" in ops
    assert "derive" not in ops and "filter" not in ops
    assert validate_intake(intake) == []
    _assert_no_graph(intake)


@pytest.mark.parametrize("doc,expected", [
    # Cited canonical đối-soát sentence → join → derive → filter.
    (_DOC_DOISOAT_SHORT, ["join", "derive", "filter"]),
    # Aggregate-only doc → just group (no spurious đối-soát verbs).
    ("Tải file Excel rồi nhóm tổng theo ngày, xuất báo cáo.", ["group"]),
    # No data-op cue at all → the single merge fallback (still non-empty).
    ("Tải dữ liệu rồi xuất báo cáo.", ["merge"]),
])
def test_mock_transform_pattern_generalizes_not_overfit(doc, expected):
    """The đối-soát decomposition is a GENERAL pattern, not over-fit to one BRD:
    non-đối-soát docs do not get spurious join/derive/filter verbs."""
    intake = extract_intake(doc, tenant_id="t", mock=True)["data"]["intake"]
    assert _ops(intake) == expected
    assert validate_intake(intake) == []
    _assert_no_graph(intake)


def test_mock_doisoat_chain_has_buildable_nonempty_params():
    """ISSUE B: the mock's đối-soát params must be NON-EMPTY + buildable (a join key, a
    derive column, a filter predicate) so the extract→map→BUILD chain is exercisable in CI.
    Empty params would make the deterministic builder REFUSE, so the chain-wiring path
    this fixture exists to cover would never run."""
    intake = extract_intake(_DOC_DOISOAT_SHORT, tenant_id="t", mock=True)["data"]["intake"]
    by_op = {t["op"]: t["params"] for t in intake["transforms"]}
    assert by_op["join"]["on"], "mock join must carry a best-effort key (not [])"
    # The derive carries the STRUCTURED no-expression {as, kind, left, right} shape — the
    # SAME contract the live prompt teaches (parity), never a free expr that could carry a
    # bare spaced/diacritic column the engine refuses (P1-D). Non-empty so the op builds.
    dp = by_op["derive"]
    assert "expr" not in dp, "mock derive must NOT emit a free-expression string (P1-D parity)"
    assert dp.get("kind") and dp.get("as") and dp.get("left") and dp.get("right"), (
        "mock derive must carry the structured {as, kind, left, right} keys"
    )
    # The filter carries the STRUCTURED {mode, match, conditions[]} list — never empty,
    # never a prose predicate string (the engine refuses prose; structured builds).
    fp = by_op["filter"]
    assert "predicate" not in fp, "mock filter must NOT emit a prose predicate string"
    assert fp.get("conditions"), "mock filter must carry a non-empty conditions[] list"
    cond0 = fp["conditions"][0]
    assert cond0.get("column") and cond0.get("op"), "each condition needs column + op"


def test_mock_doisoat_chain_builds_end_to_end():
    """The mock đối-soát doc must build a contract-valid WorkflowDefinition end-to-end
    (extract→map→build) whose report consumes the TERMINAL filter — proving the mock
    exercises the full ISSUE-A chain-wiring path in CI without an API key."""
    from services.runtime.ai.intake_builder import build_from_mapped
    from services.runtime.ai.intake_mapper import map_intake

    # TD-0182/TD-0193: the extractor declares a deliverable ONLY when the doc asks for one
    # ("Absence is meaningful" — intake_extractor_mock; the builder adds an implicit report
    # only for structured_data). The short doc has no report cue, so state it explicitly.
    doc = _DOC_DOISOAT_SHORT + " Cuối cùng xuất báo cáo kết quả."
    intake = extract_intake(doc, tenant_id="fptshop", mock=True)["data"]["intake"]
    assert intake["output"], "an explicit report cue must yield a declared output"
    # The short generic doc has no second source cue; add one so the join has 2 inputs.
    if len([s for s in intake["sources"] if s.get("role") == "input"]) < 2:
        intake["sources"].insert(1, {
            "name": "Nguồn đối chiếu", "kind": "file", "auth": "none", "role": "input",
            "match": "*.xlsx", "description": "Nguồn thứ hai để đối soát.",
        })
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    res = build_from_mapped(intake, mapped, tenant_id="fptshop", name="Đối soát mock")
    assert res["ok"] is True, res.get("issues")
    steps = {s["id"]: s for s in res["definition"]["steps"]}
    assert "transform_2_filter" in steps
    report = next(s for s in res["definition"]["steps"]
                  if (s.get("config") or {}).get("skill_spec", {}).get("skill_type") == "report")
    assert report["config"]["skill_spec"]["operations"][0]["input_ref"] == "transform_2_filter_out"


def test_mock_doisoat_without_report_cue_declares_no_output():
    """The other half of the contract above: no report cue in the doc ⇒ no invented
    deliverable (implicit vs explicitly requested delivery stays distinguishable)."""
    intake = extract_intake(_DOC_DOISOAT_SHORT, tenant_id="fptshop", mock=True)["data"]["intake"]
    assert intake["output"] == []


# ── STRUCTURED-FILTER teaching (uc10 BLOCKER root-cause) ──────────────────────
#
# The live LLM emitted a PROSE/boolean filter predicate ("NOT(contains('vật phẩm')
# AND contains('cục nóng'))") which the engine CORRECTLY refuses (MR !244 guarded
# against silently parsing prose) → the whole FAF001 DAG cascade-broke. The fix
# teaches the extractor to emit the STRUCTURED {mode, match, conditions[]} shape the
# engine accepts (services/runtime/ai/_intake_filter_rules.py filter_rules_or_issue).
# These pin the teaching in BOTH doors the model reads (system prompt + tool schema)
# and that the no-key MOCK path agrees (emits structured, never prose).

#: The op SYMBOLS the engine's _compose_one accepts (must NOT teach 'equals'/'gt'/…).
_ENGINE_FILTER_OPS = ("==", "!=", ">", ">=", "<", "<=", "contains", "not_contains",
                      "startswith", "in")


def test_system_prompt_teaches_structured_filter_not_prose():
    """The extractor SYSTEM PROMPT must teach the structured {mode,match,conditions[]}
    filter shape AND explicitly forbid a prose/boolean predicate string — the uc10
    root cause was the LLM emitting 'NOT(contains(...) AND contains(...))'."""
    p = intake_extractor._SYSTEM_PROMPT
    # Teaches the structured keys.
    assert "conditions" in p and "mode" in p and "match" in p
    # Teaches the engine op symbols (and steers AWAY from word forms).
    assert "'contains'" in p and "'not_contains'" in p
    assert "'==' not 'equals'" in p, "must teach the SYMBOL ops the engine accepts"
    # Forbids a prose/boolean predicate string for filters (the broken shape).
    low = p.lower()
    assert "never emit a free-text or boolean" in low or "never a prose" in low
    assert "not(" in p.lower().replace(" ", "") or "NOT(" in p
    # Carries the FAF001 worked example (drop rows containing BOTH strings).
    assert "vật phẩm" in p and "cục nóng" in p
    assert "'drop'" in p and "match:'all'" in p


def test_tool_schema_params_description_teaches_structured_filter():
    """The submit_intake tool's params description (the OTHER place the model reads op
    shapes — where MR !243 taught normalize/derive) must teach filter as the structured
    condition list, mirroring that style, and forbid a prose predicate string."""
    from services.runtime.ai.intake_schema import INTAKE_TOOL_SCHEMA

    desc = (
        INTAKE_TOOL_SCHEMA["input_schema"]["properties"]["transforms"]["items"]
        ["properties"]["params"]["description"]
    )
    assert "filter{mode,match,conditions}" in desc
    assert "NEVER a prose" in desc or "never a prose" in desc.lower()
    # Engine op symbols, with the steer away from word forms (parity with the engine).
    assert "'=='" in desc and "'contains'" in desc
    assert "'==' not 'equals'" in desc
    # The worked FAF001 'chứa CẢ X VÀ Y' example.
    assert "chứa CẢ X VÀ Y" in desc


def test_branched_dag_example_uses_structured_filter_shape():
    """The tool's worked input_example (which the LLM imitates) must model the
    STRUCTURED filter shape — a {column, predicate} prose example would teach the
    very shape the engine refuses."""
    from services.runtime.ai.intake_schema import INTAKE_TOOL_SCHEMA

    ex = INTAKE_TOOL_SCHEMA["input_examples"][0]
    filters = [t for t in ex["transforms"] if t["op"] == "filter"]
    assert filters, "the branched-DAG example must contain a filter step"
    for f in filters:
        params = f["params"]
        assert "predicate" not in params, "example filter must NOT use a prose predicate"
        assert params.get("conditions"), "example filter must use conditions[]"
        for c in params["conditions"]:
            assert c["op"] in _ENGINE_FILTER_OPS, f"op {c['op']!r} not engine-accepted"


def test_mock_filter_emits_structured_conditions_not_prose():
    """The no-key MOCK extractor (test/CI parity) must emit the structured filter
    shape too, so the no-key path agrees with the live teaching — never a prose
    {predicate: 'CL != 0'} string the engine would refuse from prose-only input."""
    intake = extract_intake(_DOC_DOISOAT_SHORT, tenant_id="t", mock=True)["data"]["intake"]
    filters = [t for t in intake["transforms"] if t["op"] == "filter"]
    assert filters, "the đối-soát mock must include a filter step"
    fp = filters[0]["params"]
    assert "predicate" not in fp, "mock filter must NOT emit a prose predicate string"
    assert fp.get("mode") in ("keep", "drop")
    assert fp.get("match") in ("all", "any")
    conds = fp.get("conditions")
    assert isinstance(conds, list) and conds, "mock filter needs a non-empty conditions[]"
    assert conds[0]["op"] in _ENGINE_FILTER_OPS


def test_faf001_structured_drop_both_builds_end_to_end():
    """The FAF001 case ('Xóa các dòng có cột TenSP chứa CẢ vật phẩm VÀ cục nóng')
    expressed as the taught STRUCTURED filter must BUILD end-to-end (extract→map→build)
    — proving the structured shape the prompt now teaches is buildable, unlike the
    prose 'NOT(contains(...) AND contains(...))' the engine refuses."""
    from services.runtime.ai.intake_builder import build_from_mapped
    from services.runtime.ai.intake_mapper import map_intake

    intake = {
        "goal": "Làm sạch danh mục sản phẩm.",
        "sources": [
            {"name": "Danh mục SP", "kind": "file", "auth": "none", "match": "*.xlsx",
             "role": "input", "description": "File danh mục sản phẩm người dùng tải lên."},
            {"name": "Danh mục đã lọc", "kind": "file", "auth": "none", "role": "output",
             "description": "Danh mục sau khi xóa các dòng không hợp lệ."},
        ],
        "sessions": [],
        "transforms": [
            {"op": "filter",
             "params": {"mode": "drop", "match": "all", "conditions": [
                 {"column": "TenSP", "op": "contains", "value": "vật phẩm"},
                 {"column": "TenSP", "op": "contains", "value": "cục nóng"},
             ]},
             "from_ref": "Danh mục SP",
             "description": "Xóa các dòng có TenSP chứa cả 'vật phẩm' và 'cục nóng'."},
        ],
        "output": [{"name": "Danh mục đã lọc", "format": "xlsx",
                    "description": "Danh mục sau khi lọc."}],
        "schedule": {"mode": "manual"},
    }
    assert validate_intake(intake) == []
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    res = build_from_mapped(intake, mapped, tenant_id="fptshop", name="FAF001 lọc")
    assert res["ok"] is True, res.get("issues")
    # The filter step built; its drop_rows predicate composes the AND-of-contains.
    filt = next(s for s in res["definition"]["steps"]
                if (s.get("config") or {}).get("skill_spec", {}).get("skill_type") == "transform")
    ops = filt["config"]["skill_spec"]["operations"]
    rules = ops[0]["params"]["rules"]
    assert rules and rules[0]["type"] == "drop_rows", "structured drop builds drop_rows"
    # Depth-2 (Q3): the structured drop STORES conditions (no derived predicate); the
    # AND-of-contains is composed by the executor's shared eval backend at run time.
    from services.runtime.operations._conditions import compose_conditions
    assert "predicate" not in rules[0]
    assert rules[0]["match"] == "all" and len(rules[0]["conditions"]) == 2
    assert " and " in compose_conditions(rules[0]["conditions"], rules[0]["match"]), \
        "both-contains composes an AND predicate"


# ── STRUCTURED-DERIVE teaching (P1-D: the DERIVE analogue of the filter fix) ───
#
# DERIVE had the IDENTICAL prose-refusal exposure the filter fix just closed: a free
# {field, expr} string flows through _normalize_derivations unchanged, so for the real
# FAF001 MAP-key derive (concat of the SPACED/diacritic columns "Ký hiệu HĐ" & "Số Hóa
# Đơn Đỏ") the LLM would emit a BARE spaced name — not a valid expr-engine identifier →
# the engine RAISES (ExprSyntaxError), the SAME engine-refusal DAG cascade as the original
# filter bug. The fix mirrors the filter teaching: teach DERIVE to emit the BUILDABLE shape
# (the structured {as, kind, left, right, sep} no-expression form, OR a free expr that wraps
# every spaced column as col['<exact name>']). These pin the teaching in BOTH doors the model
# reads (system prompt + tool schema) + the worked example + the no-key MOCK.

#: The structured-derive ``kind`` symbols the engine builds (_compose_derive_expr); the
#: teaching must steer to these, not a bare spaced free expr.
_STRUCTURED_DERIVE_KINDS = ("concat", "add", "sub", "mul", "div")


def test_system_prompt_teaches_structured_derive_not_bare_spaced_expr():
    """The extractor SYSTEM PROMPT must teach the structured no-expression derive shape
    AND, for the free-expr fallback, the col['<header>'] wrapping for spaced/diacritic
    columns — the P1-D root cause was a bare spaced name in a derive expr the engine
    refuses (the FAF001 MAP-key concat of 'Ký hiệu HĐ' & 'Số Hóa Đơn Đỏ')."""
    p = intake_extractor._SYSTEM_PROMPT
    assert "DERIVE PARAMS" in p, "must have a dedicated DERIVE PARAMS teaching block"
    # Teaches the structured no-expression keys + the kinds.
    assert "kind:'concat'" in p and "left:" in p and "right:" in p
    # Teaches the col['<header>'] wrapping for the free-expr fallback over spaced columns.
    assert "col['" in p and "exact header" in p
    # Names the engine hazard explicitly (bare spaced name is refused → flow breaks).
    low = p.lower()
    assert "not a valid identifier" in low and "refuses" in low
    # Carries the FAF001 MAP-key worked example over the real spaced/diacritic columns.
    assert "Ký hiệu HĐ" in p and "Số Hóa Đơn Đỏ" in p and "MAP" in p


def test_tool_schema_params_description_teaches_structured_derive():
    """The submit_intake tool's params description (the OTHER door the model reads op
    shapes) must teach derive as the structured {as, kind, left, right, sep} form and,
    for the free fallback, the col['<header>'] wrapping — mirroring the filter teaching."""
    from services.runtime.ai.intake_schema import INTAKE_TOOL_SCHEMA

    desc = (
        INTAKE_TOOL_SCHEMA["input_schema"]["properties"]["transforms"]["items"]
        ["properties"]["params"]["description"]
    )
    assert "derive{as,kind,left,right,sep}" in desc
    assert "concat" in desc and "Excel '=A&B'" in desc
    # The free-expr fallback must mandate col['<header>'] for spaced columns.
    assert "col['<exact header>']" in desc
    assert "REFUSES" in desc
    # The worked FAF001 MAP-key example over spaced/diacritic columns.
    assert "Ký hiệu HĐ" in desc and "Số Hóa Đơn Đỏ" in desc


def test_golden_example_uses_structured_derive_over_spaced_columns():
    """The golden ``example()`` intake (which the LLM imitates + which builds end-to-end,
    R-6) must model the structured DERIVE shape over SPACED/diacritic columns — a bare
    spaced free-expr example would teach the very shape the engine refuses (P1-D)."""
    from services.runtime.ai.intake_schema import example

    derives = [t for t in example()["transforms"] if t["op"] == "derive"]
    assert derives, "the golden example must contain a derive step"
    for d in derives:
        params = d["params"]
        assert "expr" not in params, "example derive must NOT use a free-expression string"
        assert params.get("kind") in _STRUCTURED_DERIVE_KINDS, "use a structured kind"
        assert params.get("as") and params.get("left") and params.get("right")
        # At least one operand is a real SPACED/diacritic header (the P1-D hazard case).
        assert any(" " in str(params[k]) for k in ("left", "right")), (
            "the example must model a SPACED column reference (the P1-D case)"
        )


def test_mock_derive_emits_structured_shape_not_free_expr():
    """The no-key MOCK extractor (test/CI parity) must emit the structured derive shape
    too, so the no-key path agrees with the live teaching — never a free {field, expr}
    string that could carry a bare spaced column the engine would refuse (P1-D)."""
    intake = extract_intake(_DOC_DOISOAT_SHORT, tenant_id="t", mock=True)["data"]["intake"]
    derives = [t for t in intake["transforms"] if t["op"] == "derive"]
    assert derives, "the đối-soát mock must include a derive step"
    dp = derives[0]["params"]
    assert "expr" not in dp, "mock derive must NOT emit a free-expression string"
    assert dp.get("kind") in _STRUCTURED_DERIVE_KINDS
    assert dp.get("as") and dp.get("left") and dp.get("right")


def test_faf001_map_key_derive_over_spaced_columns_builds_and_engine_accepts():
    """P1-D adversarial: the FAF001 MAP-key derive — concat of the SPACED/diacritic
    columns 'Ký hiệu HĐ' & 'Số Hóa Đơn Đỏ' expressed as the taught STRUCTURED derive —
    must map→build to a derive_column op whose composed expr the EXPR ENGINE ACCEPTS
    (no raise), end to end (mapped→build). This is the DERIVE analogue of
    test_faf001_structured_drop_both_builds_end_to_end: it proves the shape the prompt now
    teaches never trips the engine-refusal DAG cascade the bare spaced expr would."""
    from services.runtime.ai.intake_builder import build_from_mapped
    from services.runtime.ai.intake_mapper import map_intake
    from services.runtime.specs.expr_engine import ExprEngine, ExprError, check_expr

    intake = {
        "goal": "Tạo khóa MAP để đối soát hóa đơn.",
        "sources": [
            {"name": "Bảng kê HĐ", "kind": "file", "auth": "none", "match": "*.xlsx",
             "role": "input", "description": "File bảng kê hóa đơn người dùng tải lên."},
            {"name": "Kết quả có MAP", "kind": "file", "auth": "none", "role": "output",
             "description": "File bảng kê có thêm cột khóa MAP."},
        ],
        "sessions": [],
        "transforms": [
            # The real FAF001 MAP key = concat of two columns whose HEADERS carry SPACES +
            # Vietnamese accents — the exact P1-D hazard. The STRUCTURED form composes it as
            # cell_text(col["…"]) + cell_text(col["…"]) which the engine accepts; a bare
            # 'Ký hiệu HĐ & Số Hóa Đơn Đỏ' free expr would be a SyntaxError.
            {"op": "derive",
             "params": {"as": "MAP", "kind": "concat",
                        "left": "Ký hiệu HĐ", "right": "Số Hóa Đơn Đỏ", "sep": ""},
             "from_ref": "Bảng kê HĐ",
             "description": "Tạo khóa MAP nối Ký hiệu HĐ và Số Hóa Đơn Đỏ."},
        ],
        "output": [{"name": "Kết quả có MAP", "format": "xlsx",
                    "description": "Bảng kê có cột MAP."}],
        "schedule": {"mode": "manual"},
    }
    assert validate_intake(intake) == []

    # mapped → build (the full deterministic path, no LLM).
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    res = build_from_mapped(intake, mapped, tenant_id="fptshop", name="FAF001 MAP key")
    assert res["ok"] is True, res.get("issues")

    # The derive step built as a derive_column op (not a fake/empty op).
    deriv = next(s for s in res["definition"]["steps"]
                 if (s.get("config") or {}).get("skill_spec", {}).get("skill_type") == "transform")
    op = deriv["config"]["skill_spec"]["operations"][0]
    assert op["kind"] == "derive_column"
    derivations = op["params"]["derivations"]
    assert len(derivations) == 1 and derivations[0]["as"] == "MAP"
    expr = derivations[0]["expr"]

    # The spaced headers are reached via col["…"] (the form the engine accepts), NOT bare.
    assert 'col["Ký hiệu HĐ"]' in expr and 'col["Số Hóa Đơn Đỏ"]' in expr
    assert "Ký hiệu HĐ &" not in expr, "must NOT leave a bare spaced name in the expr"

    # THE point of P1-D: the engine ACCEPTS the built expr — no ExprError raise — both at
    # save-time (check_expr) and at run-time (evaluate), so the DAG never cascade-breaks.
    check_expr(expr)  # static safety gate — would raise ExprSyntaxError on a bare spaced name
    row = {"Ký hiệu HĐ": "AB/24E", "Số Hóa Đơn Đỏ": 12}
    value = ExprEngine().evaluate(expr, {**row, "col": row})
    assert value == "AB/24E12", "the composed MAP key concatenates the two spaced columns"

    # Negative control: the BARE spaced free expr the teaching steers AWAY from DOES raise —
    # documenting the exposure the structured form closes (same engine-refusal class as the
    # original filter prose bug).
    with pytest.raises(ExprError):
        check_expr("Ký hiệu HĐ & Số Hóa Đơn Đỏ")


# ── LIVE path (faked LLM) — validation + retry control flow ───────────────────


def test_live_valid_tool_input_passes_through():
    from services.runtime.ai.intake_schema import example
    good = example()
    stub = _StubLLM([copy.deepcopy(good)])
    res = extract_intake(_DOC_TAX, tenant_id="t", llm=stub, mock=False)
    assert res["ok"] is True
    assert validate_intake(res["data"]["intake"]) == []
    _assert_no_graph(res["data"]["intake"])
    assert stub.calls == 1  # no retry needed


def _genuinely_invalid_intake() -> dict[str, Any]:
    """A payload normalization CANNOT rescue: a bad enum + wrong type. (A bare
    ``{"goal":"x"}`` is NOT invalid — normalization fills the empty arrays + a
    manual schedule, yielding a valid minimal intake, mirroring job_analyzer.)"""
    bad = _example_intake()
    bad["sources"][0]["kind"] = "telepathy"          # not in SOURCE_KINDS enum
    bad["schedule"] = {"mode": "weekly_ish"}         # not in SCHEDULE_MODES enum
    bad["transforms"][0]["op"] = 12345               # wrong type (not a verb string)
    return bad


def test_live_schema_invalid_output_is_rejected():
    bad = _genuinely_invalid_intake()
    stub = _StubLLM([copy.deepcopy(bad), copy.deepcopy(bad)])  # both attempts invalid
    res = extract_intake(_DOC_TAX, tenant_id="t", llm=stub, mock=False)
    assert res["ok"] is False
    assert res["error"] == "INVALID_INTAKE_OUTPUT"
    assert res["validation_errors"], "must name the schema violations (fail-loud)"
    assert stub.calls == 2  # retried once on the mismatch


def test_live_retry_on_mismatch_recovers():
    bad = _genuinely_invalid_intake()  # first attempt: schema-invalid
    good = _example_intake()           # retry: valid
    stub = _StubLLM([bad, good])
    res = extract_intake(_DOC_TAX, tenant_id="t", llm=stub, mock=False)
    assert res["ok"] is True
    assert stub.calls == 2
    assert validate_intake(res["data"]["intake"]) == []


def test_live_expression_retry_gets_actionable_boolean_diagnostic_and_recovers(monkeypatch):
    monkeypatch.setattr("services.api.config.redaction_enabled", lambda **_k: False)
    bad = _example_intake()
    bad["transforms"] = [{
        "op": "derive", "description": "Phân ca",
        "params": {"field": "Ca", "expr": (
            "'Đêm' if dt_time_in_window(col['Requested time'], '22:00:01', "
            "'07:59:59', start_inclusive, end_inclusive) else 'Ngày'"
        )},
    }]
    good = copy.deepcopy(bad)
    good["transforms"][0]["params"]["expr"] = (
        "'Đêm' if dt_time_in_window(col['Requested time'], '22:00:01', "
        "'07:59:59', True, True) else 'Ngày'"
    )
    stub = _StubLLM([bad, good])
    res = extract_intake("Requested time từ 22:00:01 đến 07:59:59 là Đêm", tenant_id="t", llm=stub, mock=False)
    assert res["ok"] is True
    assert stub.calls == 2
    assert "argument 4 must be literal true or false" in stub.requests[1]["user_prompt"]
    expr = res["data"]["intake"]["transforms"][0]["params"]["expr"]
    assert "true, true" in expr


def test_live_bare_goal_normalizes_to_valid_minimal_intake():
    # Documented behaviour (parity with job_analyzer): a payload missing the empty
    # arrays is NORMALIZED to a valid minimal intake, not rejected.
    stub = _StubLLM([{"goal": "chỉ một mục tiêu", "schedule": {"mode": "manual"}}])
    res = extract_intake(_DOC_TAX, tenant_id="t", llm=stub, mock=False)
    assert res["ok"] is True
    assert validate_intake(res["data"]["intake"]) == []
    assert stub.calls == 1  # valid after normalization → no retry


def test_live_empty_tool_input_then_valid_recovers():
    from services.runtime.ai.intake_schema import example
    good = example()
    stub = _StubLLM([None, copy.deepcopy(good)])  # first call returns nothing
    res = extract_intake(_DOC_TAX, tenant_id="t", llm=stub, mock=False)
    assert res["ok"] is True
    assert stub.calls == 2


def test_live_cross_field_cron_violation_is_rejected():
    # schedule.mode == cron but no cron string → validate_intake cross-field error.
    from services.runtime.ai.intake_schema import example
    bad = example()
    bad["schedule"] = {"mode": "cron"}  # missing cron
    stub = _StubLLM([copy.deepcopy(bad), copy.deepcopy(bad)])
    res = extract_intake(_DOC_TAX, tenant_id="t", llm=stub, mock=False)
    assert res["ok"] is False
    assert res["error"] == "INVALID_INTAKE_OUTPUT"
    assert any("cron" in e for e in res["validation_errors"])


def test_live_graph_keyed_output_is_rejected_fail_loud():
    # The R-01 invariant, MECHANICALLY enforced: an LLM that wanders into
    # composition (skills/edges keys) is rejected — never passed downstream.
    composed = _example_intake()
    composed["skills"] = [{"id": "a1", "type": "fetch"}]
    composed["edges"] = [["a1", "a2"]]
    stub = _StubLLM([copy.deepcopy(composed), copy.deepcopy(composed)])
    res = extract_intake(_DOC_TAX, tenant_id="t", llm=stub, mock=False)
    assert res["ok"] is False
    assert res["error"] == "INVALID_INTAKE_OUTPUT"
    assert any("forbidden composer key" in e for e in res["validation_errors"])
    assert stub.calls == 2  # the mismatch retry fired, both attempts composed


def test_live_graph_keyed_then_clean_recovers():
    composed = _example_intake()
    composed["graph"] = {"nodes": [], "edges": []}
    stub = _StubLLM([composed, _example_intake()])
    res = extract_intake(_DOC_TAX, tenant_id="t", llm=stub, mock=False)
    assert res["ok"] is True
    assert stub.calls == 2
    _assert_no_graph(res["data"]["intake"])


def test_live_llm_unavailable_degrades_friendly():
    from services.runtime.ai.llm_service import LLMUnavailableError

    class _DownLLM:
        def complete_with_tool(self, **_kwargs: Any):
            raise LLMUnavailableError("no key")

    res = extract_intake(_DOC_TAX, tenant_id="t", llm=_DownLLM(), mock=False)
    assert res["ok"] is False
    assert res["error"] == "LLM_UNAVAILABLE"
    assert res["message"] and res["message_vi"]


def test_live_normalizes_missing_empty_arrays():
    # Claude omits empty arrays; the extractor must fill them so a genuinely-empty
    # section validates instead of failing on a missing required key.
    minimal = {"goal": "g", "schedule": {"mode": "manual"}}
    stub = _StubLLM([copy.deepcopy(minimal)])
    res = extract_intake("desc", tenant_id="t", llm=stub, mock=False)
    assert res["ok"] is True
    intake = res["data"]["intake"]
    for key in ("sources", "sessions", "transforms", "output"):
        assert key in intake and intake[key] == []


# ── R-08 — POLICY-driven mask (open → identifiers reach the mapper intact) ─────


def test_r08_open_policy_keeps_identifiers_intact(monkeypatch):
    """An OPEN intake policy (mask_identity=False) must NOT mask functional
    identifiers — a real account number / join key reaches the extraction intact,
    and no «NAME_n» sentinel appears. The mask is policy-driven, not hardcoded."""
    from services.runtime.ai.redactor import PolicyRegistry, RedactionPolicy

    # Force-resolve an OPEN policy regardless of the seed (simulates Lane G1).
    open_policy = RedactionPolicy(
        domain="generic", feature="extract_intake", mask_identity=False,
    )
    monkeypatch.setattr(
        intake_extractor, "_resolve_intake_policy", lambda: open_policy
    )
    # Also force strict mode ON: even strict must respect the open policy (the
    # policy is the authority on WHETHER identity is masked).
    monkeypatch.setattr(
        "services.api.config.redaction_strict", lambda **_k: True, raising=False,
    )

    acct = "VCB-19001234567"
    doc = f"Đối soát theo số tài khoản {acct} giữa cổng BI và file CQT."

    captured: dict[str, Any] = {}

    class _CaptureLLM:
        def complete_with_tool(self, *, user_prompt: str, **_kwargs: Any):
            captured["user_prompt"] = user_prompt
            from services.runtime.ai.intake_schema import example
            return _StubResponse(example())

    res = extract_intake(doc, tenant_id="t", llm=_CaptureLLM(), mock=False)
    assert res["ok"] is True
    # Open policy → text reached the model intact, no sentinel, account preserved.
    assert acct in captured["user_prompt"]
    assert "«" not in captured["user_prompt"]
    assert res["redaction_report"]["reason"] == "intake_mask_open_by_policy"


def test_r08_mask_decision_not_hardcoded_default_seed_masks(monkeypatch):
    """Sanity: with the in-code SEED policy (mask_identity=True) the default,
    NON-strict path still SKIPS (user-uploaded-doc disclaimer) — proving the
    masking decision flows from the policy, not a literal at the call site."""
    # Default (non-strict) path: the seed policy masks, but the default behavior
    # for a user-uploaded doc is skip-with-rationale (same as the analyzer). Force
    # the flag OFF so this test pins the policy path, not the flag override.
    monkeypatch.setattr(
        "services.api.config.redaction_strict", lambda **_k: False, raising=False,
    )
    monkeypatch.setattr(
        "services.api.config.intake_mask_open", lambda **_k: False, raising=False,
    )
    res = extract_intake(_DOC_TAX, tenant_id="t", mock=True)
    assert res["redaction_report"]["reason"] in (
        "user_uploaded_doc_with_ui_disclaimer",
        "intake_mask_open_by_policy",
    )


# ── R-08 — open-mask ADMIN FLAG (intake.mask_open) — default OFF, opt-in ───────
#
# The user-decided switch: a per-tenant admin flag (registered in
# services.runtime.admin_flags, DEFAULT OFF = masked/safe) that, when ON, leaves
# functional identifiers (account numbers, join keys, emails) INTACT on the
# intake-EXTRACTION path so they reach the mapper. These pin: OFF → redaction
# applied (unchanged, strict masks the account number); ON → identity reaches the
# extractor intact even under strict mode; and that the flag is registered.


# A 12-digit identifier (CCCD/account-number shape) — the redactor's regex layer
# masks this deterministically WITHOUT Presidio (CI parity), so the flag-OFF test
# can assert a real sentinel appears; the flag-ON test asserts it stays intact.
_ACCT = "079201001234"
_DOC_WITH_ACCT = f"Đối soát theo số tài khoản {_ACCT} giữa cổng BI và file CQT."


class _CaptureLLM:
    """Captures the user_prompt the extractor would send to the model."""

    def __init__(self) -> None:
        self.captured: dict[str, Any] = {}

    def complete_with_tool(self, *, user_prompt: str, **_kwargs: Any) -> _StubResponse:
        self.captured["user_prompt"] = user_prompt
        from services.runtime.ai.intake_schema import example
        return _StubResponse(example())


def test_r08_flag_off_redaction_applied_strict_masks_identifier(monkeypatch):
    """Flag OFF (the default) → the existing redaction is applied UNCHANGED. Under
    strict mode + the masking seed policy, the real account number is masked to a
    «NAME_n» sentinel before the LLM and does NOT leak in raw form (the safe path).
    The masked token is then un-redacted out of the returned intake so no sentinel
    is carried downstream."""
    monkeypatch.setattr(
        "services.api.config.intake_mask_open", lambda **_k: False, raising=False,
    )
    monkeypatch.setattr(
        "services.api.config.redaction_enabled", lambda **_k: True, raising=False,
    )
    monkeypatch.setattr(
        "services.api.config.redaction_strict", lambda **_k: True, raising=False,
    )
    # Seed policy masks identity (the fail-safe default) — do NOT open it.
    from services.runtime.ai.redactor import RedactionPolicy
    monkeypatch.setattr(
        intake_extractor, "_resolve_intake_policy",
        lambda: RedactionPolicy(domain="generic", feature="extract_intake", mask_identity=True),
    )

    cap = _CaptureLLM()
    res = extract_intake(_DOC_WITH_ACCT, tenant_id="t", llm=cap, mock=False)
    assert res["ok"] is True
    # Redaction was APPLIED (strict masking), NOT the open-flag skip.
    assert res["redaction_report"]["reason"] == "strict_mode_identity_redaction"
    assert res["redaction_report"]["skipped"] is False
    # The raw account number must NOT reach the model — it was masked to a sentinel.
    assert _ACCT not in cap.captured["user_prompt"]
    assert "«" in cap.captured["user_prompt"]


def test_r08_flag_on_identifiers_reach_extractor_intact(monkeypatch):
    """Flag ON for the tenant → identity params reach the extractor INTACT (no
    «NAME_n» sentinel; the real account number is preserved), EVEN under strict mode
    and EVEN when the seed policy would mask. The flag is the explicit, audited,
    per-tenant authority on whether intake identity is masked (R-08)."""
    monkeypatch.setattr(
        "services.api.config.intake_mask_open", lambda **_k: True, raising=False,
    )
    monkeypatch.setattr(
        "services.api.config.redaction_enabled", lambda **_k: True, raising=False,
    )
    # Strict ON + a MASKING seed policy: the flag must still open the mask, proving
    # the flag takes precedence over both strict mode and the policy.
    monkeypatch.setattr(
        "services.api.config.redaction_strict", lambda **_k: True, raising=False,
    )
    from services.runtime.ai.redactor import RedactionPolicy
    monkeypatch.setattr(
        intake_extractor, "_resolve_intake_policy",
        lambda: RedactionPolicy(domain="generic", feature="extract_intake", mask_identity=True),
    )

    cap = _CaptureLLM()
    res = extract_intake(_DOC_WITH_ACCT, tenant_id="t", llm=cap, mock=False)
    assert res["ok"] is True
    # The flag opened the mask: identifier intact, no sentinel, distinct rationale.
    assert _ACCT in cap.captured["user_prompt"]
    assert "«" not in cap.captured["user_prompt"]
    assert res["redaction_report"]["reason"] == "intake_mask_open_by_flag"
    assert res["redaction_report"]["skipped"] is True


def test_r08_flag_off_is_the_default_when_unset(monkeypatch):
    """Belt-and-braces: with NO env and NO per-tenant override, ``intake_mask_open``
    resolves to FALSE (the safe default) — the open path is opt-in only."""
    from services.api import config_flags

    monkeypatch.delenv("AGENTOS_INTAKE_MASK_OPEN", raising=False)
    # No tenant_id → no store lookup; resolves env → default OFF.
    assert config_flags.intake_mask_open() is False
    assert config_flags.intake_mask_open_source() == "default"


def test_r08_flag_registered_in_admin_flags_default_off(monkeypatch):
    """The flag MUST be a registered, security-sensitive admin flag so it is
    toggle-able through the audited admin flags surface and warned in the FE."""
    from services.runtime.admin_flags import get_flag

    monkeypatch.delenv("AGENTOS_INTAKE_MASK_OPEN", raising=False)
    flag = get_flag("intake.mask_open")
    assert flag is not None, "intake.mask_open must be a registered admin flag"
    assert flag.security_sensitive is True, "opening a PII mask is security-sensitive"
    # DEFAULT OFF (masked/safe) with no env/override set.
    assert flag.default_resolver() is False
    assert flag.default_source_resolver() == "default"


# NOTE (TD-0407, 2026-10-15): the FE-parity check that lived here read the legacy v2
# FE app's i18n bundles (en.json + vi.json). That tree was deleted from this repo and
# `services/ui-v2` has NO i18n bundles at all (no react-intl; Vietnamese copy is inline
# via lib/labels.ts), so there is no equivalent contract to re-point the assertion at.
# The check was REMOVED, NOT weakened — it must come back when ui-v2 gains i18n (TD-0410).
