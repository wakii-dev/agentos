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
    assert schema.CARD_KINDS == (
        "thinking", "citation", "clarify", "next_steps", "form", "confirm",
        "run_status", "approval", "held", "run_result")
    assert len(schema.chat_card_schema()["oneOf"]) == 10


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
    card = cards.form_from_definition(
        {"inputs": [{"name": "attachment", "type": "file", "label": "Tệp"}]},
        form_id="workflow:wf_x", turn_id="t", plan_hash="sha256:1",
        title="x", today=TODAY)
    assert card["fields"][0]["type"] == "text"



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
                            degraded_reason="balance=0")
    assert card["degraded_reason"] is None
    degraded = cards.run_status(run_id="r", workflow_id="w", phase="degraded",
                                degraded_reason="balance=0")
    assert degraded["degraded_reason"] == "balance=0"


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
