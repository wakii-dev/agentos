"""T-15 — the column gate tracks columns PER STEP/FRAME, not as one chain-wide union.

Spec: ``docs/specs/v3-stage3-unblock.html`` (B chose option A for question 11, 2026-10-19);
debt row: TD-0568. Evidence, session ``ts_45bb979435d7``: the composer built
``rename so_tien_ghi→so_tien`` → ``reconcile key=[ref] compare=[so_tien]`` → ``detect``, the
user edited the check by words and the model wrote

    expr: abs(so_tien - so_tien_ghi) > 1000 or col['_match'] == 'none'

The detect gate (TD-0546) caught the impossible VALUE ``'none'`` but the COLUMN half sailed
through: the gate threaded ONE accumulating union (``known |= produced_columns(op)``), a set
that only ever GROWS, so both money columns stayed "known" forever even though after the
rename + the reconcile's outer-join suffixing the frame carries only ``so_tien_left`` /
``so_tien_right`` / ``_match``. Zero issues reported; the flow failed at trial instead.

Root cause by layer (rules §13.3.3): ``intake_column_thread`` modelled the chain as a UNION
of everything ever produced, which cannot express a reshape that DROPS a name — and
``_thread_known_after_op`` is deliberately PERMISSIVE on top of that. The fix is a per-FRAME
walk (``_intake_column_flow.ColumnFlow``) that judges each op against the frames it really
READS (``input_ref`` / ``left_ref`` / ``right_ref`` + the step wiring), stepped through the
deterministic ``_synth_params.columns_after_op`` model, with the old union kept as the
per-branch FAIL-OPEN fallback for any op whose output cannot be stated.

Five groups, each RED WHEN THE FIX IS REVERTED (rules §13.3.4):

1. **flow** — the primitives: operand-ordered data refs, output keys, root discovery, and
   the frames a chain produces (including "unmodelled ⇒ unknown").
2. **catch** — the session shape now reports exactly the columns that do not exist AT THE
   CHECK STEP, with a did-you-mean naming BOTH halves of the reconcile pair.
3. **no false block** — the grounded predicate, the correct suffixed predicate, an
   unmodelled op mid-chain, and a union-only (no per-source header) run all stay clean.
4. **parity** — the readiness lane (``unresolved_columns``) and the contract gate judge the
   same chain the same way.
5. **impact** — every shipped team / intake example / template / pack / fixture through the
   REAL gate: 0 false blocks, with anti-vacuous asserts on how much was actually walked.

Pure/deterministic: no LLM, no cluster, no DB.
"""
from __future__ import annotations

import copy

from services.runtime.ai._intake_column_flow import (
    ColumnFlow,
    declared_root_refs,
    op_data_refs,
    op_output_keys,
)
from services.runtime.ai.contract_validator import (
    CODE_COLUMN_NOT_IN_SAMPLE,
    contract_validate,
)
from services.runtime.ai.intake_column_check import referenced_columns
from services.runtime.ai.intake_column_thread import (
    _thread_known_after_op,
    unresolved_columns,
)

# The REAL session's two headers (``ts_45bb979435d7``): money is spelled differently in each
# file, which is why the composer inserted the rename bridge.
BANK_COLUMNS = ["ref", "ngay", "dien_giai", "so_tien"]
LEDGER_COLUMNS = ["ref", "ngay_ghi", "tai_khoan", "so_tien_ghi"]
#: What the gate's callers pass today: the UNION across upload slots (``known_sample_columns``).
SESSION_COLUMNS = BANK_COLUMNS + [c for c in LEDGER_COLUMNS if c not in BANK_COLUMNS]
#: The per-source headers (``source_columns``) — the seam that lets the flow model a reshape
#: EXACTLY across differently-shaped sources.
SESSION_SOURCES = {"bank_upload": BANK_COLUMNS, "ledger_upload": LEDGER_COLUMNS}

#: The predicate the model actually wrote (column half only — the value half is TD-0546's).
SESSION_PREDICATE = "expr: abs(so_tien - so_tien_ghi) > 1000"
#: What the deterministic composer emits for the same rule — the shape the gate must LEAVE ALONE.
GROUNDED_PREDICATE = "expr: col['_match'] != 'match'"
#: The repair the message now points at: the reconcile's own suffixed pair.
REPAIRED_PREDICATE = "expr: abs(so_tien_left - so_tien_right) > 1000"

#: The columns the reconcile really emits for the session's two headers + key ``ref``.
RECON_FRAME = [
    "ref", "ngay", "dien_giai", "so_tien_left", "ngay_ghi", "tai_khoan",
    "so_tien_right", "_match",
]

_NO_CODE_GEN = {"escape_hatch": False, "custom_python": None}
#: Marker set handed to ``ColumnFlow.input_columns`` as the fail-open fallback: getting it
#: back means the flow could NOT state that op's input frame (so the gate fell back to the
#: chain-wide union). Lets a test MEASURE coverage through the public API only.
_FALLBACK_MARK = {"\x00fail-open"}


