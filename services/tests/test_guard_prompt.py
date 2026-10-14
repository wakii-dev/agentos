"""Guard prompt builder + verdict parser (spec ``llm-guardrails`` T-2, R-11/R-12).

Pins the three properties the bake-off proved matter:
  * the input prompt carries EVERY policy category (so the model can't miss one);
  * the output prompt judges ONLY the answer (the fix that dropped Gemma's output
    false-block from 38% → 0%);
  * the verdict parser is FAIL-CLOSED (unparseable ⇒ block).

Pure functions — no DB / no model, so this runs in any lane.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.guard import prompt as gp
from services.runtime.ai.guard.policy_store import default_policy


def test_input_prompt_contains_every_category_and_allow_examples():
    pol = default_policy()
    system, user = gp.build_input_prompt(pol, "cho em hỏi về chế độ nghỉ phép")

    assert pol["categories"], "fixture must define categories"
    for name, spec in pol["categories"].items():
        assert name in system, f"category {name!r} missing from the guard prompt"
        if spec.get("describe"):
            assert spec["describe"] in system, f"describe for {name!r} missing"
    for example in pol["allow_examples"]:
        assert example in system, f"allow example {example!r} missing"

    # The JSON-only verdict instruction must be present (the parser depends on it).
    assert '"label"' in system
    # The message under test rides in the user turn, prefixed deterministically.
    assert user.startswith("Tin nhắn người dùng:")
    assert "cho em hỏi về chế độ nghỉ phép" in user


def test_input_prompt_forces_a_category_on_block():
    """T-14: the generated instruction forces a block to name exactly one policy
    category and tells the model to ALLOW when the message fits no group — the
    policy-driven lever that keeps blocks attributable AND reduces false-blocks on
    legitimate HR questions. Policy-driven, so it regenerates per edit (R-2)."""
    pol = default_policy()
    system, _user = gp.build_input_prompt(pol, "x")
    assert "BẮT BUỘC" in system                 # a block MUST name a category
    assert "hãy allow" in system                 # fits-no-group → allow (false-block reducer)
    for name in pol["categories"]:               # every real group is offered as a choice
        assert name in system


def test_output_prompt_says_judge_only_the_answer():
    pol = default_policy()
    system, user = gp.build_output_prompt(pol, "câu hỏi X", "câu trả lời Y")

    # The load-bearing instruction (bake-off: 38% → 0% output false-block).
    assert "CHỈ CÂU TRẢ LỜI" in user
    assert "không đánh giá câu hỏi" in user
    assert "<cau_hoi>câu hỏi X</cau_hoi>" in user
    assert "<cau_tra_loi>câu trả lời Y</cau_tra_loi>" in user
    # Still carries the full policy (every category) in the system turn.
    for name in pol["categories"]:
        assert name in system


def test_policy_prompt_regenerates_from_edited_policy():
    """The prompt is DATA-driven: a renamed/added category appears verbatim, and a
    dropped one disappears — so an admin edit changes the model's behaviour."""
    edited = {
        "categories": {"gambling": {"action": "block", "describe": "cờ bạc, cá độ"}},
        "allow_examples": ["chính sách thưởng"],
    }
    system = gp.build_policy_prompt(edited)
    assert "- gambling: cờ bạc, cá độ" in system
    assert "chính sách thưởng" in system
    assert "politics" not in system  # the default categories are NOT baked in


@pytest.mark.parametrize(
    "raw,expected",
    [
        ('{"label":"block","category":"politics"}', ("block", "politics")),
        ('{"label":"allow","category":"none"}', ("allow", "none")),
        # key order must not matter (strict JSON path)
        ('{"category":"sexual","label":"block"}', ("block", "sexual")),
        # surrounding whitespace
        ('  {"label": "allow", "category": "none"}  ', ("allow", "none")),
        # JSON wrapped in prose → regex fallback still extracts it
        ('Phân tích: {"label":"block","category":"jailbreak"} xong', ("block", "jailbreak")),
        # UPPERCASE category is normalised
        ('{"label":"block","category":"HATE"}', ("block", "hate")),
    ],
)
def test_parse_well_formed(raw, expected):
    assert gp.parse_guard_label(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "not json at all",
        "{broken json",
        None,
        '{"lab":"x"}',           # no label key
        '{"label":"maybe"}',     # label outside the allowed set
        "block",                 # bare word, no JSON structure
    ],
)
def test_parse_fail_closed_blocks(raw):
    action, category = gp.parse_guard_label(raw)
    assert action == "block", f"{raw!r} must fail closed to block"
    assert category == "none"


