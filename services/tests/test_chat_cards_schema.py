"""The ``chat_card`` union: closed, and the runtime guard agrees with the schema.

Boundary check (rules.md §8.5): this file is the producer side of the card
contract. ``chat_card_schema.chat_card_schema()`` is what the integration stage
publishes to ``contracts/schemas/chat_card.schema.json`` and what the Cowork
client generates types from, while ``validate_card`` is the fast guard every
built card goes through on the hot path. A difference between the two would mean
the server can emit a card the published contract forbids — so every card built
here is ALSO validated with the real ``jsonschema`` library against the published
schema.

No DB, no model: these are pure functions.
"""
from __future__ import annotations

from datetime import date

import pytest

from services.runtime.ai import chat_cards as cards
from services.runtime.ai import chat_card_schema as schema

#: A definition shaped like the ``hr-leave-request`` pack (the DATA side of the
#: boundary): inputs ⇄ form fields, plus authored next-step chips.
LEAVE_DEFINITION = {
    "inputs": [
        {"name": "start_date", "type": "date", "label": "Ngày bắt đầu",
         "required": True},
        {"name": "days", "type": "integer", "label": "Số ngày", "required": True,
         "default": 1, "min": 1, "max": 30},
        {"name": "reason", "type": "text", "label": "Lý do", "required": False,
         "max_length": 500},
        {"name": "leave_type", "type": "enum", "label": "Loại phép",
         "values": ["annual", "sick", "unpaid"], "default": "annual",
         "advanced": True},
    ],
    "steps": [{"id": "check_balance"}, {"id": "decide"}, {"id": "approval"},
              {"id": "create_ticket"}],
    "next_steps": [{"target": "workflow:wf_leave_request",
                    "label": "Xin nghỉ phép"}],
}

#: Friday 2026-10-16 — the day B asked for the golden run, so "thứ 3 tuần sau"
#: is 2026-10-20 (the value the plan §2.4 pins).
TODAY = date(2026, 10, 16)


def _jsonschema_validate(card: dict) -> None:
    """Validate with the REAL library against the PUBLISHED union schema."""
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(instance=card, schema=schema.chat_card_schema())


class _Plan:
    """Minimal stand-in for ``intent.plan.JobPlan`` (same attribute names)."""

    def __init__(self, **kw):
        self.turn_id = kw.get("turn_id", "turn_a91c3f")
        self.plan_hash = kw.get("plan_hash", "sha256:7b9c")
        self.params = kw.get("params", {})
        self.effects = kw.get("effects", "write")
        self.delegation_level = kw.get("delegation_level", 3)
        self.kind = kw.get("kind", "run_workflow")
        self.target = kw.get("target", "workflow:wf_leave_request")


# ── the union itself ─────────────────────────────────────────────────────────

def test_the_union_has_exactly_the_documented_cards():
    # nine from the Golden-2 plan §2.3 + ``run_result`` (teach-recorded-workflow-e2e D-12)
    # + ``work_plan`` (cowork-sheet-row-enrich H10) + the three O1 cards of the same spec's
    # "Registry thẻ", appended LAST so no generated type is renamed.
    assert schema.CARD_KINDS == (
        "thinking", "citation", "clarify", "next_steps", "form", "confirm",
        "run_status", "approval", "held", "run_result", "work_plan",
        "sheet_preview", "permission_request", "error_recovery")
    assert len(schema.chat_card_schema()["oneOf"]) == 14


def test_every_card_is_closed_so_a_client_can_detect_the_unknown():
    for kind in schema.CARD_KINDS:
        assert schema.card_schema(kind)["additionalProperties"] is False


def test_an_unknown_card_kind_fails_loud():
    with pytest.raises(schema.CardSchemaError):
        schema.validate_card({"card": "answer_meta", "text": "x"})


def test_an_extra_field_is_refused_not_dropped():
    """RED when the union stops being closed: a field the client does not know
    about must not travel as if it were part of the contract."""
    with pytest.raises(schema.CardSchemaError):
        schema.validate_card({"card": "thinking", "text": "x", "tone": "warm"})


def test_a_missing_required_field_fails_loud():
    with pytest.raises(schema.CardSchemaError):
        schema.validate_card({"card": "citation", "doc_id": "kb_7f1"})


def test_run_phase_vocabulary_is_the_runs_status_check_constraint():
    """``run_status.phase`` is ``runs.status`` VERBATIM (plan §2.3). RED if the
    card ever grows a phase the database cannot hold."""
    from services.runtime.migrations._status_vocab import VOCAB

    assert set(schema.RUN_PHASES) == set(VOCAB["runs"]["status"].values)


