"""Wiring of the teaching loop (spec teach-compose-v2 T-20 — R-22, D-26, D-35).

Pins the deterministic grammar (≥ 30 sentences incl. B's three forms and tc11's three-input
join), every wiring sentence of golden v3 + held-out v3, the reading → IR-field mapping, each
R-22 check (a red case each), the LLM fallback as a proposal only (LLM + assembler doubles:
the session IR never changes), the confirm edits (stale digest, lock → unlock first) and
purity (the deterministic core imports no gateway). No DB, no model.
"""
from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from services.runtime.ai.process_ir import context as lesson_context
from services.runtime.ai.process_ir import metrics as ir_metrics
from services.runtime.ai.process_ir import wiring, wiring_checks
from services.runtime.ai.process_ir.enums import ContextCallKind, WiringCheckCode, WiringSource

FIXTURES = Path(__file__).parent / "fixtures" / "teach_compose_golden"
G = WiringSource.GRAMMAR
RULE_STATUS = {"steps": [{"keep_rows": {"cmp": {"op": "eq", "left": {"col": "Trạng thái"},
                                               "right": {"lit": "Lỗi"}}}}]}


def _ir() -> dict[str, Any]:
    """A–H: two sources, clean, reconcile, output, notification, concat, join; one approval."""
    return {
        "ir_version": "2.1",
        "sources": [
            {"id": "src_don", "letter": "A", "name": "Đọc đơn hàng", "acquire": "upload",
             "columns": ["Mã", "Tiền", "Trạng thái"], "evidence": []},
            {"id": "src_bank", "letter": "B", "name": "Đọc sao kê", "acquire": "upload",
             "columns": ["Mã", "Tiền"], "evidence": []}],
        "steps": [
            {"id": "stp_loc", "letter": "C", "name": "Lọc đơn lỗi", "kind": "clean",
             "inputs": ["src_don"], "rule": RULE_STATUS, "evidence": []},
            {"id": "stp_doi", "letter": "D", "name": "Đối soát", "kind": "reconcile",
             "inputs": ["stp_loc", "src_bank"], "evidence": [],
             "reconcile": {"keys": ["Mã"], "compare_fields": ["Tiền"]}},
            {"id": "stp_gop", "letter": "G", "name": "Gộp hai file", "kind": "merge_concat",
             "inputs": ["src_don", "src_bank"], "evidence": []},
            {"id": "stp_ghep", "letter": "H", "name": "Ghép theo mã", "kind": "join",
             "inputs": ["src_don", "src_bank"], "evidence": [],
             "join": {"left_on": ["Mã"], "right_on": ["Mã"], "how": "inner"}}],
        "outputs": [{"id": "out_bc", "letter": "E", "name": "Xuất báo cáo", "format": "xlsx",
                     "input": "stp_doi", "evidence": []}],
        "notifications": [{"id": "ntf_mail", "letter": "F", "name": "Gửi thư", "channel": "email",
                           "after": "out_bc", "evidence": []}],
        "approvals": [{"id": "apr_ke_toan", "intent": "approve", "before_step": "out_bc",
                       "evidence": []}],
    }


IR = _ir()
ID = {el["letter"]: el["id"] for sec in ("sources", "steps", "outputs", "notifications")
      for el in IR[sec]}


def _assign(parsed: wiring.Parsed) -> dict[str, list[str]]:
    letter = {v: k for k, v in ID.items()}
    return {letter[t]: [letter[s] for s in srcs] for t, srcs in parsed.assign.items()}


# ── the grammar (D-26) ───────────────────────────────────────────────────────────────