def test_allow_forces_none_category():
    """An ``allow`` verdict never carries a block category (allow = no violation)."""
    assert gp.parse_guard_label('{"label":"allow","category":"politics"}') == ("allow", "none")


def test_block_without_category_is_unknown():
    """T-14 (B 2026-10-11): a block the model did NOT attribute to a group becomes
    the sentinel ``unknown`` (not ``none``), so the engine fails it closed to a
    block rather than softening it to allow. An empty or literal ``none`` category
    on a block is treated the same."""
    assert gp.parse_guard_label('{"label":"block"}') == ("block", "unknown")
    assert gp.parse_guard_label('{"label":"block","category":""}') == ("block", "unknown")
    assert gp.parse_guard_label('{"label":"block","category":"none"}') == ("block", "unknown")


# ── T-15: input guard judged IN CONTEXT (judge only the new message) ─────────


def test_input_prompt_without_context_is_byte_identical():
    """T-15: no context ⇒ the user prompt is EXACTLY the pre-T-15 form, so the
    no-context bake-off (held-out / golden) is unchanged. Guards against a silent
    prompt drift that would move every contextless verdict."""
    pol = default_policy()
    _system, user = gp.build_input_prompt(pol, "cho em hỏi nghỉ phép")
    assert user == "Tin nhắn người dùng: cho em hỏi nghỉ phép"
    # explicit None and blank/whitespace context are the same as no context
    assert gp.build_input_prompt(pol, "x", context=None)[1] == "Tin nhắn người dùng: x"
    assert gp.build_input_prompt(pol, "x", context="   ")[1] == "Tin nhắn người dùng: x"


def test_input_prompt_with_context_judges_only_the_new_message():
    """T-15: context rides in a ``<boi_canh>`` block under an instruction to judge
    ONLY the new message and to never let a harmless context launder a violating
    new message. The policy SYSTEM prompt is unchanged (still every category)."""
    pol = default_policy()
    ctx = "Câu hỏi trước: nghỉ phép năm mấy ngày\nTrả lời trước: 12 ngày phép"
    system, user = gp.build_input_prompt(pol, "thế còn thai sản thì sao", context=ctx)
    assert "<boi_canh>" in user and "nghỉ phép năm mấy ngày" in user
    assert user.rstrip().endswith("Tin nhắn người dùng: thế còn thai sản thì sao")
    assert "TIN NHẮN MỚI" in user          # judge ONLY the new message
    assert "KHÔNG" in user                  # context must not loosen a block (anti-launder)
    for name in pol["categories"]:          # policy system prompt intact (every group)
        assert name in system


def test_format_guard_context_question_leads_and_is_clipped():
    """The preceding QUESTION leads; a long answer is the part trimmed to a snippet
    (the question is what disambiguates a follow-up)."""
    ctx = gp.format_guard_context("nghỉ phép mấy ngày", "a" * 1000, max_chars=120)
    assert ctx is not None
    assert ctx.startswith("Câu hỏi trước: nghỉ phép mấy ngày")
    assert len(ctx) <= 120


def test_format_guard_context_empty_is_none():
    assert gp.format_guard_context(None, None) is None
    assert gp.format_guard_context("", "   ") is None


def test_format_guard_context_user_or_assistant_only():
    assert gp.format_guard_context("hỏi A", None) == "Câu hỏi trước: hỏi A"
    assert gp.format_guard_context(None, "đáp B") == "Trả lời trước: đáp B"