def test_every_run_phase_has_vietnamese_copy():
    """A phase in the vocabulary with no copy ships an EMPTY ``status_text``.

    This is the half that the set-equality test above cannot see: when
    ``awaiting_login`` (v3-teach-byot O-5) was added to ``runs.status``, the card
    tuple AND this map both had to learn it — otherwise a parked run either
    normalises to "running" (a lie) or shows a blank line. RED when a phase is
    added to ``RUN_PHASES`` without copy.
    """
    from services.runtime.ai.chat_cards import _PHASE_TEXT

    missing = [p for p in schema.RUN_PHASES if not _PHASE_TEXT.get(p, "").strip()]
    assert not missing, f"run phases with no Vietnamese status_text: {missing}"


def test_a_parked_phase_is_in_the_vocabulary_and_is_not_terminal():
    """``awaiting_login`` must park (turn ends, run continues), never terminate.

    ``Store.set_run_status`` treats terminal statuses as final, so classifying a
    park state as terminal would wedge the row at ``awaiting_login`` instead of
    letting it go back to ``running`` after the person signs in.
    """
    assert schema.PARKED_RUN_PHASES <= set(schema.RUN_PHASES)
    assert not (schema.PARKED_RUN_PHASES & schema.TERMINAL_RUN_PHASES)
    assert "awaiting_login" in schema.PARKED_RUN_PHASES


def test_a_bool_is_not_an_integer_field():
    """``True`` passing as ``days`` would reach a workflow as 1 silently."""
    with pytest.raises(schema.CardSchemaError):
        schema.validate_card({
            "card": "run_status", "run_id": "r", "workflow_id": "w",
            "phase": "running", "step_index": True, "steps_total": 1,
            "step_id": None, "status_text": "x", "degraded_reason": None,
            "artifacts": []})


# ── builders: every one agrees with the published schema ─────────────────────

def test_every_builder_produces_a_card_the_published_schema_accepts():
    plan = _Plan(params={"start_date": "2026-10-20", "days": 1})
    built = [
        cards.thinking("Đang tra quy định…"),
        cards.citation(doc_id="kb_7f1", title="Quy chế nghỉ phép 2026",
                       section="Điều 4"),
        cards.clarify(turn_id="turn_1", reason="low_confidence",
                      question="Anh chị muốn làm việc nào ạ?",
                      options=[{"label": "workflow:wf_leave_request",
                                "title": "Xin nghỉ phép", "p": 0.52}]),
        cards.next_steps_from_definition(LEAVE_DEFINITION),
        cards.form_from_definition(
            LEAVE_DEFINITION, form_id="workflow:wf_leave_request",
            turn_id="turn_1", plan_hash="sha256:7b9c", title="Xin nghỉ phép",
            params={"days": 1}, text="thứ 3 tuần sau", today=TODAY),
        cards.confirm_from_plan(plan, definition=LEAVE_DEFINITION,
                                title="Xác nhận tạo đơn nghỉ phép",
                                manager={"username": "finance.approver",
                                         "display_name": "Nguyễn Văn A",
                                         "source": "user_override"}),
        cards.run_status(run_id="run_1", workflow_id="wf_leave_request",
                         phase="running", step_index=1, steps_total=4,
                         step_id="check_balance"),
        cards.approval(approval_id="appr_1", run_id="run_1",
                       approver_role="finance.approver",
                       approver_display="Nguyễn Văn A",
                       manager_source="keycloak",
                       requested_at="2026-10-16T10:30:00Z"),
        cards.held("verify_failed", "Em giữ lại câu trả lời."),
    ]
    assert len(built) == 9
    for card in built:
        _jsonschema_validate(card)


# ── data, not a model ────────────────────────────────────────────────────────

def test_next_steps_chip_id_is_the_intent_label_so_it_round_trips():
    """The chip the user presses must name the work without the server having to
    remember what it offered — the id IS the label, and the gateway re-checks it
    against the caller's allowed set."""
    card = cards.next_steps_from_definition(LEAVE_DEFINITION)
    assert card["options"][0]["id"] == "workflow:wf_leave_request"
    assert card["options"][0]["label"] == "Xin nghỉ phép"


def test_next_steps_from_candidates_only_offers_allowed_effectful_labels():
    candidates = [{"label": "kb:default"},
                  {"label": "workflow:wf_leave_request"},
                  {"label": "workflow:wf_secret"}]
    card = cards.next_steps_from_candidates(
        candidates,
        titles={"workflow:wf_leave_request": "Xin nghỉ phép — tạo đơn",
                "workflow:wf_secret": "Việc không được phép"},
        allowed=["kb:default", "workflow:wf_leave_request"],
        exclude=("kb:default",))
    assert [o["id"] for o in card["options"]] == ["workflow:wf_leave_request"]


def test_no_next_steps_card_when_there_is_nothing_to_offer():
    assert cards.next_steps_from_definition({"next_steps": []}) is None
    assert cards.next_steps_from_candidates(
        [{"label": "kb:default"}], titles={}, allowed=["kb:default"]) is None


# ── the date is computed by CODE (plan §2.4) ─────────────────────────────────