GRAMMAR = [
    # B's three forms (D-26 / R-22 example sentence)
    ("A rồi C", {"C": ["A"]}),
    ("C và G song song", {}),
    ("khi có C và B thì D đối soát", {"D": ["C", "B"]}),
    ("A rồi C; C và G song song; khi có C và B thì D đối soát",
     {"C": ["A"], "D": ["C", "B"]}),
    # tc11: a list of three inputs
    ("khi có A, B và C thì H ghép", {"H": ["A", "B", "C"]}),
    ("khi có A, B, C thì G", {"G": ["A", "B", "C"]}),
    ("khi có A và B và C thì G gộp", {"G": ["A", "B", "C"]}),
    # chains
    ("A rồi C rồi D", {"C": ["A"], "D": ["C"]}),
    ("A sau đó C", {"C": ["A"]}),
    ("A xong C", {"C": ["A"]}),
    ("A xong rồi C", {"C": ["A"]}),
    ("A -> C -> D", {"C": ["A"], "D": ["C"]}),
    ("A → C", {"C": ["A"]}),
    ("A=>C", {"C": ["A"]}),
    ("bước A rồi bước C", {"C": ["A"]}),
    ("A rồi C\nC rồi D", {"C": ["A"], "D": ["C"]}),
    ("A rồi C. C rồi D.", {"C": ["A"], "D": ["C"]}),
    ("D rồi E rồi F", {"E": ["D"], "F": ["E"]}),
    ("A rồi C; B rồi D", {"C": ["A"], "D": ["B"]}),
    ("A rồi C; B rồi C", {"C": ["A", "B"]}),
    # a list item fans out / in
    ("A rồi C và G song song", {"C": ["A"], "G": ["A"]}),
    ("A và B rồi G", {"G": ["A", "B"]}),
    ("A và B cùng lúc rồi H", {"H": ["A", "B"]}),
    ("A và B đồng thời", {}),
    ("A, B chạy song song", {}),
    # "Z dùng|ghép|đối soát|gộp P và Q"
    ("D đối soát C và B", {"D": ["C", "B"]}),
    ("H ghép A và B", {"H": ["A", "B"]}),
    ("G gộp A và B", {"G": ["A", "B"]}),
    ("E dùng D", {"E": ["D"]}),
    # "từ P và Q … Z"
    ("từ A và B ghép thành H", {"H": ["A", "B"]}),
    ("từ C và B thì D", {"D": ["C", "B"]}),
    # names and ids are references too (refs.py, the one resolver)
    ("Đọc đơn hàng rồi Lọc đơn lỗi", {"C": ["A"]}),
    ("src_don rồi stp_loc", {"C": ["A"]}),
    ("khi có Lọc đơn lỗi và Đọc sao kê thì Ghép theo mã", {"H": ["C", "B"]}),
    # a letter group stands for its last skill (D-26)
    ("khi có BC và A thì G", {"G": ["C", "A"]}),
    # accents and case are folded
    ("khi co C va B thi D doi soat", {"D": ["C", "B"]}),
    ("A RỒI C", {"C": ["A"]}),
]


@pytest.mark.parametrize(("text", "expected"), GRAMMAR)
def test_grammar_reads_each_form(text: str, expected: dict[str, list[str]]) -> None:
    parsed = wiring.parse(text, IR)
    assert parsed is not None, text
    assert _assign(parsed) == expected


def test_grammar_has_at_least_thirty_sentences() -> None:
    assert len(GRAMMAR) >= 30


def test_parallel_pairs_are_recorded() -> None:
    parsed = wiring.parse("A rồi C và G song song", IR)
    assert parsed.parallel == [("stp_loc", "stp_gop")]


def test_approval_clause() -> None:
    parsed = wiring.parse("duyệt trước khi chạy D", IR)
    assert parsed.approve == ["stp_doi"]


@pytest.mark.parametrize("text", [
    "", "xin chào", "A", "A rồi", "rồi C", "A rồi C nhưng mà D", "khi có A thì",
    "khi có thì D", "A và", "A rồi Z", "lọc giúp em loại = 'A' rồi C", "A: C",
    "C và D",  # a list without "song song" and without an arrow says nothing
])
def test_grammar_refuses_what_it_cannot_read(text: str) -> None:
    assert wiring.parse(text, IR) is None


def test_a_name_that_is_a_grammar_word_reads_as_the_word() -> None:
    """D is named "Đối soát": in "thì D đối soát" the words are the verb, not a second D;
    the bare name in the Z slot is therefore not a reference (the grammar refuses)."""
    assert _assign(wiring.parse("khi có C và B thì D đối soát", IR)) == {"D": ["C", "B"]}
    assert wiring.parse("khi có C và B thì Đối soát", IR) is None


def test_ambiguous_name_is_never_guessed() -> None:
    ir = copy.deepcopy(IR)
    ir["steps"][2]["name"] = "Lọc đơn lỗi"  # two skills share a folded name
    assert wiring.parse("A rồi Lọc đơn lỗi", ir) is None


# ── golden v3 + held-out v3: every wiring sentence is grammar ────────────────────────────

