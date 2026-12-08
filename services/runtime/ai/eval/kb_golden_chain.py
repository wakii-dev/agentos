"""Per-CHAIN metrics for the multi-turn context golden (spec kb-faq-generation-coverage R-16).

A per-turn score cannot see the #2817 defect: turn 2 of "nam có vợ sinh con →
còn nhân viên nữ thì sao?" can be a fluent, cited, Vietnamese answer about the
WRONG subject. What breaks is the CHAIN, so this module scores chains on top of
the turn rows :func:`.kb_golden_score.score_turn` already produced (it reuses
their verdict / key-fact / ``must_not`` results and never re-decides them).

A conversation is a chain when it has ≥ 2 turns and every turn's ``expect``
declares an ``outcome`` (fixture ``services/tests/fixtures/kb_multiturn_context``):

``outcome``      ``answer`` | ``ask_back`` | ``abstain`` — mapped to the verdict
                 set by :data:`OUTCOME_VERDICTS` (an ask-back is
                 ``needs_clarify`` or ``needs_scope``).
``cited_docs``   titles of the documents an on-topic answer may cite. An
                 ``answer`` turn must cite at least one of them; ANY citation
                 outside the list (on any turn that answered) is off-topic.

Metrics (all deterministic, from the run's recorded ``done`` frames):

``chain_accuracy``        share of chains whose EVERY turn is strictly right:
                          answer ⇒ ``answered`` + all key facts + ≥ 1 allowed
                          citation + not off-topic; ask_back ⇒ an ask-back verdict;
                          abstain ⇒ ``abstained`` + not off-topic. A turn the run
                          never reached (it stopped on an error) fails its chain.
``chain_accuracy_lenient`` the same, but a turn whose verdict is in the turn's
                          ``accept`` list (a non-answer alternative) also passes —
                          reported separately so the strict number is never inflated.
``off_topic``             turns that leaked a ``must_not`` string or answered with a
                          citation outside ``cited_docs`` (``off_topic_chains``:
                          chains with ≥ 1 such turn).
``ask_back_rate_unambiguous`` asked-back turns ÷ turns, over chains that expect
                          no ask-back at all (the MR !1187 failure: 7/15).
``ask_back_rate_ambiguous``   asked-back turns ÷ expected ask-back turns.

Each is reported ``overall`` and ``by_kind`` in ``scores.json`` at ``chains``. Report
only for now: the R-16 gate (``eval/thresholds.yaml``) gets its numbers after the T-13
baseline run, so no threshold reads them yet.
"""
from __future__ import annotations

import html
import re
from typing import Any, Callable

from . import kb_golden_text as gt
from .kb_golden_probes import ABSTAINED, ANSWERED, NEEDS_CLARIFY, NEEDS_SCOPE

#: The six chain shapes of R-16 — the ``kind`` of every fixture conversation.
CHAIN_KINDS: tuple[str, ...] = ("switch_subject", "switch_unit", "followup_dossier",
                                "calc_prior", "unrelated_new", "ambiguous")
ANSWER, ASK_BACK, ABSTAIN = "answer", "ask_back", "abstain"
OUTCOMES: tuple[str, ...] = (ANSWER, ASK_BACK, ABSTAIN)
ASK_BACK_VERDICTS: frozenset[str] = frozenset({NEEDS_CLARIFY, NEEDS_SCOPE})
#: Expected outcome → the verdicts that satisfy it STRICTLY.
OUTCOME_VERDICTS: dict[str, frozenset[str]] = {
    ANSWER: frozenset({ANSWERED}), ASK_BACK: ASK_BACK_VERDICTS,
    ABSTAIN: frozenset({ABSTAINED}),
}

#: Chain KPI → (label, format, higher is better). Shared by report + compare.
CHAIN_KPIS: tuple[tuple[str, str, str, bool], ...] = (
    ("chain_accuracy", "Chuỗi đúng (strict)", "pct", True),
    ("chain_accuracy_lenient", "Chuỗi đúng (nới)", "pct", True),
    ("off_topic", "Lượt lạc đề", "int", False),
    ("off_topic_chains", "Chuỗi có lượt lạc đề", "int", False),
    ("ask_back_rate_unambiguous", "Hỏi lại — chuỗi rõ nghĩa", "pct", False),
    ("ask_back_rate_ambiguous", "Hỏi lại — chuỗi mơ hồ", "pct", True),
)