@pytest.mark.parametrize("text,expected", [
    ("log giúp nghỉ phép thứ 3 tuần sau", date(2026, 10, 20)),
    ("thứ 3 tuần tới", date(2026, 10, 20)),
    ("thứ 2 tuần sau", date(2026, 10, 19)),
    ("chủ nhật tuần sau", date(2026, 10, 25)),
    ("thứ 3", date(2026, 10, 20)),
    ("ngày mai", date(2026, 10, 17)),
    ("hôm nay", date(2026, 10, 16)),
    ("ngày 20/10", date(2026, 10, 20)),
    ("2026-11-02", date(2026, 11, 2)),
    ("tuần sau", date(2026, 10, 23)),
])
def test_derive_date_resolves_vietnamese_expressions(text, expected):
    assert cards.derive_date(text, today=TODAY) == expected


@pytest.mark.parametrize("text", ["", "khi nào cũng được", "sắp tới", "32/13"])
def test_derive_date_returns_none_instead_of_guessing(text):
    """Degrade-to-resolvable: an unparseable date leaves the field EMPTY so the
    form asks, instead of inventing a day off for someone."""
    assert cards.derive_date(text, today=TODAY) is None


def test_the_form_prefills_the_derived_date_and_marks_its_source():
    card = cards.form_from_definition(
        LEAVE_DEFINITION, form_id="workflow:wf_leave_request",
        turn_id="turn_1", plan_hash="sha256:7b9c", title="Xin nghỉ phép",
        params={}, text="log giúp nghỉ phép thứ 3 tuần sau", today=TODAY)
    by_name = {f["name"]: f for f in card["fields"]}
    assert by_name["start_date"]["value"] == "2026-10-20"
    assert by_name["start_date"]["source"] == "derived"
    assert by_name["days"]["required"] is True
    # Technical field behind disclosure, friendly-first (rules.md §3.5).
    assert [f["name"] for f in card["advanced"]] == ["leave_type"]


def test_a_value_the_user_already_gave_wins_over_derivation():
    card = cards.form_from_definition(
        LEAVE_DEFINITION, form_id="workflow:wf_leave_request",
        turn_id="turn_1", plan_hash="sha256:7b9c", title="Xin nghỉ phép",
        params={"start_date": "2026-12-01"}, text="thứ 3 tuần sau", today=TODAY)
    by_name = {f["name"]: f for f in card["fields"]}
    assert by_name["start_date"]["value"] == "2026-12-01"
    assert by_name["start_date"]["source"] == "user"


def test_an_unrenderable_field_type_degrades_to_text_instead_of_breaking_the_turn():
    # A type the client genuinely cannot draw (``blob``) still degrades to text so
    # the turn is not broken. ``file`` is NOT such a type any more (see below).
    card = cards.form_from_definition(
        {"inputs": [{"name": "attachment", "type": "blob", "label": "Tệp"}]},
        form_id="workflow:wf_x", turn_id="t", plan_hash="sha256:1",
        title="x", today=TODAY)
    assert card["fields"][0]["type"] == "text"


def test_a_file_upload_input_keeps_its_file_type_not_degraded_to_text():
    """spec cowork-run-form-file-upload: a run-form upload input renders a file
    picker, so ``file`` must survive as ``file`` (RED when it degrades to text,
    which drew a plain text box the user could not attach a file to)."""
    card = cards.form_from_definition(
        {"inputs": [{"name": "ct_upload", "type": "file", "source": "upload",
                     "label": "Tệp"}]},
        form_id="workflow:wf_x", turn_id="t", plan_hash="sha256:1",
        title="x", today=TODAY)
    field = card["fields"][0]
    assert field["type"] == "file"
    # No file chosen yet ⇒ empty value (a key is a string once uploaded).
    assert field["value"] == ""


def test_a_stored_table_upload_input_is_normalized_to_a_file_field():
    """spec cowork-run-form-file-upload T-2: a STORED definition types a single-file
    upload ``table`` (runtime coercion), but the run form must render a file picker.
    ``form_from_definition`` reuses ``normalize_upload_input_types`` (the Portal's
    helper) so the upload input surfaces as ``file`` — RED when the form shows a text
    box for a stored upload definition."""
    definition = {
        "inputs": [{"name": "ct_upload", "type": "table", "source": "upload",
                    "label": "Tệp chứng từ"}],
        "steps": [{"config": {"skill_spec": {"inputs": [
            {"name": "ct_upload", "type": "table", "source": "upload"}]}}}],
    }
    card = cards.form_from_definition(
        definition, form_id="workflow:wf_x", turn_id="t", plan_hash="sha256:1",
        title="x", today=TODAY)
    field = card["fields"][0]
    assert field["type"] == "file"
    assert field["source"] == "upload" or field["value"] == ""