def _spec(skill_id, name, skill_type, mission, inputs, output, operations):
    """One skill_spec with the common boilerplate (same shape the builtin teams use)."""
    return {
        "skill_id": skill_id, "name": name, "skill_type": skill_type, "mission": mission,
        "inputs": inputs, "outputs": [{"name": output, "type": "table"}],
        "operations": operations, "acceptance_criteria": [],
        "code_gen": dict(_NO_CODE_GEN), "version": 1,
    }


def _upload(name):
    return {"name": name, "type": "table", "source": "upload", "required": True}


def _from_skill(name):
    return {"name": name, "type": "table", "source": "skill"}


def _ingest(skill_id, upload_name, out_name, label):
    """The upload ROOT: the identity ``merge(mode=concat)`` ingest skill the intake builder
    emits for a file source (``_intake_build_parts.build_ingest_skill``)."""
    return _spec(
        skill_id, label, "transform", f"Nhận tệp {label}.", [_upload(upload_name)], out_name,
        [{"id": out_name, "kind": "merge", "input_ref": upload_name,
          "params": {"mode": "concat", "on_missing_part": "warn"}}],
    )


def _session_specs(predicate: str) -> list[dict]:
    """The ts_45bb979435d7 chain as five skills: two upload roots, the rename bridge on the
    ledger side, the reconcile, and the check step the user edits by words."""
    return [
        _ingest("ingest_bank", "bank_upload", "bank_data", "sao kê ngân hàng"),
        _ingest("ingest_ledger", "ledger_upload", "ledger_data", "sổ kế toán"),
        _spec("align_ledger", "An Đổi Tên Cột", "transform",
              "Đổi tên cột số tiền phía sổ cho khớp với sao kê.",
              [_from_skill("ledger_data")], "ledger_aligned",
              [{"id": "ledger_aligned", "kind": "transform", "input_ref": "ledger_data",
                "params": {"rules": [{"type": "rename",
                                      "map": {"so_tien_ghi": "so_tien"}}]}}]),
        _spec("reconcile_two", "An Đối Soát", "reconcile",
              "Đối soát sao kê với sổ kế toán theo số chứng từ.",
              [_from_skill("bank_data"), _from_skill("ledger_aligned")], "recon",
              [{"id": "recon", "kind": "reconcile",
                "params": {"left_ref": "bank_data", "right_ref": "ledger_aligned",
                           "key": ["ref"], "compare_fields": ["so_tien"],
                           "tolerance": 1000}}]),
        _spec("check_diff", "An Kiểm Tra", "detect", "Đánh dấu dòng lệch quá mức.",
              [_from_skill("recon")], "findings",
              [{"id": "findings", "kind": "detect", "input_ref": "recon",
                "params": {"checks": [{"id": "c1", "severity": "error",
                                       "predicate": predicate}]}}]),
    ]


_SESSION_EDGES = [
    {"source": "ingest_bank", "target": "reconcile_two"},
    {"source": "ingest_ledger", "target": "align_ledger"},
    {"source": "align_ledger", "target": "reconcile_two"},
    {"source": "reconcile_two", "target": "check_diff"},
]


def _build(specs: list[dict], edges: list[dict], *, workflow_id="wf_column_flow") -> dict:
    """Compile specs+edges with the REAL builder the live activate path uses, so the steps,
    the declared inputs and the ``${ref}`` wiring are byte-identical to a real draft."""
    from services.runtime.ai.spec_workflow import build_workflow_definition

    graph = {
        "nodes": [{"id": s["skill_id"], "type": s["skill_type"],
                   "data": {"label": s["name"]}} for s in specs],
        "edges": edges,
    }
    return build_workflow_definition(
        graph, copy.deepcopy(specs), workflow_id=workflow_id, name="Đối soát",
        domain="finance")


def _session_definition(predicate: str) -> dict:
    return _build(_session_specs(predicate), _SESSION_EDGES)


def _column_issues(definition, known=None, *, source_columns=None) -> list[dict]:
    """The gate's COLUMN_NOT_IN_SAMPLE rows. ``known=None`` uses the session union; an EMPTY
    list is meaningful (no sample ⇒ the gate defers) so it must never fall back."""
    columns = SESSION_COLUMNS if known is None else known
    return [
        i for i in contract_validate(definition, known_columns=columns,
                                     source_columns=source_columns)
        if i["code"] == CODE_COLUMN_NOT_IN_SAMPLE
    ]


def _ops_of(definition) -> list[dict]:
    return [
        op
        for step in definition.get("steps") or []
        for op in (((step.get("config") or {}).get("skill_spec") or {}).get("operations") or [])
        if isinstance(op, dict)
    ]