_SECTION = {"source": "sources", "clean": "steps", "aggregate": "steps", "merge_concat": "steps",
            "merge": "steps", "join": "steps", "reconcile": "steps", "output": "outputs",
            "report": "outputs", "notification": "notifications", "notify": "notifications"}


def _case_ir(skills: list[dict[str, Any]]) -> dict[str, Any]:
    ir: dict[str, Any] = {"ir_version": "2.1", "sources": [], "steps": [], "outputs": [],
                          "notifications": []}
    for n, sk in enumerate(skills):
        kind = sk["match"]["kind"]
        kind = kind[0] if isinstance(kind, list) else kind
        letter = chr(65 + n)
        base = {"letter": letter, "name": f"Kỹ năng {n}", "evidence": []}
        sec = _SECTION[kind]
        if sec == "sources":
            ir[sec].append({"id": f"src_{n}", "acquire": "upload", **base})
        elif sec == "steps":
            step = {"id": f"stp_{n}", "kind": "merge_concat" if kind == "merge" else kind,
                    "inputs": ["src_0"], **base}
            if kind == "join":
                step["join"] = {"left_on": ["k"], "right_on": ["k"], "how": "inner"}
            if kind == "reconcile":
                step["reconcile"] = {"keys": ["k"], "compare_fields": ["v"]}
            ir[sec].append(step)
        elif sec == "outputs":
            ir[sec].append({"id": f"out_{n}", "format": "xlsx", "input": "src_0", **base})
        else:
            ir[sec].append({"id": f"ntf_{n}", "channel": "email", **base})
    return ir


def _golden() -> list[tuple[str, str, list[Any], list[dict[str, Any]]]]:
    out = []
    for name in ("cases_v3.json", "heldout_v3.json"):
        data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        for case in data["cases"] if isinstance(data, dict) else data:
            skills = case["skills"]
            sentence, edges = case["wiring"], case.get("wiring_edges") or case["expected_edges"]
            if "{S1}" in sentence:  # cases_v3 placeholders: {Sn} = the n-th skill's letter
                refs = {s["ref"]: chr(65 + i) for i, s in enumerate(skills)}
                for ref, letter in refs.items():
                    sentence = sentence.replace("{" + ref + "}", letter)
                edges = [{"any_of": [[refs[a], refs[b]] for a, b in e["any_of"]]}
                         if isinstance(e, dict) else [refs[e[0]], refs[e[1]]] for e in edges]
            out.append((case["id"], sentence, edges, skills))
    return out


GOLDEN = _golden()


def test_golden_sets_are_all_here() -> None:
    assert len(GOLDEN) == 47
    assert any("khi có A, B và C thì" in s for _, s, _, _ in GOLDEN)  # tc11


@pytest.mark.parametrize(("case_id", "sentence", "edges", "skills"), GOLDEN,
                         ids=[c[0] for c in GOLDEN])
def test_golden_wiring_is_read_by_the_grammar(case_id, sentence, edges, skills) -> None:
    ir = _case_ir(skills)
    parsed = wiring.parse(sentence, ir)
    assert parsed is not None, (case_id, sentence)
    got = {tuple(e) for e in wiring.plan(ir, wiring._resolve_parallel(ir, parsed),
                                         source=G).proposal["edges"]}
    plain = {tuple(e) for e in edges if not isinstance(e, dict)}
    assert plain <= got, case_id
    for alt in (e["any_of"] for e in edges if isinstance(e, dict)):
        assert any(tuple(a) in got for a in alt), (case_id, alt)


# ── reading → IR fields ──────────────────────────────────────────────────────────────

def _plan(text: str, ir: dict[str, Any] | None = None, samples=()) -> wiring.WiringPlan:
    ir = ir or IR
    parsed = wiring.parse(text, ir)
    assert parsed is not None, text
    return wiring.plan(ir, wiring._resolve_parallel(ir, parsed), source=G,
                       approvals=wiring._approvals(ir, parsed.approve), samples=samples)


def test_edges_map_onto_the_existing_reference_fields() -> None:
    p = _plan("G rồi E; khi có C và A thì H; H rồi F; duyệt trước khi chạy D")
    idx = {el["id"]: el for sec in ("steps", "outputs", "notifications", "approvals")
           for el in p.ir_after[sec]}
    assert idx["out_bc"]["input"] == "stp_gop"          # Output.input
    assert idx["stp_ghep"]["inputs"] == ["stp_loc", "src_don"]  # Step.inputs, in order
    assert idx["ntf_mail"]["after"] == "stp_ghep"       # Notification.after
    assert idx["apr_ke_toan"]["before_step"] == "stp_doi"  # Approval.before_step
    assert set(p.changed) == {"out_bc", "stp_ghep", "ntf_mail", "apr_ke_toan"}
    assert "Duyệt trước khi chạy D" in p.proposal["readback"]