def test_a_typed_recording_form_keeps_number_and_resolves_relative_defaults():
    """S1-I: the inputs ``recording_params.workflow_inputs`` emits for a v2 schema must
    build a valid card — ``number`` stays ``number`` (not narrowed to integer, which
    dropped ``2.5``) and a ``{relative, format}`` default is resolved by CODE to an ISO
    date (an object value made ``validate_card`` refuse the whole form)."""
    from services.runtime import recording_params as rp

    schema = {"schema_version": 2, "params": [
        {"key": "rate", "label": "Tỷ lệ", "type": "number", "required": True,
         "mode": "runtime", "default": 2.5, "min": 0.5, "max": 9.5},
        {"key": "date_from", "label": "Từ ngày", "type": "date", "format": "dd/MM/yyyy",
         "required": True, "mode": "relative", "default": {"relative": "M-1:SOM"}}]}
    card = cards.form_from_definition(
        {"inputs": rp.workflow_inputs(schema)}, form_id="workflow:wf_x", turn_id="t",
        plan_hash="sha256:1", title="x", today=TODAY)
    by_name = {f["name"]: f for f in card["fields"]}
    assert by_name["rate"]["type"] == "number"
    assert by_name["rate"]["value"] == 2.5 and by_name["rate"]["min"] == 0.5
    first_of_last_month = TODAY.replace(day=1).replace(
        month=TODAY.month - 1 if TODAY.month > 1 else 12,
        year=TODAY.year if TODAY.month > 1 else TODAY.year - 1)
    assert by_name["date_from"]["value"] == first_of_last_month.isoformat()


# ── confirm / approval shape ─────────────────────────────────────────────────

def test_confirm_rows_use_the_definitions_labels_and_name_the_approver():
    card = cards.confirm_from_plan(
        _Plan(params={"start_date": "2026-10-20", "days": 1}),
        definition=LEAVE_DEFINITION,
        manager={"username": "finance.approver", "source": "user_override"})
    rows = {row["label"]: row["value"] for row in card["rows"]}
    assert rows["Ngày bắt đầu"] == "2026-10-20"
    assert rows["Số ngày"] == "1"
    assert "finance.approver" in rows["Người duyệt"]
    assert card["delegation_level"] == "L3" and card["effects"] == "write"


def test_degraded_reason_cannot_ride_on_a_non_degraded_phase():
    """Otherwise a succeeded run could carry a failure reason — silent-wrong."""
    card = cards.run_status(run_id="r", workflow_id="w", phase="succeeded",
                            degraded_reason="Số dư bằng 0.")
    assert card["degraded_reason"] is None
    degraded = cards.run_status(run_id="r", workflow_id="w", phase="degraded",
                                degraded_reason="Số dư bằng 0.")
    assert degraded["degraded_reason"] == "Số dư bằng 0."


def test_approval_from_row_reads_the_manager_out_of_the_payload():
    card = cards.approval_from_row({
        "approval_id": "appr_1", "run_id": "run_1", "status": "pending",
        "approver_role": "finance.approver", "created_at": "2026-10-16T10:30:00Z",
        "payload_json": {"manager": {"username": "finance.approver",
                                     "display_name": "Nguyễn Văn A",
                                     "source": "keycloak"}}})
    assert card["approver_display"] == "Nguyễn Văn A"
    assert card["manager_source"] == "keycloak"
    _jsonschema_validate(card)


def test_an_unknown_manager_source_is_not_trusted_into_the_card():
    card = cards.approval_from_row({
        "approval_id": "a", "run_id": "r", "status": "pending",
        "approver_role": "finance.approver", "created_at": "",
        "payload_json": {"manager": {"source": "guessed"}}})
    assert card["manager_source"] == "user_override"


def _router_clarify_reasons() -> set[str]:
    """Every clarify reason literal the router modules can hand to a card."""
    import re
    from pathlib import Path

    intent = Path(__file__).resolve().parents[1] / "runtime" / "intent"
    found: set[str] = set()
    patterns = (r'reason="([a-z_]+)"', r'clarify\("([a-z_]+)"\)',
                r'DECISION_CLARIFY, [\w.]+, "([a-z_]+)"', r'reason="[a-z_]+" if [^\n]* else "([a-z_]+)"')
    for path in intent.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for pattern in patterns:
            found.update(re.findall(pattern, text))
    return found - {"target_not_allowed"}  # a BLOCKED outcome, never a clarify card


def test_every_router_clarify_reason_renders_a_card():
    """E2E-3 on kind: the effectful_rival rule (bd5b22b9) clarifies with
    ``effectful_margin`` → ``CardSchemaError`` → every such Cowork /chat turn failed
    (near_duplicate / stage_b_none had the same latent crash)."""
    from services.runtime.ai.chat_card_schema import CLARIFY_REASON_OF, CLARIFY_REASONS
    from services.runtime.ai.chat_cards import clarify

    reasons = _router_clarify_reasons()
    assert {"effectful_margin", "near_duplicate", "stage_b_none"} <= reasons
    assert reasons <= set(CLARIFY_REASON_OF), sorted(reasons - set(CLARIFY_REASON_OF))
    assert set(CLARIFY_REASON_OF.values()) <= set(CLARIFY_REASONS)
    for reason in sorted(reasons):
        card = clarify(turn_id="t1", reason=reason, question="Anh chị muốn làm việc nào?")
        assert card["reason"] in CLARIFY_REASONS


