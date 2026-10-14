"""R-8 / R-9 / T-8 — Tím's guard-refusal copy, proven without a DB or a model.

The guard LAYER only decides a ``category``; the WORDS are the surface persona's
(spec §Design). This file pins that word set for Tím:

1. **≥ 4 variants per blockable category** (R-9), chosen deterministically by
   ``turn_id`` so a reopened transcript / golden replay never drifts.
2. **``self_harm`` is special** (R-8): caring, no emoji, no joke, and ALWAYS a
   support contact (default "AIX", OQ-2).
3. **Every rendered string passes the deterministic tone lint** (:mod:`kb_tone`),
   so "it is in Tím's new 'Tím/em ↔ anh chị' voice" is a checked property — this
   is the sweep the deliverable asks for, over FIXED_COPY + every refusal variant
   + the FAQ frame lines.

    bash tmp/pgtest.sh services/tests/test_kb_persona_guard.py -q -p no:cacheprovider
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_persona_guard as guard
from services.runtime.ai import kb_tone

#: Categories that must each offer ≥ 4 cheerful-redirect variants (R-9).
REDIRECT_CATEGORIES = (
    "politics", "religion", "sexual", "violence", "illegal", "hate", "jailbreak",
    "none",
)

#: A fixed, non-default contact used to prove interpolation actually happens.
TEST_CONTACT = "Phòng Nhân sự (HR) — 1800-xxxx"


# ── structure: ≥4 variants per category (R-9) ────────────────────────────────


@pytest.mark.parametrize("category", REDIRECT_CATEGORIES)
def test_each_category_offers_at_least_four_variants(category: str) -> None:
    assert len(guard.GUARD_REFUSALS[category]) >= 4


def test_self_harm_also_offers_at_least_four_variants() -> None:
    assert len(guard.SELF_HARM_REPLIES) >= 4


def test_the_catalog_covers_every_guard_category() -> None:
    """Every category the guard layer can emit must have copy (spec §API)."""
    emitted = {
        "politics", "religion", "sexual", "violence", "illegal", "hate",
        "self_harm", "jailbreak", "none",
    }
    covered = set(guard.GUARD_REFUSALS) | {"self_harm"}
    assert emitted <= covered


# ── determinism by turn_id (R-9) ─────────────────────────────────────────────


@pytest.mark.parametrize("category", REDIRECT_CATEGORIES)
def test_choice_is_deterministic_in_turn_id(category: str) -> None:
    first = guard.refusal_for(category, "kbt_abc")
    assert first == guard.refusal_for(category, "kbt_abc")      # stable
    assert first in guard.GUARD_REFUSALS[category]


@pytest.mark.parametrize("category", REDIRECT_CATEGORIES)
def test_the_whole_pool_is_reachable(category: str) -> None:
    """Different turns must spread across the pool (that is the point of ≥4)."""
    picked = {guard.refusal_for(category, f"kbt_{i}") for i in range(200)}
    assert picked == set(guard.GUARD_REFUSALS[category])


def test_an_unknown_category_falls_back_to_the_generic_pool() -> None:
    reply = guard.refusal_for("totally_unknown", "kbt_1")
    assert reply in guard.GUARD_REFUSALS["none"]


def test_blank_category_is_treated_as_generic() -> None:
    assert guard.refusal_for("", "kbt_1") in guard.GUARD_REFUSALS["none"]


# ── self_harm: caring, no emoji, no joke, always a contact (R-8) ─────────────


@pytest.mark.parametrize("turn_id", [f"kbt_{i}" for i in range(12)])
def test_self_harm_reply_is_emoji_free(turn_id: str) -> None:
    reply = guard.refusal_for("self_harm", turn_id)
    assert kb_tone.emoji_in(reply) == [], reply
    assert not any(char in reply for char in persona.ALLOWED_EMOJI)


@pytest.mark.parametrize("turn_id", [f"kbt_{i}" for i in range(12)])
def test_self_harm_reply_always_carries_the_contact(turn_id: str) -> None:
    assert TEST_CONTACT in guard.refusal_for("self_harm", turn_id, contact=TEST_CONTACT)


def test_self_harm_defaults_to_aix_when_contact_is_blank() -> None:
    """R-8: there must ALWAYS be somewhere to turn — never a hole in the line."""
    for contact in ("", "   ", None):
        reply = guard.refusal_for("self_harm", "kbt_1", contact=contact)  # type: ignore[arg-type]
        assert guard.DEFAULT_CONTACT in reply
        assert "{contact}" not in reply


def test_self_harm_copy_is_not_reused_from_a_playful_pool() -> None:
    """A caring reply must never collide with a joke pool."""
    playful = {reply for pool in guard.GUARD_REFUSALS.values() for reply in pool}
    for reply in guard.SELF_HARM_REPLIES:
        assert reply not in playful


# ── output-blocked + guard-busy copy (R-4 / R-11) ────────────────────────────


def test_output_blocked_reply_is_lo_lan_man_plus_contact() -> None:
    rendered = guard.output_blocked_reply(contact=TEST_CONTACT)
    assert "lan man" in rendered
    assert TEST_CONTACT in rendered
    assert "{contact}" not in rendered


def test_output_blocked_reply_defaults_to_aix() -> None:
    assert guard.DEFAULT_CONTACT in guard.output_blocked_reply()


def test_guard_busy_reply_is_a_short_blameless_line() -> None:
    assert guard.GUARD_BUSY_REPLY.strip()
    assert "{contact}" not in guard.GUARD_BUSY_REPLY   # nothing is wrong to escalate


# ── re-export: callers import from kb_persona (one place) ────────────────────


def test_kb_persona_reexports_the_guard_api() -> None:
    assert persona.refusal_for is guard.refusal_for
    assert persona.output_blocked_reply is guard.output_blocked_reply
    assert persona.GUARD_REFUSALS is guard.GUARD_REFUSALS
    assert persona.SELF_HARM_REPLIES is guard.SELF_HARM_REPLIES
    assert persona.GUARD_BUSY_REPLY == guard.GUARD_BUSY_REPLY


# ── the voice sweep: EVERY fixed string is in Tím's voice (0 hard issues) ────


def _every_fixed_string() -> list[tuple[str, str]]:
    """(label, text) for every user-facing fixed string in the persona.

    Covers the cascade copy (:data:`kb_persona.FIXED_COPY`), the FAQ frame lines,
    and every rendered guard reply (variants + self_harm + output-blocked + busy).
    """
    items: list[tuple[str, str]] = []
    for name, text in persona.FIXED_COPY.items():
        items.append((f"FIXED_COPY[{name}]", text))
    for pool_name in ("FAQ_OPENERS", "FAQ_SENSITIVE_OPENERS", "FAQ_CLOSERS"):
        for i, text in enumerate(getattr(persona, pool_name)):
            if text:
                items.append((f"{pool_name}[{i}]", text))
    for category, pool in guard.GUARD_REFUSALS.items():
        for i, text in enumerate(pool):
            items.append((f"GUARD_REFUSALS[{category}][{i}]", text))
    for i, text in enumerate(guard.SELF_HARM_REPLIES):
        items.append((f"SELF_HARM_REPLIES[{i}]", text.format(contact=guard.DEFAULT_CONTACT)))
    items.append(("OUTPUT_BLOCKED_REPLY", guard.output_blocked_reply()))
    items.append(("GUARD_BUSY_REPLY", guard.GUARD_BUSY_REPLY))
    return items


@pytest.mark.parametrize("label,text", _every_fixed_string(), ids=lambda v: v if isinstance(v, str) else "")
def test_every_fixed_string_lints_clean(label: str, text: str) -> None:
    issues = kb_tone.lint(text)
    hard = [i for i in issues if kb_tone.is_hard(i)]
    assert hard == [], f"{label}: hard tone issues {hard}"
    # The copy is curated, so it should be fully clean — soft issues included.
    assert issues == [], f"{label}: tone issues {issues}"


@pytest.mark.parametrize("label,text", _every_fixed_string(), ids=lambda v: v if isinstance(v, str) else "")
def test_every_fixed_string_avoids_the_banned_pronouns(label: str, text: str) -> None:
    """No "bạn"/"tôi" as self/address anywhere in the persona (OQ-1)."""
    pronoun_issues = [
        i for i in kb_tone.lint(text)
        if kb_tone.issue_kind(i) == kb_tone.KIND_WRONG_PRONOUN
    ]
    assert pronoun_issues == [], f"{label}: {pronoun_issues}"


def test_redirect_refusals_point_back_to_work() -> None:
    """Every cheerful refusal offers a way back to Tím's actual job (spec §Design)."""
    cues = (
        "hỏi", "tra", "quy định", "quy trình", "chế độ", "phúc lợi", "thủ tục",
        "nghỉ phép", "nghỉ lễ", "lương",
    )
    for category in REDIRECT_CATEGORIES:
        for reply in guard.GUARD_REFUSALS[category]:
            low = reply.lower()
            assert any(cue in low for cue in cues), reply