def _walk_coverage(definition, known, *, source_columns=None) -> tuple[int, int]:
    """``(framed, fail_open)`` op counts for the SAME walk the gate performs — how much of
    the chain the per-frame model could really state. Guards every impact assert against
    passing vacuously (a chain that is 100% fail-open proves nothing about the new path)."""
    flow = ColumnFlow(known, source_columns=source_columns,
                      root_refs=declared_root_refs(definition.get("steps") or []))
    union = {c for c in known if isinstance(c, str)}
    framed = fail_open = 0
    for step in definition.get("steps") or []:
        spec = (step.get("config") or {}).get("skill_spec")
        if not isinstance(spec, dict):
            continue
        flow.enter_step(step)
        for op in spec.get("operations") or []:
            if not isinstance(op, dict):
                continue
            if flow.input_columns(op, fallback=_FALLBACK_MARK) == _FALLBACK_MARK:
                fail_open += 1
            else:
                framed += 1
            flow.record(op)
            union = _thread_known_after_op(union, op)
        flow.leave_step(step)
    return framed, fail_open


# ── 1. flow — the primitives the gate stands on ───────────────────────────────────────


class TestFlowPrimitives:
    def test_data_refs_keep_operand_order(self):
        """A reconcile's operands come back LEFT then RIGHT: swapping them would mis-assign
        the ``_left``/``_right`` suffixes in the output model."""
        op = {"id": "r", "kind": "reconcile",
              "params": {"left_ref": "a", "right_ref": "b", "key": ["k"]}}
        assert op_data_refs(op) == ["a", "b"]
        # The draft/test spelling (``left``/``right``, or op-level) resolves the same way.
        assert op_data_refs({"kind": "reconcile", "params": {"left": "a", "right": "b"}}) \
            == ["a", "b"]
        assert op_data_refs({"kind": "reconcile", "left_ref": "${a}", "right_ref": "b"}) \
            == ["a", "b"]

    def test_data_refs_cover_single_and_fan_in_and_intake_shapes(self):
        assert op_data_refs({"kind": "transform", "input_ref": "prev"}) == ["prev"]
        assert op_data_refs({"kind": "merge", "input_ref": ["a", "b"]}) == ["a", "b"]
        assert op_data_refs({"op": "filter", "params": {"from": "src"}}) == ["src"]
        assert op_data_refs({"op": "derive", "params": {"field": "MAP"}}) == []
        assert op_data_refs(None) == []

    def test_output_keys_match_the_interpreter_namespace(self):
        """``interpreter`` binds an op's output under BOTH ``op_id`` and ``op_id.output``."""
        assert op_output_keys({"id": "op_x"}) == ["op_x", "op_x.output"]
        assert op_output_keys({"kind": "transform"}) == []

    def test_only_user_supplied_frames_are_roots(self):
        """A root is a DATA frame the user supplies: ``source: user|upload`` + a frame type.
        A scalar run parameter is not a frame, and a ``skill`` input is an upstream output —
        counting either would mis-root a ref and inflate the count that decides exactness."""
        steps = [{"id": "s", "config": {"skill_spec": {"inputs": [
            _upload("bank_upload"),
            {"name": "nam", "type": "number", "source": "user"},
            _from_skill("prev_out"),
            {"name": "api", "type": "table", "source": "fetch"},
        ]}}}]
        assert declared_root_refs(steps) == ["bank_upload"]
        assert declared_root_refs([]) == []

    def test_root_declarations_are_counted_not_deduped(self):
        """ONE workbook split per chosen sheet declares the SAME ``<file>_upload`` name in
        SEVERAL ingest skills, and each of those frames is a DIFFERENT sheet header while the
        sampled header is their UNION. Deduping the names would call that union "exact" and
        the reconcile model could then drop a bare column that really survives — a false
        block. So the declarations are kept and the flow stays permissive."""
        sheet_steps = [
            {"id": "ingest_s1", "config": {"skill_spec": {
                "inputs": [_upload("book_upload")],
                "outputs": [{"name": "s1_data", "type": "table"}],
                "operations": [{"id": "s1_data", "kind": "merge", "input_ref": "book_upload",
                                "params": {"mode": "concat"}}]}}},
            {"id": "ingest_s2", "config": {"skill_spec": {
                "inputs": [_upload("book_upload")],
                "outputs": [{"name": "s2_data", "type": "table"}],
                "operations": [{"id": "s2_data", "kind": "merge", "input_ref": "book_upload",
                                "params": {"mode": "concat"}}]}}},
        ]
        roots = declared_root_refs(sheet_steps)
        assert roots == ["book_upload", "book_upload"]      # duplicates KEPT
        flow = ColumnFlow(SESSION_COLUMNS, root_refs=roots)
        flow.record({"id": "r", "kind": "reconcile",
                     "params": {"left_ref": "book_upload", "right_ref": "book_upload",
                                "key": ["ref"]}})
        assert "so_tien" in set(flow.frame_of("r").columns)  # bare name kept (not exact)

    def test_a_step_output_whose_name_differs_from_the_op_id_still_resolves(self):
        """``_wire_inputs`` binds a downstream step's input to the upstream step's OUTPUT
        NAME, which need not equal the producing op's id — ``interpreter._map_outputs`` then
        maps ``outputs[0]`` to the LAST op. The walk mirrors that, else the next step's ref
        would resolve to nothing and the whole branch would silently fail open."""
        produce = {
            "id": "align", "inputs": {"src_data": "${src_data}"},
            "config": {"skill_spec": {
                "inputs": [_from_skill("src_data")],
                "outputs": [{"name": "aligned_out", "type": "table"}],
                "operations": [{"id": "op_rename", "kind": "transform",
                                "input_ref": "src_data",
                                "params": {"rules": [{"type": "rename",
                                                      "map": {"so_tien_ghi": "so_tien"}}]}}]}},
        }
        consume = {"id": "op_detect", "kind": "detect", "input_ref": "aligned_out",
                   "params": {"checks": [{"id": "c", "predicate": "expr: so_tien > 1"}]}}
        flow = ColumnFlow(LEDGER_COLUMNS, root_refs=["src_upload"])
        flow.record({"id": "src_data", "kind": "merge", "input_ref": "src_upload",
                     "params": {"mode": "concat"}})
        flow.enter_step(produce)
        flow.record(produce["config"]["skill_spec"]["operations"][0])
        flow.leave_step(produce)
        assert set(flow.frame_of("aligned_out").columns) == {"ref", "ngay_ghi", "tai_khoan",
                                                             "so_tien"}
        assert flow.frame_of("align") is not None          # the step id resolves too
        assert flow.input_columns(consume, fallback=_FALLBACK_MARK) != _FALLBACK_MARK

    def test_frames_follow_the_chain_and_unmodelled_ops_are_unknown(self):
        """The walk binds each op's frame; an op whose output ``columns_after_op`` cannot
        state (an aggregate) becomes UNKNOWN so its consumers fail open."""
        flow = ColumnFlow(BANK_COLUMNS, root_refs={"bank_upload"})
        flow.record({"id": "ingested", "kind": "merge", "input_ref": "bank_upload",
                     "params": {"mode": "concat"}})
        assert set(flow.frame_of("ingested").columns) == set(BANK_COLUMNS)
        assert flow.frame_of("ingested.output") is not None   # both namespace spellings
        flow.record({"id": "renamed", "kind": "transform", "input_ref": "ingested",
                     "params": {"rules": [{"type": "rename", "map": {"so_tien": "amount"}}]}})
        renamed = set(flow.frame_of("renamed").columns)
        assert "amount" in renamed and "so_tien" not in renamed  # the DROP is modelled
        flow.record({"id": "agg", "kind": "aggregate", "input_ref": "renamed",
                     "params": {"group_by": ["ref"], "aggregations": []}})
        assert flow.frame_of("agg") is None                   # honest "cannot say"
        assert flow.frame_of("nothing_like_this") is None

    def test_a_root_is_exact_only_when_it_is_the_only_one(self):
        """The sampled header is a UNION across slots, so a bare root frame may be a SUPERSET
        of the real one. With TWO roots the reconcile suffix model would then drop a bare name
        that really survives, so it stays permissive; with ONE root the union IS that frame."""
        recon = {"id": "r", "kind": "reconcile",
                 "params": {"left_ref": "a", "right_ref": "b", "key": ["ref"]}}
        two = ColumnFlow(SESSION_COLUMNS, root_refs={"a", "b"})
        two.record(recon)
        assert "so_tien" in set(two.frame_of("r").columns)       # bare name KEPT (superset)
        one = ColumnFlow(SESSION_COLUMNS, root_refs={"a"})
        one.record({**recon, "params": {**recon["params"], "right_ref": "a"}})
        assert "so_tien" not in set(one.frame_of("r").columns)   # exact ⇒ suffixed only
        assert {"so_tien_left", "so_tien_right", "_match"} <= set(one.frame_of("r").columns)