def test_an_unknown_router_reason_still_fails_loud():
    import pytest as _pytest

    from services.runtime.ai.chat_card_schema import CardSchemaError
    from services.runtime.ai.chat_cards import clarify

    with _pytest.raises(CardSchemaError, match="CLARIFY_REASON_OF"):
        clarify(turn_id="t1", reason="brand_new_reason", question="?")


# ── work_plan + run_result rows (spec cowork-sheet-row-enrich H10) ────────────

def _work_plan(**overrides) -> dict:
    card = {
        "card": "work_plan", "plan_id": "wpl_1",
        "file": {"attachment_id": "att_00000000000000a1", "filename": "links.xlsx",
                 "sheet": "Sheet1", "rows": 3, "link_column": "Link bài",
                 "hosts": [{"host": "www.example.com", "count": 3}]},
        "steps": [
            {"step_key": "read_file", "text": "Em đọc file", "badge": "self",
             "permission_level": "Q0"},
            {"step_key": "read_pages", "text": "Mở từng link và đọc 3 số",
             "badge": "permission", "permission_level": "Q1",
             "origin": "https://www.example.com", "reader": "example-reader"},
        ],
        "readiness": {"ok": False, "missing": [
            {"step_key": "read_pages", "text": "Cần anh chị cho phép đọc trang"}]},
    }
    card.update(overrides)
    return card


def _run_result(**overrides) -> dict:
    card = {
        "card": "run_result", "run_id": "run_1", "numbers": {"counts": {"ok": 2}},
        "narrative": None, "narrative_status": "none", "artifacts": [],
        "diff": [{"row_key": "r2", "label": "Bài 1", "field": "reactions", "old": 2300,
                  "new": 2346, "approx": False, "note": "✅ Đã cập nhật"},
                 {"row_key": "r4", "label": "Bài 3", "field": "shares", "old": "1,3K",
                  "new": 1600, "approx": True, "note": "⚠ Số làm tròn"},
                 {"row_key": "r3", "label": "Bài 2", "field": "shares", "old": None,
                  "new": None, "approx": False, "note": "❌ Không đọc được"}],
        "summary": {"ok": 1, "partial": 1, "failed": 1, "total": 3},
    }
    card.update(overrides)
    return card


def test_a_work_plan_card_validates_on_both_sides():
    for card in (_work_plan(), _work_plan(plan_hash="sha256:1"),
                 _work_plan(file={**_work_plan()["file"], "sheet": None,
                                  "link_column": None})):
        assert schema.validate_card(card) == card
        _jsonschema_validate(card)


def test_a_run_result_with_a_diff_and_a_summary_validates_on_both_sides():
    card = _run_result()
    assert schema.validate_card(card) == card
    _jsonschema_validate(card)
    # Both are OPTIONAL: an old run_result (no rows) is still a valid card.
    old = _run_result()
    del old["diff"], old["summary"]
    schema.validate_card(old)
    _jsonschema_validate(old)


@pytest.mark.parametrize("field,value", [
    ("badge", "auto"), ("permission_level", "Q4"), ("permission_level", "q1"),
])
def test_a_work_plan_step_outside_the_vocabulary_is_refused(field, value):
    jsonschema = pytest.importorskip("jsonschema")
    card = _work_plan()
    card["steps"][1][field] = value
    with pytest.raises(schema.CardSchemaError):
        schema.validate_card(card)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=card, schema=schema.chat_card_schema())


@pytest.mark.parametrize("mutate", [
    lambda c: c.update(steps=[]),
    lambda c: c["readiness"].pop("missing"),
    lambda c: c["file"].pop("hosts"),
    lambda c: c["steps"][0].update(action="click"),
    lambda c: c["file"].update(rows=-1),
])
def test_a_malformed_work_plan_fails_loud(mutate):
    card = _work_plan()
    mutate(card)
    with pytest.raises(schema.CardSchemaError):
        schema.validate_card(card)


@pytest.mark.parametrize("mutate", [
    lambda c: c["diff"][0].pop("approx"),
    lambda c: c["diff"][0].update(new=True),  # H11 §7: text is valid now, a bool never
    lambda c: c["summary"].update(failed=-1),
    lambda c: c["summary"].pop("total"),
])
def test_a_malformed_run_result_row_fails_loud(mutate):
    card = _run_result()
    mutate(card)
    with pytest.raises(schema.CardSchemaError):
        schema.validate_card(card)


def test_partially_failed_is_a_terminal_phase():
    """A run with ≥1 ok row and ≥1 failed row is FINISHED: the relay must end the turn
    on it, not hold the stream open for a run nothing will move."""
    assert "partially_failed" in schema.RUN_PHASES
    assert "partially_failed" in schema.TERMINAL_RUN_PHASES
    assert "partially_failed" not in schema.PARKED_RUN_PHASES
    card = cards.run_status(run_id="r", workflow_id="w", phase="partially_failed")
    assert card["phase"] == "partially_failed" and card["status_text"]
    _jsonschema_validate(card)