def test_reading_never_mutates_the_input_ir() -> None:
    before = json.dumps(IR, sort_keys=True)
    _plan("G rồi E; khi có C và A thì H")
    assert json.dumps(IR, sort_keys=True) == before


def test_steps_are_reordered_topologically() -> None:
    p = _plan("H rồi C")  # C (listed before H) now reads H
    order = [s["id"] for s in p.ir_after["steps"]]
    assert order.index("stp_ghep") < order.index("stp_loc")


@pytest.mark.parametrize(("text", "code", "letters"), [
    ("C rồi A", "WIRING_EDGE_INVALID", ["A"]),            # a source reads nothing
    ("khi có C và D thì E", "WIRING_EDGE_INVALID", ["E"]),  # an output reads one input
    ("khi có A và B thì C", "WIRING_EDGE_INVALID", ["C"]),  # clean reads one input
    ("F rồi C", "WIRING_EDGE_INVALID", ["F", "C"]),         # nothing reads a notification
    ("C rồi D; C và D song song", "WIRING_CONTRADICTION", ["C", "D"]),
])
def test_unrepresentable_readings_fail_loud(text: str, code: str, letters: list[str]) -> None:
    with pytest.raises(wiring.WiringError) as exc:
        _plan(text)
    assert exc.value.code == code and exc.value.letters == letters


def test_parallel_rewires_onto_the_shared_upstream() -> None:
    ir = copy.deepcopy(IR)
    ir["steps"][2]["inputs"] = ["stp_loc"]  # G reads C today
    p = _plan("C và G song song", ir)
    gop = next(s for s in p.ir_after["steps"] if s["id"] == "stp_gop")
    assert gop["inputs"] == ["src_don"]  # G now reads what C reads: no edge C↔G


def test_approval_needs_exactly_one_approval() -> None:
    ir = copy.deepcopy(IR)
    ir["approvals"].append({"id": "apr_two", "intent": "approve", "before_step": "out_bc",
                            "evidence": []})
    with pytest.raises(wiring.WiringError) as exc:
        _plan("duyệt trước khi chạy D", ir)
    assert exc.value.code == "APPROVAL_UNNAMED"


# ── the six R-22 checks — each has a red case ────────────────────────────────────────

def _checks(ir: dict[str, Any], samples=()) -> dict[str, dict[str, Any]]:
    return {c["code"]: c for c in wiring_checks.check(ir, samples)}


def _small() -> dict[str, Any]:
    """A clean chain A → C → D(reconcile with B) → E: every check green."""
    ir = copy.deepcopy(IR)
    ir["steps"] = ir["steps"][:2]
    ir["notifications"], ir["approvals"] = [], []
    return ir


def test_all_checks_green_on_a_sound_wiring() -> None:
    checks = _checks(_small())
    assert list(checks) == [c.value for c in WiringCheckCode]  # one per R-22 code, in order
    assert all(c["ok"] for c in checks.values()), checks


def test_no_cycle_red() -> None:
    p = wiring.plan(_small(), {"stp_loc": ["stp_doi"]}, source=G)
    c = {x["code"]: x for x in p.proposal["checks"]}["no_cycle"]
    assert not c["ok"] and set(c["letters"]) == {"C", "D"} and "C" in c["text"]
    assert not p.confirmable and not p.auto_apply


def test_columns_available_red_for_a_rule_column() -> None:
    p = wiring.plan(_small(), {"stp_loc": ["src_bank"]}, source=G)  # B has no "Trạng thái"
    c = {x["code"]: x for x in p.proposal["checks"]}["columns_available"]
    assert not c["ok"] and c["letters"] == ["C"] and "Trạng thái" in c["text"]


def test_columns_available_red_for_a_report_column() -> None:
    ir = _small()
    ir["outputs"][0].update(input="src_bank", columns=["Trạng thái"])
    assert not _checks(ir)["columns_available"]["ok"]