# ── 2. catch — the TD-0568 hole, on the REAL built definition ─────────────────────────


class TestStaleColumnIsCaught:
    def test_session_predicate_names_only_the_columns_gone_at_that_step(self):
        """THE HOLE: ``abs(so_tien - so_tien_ghi) > 1000`` after ``rename`` + ``reconcile``
        gave 0 issues. Both names are gone AT THE CHECK STEP (``so_tien`` became the
        ``_left``/``_right`` pair, ``so_tien_ghi`` was renamed away upstream) — and nothing
        else is reported. RED WHEN REVERTED."""
        issues = _column_issues(_session_definition(SESSION_PREDICATE),
                                source_columns=SESSION_SOURCES)
        assert len(issues) == 1
        assert issues[0]["where"] == "step:check_diff:op:findings"
        assert issues[0]["severity"] == "error"
        assert "'so_tien'" in issues[0]["detail"] and "'so_tien_ghi'" in issues[0]["detail"]

    def test_message_offers_both_halves_of_the_reconcile_pair(self):
        """The T-2 chat feedback forwards ``message`` only, so the repair must be IN it:
        both suffixed halves as did-you-mean (naming one half led the model to write
        ``abs(so_tien_left - so_tien_left)``) plus the columns that DO exist at that step."""
        message = _column_issues(_session_definition(SESSION_PREDICATE),
                                 source_columns=SESSION_SOURCES)[0]["message"]
        assert "Có phải ý bạn là" in message
        assert "Các cột có ở bước này" in message
        # Pin ONE column's hint exactly: a reconcile splits a shared column into a PAIR, so
        # both halves must be offered FOR THAT COLUMN. (A looser check would pass with a
        # single suggestion per column, since the two missing names and the available-column
        # list between them already mention both halves somewhere in the sentence.)
        assert "“so_tien” → “so_tien_left” / “so_tien_right”" in message
        for column in RECON_FRAME:
            assert column in message
        assert "so_tien_ghi”?" not in message  # never suggest the name that is gone

    def test_the_column_gate_is_the_only_blocker(self):
        """The rest of the definition is contract-clean, so the chain is refused for exactly
        this reason — no second, confusing issue on the same step."""
        definition = _session_definition(SESSION_PREDICATE)
        codes = {
            i["code"]
            for i in contract_validate(definition, known_columns=SESSION_COLUMNS,
                                       source_columns=SESSION_SOURCES)
        }
        assert codes == {CODE_COLUMN_NOT_IN_SAMPLE}

    def test_a_stale_name_after_a_rename_needs_no_per_source_header(self):
        """The common single-source shape needs NO caller wiring: one root ⇒ the sampled
        header IS that frame, so a check still naming the pre-rename column fails loud."""
        specs = [
            _ingest("ingest_src", "src_upload", "src_data", "sổ kế toán"),
            _spec("align", "An Đổi Tên Cột", "transform", "Đổi tên cột số tiền.",
                  [_from_skill("src_data")], "aligned",
                  [{"id": "aligned", "kind": "transform", "input_ref": "src_data",
                    "params": {"rules": [{"type": "rename",
                                          "map": {"so_tien_ghi": "so_tien"}}]}}]),
            _spec("check", "An Kiểm Tra", "detect", "Đánh dấu dòng lệch.",
                  [_from_skill("aligned")], "findings",
                  [{"id": "findings", "kind": "detect", "input_ref": "aligned",
                    "params": {"checks": [{"id": "c1", "severity": "error",
                                           "predicate": "expr: so_tien_ghi > 1000"}]}}]),
        ]
        edges = [{"source": "ingest_src", "target": "align"},
                 {"source": "align", "target": "check"}]
        definition = _build(specs, edges, workflow_id="wf_single_root")
        issues = _column_issues(definition, known=LEDGER_COLUMNS)
        assert [i["where"] for i in issues] == ["step:check:op:findings"]
        assert "so_tien_ghi" in issues[0]["detail"]
        assert "“so_tien_ghi” → “so_tien”" in issues[0]["message"]
        # The SAME chain with the post-rename name is clean (the fix must not move the wall).
        fixed = copy.deepcopy(specs)
        fixed[-1]["operations"][0]["params"]["checks"][0]["predicate"] = "expr: so_tien > 1000"
        assert _column_issues(_build(fixed, edges, workflow_id="wf_single_root"),
                              known=LEDGER_COLUMNS) == []

    def test_a_sibling_branch_cannot_borrow_the_other_branchs_column(self):
        """Parallel branches keep their OWN columns: branch B reading a column branch A
        derived would crash at run, and the chain-wide union hid exactly that."""
        specs = [
            _ingest("ingest_src", "src_upload", "src_data", "nguồn"),
            _spec("branch_a", "An Nhánh A", "transform", "Tạo cột MAP.",
                  [_from_skill("src_data")], "a_out",
                  [{"id": "a_out", "kind": "transform", "input_ref": "src_data",
                    "params": {"rules": [{"type": "derive", "field": "MAP",
                                          "value": "expr: ref"}]}}]),
            _spec("branch_b", "An Nhánh B", "transform", "Lọc theo MAP.",
                  [_from_skill("src_data")], "b_out",
                  [{"id": "b_out", "kind": "transform", "input_ref": "src_data",
                    "params": {"rules": [{"type": "keep_rows",
                                          "predicate": "expr: MAP != null"}]}}]),
            _spec("gather", "An Gộp", "transform", "Gộp hai nhánh.",
                  [_from_skill("a_out"), _from_skill("b_out")], "merged",
                  [{"id": "merged", "kind": "merge", "input_ref": ["a_out", "b_out"],
                    "params": {"mode": "concat", "expected_parts": 2}}]),
        ]
        edges = [{"source": "ingest_src", "target": "branch_a"},
                 {"source": "ingest_src", "target": "branch_b"},
                 {"source": "branch_a", "target": "gather"},
                 {"source": "branch_b", "target": "gather"}]
        definition = _build(specs, edges, workflow_id="wf_branches")
        issues = _column_issues(definition, known=BANK_COLUMNS)
        assert [i["where"] for i in issues] == ["step:branch_b:op:b_out"]
        assert "'MAP'" in issues[0]["detail"]
        # …and the branch that DOES produce MAP, plus the gather reading both, stay clean.
        fixed = copy.deepcopy(specs)
        fixed[2]["operations"][0]["params"]["rules"][0]["predicate"] = "expr: ref != null"
        assert _column_issues(_build(fixed, edges, workflow_id="wf_branches"),
                              known=BANK_COLUMNS) == []