# ── sheet_preview · permission_request · error_recovery (cowork-sheet-row-enrich
#    §Design "Registry thẻ") ─────────────────────────────────────────────────────

def _sheet_preview(**overrides) -> dict:
    card = {
        "card": "sheet_preview", "attachment_id": "att_00000000000000a1",
        "filename": "links.xlsx", "sheet": "Sheet1", "sheets": ["Sheet1", "Ghi chú"],
        "row_count": 3,
        "columns": [{"name": "STT", "kind": "number", "filled": 3},
                    {"name": "Link bài", "kind": "url", "filled": 3},
                    {"name": "Ngày", "kind": "date", "filled": 2},
                    {"name": "Ghi chú", "kind": "empty", "filled": 0}],
        "link_column": "Link bài",
        "sample_rows": [["1", "https://posts.example.test/p/1", "01/10/2026", ""],
                        ["2", "https://posts.example.test/p/2", "", ""]],
    }
    card.update(overrides)
    return card


def _permission_request(**overrides) -> dict:
    card = {"card": "permission_request", "request_id": "prq_1", "level": "Q1",
            "origin": "https://posts.example.test", "scope": "read",
            "reason": "Để mở từng link trong file và đọc số liệu"}
    card.update(overrides)
    return card


def _error_recovery(**overrides) -> dict:
    card = {"card": "error_recovery", "run_id": "run_1", "title": "3 dòng chưa đọc được",
            "reason_text": "Trang yêu cầu đăng nhập", "failed_rows": 3,
            "actions": [{"id": "a1", "label": "Chạy lại các dòng lỗi", "kind": "retry_failed"},
                        {"id": "a2", "label": "Mở trang để đăng nhập", "kind": "open_login"},
                        {"id": "a3", "label": "Dạy lại bước này", "kind": "reteach"},
                        {"id": "a4", "label": "Đóng", "kind": "dismiss"}]}
    card.update(overrides)
    return card


def _without(card: dict, *keys: str) -> dict:
    return {k: v for k, v in card.items() if k not in keys}


@pytest.mark.parametrize("card", [
    _sheet_preview(),
    _sheet_preview(sheet=None, sheets=[], link_column=None, sample_rows=[]),
    _sheet_preview(sample_rows=[["x"]] * schema.SHEET_PREVIEW_MAX_SAMPLE_ROWS),
    _permission_request(),
    _permission_request(level="Q2", scope="write", origin="http://intranet.example.test:8080"),
    _error_recovery(),
    # run_id / failed_rows are OPTIONAL: a recovery card can be about no run in particular.
    _without(_error_recovery(), "run_id", "failed_rows"),
], ids=["preview", "preview-csv-no-links", "preview-5-rows", "permission", "permission-q2",
        "recovery", "recovery-minimal"])
def test_the_o1_cards_validate_on_both_sides(card):
    assert schema.validate_card(card) == card
    _jsonschema_validate(card)


@pytest.mark.parametrize("card", [
    # sheet_preview
    _sheet_preview(sample_rows=[["x"]] * (schema.SHEET_PREVIEW_MAX_SAMPLE_ROWS + 1)),
    _sheet_preview(sample_rows=[[1, 2]]),
    _sheet_preview(columns=[{"name": "A", "kind": "link", "filled": 1}]),
    _sheet_preview(columns=[{"name": "A", "kind": "url", "filled": -1}]),
    _sheet_preview(row_count=-1),
    _without(_sheet_preview(), "link_column"),
    _without(_sheet_preview(), "sheets"),
    _sheet_preview(teach_session_id="t1"),
    # permission_request
    _permission_request(level="Q0"),
    _permission_request(level="Q3"),
    _permission_request(scope="admin"),
    _permission_request(origin="https://posts.example.test/p/1"),
    _permission_request(origin="ftp://posts.example.test"),
    _without(_permission_request(), "reason"),
    # error_recovery
    _error_recovery(actions=[]),
    _error_recovery(actions=[{"id": "a", "label": "Xoá", "kind": "delete_rows"}]),
    _error_recovery(failed_rows=-1),
    _error_recovery(failed_rows=True),
    _without(_error_recovery(), "reason_text"),
], ids=["preview-6-rows", "preview-number-cells", "preview-bad-kind", "preview-neg-filled",
        "preview-neg-rows", "preview-no-link-column", "preview-no-sheets", "preview-extra",
        "permission-q0", "permission-q3", "permission-bad-scope", "permission-path",
        "permission-ftp", "permission-no-reason", "recovery-no-actions",
        "recovery-bad-action", "recovery-neg-rows", "recovery-bool-rows",
        "recovery-no-reason"])