def test_join_keys_present_red() -> None:
    ir = copy.deepcopy(IR)
    ir["sources"].append({"id": "src_le", "letter": "I", "name": "Không có mã",
                          "acquire": "upload", "columns": ["Tên"], "evidence": []})
    p = wiring.plan(ir, {"stp_ghep": ["src_don", "src_le"]}, source=G)
    c = {x["code"]: x for x in p.proposal["checks"]}["join_keys_present"]
    assert not c["ok"] and c["letters"] == ["H"]
    one = wiring.plan(IR, {"stp_ghep": ["src_don"]}, source=G)  # a join needs ≥ 2 inputs
    assert not {x["code"]: x for x in one.proposal["checks"]}["join_keys_present"]["ok"]


def test_reconcile_sides_red() -> None:
    three = wiring.plan(_small(), {"stp_doi": ["stp_loc", "src_bank", "src_don"]}, source=G)
    assert not {x["code"]: x for x in three.proposal["checks"]}["reconcile_sides"]["ok"]
    ir = _small()
    ir["sources"][1]["columns"] = ["Mã", "Ghi chú"]  # the right side has no compared column
    c = _checks(ir)["reconcile_sides"]
    assert not c["ok"] and c["letters"] == ["D"]


def test_reaches_output_red() -> None:
    ir = _small()
    ir["steps"][1]["inputs"] = ["stp_loc", "src_don"]  # B is read by nothing
    c = _checks(ir)["reaches_output"]
    assert not c["ok"] and c["letters"] == ["B"]


def test_reaches_output_without_a_report_needs_one_end() -> None:
    ir = _small()
    ir["outputs"] = []
    assert _checks(ir)["reaches_output"]["ok"]  # D is the flow's one end
    ir["steps"][1]["inputs"] = ["stp_loc", "src_don"]
    assert not _checks(ir)["reaches_output"]["ok"]  # D and B both end the flow


def test_approval_target_red() -> None:
    ir = copy.deepcopy(IR)
    ir["approvals"][0]["before_step"] = "stp_khong_co"
    assert not _checks(ir)["approval_target"]["ok"]


# ── proposals, digests, metrics ──────────────────────────────────────────────────────

def _session(ir: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"session_id": "ts_1", "process_ir": {"ir": copy.deepcopy(ir or _small()),
                                                  "turns": ["Đối soát đơn lỗi với sao kê."],
                                                  "patches": []}}


class _Llm:
    def __init__(self, answer: Any) -> None:
        self.answer, self.calls = answer, []

    def complete_with_tool(self, **kw: Any) -> SimpleNamespace:
        self.calls.append(kw)
        return SimpleNamespace(tool_input=copy.deepcopy(self.answer))


class _NoLlm:
    def complete_with_tool(self, **kw: Any) -> None:
        raise AssertionError("the grammar must not call the model")


def test_grammar_proposal_is_deterministic_and_auto_applies(monkeypatch) -> None:
    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(ir_metrics, "record_wiring_parse",
                        lambda s, o: seen.append((str(s), str(o))))
    text = "A rồi C; khi có C và B thì D đối soát; D rồi E"
    one = wiring.propose_plan(_session(), text, tenant_id="t1", llm=_NoLlm())
    two = wiring.propose(_session(), text, tenant_id="t1", llm=_NoLlm())
    assert json.dumps(one.proposal, sort_keys=True) == json.dumps(two, sort_keys=True)
    assert two["source"] == "grammar" and two["confirmed"] is False
    assert two["readback"].startswith("Em hiểu: A → C, C → D, B → D, D → E")
    assert one.auto_apply and seen == [("grammar", "applied")] * 2


def test_tim_reads_back_the_ir_edges() -> None:
    p = wiring.propose(_session(), None, tenant_id="t1", llm=_NoLlm())
    assert p["source"] == "tim" and p["edges"] == [["A", "C"], ["C", "D"], ["B", "D"],
                                                   ["D", "E"]]