# ── 3. no false block — every correct chain stays activatable ─────────────────────────


class TestNoFalseBlock:
    def test_the_grounded_predicate_stays_clean(self):
        """What the deterministic composer (T-1) emits for the same rule reads the
        reconcile's own verdict column — it must remain activatable."""
        definition = _session_definition(GROUNDED_PREDICATE)
        assert _column_issues(definition, source_columns=SESSION_SOURCES) == []
        assert _column_issues(definition) == []

    def test_the_repaired_predicate_the_message_points_at_is_clean(self):
        """The repair the message names (``so_tien_left`` / ``so_tien_right``) must pass —
        otherwise the gate would send the model in circles."""
        assert _column_issues(_session_definition(REPAIRED_PREDICATE),
                              source_columns=SESSION_SOURCES) == []

    def test_no_sample_header_still_defers(self):
        """Without a sampled header the gate cannot judge — the documented stance."""
        assert _column_issues(_session_definition(SESSION_PREDICATE), known=[]) == []
        assert not [
            i for i in contract_validate(_session_definition(SESSION_PREDICATE))
            if i["code"] == CODE_COLUMN_NOT_IN_SAMPLE
        ]

    def test_an_unmodelled_op_fails_open_for_its_branch_only(self):
        """A ``pivot`` output cannot be stated exactly (its wide columns come from the DATA),
        so everything downstream of it is judged by the permissive union (today's behaviour) —
        the consumer of the pivot fails open, the pivot itself is framed."""
        specs = [
            _ingest("ingest_src", "src_upload", "src_data", "nguồn"),
            _spec("wide", "An Tổng Hợp", "aggregate", "Tiền theo chứng từ × ngày.",
                  [_from_skill("src_data")], "wide_out",
                  [{"id": "wide_out", "kind": "pivot", "input_ref": "src_data",
                    "params": {"index": ["ref"], "columns": ["ngay"],
                               "values": ["so_tien"], "aggfunc": "sum"}}]),
            _spec("big_only", "An Lọc Lớn", "transform", "Chỉ giữ dòng tổng tiền lớn.",
                  [_from_skill("wide_out")], "big_out",
                  [{"id": "big_out", "kind": "transform", "input_ref": "wide_out",
                    "params": {"rules": [{"type": "keep_rows",
                                          "predicate": "expr: ref != ''"}]}}]),
        ]
        edges = [{"source": "ingest_src", "target": "wide"},
                 {"source": "wide", "target": "big_only"}]
        definition = _build(specs, edges, workflow_id="wf_failopen")
        assert _column_issues(definition, known=BANK_COLUMNS) == []
        framed, fail_open = _walk_coverage(definition, BANK_COLUMNS)
        assert (framed, fail_open) == (2, 1), "the pivot's consumer must fail open"

    def test_an_aggregate_output_is_stated_exactly(self):
        """``aggregate`` emits its ``group_by`` keys + each ``as`` (``_op_columns``, golden
        round 2 FI): its consumer is framed, its own output column passes, and a column the
        aggregate dropped is caught instead of failing open."""
        def chain(predicate: str) -> dict:
            specs = [
                _ingest("ingest_src", "src_upload", "src_data", "nguồn"),
                _spec("totals", "An Tổng Hợp", "aggregate", "Tổng tiền theo chứng từ.",
                      [_from_skill("src_data")], "totals_out",
                      [{"id": "totals_out", "kind": "aggregate", "input_ref": "src_data",
                        "params": {"group_by": ["ref"],
                                   "aggregations": [{"field": "so_tien", "func": "sum",
                                                     "as": "tong_tien"}]}}]),
                _spec("big_only", "An Lọc Lớn", "transform", "Chỉ giữ dòng tổng tiền lớn.",
                      [_from_skill("totals_out")], "big_out",
                      [{"id": "big_out", "kind": "transform", "input_ref": "totals_out",
                        "params": {"rules": [{"type": "keep_rows", "predicate": predicate}]}}]),
            ]
            edges = [{"source": "ingest_src", "target": "totals"},
                     {"source": "totals", "target": "big_only"}]
            return _build(specs, edges, workflow_id="wf_agg_exact")
        kept = chain("expr: tong_tien > 1000")
        assert _column_issues(kept, known=BANK_COLUMNS) == []
        assert _walk_coverage(kept, BANK_COLUMNS) == (3, 0)
        assert _column_issues(chain("expr: so_tien > 1000"), known=BANK_COLUMNS)

    def test_a_union_only_run_degrades_instead_of_blocking(self):
        """Pinned on purpose (rules §0 degrade-to-resolvable): with only the UNION header the
        two differently-shaped sources cannot be told apart, so the multi-root reconcile
        keeps both spellings and reports NOTHING rather than risking a false block. Supplying
        ``source_columns`` is what sharpens it (see TestStaleColumnIsCaught)."""
        definition = _session_definition(SESSION_PREDICATE)
        assert _column_issues(definition) == []
        assert len(_column_issues(definition, source_columns=SESSION_SOURCES)) == 1
        # Still fully walked (not silently skipped): every op was frame-scoped either way.
        assert _walk_coverage(definition, SESSION_COLUMNS)[0] == len(_ops_of(definition))

    def test_an_intake_verb_chain_is_unchanged(self):
        """An intake-verb chain carries no refs at all, so it is entirely fail-open ⇒
        byte-identical to the previous union behaviour (the ``derive MAP → group by MAP``
        regression guard in ``test_intake_column_check`` keeps passing for that reason)."""
        chain = [
            {"op": "derive", "params": {"field": "MAP", "expr": "col['ref'] + col['ngay']"}},
            {"op": "group", "params": {"by": ["MAP"], "agg": {"so_tien": "sum"}}},
        ]
        assert unresolved_columns(chain, BANK_COLUMNS) == []
        assert unresolved_columns(
            chain + [{"op": "filter", "params": {"predicate": "khong_co_cot_nay > 0"}}],
            BANK_COLUMNS) == ["khong_co_cot_nay"]

    def test_closed_domain_value_check_survives_the_rewrite(self):
        """TD-0546's value guard rides the SAME walk: an impossible ``_match`` literal is
        still reported (and the column itself is not double-reported)."""
        issues = _column_issues(
            _session_definition("expr: col['_match'] == 'none'"),
            source_columns=SESSION_SOURCES)
        assert len(issues) == 1
        assert "'none'" in issues[0]["detail"]
        assert "missing_left" in issues[0]["message"]