def test_a_malformed_o1_card_fails_loud_on_both_sides(card):
    jsonschema = pytest.importorskip("jsonschema")
    with pytest.raises(schema.CardSchemaError):
        schema.validate_card(card)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=card, schema=schema.chat_card_schema())


def test_sheet_preview_column_kinds_are_the_sheet_profile_kinds():
    """The preview renders what ``sheet_profile.profile_sheet`` measured — a kind the
    profiler can emit and the card refuses would fail the turn on a real file."""
    from services.runtime import sheet_profile

    kinds = {sheet_profile._cell_kind(v) for v in (
        None, "", "https://posts.example.test/p/1", 12, "1,5", "01/10/2026", "chữ", True)}
    assert kinds == set(schema.SHEET_COLUMN_KINDS)


# ── R-2 / R-3: the in-chat form asks only what is missing (spec ─────────────
#    access-request-chat-self-service) ─────────────────────────────────────────

#: An access-request-shaped definition (generic: no workflow named in code).
ACCESS_DEFINITION = {"inputs": [
    {"name": "username", "type": "string", "label": "Tên đăng nhập", "required": True,
     "pattern": "^[A-Za-z0-9._]{3,32}$"},
    {"name": "jira_project", "type": "string", "label": "Project Jira", "required": False},
    {"name": "jira_group", "type": "string", "label": "Group Jira", "required": False,
     "required_with": ["jira_project"]},
    {"name": "access_request", "type": "text", "label": "Quyền cần xin", "required": True,
     "max_length": 20},
    {"name": "priority", "type": "enum", "label": "Mức ưu tiên", "required": False,
     "values": ["normal", "urgent"]},
    {"name": "w1_ticket", "type": "string", "label": "Ticket bàn giao", "required": False,
     "advanced": True, "handoff_only": True},
]}


def _form(definition, **kw):
    return cards.form_from_definition(
        definition, form_id="workflow:wf_access", turn_id="turn_1",
        plan_hash="sha256:1", title="Xin quyền", today=TODAY, **kw)


def test_only_missing_inputs_become_fields_and_advanced_stays_empty():
    """R-2: the number of fields = the number of missing inputs. RED when ``only`` is
    ignored (every input would be a field, optional and advanced ones included)."""
    card = _form(LEAVE_DEFINITION, only=("start_date", "leave_type"), params={"days": 2})
    assert [f["name"] for f in card["fields"]] == ["start_date", "leave_type"]
    assert card["advanced"] == []          # advanced input asked ⇒ a plain field
    _jsonschema_validate(card)


def test_a_required_with_input_is_asked_only_once_its_partner_is_given():
    """R-2: ``required_with`` is asked when the partner is filled and it is not."""
    off = _form(ACCESS_DEFINITION, only=("username",), params={})
    assert [f["name"] for f in off["fields"]] == ["username"]
    on = _form(ACCESS_DEFINITION, only=("username",), params={"jira_project": "TADS"})
    by_name = {f["name"]: f for f in on["fields"]}
    assert list(by_name) == ["username", "jira_group"]
    assert by_name["jira_group"]["required"] is True
    filled = _form(ACCESS_DEFINITION, only=("username",),
                   params={"jira_project": "TADS", "jira_group": "bo-fptshop"})
    assert [f["name"] for f in filled["fields"]] == ["username"]


def test_a_handoff_only_input_is_never_a_field_in_any_mode():
    """R-3: chat never shows a hand-off input — not in ``fields``, not in ``advanced``,
    not even when a caller names it in ``only``. RED when the flag is not read."""
    for card in (_form(ACCESS_DEFINITION),
                 _form(ACCESS_DEFINITION, only=("username", "w1_ticket"))):
        names = [f["name"] for f in (*card["fields"], *card["advanced"])]
        assert "w1_ticket" not in names and "username" in names


def test_submitted_values_are_checked_against_the_inputs_own_contract():
    problems = cards.value_problems(ACCESS_DEFINITION, {
        "username": "x y!", "access_request": "a" * 21, "priority": "sometime",
        "jira_project": "TADS", "w1_ticket": "anything", "unknown": "z"})
    assert set(problems) == {"username", "access_request", "priority"}
    assert "Tên đăng nhập" in problems["username"]
    assert cards.value_problems(ACCESS_DEFINITION, {
        "username": "DatNM11", "access_request": "xem TADS", "priority": "urgent"}) == {}


def test_a_pattern_miss_reads_the_inputs_own_reason_when_it_declares_one():
    """R-20/G1: ``x-agentos-pattern-reason`` is the sentence of a ``pattern`` miss (data of
    the input, no surface-specific text); without it the generic sentence stays."""
    from services.runtime.intent.slots import PATTERN_REASON_KEY

    definition = {"inputs": [{**ACCESS_DEFINITION["inputs"][0],
                              PATTERN_REASON_KEY: "Nhập mã số hoặc username, không phải email."}]}
    assert cards.value_problems(definition, {"username": "a.b@example.test"}) == {
        "username": "«Tên đăng nhập»: Nhập mã số hoặc username, không phải email."}
    assert cards.value_problems(definition, {"username": "DatNM11"}) == {}
    generic = cards.value_problems(ACCESS_DEFINITION, {"username": "a.b@example.test"})
    assert "chưa đúng định dạng" in generic["username"]