def test_fallback_is_only_a_proposal(monkeypatch) -> None:
    """Unparsed text ⇒ ONE gateway call over context.assemble("wiring_fallback"); the edges
    are proposed, the session IR does not change by one byte, nothing is persisted."""
    asked: list[dict[str, Any]] = []
    real = lesson_context.assemble

    def assembler(kind, **kw):
        asked.append({"kind": kind, **kw})
        return real(kind, **kw)

    monkeypatch.setattr(lesson_context, "assemble", assembler)
    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(ir_metrics, "record_wiring_parse",
                        lambda s, o: seen.append((str(s), str(o))))
    from services.api import teams_session_store
    monkeypatch.setattr(teams_session_store, "get_teams_session_store",
                        lambda: pytest.fail("a proposal must not persist"))
    session = _session()
    frozen = json.dumps(session, sort_keys=True)
    llm = _Llm({"edges": [["A", "C"], ["C", "D"], ["B", "D"], ["D", "E"]]})
    text = "đầu tiên lấy đơn lọc lỗi, xong so với ngân hàng ra báo cáo"
    plan = wiring.propose_plan(session, text, tenant_id="t1", llm=llm)
    assert json.dumps(session, sort_keys=True) == frozen
    assert plan.proposal["source"] == "llm" and plan.proposal["confirmed"] is False
    assert not plan.auto_apply and seen == [("llm", "proposed")]
    assert [a["kind"] for a in asked] == [ContextCallKind.WIRING_FALLBACK]
    assert asked[0]["target"] is None and asked[0]["current_turn"] == 1
    call, = llm.calls
    assert call["feature"] == "teach_ir.wiring" and call["json_schema_output"] is True
    assert call["max_tokens"] == lesson_context.BUDGETS[ContextCallKind.WIRING_FALLBACK] \
        .output_tokens
    enum = call["tools"][0]["input_schema"]["properties"]["edges"]["items"]["items"]["enum"]
    assert enum == ["A", "B", "C", "D", "E"]
    assert text in call["user_prompt"]


@pytest.mark.parametrize("answer", [None, {"edges": []}, {"edges": [["A", "Z"]]}, {"x": 1}])
def test_fallback_garbage_is_unparsed(monkeypatch, answer) -> None:
    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(ir_metrics, "record_wiring_parse",
                        lambda s, o: seen.append((str(s), str(o))))
    with pytest.raises(wiring.WiringError) as exc:
        wiring.propose(_session(), "nối giúp em", tenant_id="t1", llm=_Llm(answer))
    assert exc.value.code == "WIRING_UNPARSED" and seen == [("llm", "unparsed")]


def test_fallback_into_a_source_is_rejected(monkeypatch) -> None:
    with pytest.raises(wiring.WiringError) as exc:
        wiring.propose(_session(), "nối giúp em", tenant_id="t1",
                       llm=_Llm({"edges": [["C", "A"]]}))
    assert exc.value.code == "WIRING_EDGE_INVALID"


# ── confirm (D-25 edits, D-35 lock) ──────────────────────────────────────────────────

def _locked(ir: dict[str, Any], eid: str) -> dict[str, Any]:
    ir = copy.deepcopy(ir)
    for sec in ("steps", "outputs"):
        for el in ir[sec]:
            if el["id"] == eid:
                el["review"] = {"state": "locked", "test_digest": "0" * 64,
                                "locked_at": "2026-10-23T00:00:00+00:00", "locked_by": "u1"}
    return ir


def test_confirm_edits_set_inputs_with_provenance() -> None:
    ir = _small()
    p = wiring.plan(ir, {"out_bc": ["stp_loc"]}, source=WiringSource.LLM)
    # E reading C: D now ends nowhere ⇒ not confirmable
    with pytest.raises(wiring.WiringError) as exc:
        wiring.confirm_edits(ir, p.state(), p.proposal["proposal_digest"], actor="u1",
                             next_seq=1)
    assert exc.value.code == "WIRING_NOT_CONFIRMABLE"
    ok = wiring.plan(ir, {"stp_doi": ["src_bank", "stp_loc"]}, source=WiringSource.LLM)
    edits, after = wiring.confirm_edits(ir, ok.state(), ok.proposal["proposal_digest"],
                                        actor="u1", next_seq=4, turn=2, at="2026-10-23T00:00Z")
    edit, = edits
    assert edit["op"] == "set_inputs" and edit["element_id"] == "stp_doi" and edit["seq"] == 4
    assert edit["source"] == "wiring_llm_confirmed" and edit["turn"] == 2
    assert edit["patch"] == [{"op": "replace", "path": "/steps/1/inputs",
                              "value": ["src_bank", "stp_loc"]}]
    assert edit["before_digest"] != edit["after_digest"]
    assert edit["grounding"] == [{"path": "/steps/1/inputs", "leaf": "ref", "by": "enum"}]
    assert after["steps"][1]["inputs"] == ["src_bank", "stp_loc"]