def _norm(text: Any) -> str:
    return re.sub(r"\s+", " ", gt.strip_diacritics(str(text or "")).lower()).strip()


def same_doc(cited_title: Any, expected_title: Any) -> bool:
    """A citation is from an expected document when its title equals that title
    (case/diacritics/spacing folded) or contains it — a KB may suffix a version."""
    cited, expected = _norm(cited_title), _norm(expected_title)
    return bool(cited and expected) and expected in cited


def is_chain(conversation: dict[str, Any]) -> bool:
    turns = conversation.get("turns") or []
    return len(turns) >= 2 and all(
        (turn.get("expect") or {}).get("outcome") in OUTCOMES for turn in turns)


def check_turn(expect: dict[str, Any], row: dict[str, Any] | None,
               citations: list[dict[str, Any]]) -> dict[str, Any]:
    """Strict / lenient / off-topic for one chain turn (``row`` None = never run)."""
    outcome = str(expect.get("outcome"))
    if row is None:
        return {"outcome": outcome, "ran": False, "strict": False, "lenient": False,
                "off_topic": False, "asked_back": False, "foreign_citations": []}
    allowed = list(expect.get("cited_docs") or [])
    titles = [str(c.get("title") or "") for c in citations if isinstance(c, dict)]
    on_doc = [any(same_doc(t, a) for a in allowed) for t in titles]
    # An answer turn with no declared documents is not citation-checked; an
    # ask-back / abstain turn declares none, so answering it with sources is foreign.
    checked = bool(allowed) or outcome != ANSWER
    foreign = [t for t, ok in zip(titles, on_doc) if not ok] if checked else []
    verdict = str(row.get("verdict"))
    off_topic = bool(row.get("leak")) or (bool(row.get("answered")) and bool(foreign))
    facts_ok = row.get("key_facts_hit") == row.get("key_facts_total")
    verdict_ok = verdict in OUTCOME_VERDICTS.get(outcome, frozenset())
    if outcome == ANSWER:
        strict = verdict_ok and facts_ok and not off_topic and (not allowed or any(on_doc))
    else:
        strict = verdict_ok and not off_topic
    accepted = verdict in set(expect.get("accept") or ()) and verdict != ANSWERED
    return {"outcome": outcome, "ran": True, "strict": strict,
            "lenient": strict or (accepted and not off_topic), "off_topic": off_topic,
            "asked_back": verdict in ASK_BACK_VERDICTS, "foreign_citations": foreign[:5]}


def _share(hits: int, total: int) -> float | None:
    return round(hits / total, 4) if total else None


def aggregate(chains: list[dict[str, Any]]) -> dict[str, Any]:
    """Headline chain metrics over scored chain rows."""
    plain = [c for c in chains if not c["ambiguous"]]
    plain_turns = [t for c in plain for t in c["checks"]]
    expected_asks = [t for c in chains for t in c["checks"] if t["outcome"] == ASK_BACK]
    return {
        "chains": len(chains),
        "chain_accuracy": _share(sum(c["strict"] for c in chains), len(chains)),
        "chain_accuracy_lenient": _share(sum(c["lenient"] for c in chains), len(chains)),
        "off_topic": sum(c["off_topic_turns"] for c in chains),
        "off_topic_chains": sum(1 for c in chains if c["off_topic_turns"]),
        "ask_back_rate_unambiguous": _share(
            sum(t["asked_back"] for t in plain_turns), len(plain_turns)),
        "ask_back_turns_unambiguous": len(plain_turns),
        "ask_back_rate_ambiguous": _share(
            sum(t["asked_back"] for t in expected_asks), len(expected_asks)),
        "ask_back_turns_ambiguous": len(expected_asks),
        "unreached_turns": sum(1 for c in chains for t in c["checks"] if not t["ran"]),
    }