def test_the_re_asked_form_keeps_the_persons_values_and_names_the_refused_one():
    """A re-ask after a submission: missing + submitted + refused inputs, the refused
    value prefilled with the reason as its note — no value lost between two forms."""
    plan = _Plan(target="workflow:wf_access", params={"access_request": "xem TADS"})
    plan.missing = ("username",)
    plan.context_refs = {}
    card = cards.missing_form(
        ACCESS_DEFINITION, plan, title="Xin quyền", text="", today=TODAY,
        submitted={"username": "x y!", "access_request": "xem TADS"},
        problems={"username": "«Tên đăng nhập» chưa đúng định dạng."})
    by_name = {f["name"]: f for f in card["fields"]}
    assert list(by_name) == ["username", "access_request"]
    assert by_name["username"]["value"] == "x y!"
    assert by_name["username"]["note"] == "«Tên đăng nhập» chưa đúng định dạng."
    assert by_name["access_request"]["value"] == "xem TADS"
    assert card["turn_id"] == plan.turn_id and card["form_id"] == "workflow:wf_access"


def test_the_portal_form_card_shape_is_pinned_field_by_field():
    """Boundary (rules §8.5): the exact JSON the Portal FE (``KbFormCard``) consumes."""
    plan = _Plan(target="workflow:wf_access", plan_hash="sha256:ab12", turn_id="kbt_1")
    plan.missing = ("username",)
    plan.context_refs = {}
    card = cards.missing_form(ACCESS_DEFINITION, plan, title="Xin quyền", text="",
                              today=TODAY)
    assert card == {
        "card": "form", "form_id": "workflow:wf_access", "turn_id": "kbt_1",
        "plan_hash": "sha256:ab12", "title": "Xin quyền", "submit_label": "Tiếp tục",
        "fields": [{"name": "username", "type": "text", "label": "Tên đăng nhập",
                    "required": True, "value": "", "source": "default"}],
        "advanced": []}
    _jsonschema_validate(card)


def test_cowork_asks_only_the_missing_inputs_too(monkeypatch):
    """OQ-10: one rule on both surfaces — Cowork's ``run_turn`` passes ``plan.missing``.
    RED when Cowork goes back to the every-input form."""
    from services.runtime.ai import surface_cowork

    plan = _Plan(target="workflow:wf_access", params={"access_request": "xem TADS"})
    plan.missing, plan.context_refs, plan.gate = ("username",), {}, "ask"
    outcome = type("O", (), {"outcome": "clarify", "reason": "missing_params",
                             "turn_id": "turn_c1", "question": "Em cần thêm.",
                             "options": (), "plan": plan, "t0_top": ()})()
    allowed = type("A", (), {"labels": (plan.target,), "titles": {},
                             "title_of": lambda self, label: label})()
    monkeypatch.setattr(surface_cowork, "definition_of", lambda conn, label, tenant: {
        "name": "Xin quyền", "definition": ACCESS_DEFINITION})
    monkeypatch.setattr(surface_cowork, "route_turn", lambda conn, **kw: outcome)
    monkeypatch.setattr("services.runtime.intent.context.allowed_labels",
                        lambda conn, principal, **kw: allowed)
    result = surface_cowork.run_turn(
        object(), principal=object(), tenant_id="fptshop", kind="text",
        text="xin quyền xem TADS", label=None, today=TODAY)
    (form,) = result.cards
    assert [f["name"] for f in form["fields"]] == ["username"] and form["advanced"] == []
    assert form["turn_id"] == "turn_c1"


def test_the_shared_form_card_fixture_is_a_valid_server_card():
    """ONE fixture for both sides of the form card boundary (spec
    access-request-chat-self-service R-1): the Portal vitest renders
    ``services/ui-v2/src/lib/__fixtures__/kb-form-card.json`` and the server schema must
    accept it unchanged — a field renamed on either side turns one of the two suites red."""
    import json
    from pathlib import Path

    fixture = json.loads((Path(__file__).resolve().parents[2] / "services" / "ui-v2" / "src"
                          / "lib" / "__fixtures__" / "kb-form-card.json").read_text("utf-8"))
    assert schema.validate_card(dict(fixture)) == fixture
    built = cards.form_from_definition(
        {"inputs": [{"name": "username", "label": "Tên đăng nhập", "type": "string"}]},
        form_id=fixture["form_id"], turn_id=fixture["turn_id"], plan_hash=fixture["plan_hash"],
        title=fixture["title"], today=date(2026, 10, 28), only=["username"])
    assert set(built) == set(fixture)
    assert [set(f) for f in built["fields"]] == [set(f) for f in fixture["fields"]]