# ── 4. parity — the readiness lane and the contract gate agree ────────────────────────


class TestLaneParity:
    def test_readiness_lane_sees_the_same_stale_columns(self):
        """``unresolved_columns`` (the /confirm readiness lane) walks the same flow, so a
        chain the activate gate refuses is not called "ready" first."""
        definition = _session_definition(SESSION_PREDICATE)
        ops = _ops_of(definition)
        assert unresolved_columns(ops, SESSION_COLUMNS,
                                  source_columns=SESSION_SOURCES) == ["so_tien", "so_tien_ghi"]
        assert unresolved_columns(
            _ops_of(_session_definition(GROUNDED_PREDICATE)), SESSION_COLUMNS,
            source_columns=SESSION_SOURCES) == []

    def test_readiness_lane_keeps_deferring_without_a_sample(self):
        assert unresolved_columns(_ops_of(_session_definition(SESSION_PREDICATE)), []) == []

    def test_readiness_lane_is_order_stable_and_deduped(self):
        """Two ops naming the same phantom column report it ONCE, at first appearance."""
        chain = [
            {"id": "a", "kind": "transform", "input_ref": "src",
             "params": {"rules": [{"type": "keep_rows", "predicate": "expr: ghost > 1"}]}},
            {"id": "b", "kind": "transform", "input_ref": "a",
             "params": {"rules": [{"type": "keep_rows", "predicate": "expr: ghost < 9"}]}},
        ]
        assert unresolved_columns(chain, BANK_COLUMNS) == ["ghost"]

    def test_readiness_lane_degrades_when_the_roots_are_not_named(self):
        """Pinned on purpose. The readiness lane is handed a FLAT op list
        (``_intake_column_gate._definition_ops``), so it cannot tell a ROOT upload ref from a
        producer ref it merely failed to resolve — and guessing "root" would false-block a
        user-facing checklist whenever a step's output name differs from its op id. So an
        unresolvable ref degrades to the permissive union: here the activate gate reports the
        stale name and the readiness checklist stays quiet (fail-loud at the stricter gate,
        never silently-wrong at run). Naming the roots (``source_columns``) closes the gap —
        see :meth:`test_readiness_lane_sees_the_same_stale_columns`."""
        chain = [
            {"id": "src_data", "kind": "merge", "input_ref": "src_upload",
             "params": {"mode": "concat"}},
            {"id": "aligned", "kind": "transform", "input_ref": "src_data",
             "params": {"rules": [{"type": "rename", "map": {"so_tien_ghi": "so_tien"}}]}},
            {"id": "findings", "kind": "detect", "input_ref": "aligned",
             "params": {"checks": [{"id": "c1", "predicate": "expr: so_tien_ghi > 1000"}]}},
        ]
        assert unresolved_columns(chain, LEDGER_COLUMNS) == []
        assert unresolved_columns(chain, LEDGER_COLUMNS,
                                  source_columns={"src_upload": LEDGER_COLUMNS}) \
            == ["so_tien_ghi"]