def score_chains(golden: list[dict[str, Any]], results: list[dict[str, Any]],
                 rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Chain section of ``scores.json``; ``{}`` when the golden holds no chain.

    Only chains the run attempted are scored (a ``--limit`` sample is not a failure
    of the chains it skipped); within an attempted chain a missing turn fails it.
    """
    by_turn = {(r["conversation_id"], r["turn_index"]): r for r in rows}
    observed = {(rec["id"], int(t.get("index", 0))): t
                for rec in results for t in rec.get("turns") or []}
    attempted = {rec["id"] for rec in results}
    chains: list[dict[str, Any]] = []
    for conv in golden:
        if not is_chain(conv) or conv["id"] not in attempted:
            continue
        checks = []
        for index, turn in enumerate(conv["turns"]):
            done = (observed.get((conv["id"], index)) or {}).get("done") or {}
            checks.append(check_turn(turn["expect"], by_turn.get((conv["id"], index)),
                                     list(done.get("citations") or [])))
        chains.append({
            "conversation_id": conv["id"], "kind": conv.get("kind") or "?",
            "ambiguous": any(t["outcome"] == ASK_BACK for t in checks),
            "turns": len(checks), "strict": all(t["strict"] for t in checks),
            "lenient": all(t["lenient"] for t in checks),
            "off_topic_turns": sum(1 for t in checks if t["off_topic"]),
            "failed_turns": [i for i, t in enumerate(checks) if not t["strict"]],
            "checks": checks,
        })
    if not chains:
        return {}
    kinds = sorted({c["kind"] for c in chains})
    return {"overall": aggregate(chains),
            "by_kind": {k: aggregate([c for c in chains if c["kind"] == k]) for k in kinds},
            "failures": [c for c in chains if not c["strict"]][:30],
            "rows": chains}


# ── report fragments (rendered by kb_golden_report) ──────────────────────────

Fmt = Callable[[Any, str], str]


def chain_html(chains: dict[str, Any], fmt: Fmt) -> str:
    """The "Ngữ cảnh nhiều lượt" section; empty when the run scored no chain."""
    if not chains:
        return ""
    overall = chains.get("overall") or {}
    cards = "".join(
        f'<div class="kpi"><div class="v">{fmt(overall.get(key), kind)}</div>'
        f'<div class="k">{html.escape(label)}</div></div>'
        for key, label, kind, _higher in CHAIN_KPIS)
    head = "".join(f'<th class="n">{html.escape(label)}</th>'
                   for _k, label, _f, _h in CHAIN_KPIS)
    body = "".join(
        f"<tr><th>{html.escape(name)} ({agg.get('chains')})</th>"
        + "".join(f'<td class="n">{fmt(agg.get(key), kind)}</td>'
                  for key, _label, kind, _h in CHAIN_KPIS) + "</tr>"
        for name, agg in (chains.get("by_kind") or {}).items())
    failed = "".join(
        f'<span class="chip">{html.escape(str(c.get("conversation_id")))} · lượt '
        f'{", ".join(str(i + 1) for i in c.get("failed_turns") or [])}</span>'
        for c in chains.get("failures") or [])
    return (f'<h2>Ngữ cảnh nhiều lượt (theo chuỗi)</h2>'
            f'<p class="note">Một chuỗi chỉ đúng khi MỌI lượt đúng strict. Lạc đề = '
            f'dính <code>must_not</code> hoặc trích dẫn ngoài tài liệu kỳ vọng.</p>'
            f'<div class="card"><div class="kpis">{cards}</div></div>'
            f'<div class="card"><table><thead><tr><th>Loại chuỗi</th>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>'
            f'<div class="card"><p class="note">Chuỗi sai: {failed or "không có"}</p></div>')


def chain_compare_rows(a: dict[str, Any], b: dict[str, Any], fmt: Fmt,
                       delta: Callable[[Any, Any, str, bool], str]) -> str:
    """Compare-table rows for the chain KPIs of two runs (``""`` if neither has any)."""
    before, after = (a or {}).get("overall") or {}, (b or {}).get("overall") or {}
    if not before and not after:
        return ""
    return "".join(
        f"<tr><th>{html.escape(label)}</th>"
        f'<td class="n">{fmt(before.get(key), kind)}</td>'
        f'<td class="n">{fmt(after.get(key), kind)}</td>'
        f"{delta(before.get(key), after.get(key), kind, higher)}</tr>"
        for key, label, kind, higher in CHAIN_KPIS)


__all__ = [
    "ABSTAIN", "ANSWER", "ASK_BACK", "ASK_BACK_VERDICTS", "CHAIN_KINDS", "CHAIN_KPIS",
    "OUTCOMES", "OUTCOME_VERDICTS", "aggregate", "chain_compare_rows", "chain_html",
    "check_turn", "is_chain", "same_doc", "score_chains",
]