def test_confirm_refuses_a_stale_proposal() -> None:
    ir = _small()
    p = wiring.plan(ir, {"stp_doi": ["src_bank", "stp_loc"]}, source=G)
    moved = copy.deepcopy(ir)
    moved["outputs"][0]["name"] = "Báo cáo khác"
    with pytest.raises(wiring.WiringError) as exc:
        wiring.confirm_edits(moved, p.state(), p.proposal["proposal_digest"], actor="u1",
                             next_seq=1)
    assert exc.value.code == "WIRING_STALE"
    with pytest.raises(wiring.WiringError):
        wiring.confirm_edits(ir, p.state(), "f" * 64, actor="u1", next_seq=1)


def test_pending_proposal_is_stored_in_the_lesson_state_and_confirmed_from_it() -> None:
    """w6 R1: the LLM plan is kept in loop.wiring.pending (contract) and confirm applies it."""
    from services.runtime.ai.process_ir import lesson_state

    ir = _small()
    p = wiring.plan(ir, {"stp_doi": ["src_bank", "stp_loc"]}, source=WiringSource.LLM)
    digest = p.proposal["proposal_digest"]
    loop = lesson_state.set_wiring_pending(lesson_state.initial_loop(ir, draft_version=1),
                                           json.loads(json.dumps(p.state())))
    lesson_state.validate_loop(loop)
    assert loop["wiring"] == {"pending": p.state(), "proposal_digest": digest}
    edits, after = wiring.confirm_pending(ir, loop, digest, actor="u1", next_seq=1)
    assert [e["op"] for e in edits] == ["set_inputs"]
    assert after["steps"][1]["inputs"] == ["src_bank", "stp_loc"]
    done = lesson_state.mark_wiring_confirmed(loop, digest)
    assert done["wiring"] == {"pending": None, "proposal_digest": digest,
                              "confirmed_digest": digest}
    with pytest.raises(wiring.WiringError) as exc:  # nothing pending any more
        wiring.confirm_pending(ir, done, digest, actor="u1", next_seq=2)
    assert exc.value.code == "WIRING_STALE"
    with pytest.raises(lesson_state.LessonStateInvalid):
        lesson_state.mark_wiring_confirmed(loop, "f" * 64)
    with pytest.raises(lesson_state.LessonStateInvalid):  # the contract closes the shape
        lesson_state.set_wiring_pending(loop, {**p.state(), "source": "guess"})


def test_wiring_into_a_locked_skill_unlocks_it_first() -> None:
    ir = _locked(_small(), "stp_doi")
    p = wiring.plan(ir, {"stp_doi": ["src_bank", "stp_loc"]}, source=WiringSource.TIM)
    assert p.locked == ("stp_doi",) and not p.auto_apply
    assert "sẽ mở khoá D" in p.proposal["readback"]
    edits, _ = wiring.confirm_edits(ir, p.state(), p.proposal["proposal_digest"], actor="u1",
                                    next_seq=7)
    assert [(e["op"], e["seq"]) for e in edits] == [("unlock", 7), ("set_inputs", 8)]
    assert edits[0]["patch"][0]["value"] == {"state": "proposed",
                                             "stale_reason": "wiring_changed"}
    assert edits[0]["grounding"] == [] and edits[1]["source"] == "tim_proposal"


def test_grammar_touching_a_locked_skill_does_not_auto_apply() -> None:
    ir = _locked(_small(), "stp_doi")
    assert not wiring.plan(ir, {"stp_doi": ["src_bank", "stp_loc"]}, source=G).auto_apply
    assert wiring.plan(ir, {"stp_doi": ["stp_loc", "src_bank"]}, source=G).locked == ()


# ── purity ───────────────────────────────────────────────────────────────────────────

def _top_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            out |= {node.module or ""} | {a.name for a in node.names}
        elif isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
    return out


def test_deterministic_core_imports_no_gateway() -> None:
    for mod in (wiring, wiring_checks):
        names = _top_imports(Path(mod.__file__))
        assert not any("llm" in n or "teams_chat_store" in n or n == "context" for n in names), \
            (mod.__name__, names)
    text = Path(wiring_checks.__file__).read_text(encoding="utf-8")
    assert "complete_with_tool" not in text and "llm_service" not in text
