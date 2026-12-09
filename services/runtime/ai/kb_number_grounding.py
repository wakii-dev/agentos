"""R-8 — every number in an answer must trace to a citation or to a tool result.

Spec ``kb-harness-wave-3`` R-8 · T-15 · harness component 3 (**Validation**).

Two jobs, and they are the same job:

1. **The number-claim vocabulary.** What counts as a figure in a Vietnamese
   answer, and how two spellings of the same figure compare ("1.500.000" in the
   reply vs "1500000" in the passage). This used to live inside
   :mod:`kb_answer_verify`; it moved here so the verifier (at its 500-LOC budget)
   could grow ``offending`` and so there is ONE definition every reader shares —
   the verifier, the salvage's claim graph and the golden scorer's 8th check.
   Nothing about check 3 was relaxed in the move: :func:`claim_set` is the former
   ``_claim_set`` and :func:`ungrounded_numbers` is the former set difference.
2. **The second legal source of a figure (new in R-8).** Before R-6 there was
   exactly one: an already-cited passage. A COMPUTED figure (a per-diem total) is
   in no passage at all, so the old rule rejected every correct computation — and
   would have made the whole tool path (R-6) unshippable. The tool result of THIS
   turn is therefore admitted as a source, and admitted **narrowly**::

       a value with a row citation          → grounded   (tbl_lookup: a real row)
       a calculator output                  → grounded ONLY IF every NUMERIC
                                              argument of that call is itself
                                              grounded, in plan order

The second rule is the whole point, and it is the one that blocks the R-15 defect
class the spec names ("số lấy từ mức chính sách rồi trình bày như số của người
hỏi"). ``tbl_rate_total`` takes ``rate`` as *input* and cannot look one up, so a
model that invents a rate — or borrows a different row's rate — gets a ``total``
that LOOKS tool-produced. Requiring its arguments to be grounded means a total can
only be the product of figures that are themselves in a cited passage or in an
earlier row lookup of the same plan. The planner's system prompt asks the model to
pass the looked-up rate; this makes it a property the code CHECKS (rules.md §0
invariant 2: reliability from the harness, not from a prompt that asks nicely).

``tbl_date_span`` has no numeric argument (two date strings), so its ``days``
grounds vacuously — the arithmetic is code's, and the day count is derived from
dates the employee stated. The dates themselves are NOT checked against the
question (the verifier is not given the question); that residual gap is TD-0551,
not a silent assumption.

**Nothing here decides ``ok``.** :func:`~kb_answer_verify.verify_answer` stays the
only judge; this module hands it a set difference (spec R-8: "nối vào
kb_answer_verify hiện có, **không** thành pass song song").
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, NamedTuple, Sequence

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: Vietnamese grouped-thousands form (1.500.000) → dotless, so both sides of the
#: comparison normalise to the same token.
_GROUPED_RE = re.compile(r"^\d{1,3}(?:\.\d{3})+$")

#: A list ordinal at line start ("1.", "2)", "**3." in a bold heading) is layout,
#: not a policy figure — counting it as a claim rejected well-cited numbered lists.
_LIST_ORDINAL_RE = re.compile(r"(?m)^(\s*(?:[*_]{1,2})?)\d{1,2}[.)](?=\s)")

#: Result fields of the four R-6 tools that carry a NUMBER. Mirrors
#: :meth:`kb_table_planner.TablePlan.numbers` — pinned equal by
#: ``test_kb_number_grounding.py::test_from_plan_matches_tableplan_numbers``, so the
#: two cannot drift (this module additionally needs the call's ARGUMENTS, which
#: ``numbers()`` drops; merging them is TD-0552).
TOOL_VALUE_FIELDS: tuple[str, ...] = ("value_num", "total", "days")

#: Result fields carrying the value as the source WROTE it ("7.000.000"), which is
#: usually the form the answer repeats. Admitted next to the numeric field of the
#: SAME run — same row, same citation, no extra trust.
TOOL_TEXT_FIELDS: tuple[str, ...] = ("value_text",)

#: The tools that COMPUTE rather than read a row — the only ones allowed to ground a
#: figure from their own arguments. Mirrored as a literal (not imported) so the
#: verifier path stays free of ``jsonschema`` + the tool registry, exactly as
#: ``kb_turn_outcome.INFRA_STAGES`` mirrors ``knowledge.metrics.INFRA_STAGES``; a
#: test pins it equal to ``kb_table_tools.DB_FREE_TOOLS``.
#:
#: The distinction is load-bearing and fail-closed: a DB READ whose row cannot be
#: quoted (:attr:`ToolNumber.from_row` false) grounds NOTHING — its value came from
#: somewhere this reader cannot point at — while a calculator is judged on its
#: inputs. Without the split, a ``tbl_lookup`` result that lost its citation would
#: self-ground on a vacuous "all zero numeric arguments are grounded".
#:
#: ``kb_calc`` (#2835) is a calculator whose inputs are NESTED operands with
#: provenance, so it is judged on those (:mod:`.kb_number_operands`), never on the
#: vacuous "all zero top-level numeric arguments are grounded".
CALCULATOR_TOOLS: tuple[str, ...] = ("tbl_date_span", "tbl_rate_total", "kb_calc")

#: Where the composer finds this turn's tool plan. A plain instance attribute on
#: ``KbTurn``, exactly as ``kb_turn_outcome._INFRA_ATTR`` and
#: ``kb_answer_stages._HISTORY_ATTR`` do it: the field belongs on the dataclass, but
#: ``kb_answer_frames`` sits at its LOC budget. R-31 (ADR-0074) sets it:
#: :func:`kb_table_detect.wire_table_plan` does the one ``setattr`` after the
#: deterministic detector fires, BEFORE the composer verify, so ``from_turn`` reads a
#: real :class:`~kb_table_planner.TablePlan`. A turn whose detector did not fire never
#: sets it, so ``from_turn`` reads ``()`` and R-8 is exactly the old citation rule.
TURN_ATTR = "_kb_table_plan"

#: Why a tool value was NOT admitted — bounded, for the log line only.
REJECT_NO_CITATION = "no_row_citation"
REJECT_UNGROUNDED_ARGUMENT = "ungrounded_argument"

#: ``sentence_index``/``line_index`` of an offence that is NOT located. The reasons
#: that use it are never salvageable (R-7), so an index would be decoration — and a
#: wrong ``0`` would read as "the first sentence".
UNLOCATED = -1


class Offence(NamedTuple):
    """WHERE one verification failure is (R-7 (1)).

    ``sentence_index`` is the sentence's position WITHIN its line, ``line_index``
    the line's among the answer's non-empty lines — the pair addresses a node of
    :func:`kb_verify_salvage.claim_graph`. ``claim`` is the offending figure, or
    the sentence (≤160 chars) for a whole-sentence reason.

    Lives in the CLAIM layer: locating a claim is what this module is about, while
    :func:`~kb_answer_verify.verify_answer` stays the only code that decides which
    located offence is fatal (and :mod:`kb_answer_verify` re-exports the name, so
    its consumers import it from the verifier as before)."""

    sentence_index: int
    line_index: int
    reason: str
    claim: str


#: One walked content sentence: ``(line_index, sentence_index, sentence, cited)``,
#: as :func:`kb_answer_verify.content_sentences` yields it. Taken as an ARGUMENT so
#: this module needs none of the verifier's marker/persona vocabulary — one
#: direction of dependency, no cycle.
Walked = Sequence[tuple[int, int, str, bool]]


def uncited_offences(walked: Walked) -> tuple[Offence, ...]:
    """EVERY uncited content sentence, located (R-7 (1)) — the verifier names only
    the first in ``reason``/``detail``, while the salvage needs all of them."""
    return tuple(Offence(i, line, UNCITED_REASON, s[:160])
                 for line, i, s, cited in walked if not cited)


def claim_offences(walked: Walked, claims: Sequence[str],
                   reason: str) -> tuple[Offence, ...]:
    """Each claim in ``claims``, located at every content sentence that states it.

    A figure stated twice yields TWO offences on purpose: R-7 may prune only when a
    figure localises to exactly ONE sentence, which must be readable off this list
    rather than assumed."""
    wanted = set(claims)
    return tuple(Offence(i, line, reason, token)
                 for line, i, s, _c in walked
                 for token in sorted(wanted & claim_set(s)))


def unlocated_offences(reason: str, items: Sequence[str]) -> tuple[Offence, ...]:
    """Offences of a reason that is never salvageable (R-7): reported, not located."""
    return tuple(Offence(UNLOCATED, UNLOCATED, reason, str(item)[:160])
                 for item in items)


#: ``kb_answer_verify.REASON_UNCITED_SENTENCE`` as a literal — importing it would
#: close a cycle, and a test pins the two equal.
UNCITED_REASON = "uncited_content_sentence"


def normalize_claim(value: Any) -> str:
    """Canonical form of one claim token: drop the ``%``/rank decoration and the
    Vietnamese thousands dots so the two sides compare on the digits."""
    token = str(value or "").strip().lower()
    if token.startswith("top-"):
        token = token[4:]
    token = token.rstrip("%")
    if _GROUPED_RE.match(token):
        token = token.replace(".", "")
    return token


def claim_set(text: str) -> set[str]:
    """Normalised numeric/date claims of ``text`` (the former ``_claim_set``).

    The SAME extractor runs on both sides of every comparison
    (:func:`services.runtime.ai.eval.grounding.extract_atomic_claims`), which is
    what makes "1.500.000" in an answer match "1500000" in a source while "15"
    never matches a source that only says "12".
    """
    from .eval.grounding import extract_atomic_claims

    return {
        normalize_claim(claim.value)
        for claim in extract_atomic_claims(text or "")
        if normalize_claim(claim.value)
    }


def strip_list_ordinals(text: str) -> str:
    """``text`` with line-leading list ordinals removed (layout, not figures)."""
    return _LIST_ORDINAL_RE.sub(r"\1", text or "")


def passage_claim_set(source: str) -> set[str]:
    """Claims a cited PASSAGE grounds; a "3." list item is layout there too (#2835 V)."""
    return claim_set(strip_list_ordinals(source))


def number_token(value: Any) -> str:
    """One numeric tool value as a comparable token.

    ``7000000.0`` → ``"7000000"``: a float whose value is integral must compare
    equal to the "7.000.000" the answer writes, or every grounded total would read
    as fabricated. A genuinely fractional value keeps its decimals.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return ""
    number = float(value)
    return normalize_claim(str(int(number)) if number.is_integer() else repr(number))


@dataclass(frozen=True)
class ToolNumber:
    """One number a tool produced, with everything needed to judge it (R-8).

    ``citation`` is the tool's own row citation (``kb_table_tools._citation``:
    ``table_key`` / ``row_id`` / ``evidence_span``); ``arguments`` is what the model
    filled in for that call, which is what makes a calculator's output checkable.
    """

    tool: str
    field_name: str
    value: Any
    text: str = ""
    citation: Mapping[str, Any] | None = None
    arguments: Mapping[str, Any] = field(default_factory=dict)
    #: ``kb_calc`` only: ``""`` = operands proven + total re-computes, else the
    #: reject reason (:func:`kb_number_operands.calc_verdict`); ``None`` otherwise.
    calc_reject: str | None = None

    @property
    def from_row(self) -> bool:
        """Does this value come from a QUOTABLE table row?

        All three of ``table_key`` / ``row_id`` / ``evidence_span`` must be present:
        a row the grid could not point at is not a source a reader could check, so
        it grounds nothing (fail-closed — the turn refuses instead of showing an
        unquotable figure).
        """
        cite = self.citation if isinstance(self.citation, Mapping) else {}
        return bool(cite.get("table_key")) and cite.get("row_id") is not None \
            and bool(cite.get("evidence_span"))

    def numeric_arguments(self) -> tuple[Any, ...]:
        """The call's top-level NUMERIC arguments, in a stable order.

        Only top level: a nested object (``tbl_date_span.thresholds``) carries
        policy bucket bounds, not a figure the answer presents, and it never
        reaches the result. ``bool`` is excluded (it is not a figure).
        """
        args = self.arguments if isinstance(self.arguments, Mapping) else {}
        return tuple(
            value for _k, value in sorted(args.items())
            if isinstance(value, (int, float)) and not isinstance(value, bool))


def from_plan(plan: Any) -> tuple[ToolNumber, ...]:
    """Read a :class:`kb_table_planner.TablePlan` into :class:`ToolNumber` rows.

    DUCK-TYPED on purpose: the verifier path must not import the planner (which
    pulls in ``jsonschema`` and the tool registry), and the contract it needs is
    three attributes — ``plan.results`` → ``run.tool`` / ``run.arguments`` /
    ``run.result``. Order is preserved because it is EXECUTION order, which is what
    lets a later total be grounded by an earlier lookup and never the reverse.

    #2835: a ``kb_calc`` run is judged here, once, against the plan's own
    ``evidence`` (admitted chunk id → text) and ``asked`` (the un-redacted question)
    plus the quotable lookups executed BEFORE it — read duck-typed like the rest.
    """
    from . import kb_number_operands as operands_mod

    out: list[ToolNumber] = []
    lookups: list[tuple[str, str]] = []
    for run in getattr(plan, "results", ()) or ():
        result = getattr(run, "result", None) or {}
        if not isinstance(result, Mapping):
            continue
        tool = str(getattr(run, "tool", "") or "")
        arguments = getattr(run, "arguments", None) or {}
        reject = None if tool != operands_mod.KB_CALC else operands_mod.display_verdict(
            arguments, result.get("total"), evidence=getattr(plan, "evidence", None) or {},
            question=str(getattr(plan, "asked", "") or ""), lookups=tuple(lookups))
        citation = result.get("citation")
        text = next((str(result.get(f) or "") for f in TOOL_TEXT_FIELDS
                     if result.get(f)), "")
        for name in TOOL_VALUE_FIELDS:
            value = result.get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            number = ToolNumber(
                tool=tool, field_name=name, value=value, text=text,
                citation=citation if isinstance(citation, Mapping) else None,
                arguments=arguments, calc_reject=reject)
            out.append(number)
            if number.from_row:
                lookups.append((number_token(value),
                                str(number.citation.get("evidence_span") or "")))
    return tuple(out)


def from_turn(turn: Any) -> tuple[ToolNumber, ...]:
    """This turn's grounded tool numbers, or ``()`` when it ran no plan.

    One door (:data:`TURN_ATTR`) so the composer, the salvage's re-verify and the
    condition audit's re-verify all read the SAME evidence — a re-verify that saw
    fewer tool numbers than the first pass would refuse an answer the verifier had
    already certified.
    """
    return from_plan(getattr(turn, TURN_ATTR, None))


#: Header of the code-generated calculation block (part 2 of the OQ-24 answer
#: shape). A FIXED string the code emits, never a sentence the model writes — the
#: boundary between the verbatim/cited part (1) and the computed part (2) is
#: structure, not prose (ADR-0074 §Decision 6).
CALC_BLOCK_HEADER = "Phần tính toán (do hệ thống tính từ số liệu đã tra):"

#: Where a calculator input came from, LABELLED by code so the two-part answer says
#: which figure is from the regulation and which the user stated (OQ-24 (b)).
SOURCE_PASSAGE = "từ văn bản"
SOURCE_LOOKUP = "tra từ bảng định mức"
SOURCE_ASKED = "do anh chị nêu"


def calculation_block(
    plan: Any, *, source: str = "", question: str = "",
) -> str | None:
    """The CODE-generated, labelled calculation block for part (2) — or ``None``.

    Built from the :class:`~kb_table_planner.TablePlan` (not the model's prose): for
    each calculator run it renders the tool's own ``formula`` and labels every
    numeric input with where it came from (:data:`SOURCE_PASSAGE` /
    :data:`SOURCE_LOOKUP` / :data:`SOURCE_ASKED`). The boundary is a fixed header
    (:data:`CALC_BLOCK_HEADER`), so part (1) and part (2) are separated by
    STRUCTURE the code owns, never by a model-written lead-in (ADR-0074 §Decision 6,
    alternative A4 rejected).

    Returns ``None`` — degrade to part (1) alone, never mix (B-5) — when the plan
    produced no calculator result, or when ANY calculator input cannot be labelled
    (its source is neither the regulation, an earlier lookup, nor the question). A
    block is emitted only when every figure in it is accounted for, so part (2) can
    never smuggle an ungrounded number past the part-(1) verifier.

    #2835: a ``kb_calc`` run is rendered only when its operands are proven and its
    total re-computes (``calc_reject == ""``), labelled by each operand's PROVEN
    source; a rejected one degrades the whole block exactly like an unlabelled input.
    """
    from . import kb_number_operands as operands_mod

    numbers = from_plan(plan)
    if not numbers:
        return None
    passage_claims = passage_claim_set(source) if source else set()
    question_claims = claim_set(question) if question else set()
    lookup_claims = {t for n in numbers if n.from_row
                     for t in (number_token(n.value),
                               normalize_claim(n.text) if n.text else "") if t}
    lines: list[str] = []
    for number in numbers:
        if number.tool not in CALCULATOR_TOOLS:
            continue
        run_formula = operands_mod.formula_of(plan, number.tool, number.field_name,
                                              number.value)
        if number.tool == operands_mod.KB_CALC:
            if number.calc_reject != "":
                return None
            lines.append(operands_mod.calc_line(run_formula, number.arguments))
            continue
        inputs: list[str] = []
        ok = True
        for token in (number_token(v) for v in number.numeric_arguments()):
            if not token:
                continue
            label = operands_mod.input_source(
                token, passage_claims=passage_claims, lookup_claims=lookup_claims,
                question_claims=question_claims)
            if label is None:
                ok = False
                break
            inputs.append(f"{token} ({label})")
        if not ok:
            # One unlabelled input ⇒ no honest block can be built; degrade to (1).
            return None
        total = number_token(number.value)
        detail = run_formula or (" × ".join(number_token(v)
                                            for v in number.numeric_arguments()))
        # A tool formula already ends "= <total>" — never print the total twice.
        line = (f"• {detail}" if "=" in detail else f"• {detail} = {total}") if detail \
            else f"• {total}"
        if inputs:
            line += "  [" + "; ".join(inputs) + "]"
        lines.append(line)
    if not lines:
        return None
    return CALC_BLOCK_HEADER + "\n" + "\n".join(lines)


def tool_claims(
    tool_numbers: Sequence[ToolNumber], *, passage_claims: set[str],
    question_claims: set[str] | None = None,
) -> set[str]:
    """Claim tokens the TOOLS of this turn ground (R-8 source (a)).

    Walked in plan order, admitting a value when either

    * it carries a quotable row citation (:attr:`ToolNumber.from_row`), or
    * it is a :data:`CALCULATOR_TOOLS` output whose every numeric argument is
      already grounded — by a cited passage, by a value admitted EARLIER in this
      same walk, or by a number the QUESTION itself states.

    The third source is TD-0551 / OQ-24 (B 2026-10-20): a calculator argument the
    USER supplied ("12 ca đêm tổng bao nhiêu" — the shift count is theirs, no
    passage holds it) is a legitimate input, so a total over it grounds. This does
    NOT widen the R-15 class: an invented *rate* that is in no passage, no earlier
    lookup and NOT in the question still fails (``tbl_rate_total`` cannot look a
    rate up), and a plain figure in the answer PROSE is never grounded by the
    question — only a calculator's own arguments are, because the labelled
    calculation block (part 2) is where a user-stated input belongs.

    Everything else grounds nothing: a row read whose citation is missing, and any
    tool this module does not know. A rejected value is logged with its reason; it
    does not raise, because an unverifiable figure is a verification failure of the
    answer (the caller's ``verify_failed`` + the standard refusal), not a crash.
    """
    asked = question_claims or set()
    grounded: set[str] = set()
    for number in tool_numbers or ():
        tokens = {number_token(number.value)} | (
            {normalize_claim(number.text)} if number.text else set())
        tokens = {t for t in tokens if t}
        if not tokens:
            continue
        if number.from_row:
            grounded |= tokens
            continue
        if number.tool == "kb_calc":
            # #2835: proven operands AND a re-computed total, or nothing (fail-closed:
            # a number whose verdict was never computed is ``None`` ⇒ refused).
            if number.calc_reject == "":
                grounded |= tokens
            else:
                logger.info("kb number grounding: %s.%s not admitted (%s)",
                            number.tool, number.field_name, number.calc_reject)
            continue
        if number.tool not in CALCULATOR_TOOLS:
            logger.info("kb number grounding: %s.%s not admitted (%s)",
                        number.tool, number.field_name, REJECT_NO_CITATION)
            continue
        arguments = {number_token(value) for value in number.numeric_arguments()}
        arguments = {t for t in arguments if t}
        missing = arguments - passage_claims - grounded - asked
        if missing:
            logger.info("kb number grounding: %s.%s not admitted (%s: %s)",
                        number.tool, number.field_name, REJECT_UNGROUNDED_ARGUMENT,
                        sorted(missing))
            continue
        grounded |= tokens
    return grounded


def ungrounded_numbers(
    text: str, source: str, *, tool_numbers: Sequence[ToolNumber] = (),
    question: str = "",
) -> tuple[str, ...]:
    """Claim tokens of ``text`` that neither ``source`` nor the tools ground.

    ``text`` is the answer with its citation markers already removed (a marker id
    is numeric — counting it as a figure read every chunk id as a policy number)
    and ``source`` the concatenated text of the CITED passages. ``question`` lets a
    calculator admit a user-stated input (TD-0551/OQ-24); it grounds ONLY a
    calculator argument, never a bare figure in the answer prose. Empty result ⇒
    every number in the answer traces to a legal source.
    """
    claims = claim_set(strip_list_ordinals(text))
    if not claims:
        return ()
    passage_claims = passage_claim_set(source)
    grounded = passage_claims | tool_claims(
        tool_numbers, passage_claims=passage_claims,
        question_claims=claim_set(question) if question else None)
    return tuple(sorted(claims - grounded))


__all__ = [
    "CALCULATOR_TOOLS", "CALC_BLOCK_HEADER", "REJECT_NO_CITATION", "REJECT_UNGROUNDED_ARGUMENT",
    "SOURCE_ASKED", "SOURCE_LOOKUP", "SOURCE_PASSAGE", "TOOL_TEXT_FIELDS", "TOOL_VALUE_FIELDS",
    "TURN_ATTR", "UNCITED_REASON", "UNLOCATED", "Offence", "ToolNumber", "Walked",
    "calculation_block", "claim_offences", "claim_set", "from_plan", "from_turn",
    "normalize_claim", "number_token", "passage_claim_set", "strip_list_ordinals", "tool_claims",
    "uncited_offences", "ungrounded_numbers", "unlocated_offences",
]