# ── 5. impact — nothing that ships today starts failing ───────────────────────────────


class TestNoFalseBlockOnShippedFlows:
    def test_every_builtin_usecase_team_passes_the_gate(self):
        """All 7 shipped teams through the REAL gate with their REAL embedded columns. They
        are FETCH-rooted (no user upload ⇒ no root frame), so every op legitimately falls
        back to the union model — asserted explicitly so this test cannot be mistaken for
        coverage of the per-frame path."""
        from services.runtime.ai import builtin_usecase_teams as builtin
        from services.runtime.ai.builtin_usecase_teams import build_team_definition

        checked_teams = 0
        for team in builtin._USECASE_TEAMS:
            definition = build_team_definition(
                team["graph"], team["skill_specs"], workflow_id=team["workflow_id"],
                name=team["name"], domain=team["domain"],
                fetch_snapshots=team["fetch_snapshots"],
                extra_steps=team.get("extra_steps"))
            columns: list[str] = []
            for ops in team["fetch_snapshots"].values():
                for records in ops.values():
                    for record in records or []:
                        columns.extend(k for k in record if k not in columns)
            assert _column_issues(definition, known=columns) == [], team["workflow_id"]
            framed, fail_open = _walk_coverage(definition, columns)
            assert framed == 0 and fail_open == len(_ops_of(definition)), team["workflow_id"]
            checked_teams += 1
        assert checked_teams == 7  # guard the guard: never pass on an empty team list

    def test_every_shipped_intake_example_passes_the_gate(self):
        """The intake examples shipped in the extractor's own schema docs, BUILT with the
        real builder (upload-rooted ⇒ really frame-scoped) and judged against a header where
        every referenced column exists: 0 issues."""
        from services.runtime.ai import intake_schema_defs as defs
        from services.runtime.ai.intake_builder import build_from_mapped
        from services.runtime.ai.intake_mapper import map_intake

        total_framed = 0
        for name in ("INTAKE_EXAMPLE", "_BRANCHED_DAG_EXAMPLE", "_BRANCH_OUTPUT_EXAMPLE"):
            intake = getattr(defs, name)
            mapped = map_intake(intake, tenant_id="fptshop").as_dict()
            built = build_from_mapped(intake, mapped, tenant_id="fptshop", name=name)
            assert built["ok"], (name, built.get("issues"))
            definition = built["definition"]
            known = sorted({c for op in _ops_of(definition) for c in referenced_columns(op)})
            assert known, name  # a chain with no column refs would prove nothing
            assert _column_issues(definition, known=known) == [], name
            framed, _fail_open = _walk_coverage(definition, known)
            total_framed += framed
        assert total_framed >= 10, "the per-frame path must really have been exercised"

    def test_shipped_templates_and_packs_pass_the_gate(self):
        """Every template + workforce pack through the REAL gate (TD-1408). Most are
        ACTIVITY flows with no ``skill_spec`` operations; a pack that DOES carry ops (an MCP
        pack's ``fetch`` / ``tool_call`` steps) is judged like any other chain — against an
        unrelated header AND against the header of its own referenced columns — instead of
        being assumed empty, so a shipped op that names a missing column fails here."""
        import glob
        import json

        checked = ops_checked = 0
        for path in sorted(glob.glob("templates/*.json")) + sorted(
                glob.glob("services/runtime/workforce_seed/packs/*.json")):
            with open(path, encoding="utf-8") as fh:
                raw = json.load(fh)
            definition = raw.get("workflow", {}).get("definition", raw)
            assert _column_issues(definition, known=BANK_COLUMNS) == [], path
            ops = _ops_of(definition)
            if ops:
                own = sorted({c for op in ops for c in referenced_columns(op)})
                assert _column_issues(definition, known=own) == [], path
                framed, fail_open = _walk_coverage(definition, own)
                assert framed + fail_open == len(ops), path  # every op really walked
                ops_checked += len(ops)
            checked += 1
        assert checked >= 17
        assert ops_checked >= 1  # an ops-bearing pack ships today: never pass vacuously

    def test_the_shipped_skill_spec_fixture_passes_the_gate(self):
        """``an_khoa_skill_spec.json`` (a real captured skill spec) is frame-scoped end to end
        and must stay clean against its own referenced columns."""
        import json

        with open("services/tests/fixtures/an_khoa_skill_spec.json", encoding="utf-8") as fh:
            spec = json.load(fh)
        definition = {"steps": [{
            "id": spec["skill_id"], "type": "ai_generated",
            "inputs": {i["name"]: "${%s}" % i["name"] for i in spec.get("inputs") or []},
            "config": {"skill_spec": spec},
        }]}
        known = sorted({c for op in _ops_of(definition) for c in referenced_columns(op)})
        assert known
        assert _column_issues(definition, known=known) == []
        framed, _ = _walk_coverage(definition, known)
        assert framed == len(_ops_of(definition))
