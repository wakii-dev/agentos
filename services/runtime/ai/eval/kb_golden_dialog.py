"""Dialog-level deterministic checks for a KB golden run (G1–G3, G5 measurement).

The seven checks in :mod:`.kb_golden_score` grade **one turn in isolation**: was
the verdict right, are the figures there, is there a citation. A reply can pass
every one of them and still make the chat feel robotic, because the defect lives
*between* turns or *inside the frame* rather than in the facts:

* the same canned opener on every answer, twice in a row (G1);
* an empathy opener on "làm sao xin nghỉ việc", which is a procedure (G2);
* a verbatim FAQ body that still carries its sheet artefacts — ``TRẢ LỜI:``,
  ``Chào Anh/Chị!``, ``Bạn …``, plus a second "Tím xin trả lời anh chị …:"
  lead-in (G3).

Everything here is a **pure function of the conversation's own replies** — no
model, no clock, no network — so the numbers are reproducible and free, like the
rest of the scorer (``.kiro/steering/rules.md`` §7).

Three deliberate design choices:

**The voice rules are not re-implemented.** Whether a line is a curated frame
line comes from :data:`kb_persona.PERSONA_FRAME_LINES`, whether the body is in
the wrong voice comes from :func:`kb_tone.lint`, and whether the body opens with
a greeting comes from :func:`faq_clean_rules.salutation_span` — the modules that
*own* those rules. The first two arrive through :class:`PersonaVoice` (lazily
imported, degrading to ``available=False``) so this module stays importable and
unit-testable while the persona is being edited, and so a test can inject its
own closed set.

**A new canned opener must still be caught.** Membership in the curated set alone
would go blind the moment someone adds a fifth opener, so :func:`frame_kind` has
a second, generic leg: a short first line that ends with ``:``, states no figure
and carries no citation marker, in front of a real body, is a frame whoever wrote
it. The two legs are reported separately (``frame_curated`` /
``frame_heuristic``) because the heuristic leg can also catch a genuine list
lead-in — a known and visible false-positive mode, not a hidden one. That is
also why only the curated leg is *gated*.

**A gate must measure the policy, not the corpus.** The approved frame policy is
"greet ONCE per conversation, never repeat a frame line", so the gate counts
*conversations that greeted twice* and *openers reused inside a conversation* —
see :data:`MAX_MULTIPLE_OPENER_CONVERSATIONS` for the run-wide ratio it replaced.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

# Re-exported: the pattern data and pure classifiers live in the rules module (the
# 500-LOC split, §6.2), but ``dlg.frame_kind`` / ``dlg.paragraphs`` /
# ``dlg.is_procedural`` / ``dlg.ARTEFACT_LABELS`` remain this module's public API for
# the scorer, the report and the tests — the split must not become a second surface.
from .kb_golden_dialog_rules import (
    ARTEFACT_LABELS, CURATED_BODY_TIERS, MAX_FRAME_WORDS,
    PROCEDURAL_MARKERS, body_lint, frame_kind, is_procedural, meta_lead_in,
    paragraphs, repeat_counts, salutation_artefact, scan_head, states_fact,
)

# ── thresholds (data — the gate reads these, nothing is hardcoded below) ─────

#: An opener/closer repeated on two consecutive answered replies. ZERO tolerated:
#: it is the single loudest "I am a bot" signal, and it is free to avoid (pick a
#: different line, or none).
MAX_BACK_TO_BACK = 0

#: Conversations allowed to carry MORE THAN ONE persona opener. ZERO: the approved
#: frame policy is "greet ONCE per conversation, never repeat a frame line", so the
#: defect is a second greeting inside the same chat — nothing else.
#:
#: This replaces an aggregate ``frame_rate ≤ 0.35`` gate that **failed by
#: construction**: ``frame_rate`` is openers ÷ answered replies across the whole
#: run, so a corpus averaging 2.4 answers per conversation scores ≈ 0.44 even when
#: every conversation greets exactly once (post-fix: 148 curated openers over 148
#: conversations with answers — perfect compliance, gate red). A per-conversation
#: ceiling measures the policy; a run-wide ratio measured turn-length distribution.
MAX_MULTIPLE_OPENER_CONVERSATIONS = 0

#: Share of answered replies whose opener also appears on another reply of the SAME
#: conversation. ZERO: the second half of the policy. Unlike the count above it
#: spans both frame legs, so a canned opener nobody added to the closed set is
#: still caught the moment it is reused.
MAX_REPEATED_OPENER_SHARE = 0.0

#: Hard tone issues (wrong self/other-reference, officialese, slang, English-only)
#: found INSIDE the answer body. Reported, NOT gated since OQ-7 — see
#: :data:`MAX_BODY_VOICE_HARD_EXCL_THIRD_PERSON`, the gate that replaced it.
MAX_BODY_VOICE_HARD = 0

#: Hard tone issues in the body that are NOT a third-person read of the address
#: word (``kb_tone.is_third_person``). Zero: a wrong self-reference ("chúng tôi")
#: or a real "bạn …" is a voice defect, and the body is what the employee reads.
#: The OQ-7 split, approved by B 2026-10-19. ``body_voice_hard`` counted sentences
#: ABOUT a third person ("bạn ấy đã nộp"), which :mod:`kb_address` refuses to
#: rewrite because that changes WHO the sentence is about (TD-0507); that leg is
#: now informational (``wrong_pronoun_third_person``). Real self-reference pronouns
#: keep threshold 0: the carve-out reads ``kb_tone.PRONOUN_NOT_ADDRESS``, which has
#: no shape for ``tôi`` / ``quý khách``, so they can never be excused by it.
#:
#: OQ-21 (B 2026-10-20) took one more leg out: a body the product serves VERBATIM
#: (:data:`CURATED_BODY_TIERS`) is source content, counted in
#: ``body_voice_curated`` instead. A composed (T2) body keeps threshold 0.
MAX_BODY_VOICE_HARD_EXCL_THIRD_PERSON = 0

#: Q&A-sheet artefacts at the start of the body — a ``TRẢ LỜI:``-style label, a
#: ``Chào Anh/Chị!`` greeting, or a "xin trả lời anh chị …:" meta lead-in. Zero:
#: they are pure formatting debris from the source workbook, never content.
MAX_ARTEFACT_LABELS = 0

#: ``metric → (limit, comparison)``. ``"<="`` reads "observed must be ≤ limit".
#: Only what the approved policy requires; a merely informative metric
#: (``frame_rate``, ``lead_in_generic``, ``frame_heuristic``, ``misplaced_empathy``,
#: and since OQ-7 ``body_voice_hard`` / ``wrong_pronoun_third_person``) is reported
#: and deliberately absent, so no report colours a number against a limit nobody
#: agreed to.
THRESHOLDS: dict[str, tuple[float, str]] = {
    "conversations_with_multiple_openers": (MAX_MULTIPLE_OPENER_CONVERSATIONS, "<="),
    "repeated_opener_share": (MAX_REPEATED_OPENER_SHARE, "<="),
    "back_to_back": (MAX_BACK_TO_BACK, "<="),
    "body_voice_hard_excl_third_person": (
        MAX_BODY_VOICE_HARD_EXCL_THIRD_PERSON, "<="),
    "artefact_labels": (MAX_ARTEFACT_LABELS, "<="),
}

# ── frame detection ─────────────────────────────────────────────────────────

FLAG_BACK_TO_BACK_OPENER = "back_to_back_opener"
FLAG_BACK_TO_BACK_CLOSER = "back_to_back_closer"
FLAG_ARTEFACT_LABEL = "artefact_label"
FLAG_SALUTATION = "salutation"
FLAG_LEAD_IN_META = "lead_in_meta"
FLAG_BODY_VOICE = "body_voice"
FLAG_MISPLACED_EMPATHY = "misplaced_empathy"

#: Examples kept per conversation for the report — bounded so ``scores.json``
#: stays a report, not a transcript dump.
MAX_EXAMPLES = 6


@dataclass(frozen=True)
class PersonaVoice:
    """The voice rules, borrowed from the modules that own them.

    ``available=False`` (persona/tone not importable) degrades to the heuristic
    frame leg and no body lint — reported, never silently treated as clean.
    """

    frame_lines: frozenset[str] = frozenset()
    sensitive_openers: frozenset[str] = frozenset()
    lint: Callable[[str], Sequence[str]] | None = None
    is_hard: Callable[[str], bool] | None = None
    issue_kind: Callable[[str], str] | None = None
    #: ``kb_tone.is_third_person``; absent ⇒ nothing is excused (fail-loud).
    third_person: Callable[[str, str], bool] | None = None
    available: bool = False
    reason: str = "unavailable"

    def hard_issues(self, text: str) -> list[str]:
        """Hard tone issues in ``text`` (``[]`` when the lint is unavailable)."""
        if not self.lint or not self.is_hard or not (text or "").strip():
            return []
        return [issue for issue in self.lint(text) if self.is_hard(issue)]

    def third_person_in(self, issues: Sequence[str], text: str) -> tuple[str, ...]:
        """The subset of ``issues`` that only read as a third person in ``text``."""
        if not self.third_person:
            return ()
        return tuple(issue for issue in issues if self.third_person(issue, text))

    def kind_of(self, issue: str) -> str:
        return self.issue_kind(issue) if self.issue_kind else issue


def default_voice() -> PersonaVoice:
    """:class:`PersonaVoice` from the live persona + tone modules.

    Imported here rather than at module import time: the persona is edited
    concurrently with this eval, and a scorer that cannot be imported is worse
    than one that reports its own degraded backend.
    """
    try:
        from services.runtime.ai import kb_persona, kb_tone
    except ImportError as exc:  # pragma: no cover - exercised by the fallback test
        return PersonaVoice(reason=f"unavailable: {type(exc).__name__}: {exc}")
    return PersonaVoice(
        frame_lines=frozenset(kb_persona.PERSONA_FRAME_LINES),
        sensitive_openers=frozenset(
            line.strip() for line in kb_persona.FAQ_SENSITIVE_OPENERS if line.strip()),
        lint=kb_tone.lint, is_hard=kb_tone.is_hard, issue_kind=kb_tone.issue_kind,
        third_person=kb_tone.is_third_person,
        available=True, reason="kb_persona + kb_tone")


# ── one reply ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class DialogTurn:
    """One observed turn, reduced to what a dialog check needs.

    ``expected_intent`` is the probe's optional ``expect.intent`` — a tuple of
    ACCEPTABLE intent labels (empty ⇒ not checked), because "informational, not
    an action" is a set of labels rather than one.

    ``tier`` is the answer tier the run recorded for this reply. It is here for
    one reason: a body served VERBATIM from curated content is not the dialog's
    voice (:data:`CURATED_BODY_TIERS`). Empty ⇒ unknown ⇒ nothing is waived.
    """

    index: int
    question: str
    reply: str
    answered: bool
    intent: str = ""
    expected_intent: tuple[str, ...] = ()
    tier: str = ""

    @property
    def intent_ok(self) -> bool:
        return not self.expected_intent or self.intent in self.expected_intent


@dataclass(frozen=True)
class ReplyShape:
    """Frame/body split of one reply plus every finding inside it."""

    opener: str = ""
    opener_kind: str = ""
    closer: str = ""
    body: str = ""
    artefact_line: str = ""
    artefact_labels: int = 0
    salutation: int = 0
    lead_in_meta: int = 0
    lead_in_generic: int = 0
    body_voice: tuple[str, ...] = ()
    #: The subset of :attr:`body_voice` that only reads as a third person, kept as
    #: its own field so the gated count is a subtraction, never a re-lint.
    body_voice_third_person: tuple[str, ...] = ()
    #: Findings on a body the product serves VERBATIM (:data:`CURATED_BODY_TIERS`):
    #: NOT in :attr:`body_voice` at all, because they are a defect of the source
    #: content, not of the dialog (OQ-21). Published so the waiver is countable.
    body_voice_curated: tuple[str, ...] = ()
    misplaced_empathy: bool = False

    @property
    def framed(self) -> bool:
        return bool(self.opener_kind)

    @property
    def body_voice_hard_excl_third_person(self) -> int:
        """What the gate counts (OQ-7): hard body issues minus third-person reads."""
        return len(self.body_voice) - len(self.body_voice_third_person)
    @property
    def artefacts(self) -> int:
        """Debris at the head of the body — what :data:`MAX_ARTEFACT_LABELS` gates."""
        return self.artefact_labels + self.salutation + self.lead_in_meta


def shape_reply(turn: DialogTurn, voice: PersonaVoice, *,
                procedural: Callable[[str], bool] = is_procedural) -> ReplyShape:
    """Split one reply into frame + body and run every in-reply check."""
    blocks = paragraphs(turn.reply)
    if not blocks:
        return ReplyShape()
    opener_kind = frame_kind(blocks[0], frame_lines=voice.frame_lines,
                             has_body=len(blocks) > 1)
    opener = blocks[0] if opener_kind else ""
    rest = blocks[1:] if opener_kind else blocks
    closer = ""
    if rest and frame_kind(rest[-1], frame_lines=voice.frame_lines,
                           has_body=True) == "curated":
        closer = rest[-1]
        rest = rest[:-1]
    body = "\n\n".join(rest)
    # What the employee reads, with persona chrome (a CURATED opener/closer) taken
    # off — a heuristic frame is only a guess, so it stays in the window and the
    # head walk judges it like any other line.
    answer_blocks = blocks[1:] if opener_kind == "curated" else list(blocks)
    if closer and answer_blocks and answer_blocks[-1] == closer:
        answer_blocks = answer_blocks[:-1]
    head = scan_head(answer_blocks)
    # OQ-21: on a curated tier the body IS the published source text (R-32 forbids
    # editing it at serve time), so its voice belongs to publish-time lint, not to
    # the dialog gate. Same vocabulary ``kb_golden_score.score_turn`` reads.
    body_voice, body_curated = body_lint(voice.hard_issues(body), turn.tier)
    return ReplyShape(
        opener=opener, opener_kind=opener_kind, closer=closer, body=body,
        artefact_line=head.line,
        artefact_labels=head.labels,
        salutation=head.salutations,
        lead_in_meta=head.lead_in_meta,
        lead_in_generic=head.lead_in_generic,
        body_voice=body_voice,
        body_voice_third_person=voice.third_person_in(body_voice, body),
        body_voice_curated=body_curated,
        misplaced_empathy=bool(opener and opener in voice.sensitive_openers
                               and procedural(turn.question)),
    )


# ── one conversation ────────────────────────────────────────────────────────


def score_conversation(conversation_id: str, turns: Sequence[DialogTurn], *,
                       voice: PersonaVoice | None = None,
                       procedural: Callable[[str], bool] = is_procedural,
                       **meta: Any) -> dict[str, Any]:
    """Dialog metrics for ONE conversation (field names are the public contract)."""
    voice = voice or default_voice()
    answered = [turn for turn in turns if turn.answered and (turn.reply or "").strip()]
    shapes = [shape_reply(turn, voice, procedural=procedural) for turn in answered]
    repeated_opener, btb_opener = repeat_counts([s.opener for s in shapes])
    repeated_closer, btb_closer = repeat_counts([s.closer for s in shapes])
    issues: list[str] = [issue for shape in shapes for issue in shape.body_voice]
    third_person = [i for shape in shapes for i in shape.body_voice_third_person]
    framed = [s for s in shapes if s.framed]
    checked_intent = [t for t in turns if t.expected_intent]
    row: dict[str, Any] = {
        "conversation_id": conversation_id,
        "turns": len(turns),
        "answered_replies": len(answered),
        "frame_replies": len(framed),
        "frame_rate": _share(len(framed), len(answered)),
        "frame_curated": sum(1 for s in framed if s.opener_kind == "curated"),
        "frame_heuristic": sum(1 for s in framed if s.opener_kind == "heuristic"),
        "closer_replies": sum(1 for s in shapes if s.closer),
        "repeated_opener": repeated_opener,
        "repeated_closer": repeated_closer,
        "repeated_opener_share": _share(repeated_opener, len(answered)),
        "back_to_back_opener": btb_opener,
        "back_to_back_closer": btb_closer,
        "back_to_back": btb_opener + btb_closer,
        "body_voice_hard": len(issues),
        # OQ-7: the GATED count + the leg taken out of it, both published so the
        # split is auditable from the report alone.
        "body_voice_hard_excl_third_person": len(issues) - len(third_person),
        "wrong_pronoun_third_person": len(third_person),
        # OQ-21: findings the gate no longer sees because the body is curated
        # (verbatim) content — informational, and the publish-time lint backlog.
        "body_voice_curated": sum(len(s.body_voice_curated) for s in shapes),
        "body_voice_replies": sum(1 for s in shapes if s.body_voice),
        "body_voice_replies_excl_third_person": sum(
            1 for s in shapes if s.body_voice_hard_excl_third_person),
        "body_voice_kinds": sorted({voice.kind_of(issue) for issue in issues}),
        "artefact_labels": sum(s.artefacts for s in shapes),
        "artefact_label_replies": sum(1 for s in shapes if s.artefact_labels),
        "salutation": sum(s.salutation for s in shapes),
        "lead_in_meta": sum(s.lead_in_meta for s in shapes),
        "lead_in_generic": sum(s.lead_in_generic for s in shapes),
        # The policy metric: how many persona greetings this ONE conversation got.
        # CURATED leg only — that closed set is what the persona owns and what
        # "greet once" is a statement about. 9 of the 11 lines the heuristic leg
        # flagged on the post-fix run were legitimate list lead-ins ("… qua các
        # cách sau nè:"), so gating on it would fail by construction the way
        # ``frame_rate`` did. A genuinely new canned opener is still caught — by
        # ``repeated_opener_share`` and ``back_to_back``, which span both legs.
        "multiple_openers": int(
            sum(1 for s in shapes if s.opener_kind == "curated") > 1),
        "sensitive_opener_replies": sum(
            1 for s in shapes if s.opener and s.opener in voice.sensitive_openers),
        "misplaced_empathy": sum(1 for s in shapes if s.misplaced_empathy),
        "intent_checked": len(checked_intent),
        "intent_mismatch": sum(1 for t in checked_intent if not t.intent_ok),
        "examples": _examples(answered, shapes),
    }
    row.update(meta)
    return row


def _examples(turns: Sequence[DialogTurn],
              shapes: Sequence[ReplyShape]) -> list[dict[str, Any]]:
    """The flagged lines themselves, so a report shows evidence not just counts."""
    out: list[dict[str, Any]] = []
    previous = ReplyShape()
    for turn, shape in zip(turns, shapes):
        flags: list[tuple[str, str]] = []
        if shape.opener and shape.opener == previous.opener:
            flags.append((FLAG_BACK_TO_BACK_OPENER, shape.opener))
        if shape.closer and shape.closer == previous.closer:
            flags.append((FLAG_BACK_TO_BACK_CLOSER, shape.closer))
        if shape.artefact_labels:
            flags.append((FLAG_ARTEFACT_LABEL, shape.artefact_line[:160]))
        if shape.salutation:
            flags.append((FLAG_SALUTATION, shape.artefact_line[:160]))
        if shape.lead_in_meta:
            flags.append((FLAG_LEAD_IN_META, shape.artefact_line[:160]))
        if shape.body_voice:
            flags.append((FLAG_BODY_VOICE, ",".join(shape.body_voice)))
        if shape.misplaced_empathy:
            flags.append((FLAG_MISPLACED_EMPATHY, shape.opener))
        for flag, text in flags:
            out.append({"turn_index": turn.index, "flag": flag,
                        "question": turn.question[:160], "text": text})
        previous = shape
    return out[:MAX_EXAMPLES]


# ── aggregate + gate ────────────────────────────────────────────────────────


def _share(hits: int, total: int) -> float | None:
    return round(hits / total, 4) if total else None


_SUMS = ("turns", "answered_replies", "frame_replies", "frame_curated",
         "frame_heuristic", "closer_replies", "repeated_opener", "repeated_closer",
         "back_to_back_opener", "back_to_back_closer", "back_to_back",
         "body_voice_hard", "body_voice_hard_excl_third_person",
         "wrong_pronoun_third_person", "body_voice_curated", "body_voice_replies",
         "body_voice_replies_excl_third_person", "artefact_labels",
         "artefact_label_replies", "salutation", "lead_in_meta", "lead_in_generic",
         "multiple_openers", "sensitive_opener_replies", "misplaced_empathy",
         "intent_checked", "intent_mismatch")


def aggregate(rows: Sequence[dict[str, Any]], *,
              voice: PersonaVoice | None = None) -> dict[str, Any]:
    """Totals over conversations. Shares are recomputed from the totals, never
    averaged over per-conversation shares (a 1-turn chat must not weigh as much
    as a 15-turn one).

    The gated frame metric is the opposite shape: a COUNT OF CONVERSATIONS
    (``conversations_with_multiple_openers``), because "greet once per
    conversation" is a per-conversation rule that no run-wide ratio can express —
    see :data:`MAX_MULTIPLE_OPENER_CONVERSATIONS`.
    """
    totals = {key: sum(int(row.get(key) or 0) for row in rows) for key in _SUMS}
    answered = totals["answered_replies"]
    out: dict[str, Any] = {
        "conversations": len(rows),
        "conversations_with_answers": sum(1 for row in rows
                                          if row.get("answered_replies")),
        **totals,
        "frame_rate": _share(totals["frame_replies"], answered),
        "repeated_opener_share": _share(totals["repeated_opener"], answered),
        "repeated_closer_share": _share(totals["repeated_closer"], answered),
        "conversations_with_multiple_openers": totals["multiple_openers"],
        "conversations_with_back_to_back": sum(1 for row in rows
                                               if row.get("back_to_back")),
        "conversations_with_artefact": sum(1 for row in rows
                                           if row.get("artefact_labels")),
        "conversations_with_body_voice": sum(
            1 for row in rows if row.get("body_voice_hard")),
        "conversations_with_body_voice_excl_third_person": sum(
            1 for row in rows if row.get("body_voice_hard_excl_third_person")),
        "body_voice_kinds": sorted({kind for row in rows
                                    for kind in (row.get("body_voice_kinds") or [])}),
        "voice_backend": (voice or PersonaVoice()).reason,
        "thresholds": {key: {"limit": limit, "cmp": cmp}
                       for key, (limit, cmp) in THRESHOLDS.items()},
    }
    out["gate"] = gate(out)
    return out


def gate(agg: dict[str, Any]) -> dict[str, Any]:
    """``{"pass": bool, "failures": [...]}`` against :data:`THRESHOLDS`.

    A metric with no data (``None``: no answered reply at all) cannot fail — the
    gate reports what it measured and stays silent about what it did not.
    """
    failures: list[dict[str, Any]] = []
    for key, (limit, _cmp) in THRESHOLDS.items():
        observed = agg.get(key)
        if observed is None:
            continue
        if float(observed) > float(limit):
            failures.append({"metric": key, "observed": observed, "limit": limit})
    return {"pass": not failures, "failures": failures}


def worst_conversations(rows: Sequence[dict[str, Any]],
                        limit: int = 25) -> list[dict[str, Any]]:
    """Most informative dialog failures first (artefacts, then repetition)."""
    def rank(row: dict[str, Any]) -> tuple:
        return (-int(row.get("artefact_labels") or 0),
                -int(row.get("body_voice_hard") or 0),
                -int(row.get("back_to_back") or 0),
                -int(row.get("misplaced_empathy") or 0),
                -float(row.get("frame_rate") or 0.0),
                str(row.get("conversation_id") or ""))
    return sorted(rows, key=rank)[:limit]


__all__ = [
    "ARTEFACT_LABELS", "CURATED_BODY_TIERS", "DialogTurn", "FLAG_ARTEFACT_LABEL",
    "FLAG_BODY_VOICE", "FLAG_BACK_TO_BACK_CLOSER", "FLAG_BACK_TO_BACK_OPENER",
    "FLAG_LEAD_IN_META", "FLAG_MISPLACED_EMPATHY", "FLAG_SALUTATION",
    "MAX_ARTEFACT_LABELS", "MAX_BACK_TO_BACK",
    "MAX_BODY_VOICE_HARD", "MAX_BODY_VOICE_HARD_EXCL_THIRD_PERSON",
    "MAX_FRAME_WORDS", "MAX_MULTIPLE_OPENER_CONVERSATIONS",
    "MAX_REPEATED_OPENER_SHARE", "PROCEDURAL_MARKERS", "PersonaVoice", "ReplyShape",
    "THRESHOLDS", "aggregate", "body_lint", "default_voice", "frame_kind", "gate",
    "is_procedural", "meta_lead_in", "paragraphs", "repeat_counts",
    "salutation_artefact",
    "score_conversation", "shape_reply", "states_fact", "worst_conversations",
]
