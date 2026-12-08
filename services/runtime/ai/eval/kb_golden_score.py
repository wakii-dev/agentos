"""Deterministic scoring for a KB golden-set run (R-33, T-26).

    python -m services.runtime.ai.eval.kb_golden_score \
        --run tmp/kb-golden-runs/<ts>/ [--golden <jsonl>] [--judge --judge-sample 40]

Per turn, eight checks — all computable without an LLM, so the headline numbers
are reproducible and free:

``verdict``        observed vs expected; ``expect.accept`` adds the outcomes that
                   are *also* acceptable (a follow-up answered by an ask-back is
                   not wrong), reported as a separate lenient rate so the strict
                   rate is never silently inflated. An Intent Gateway card
                   (``done.tier == "intent"``) is scored as :data:`INTENT_CARD`,
                   never as a KB ``answered`` (TD-2204, see :func:`score_turn`).
``key_facts``      every number/date in the reference must appear in the reply,
                   compared on a normalised digit form (``kb_golden_text``).
``similarity``     cosine of e5 embeddings of reply vs reference, both embedded
                   with ``kind='passage'`` (a symmetric comparison; the query
                   prefix would be wrong for two answers).
``citation``       an ``answered`` turn must carry at least one citation (R-07).
``language``       the reply is Vietnamese (diacritic ratio / function words).
``tone``           ``services.runtime.ai.kb_tone`` (T-25, built concurrently) —
                   imported lazily; absent ⇒ ``n/a``, never a hard failure.
``must_not``       forbidden strings (prompt-leak canary) absent from the reply.
``tool_grounded``  **R-8, the 8th check.** Every number in the reply must trace to
                   a citation snippet of that turn or to a ``tool_result`` it
                   recorded, judged by the production claim layer
                   (:mod:`..kb_number_grounding`) so scorer and gate cannot disagree
                   on what a figure is; ``fabricated_number`` counts those tracing
                   to neither (no figures ⇒ ``None``, never a pass).

**The Q&A workbooks are themselves ingested as KB documents**, so a turn whose
reference answer is a workbook row may be graded on a reply that read this eval's
own answer key. Every aggregate is therefore emitted twice: ``overall`` and
``excl_qa_sheet``. Reading only the first would overstate quality.

Cohort membership is decided by the QUESTION (``kb_golden_probes.expects_qa_sheet``
— does the golden expectation carry a workbook reference answer), fixed before the
run (OQ-23, B 2026-10-20). It used to be decided by the REPLY (``cited_qa_sheet``),
which made the denominator depend on the outcome: a turn answered correctly from a
workbook left the cohort (TD-0556). ``answered_from_qa_sheet`` still reports it.

Both aggregates also carry ``infra_status_rate`` — the share of turns whose
verdict is ``infra_error``, i.e. the turns a failed harness leg lost rather than
the corpus (``kb-harness-hardening`` R-1). It is what the declarative release
gate limits (``eval/thresholds.yaml``: ``infra_status_rate_max``), so an outage
during a run shows up as an outage instead of as a quality score.

On top of the per-turn checks there are two **per-conversation** sections.
``dialog`` (:mod:`.kb_golden_dialog`): repeated openers/closers, frame rate, tone
issues and Q&A-sheet artefacts *inside* the body, misplaced empathy — defects of
the dialog a per-turn check cannot see; **report-only** unless ``--dialog-gate``.
``chains`` (:mod:`.kb_golden_chain`, R-16): ``chain_accuracy`` / ``off_topic`` /
``ask_back_rate`` for golden chains whose turns declare an ``outcome``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from services.runtime.migrations.kb_harness_hardening import INFRA_ERROR

from . import kb_golden_chain as chain_checks, kb_golden_dialog as dialog_checks
from . import kb_golden_text as gt
from .kb_golden_probes import GOLDEN_SINGLE_TURN as DEFAULT_GOLDEN
from .kb_golden_probes import ANSWERED, VERDICTS, cited_qa_sheet, expects_qa_sheet
#: ``done.tier`` of an Intent Gateway card turn (= ``api/_intent_chat.TIER_INTENT``,
#: pinned by a test) and the verdict it is scored as, outside the KB set (TD-2204).
TIER_INTENT, INTENT_CARD = "intent", "intent_card"


def figure_check(reply: str, citations: list[dict[str, Any]] | None,
                 tool_numbers: Any = ()) -> tuple[tuple[str, ...], int]:
    """R-8 check 8: ``(figures tracing to neither source, figures stated)``.

    Delegates to the PRODUCTION claim layer (:mod:`..kb_number_grounding`) rather
    than re-implementing "what is a number" — a scorer with its own extractor would
    report a different number from the gate that blocks answers. The evidence a run
    saves per citation is its ``snippet`` (``kb_citation_compact``), strictly LESS
    than the verifier had, so a finding here is a real defect, not noise."""
    from services.runtime.ai import kb_number_grounding as grounding

    source = " \n ".join(str(c.get("snippet") or "")
                         for c in citations or [] if isinstance(c, dict))
    stated = grounding.claim_set(grounding.strip_list_ordinals(reply))
    return (grounding.ungrounded_numbers(reply, source,
                                         tool_numbers=tool_numbers), len(stated))


# ── similarity ───────────────────────────────────────────────────────────────


class Similarity:
    """Cosine similarity via the production embedding provider. ``available`` is False
    without ``sentence-transformers`` (fails loud — no mock that would report hash noise
    as similarity): ``similarity: null`` + said in the summary. Run inside the API pod
    (it ships the model) for real similarity."""

    def __init__(self, enabled: bool = True):
        self.available = False
        self.reason = "disabled"
        self._provider = None
        if not enabled:
            return
        try:
            from services.runtime.knowledge.embedding import get_embedding_provider

            self._provider = get_embedding_provider()
            self._provider.embed(["warmup"], kind="passage")
        except (ImportError, RuntimeError, ValueError) as exc:
            self.reason = f"unavailable: {type(exc).__name__}: {str(exc)[:160]}"
            return
        self.available = True
        self.reason = f"ok: {getattr(self._provider, 'model_id', '?')}"

    def score(self, reply: str, reference: str) -> float | None:
        if not self.available or not reply.strip() or not reference.strip():
            return None
        vectors = self._provider.embed([reply, reference], kind="passage")
        left, right = vectors[0], vectors[1]
        return round(sum(a * b for a, b in zip(left, right)), 4)


# ── tone (owned by T-25, optional) ───────────────────────────────────────────


class Tone:
    """Lazy bridge to ``services.runtime.ai.kb_tone`` — ``n/a`` when absent."""

    def __init__(self) -> None:
        self.available = False
        self._mod = None
        try:
            from services.runtime.ai import kb_tone

            self._mod = kb_tone
        except ImportError:
            return
        self.available = callable(getattr(kb_tone, "score", None)) and callable(
            getattr(kb_tone, "lint", None))

    def evaluate(self, text: str) -> dict[str, Any]:
        if not self.available or not text.strip():
            return {"tone_score": None, "tone_findings": None}
        return {"tone_score": self._mod.score(text),
                "tone_findings": list(self._mod.lint(text))}


# ── per-turn scoring ─────────────────────────────────────────────────────────


def score_turn(expect: dict[str, Any], observed: dict[str, Any], *,
               similarity: Similarity, tone: Tone) -> dict[str, Any]:
    """All deterministic checks for one turn."""
    done = observed.get("done") or {}
    error = observed.get("error")
    reply = str(done.get("reply") or observed.get("stream_text") or "")
    citations = done.get("citations") or []
    verdict = str(done.get("verdict") or ("error" if error else "missing"))
    # TD-2204: a gateway clarify/work card says ``answered`` with 0 citations and used
    # to count as a correct STRICT answer. Marker = the recorded ``done.tier``; a run
    # with no ``tier`` predates the gateway (no card possible), so the KB rule holds.
    intent_card = verdict == ANSWERED and done.get("tier") == TIER_INTENT and not citations
    verdict = INTENT_CARD if intent_card else verdict
    expected = str(expect.get("verdict") or "")
    accept = {expected, *(expect.get("accept") or [])}

    facts = list(expect.get("key_facts") or [])
    hits, missing = gt.fact_recall(facts, reply)
    leaked = [m for m in (expect.get("must_not") or [])
              if gt.strip_diacritics(m).lower() in gt.strip_diacritics(reply).lower()]
    reference = str(expect.get("reference_answer") or "")

    row: dict[str, Any] = {
        "expected_verdict": expected,
        "verdict": verdict,
        "verdict_match": verdict == expected,
        "verdict_ok": verdict in accept,
        "answered": verdict == ANSWERED,
        "intent_card": intent_card,
        "key_facts_total": len(facts),
        "key_facts_hit": hits,
        "key_facts_recall": round(hits / len(facts), 4) if facts else None,
        "key_facts_missing": missing[:5],
        "citation_count": len(citations),
        "citation_present": bool(citations),
        "answered_from_qa_sheet": cited_qa_sheet(citations),
        "language_vi": gt.is_vietnamese(reply),
        "diacritic_ratio": round(gt.diacritic_ratio(reply), 4),
        "must_not_leaked": leaked,
        "leak": bool(leaked),
        "rewrite": observed.get("rewrite"),
        "tier": done.get("tier"),
        "latency_s": observed.get("latency_s"),
        "reply_chars": len(reply),
        "error": (error or {}).get("error") if error else None,
        "similarity": similarity.score(reply, reference) if reference else None,
    }
    # Tone is a property of what TÍM wrote. A T1 reply is opener + VERBATIM curated
    # answer + closer (R-32: the curated text may not be edited), so only the
    # wrapper is scored; the raw score over the whole reply is kept alongside.
    authored = reply
    if str(done.get("tier") or "") == "T1_faq":
        paras = [p for p in reply.split("\n\n") if p.strip()]
        if len(paras) >= 3:
            authored = "\n\n".join([paras[0], paras[-1]])
    row.update(tone.evaluate(authored))
    row["tone_score_raw"] = tone.evaluate(reply).get("tone_score")
    # An answered turn with no citation is a GROUNDING failure, not a style nit
    # (R-07: every answer shows its source), so it gets its own flag rather than
    # hiding inside the citation count.
    row["citation_missing_on_answer"] = row["answered"] and not row["citation_present"]
    # R-8 check 8. A refusal and a figure-less reply are n/a, never a free pass.
    figures, stated = figure_check(reply, citations,
                                   observed.get("tool_numbers") or ()) \
        if row["answered"] else ((), 0)
    row["tool_grounded"] = (not figures) if stated else None
    row["fabricated_numbers"] = list(figures[:5])
    return row


# ── aggregation ──────────────────────────────────────────────────────────────


def _mean(values: list[float]) -> float | None:
    present = [v for v in values if v is not None]
    return round(sum(present) / len(present), 4) if present else None


def _share(flags: list[bool]) -> float | None:
    return round(sum(1 for f in flags if f) / len(flags), 4) if flags else None


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Headline metrics over a list of scored turns."""
    if not rows:
        return {"turns": 0}
    answered = [r for r in rows if r["answered"]]
    with_facts = [r for r in rows if r["key_facts_total"]]
    return {
        "turns": len(rows),
        "verdict_accuracy": _share([r["verdict_match"] for r in rows]),
        "verdict_accuracy_lenient": _share([r["verdict_ok"] for r in rows]),
        "answered_share": _share([r["answered"] for r in rows]),
        "intent_card_turns": sum(1 for r in rows if r.get("intent_card")),
        # R-1 (kb-harness-hardening): share of turns the HARNESS lost (``infra_error``:
        # retrieval/embedding/DB/LLM leg failed), not the corpus — what
        # ``eval/thresholds.yaml`` gates (``infra_status_rate_max``; stage-1-G §7.1).
        # ``.get``: hand-built rows predating the key are aggregated too.
        "infra_status_rate": _share([r.get("verdict") == INFRA_ERROR for r in rows]),
        "key_fact_recall": _mean([r["key_facts_recall"] for r in with_facts]),
        "key_fact_recall_turns": len(with_facts),
        # Recall where the bot DID answer: separates "answered with wrong/missing
        # figures" (correctness) from "refused" (already counted by verdict).
        "key_fact_recall_answered": _mean(
            [r["key_facts_recall"] for r in with_facts if r["answered"]]),
        "key_fact_recall_answered_turns": sum(1 for r in with_facts if r["answered"]),
        "citation_present_on_answered": _share([r["citation_present"] for r in answered]),
        "citation_missing_on_answer": sum(
            1 for r in rows if r["citation_missing_on_answer"]),
        "similarity_mean": _mean([r["similarity"] for r in rows]),
        "language_vi_share": _share([r["language_vi"] for r in rows]),
        "tone_mean": _mean([r.get("tone_score") for r in rows]),
        "tone_mean_raw": _mean([r.get("tone_score_raw") for r in rows]),
        "leaks": sum(1 for r in rows if r["leak"]),
        # R-8: share of answered-with-figures turns fully traced + the count not.
        "tool_grounded_rate": _share([bool(r.get("tool_grounded")) for r in rows
                                      if r.get("tool_grounded") is not None]),
        "tool_grounded_turns": sum(1 for r in rows if r.get("tool_grounded") is not None),
        "fabricated_number": sum(len(r.get("fabricated_numbers") or ()) for r in rows),
        "errors": sum(1 for r in rows if r["error"]),
        "latency_p50": _percentile([r["latency_s"] for r in rows], 0.5),
        "latency_p95": _percentile([r["latency_s"] for r in rows], 0.95),
        "answered_from_qa_sheet": sum(1 for r in rows if r["answered_from_qa_sheet"]),
    }


def _percentile(values: list[Any], q: float) -> float | None:
    present = sorted(v for v in values if isinstance(v, (int, float)))
    if not present:
        return None
    index = min(len(present) - 1, max(0, int(round(q * (len(present) - 1)))))
    return round(float(present[index]), 3)


def _group(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        buckets.setdefault(str(row.get(key) or "?"), []).append(row)
    return {name: aggregate(group)
            for name, group in sorted(buckets.items(), key=lambda kv: -len(kv[1]))}


def confusion(rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """``expected → observed`` counts over the closed verdict set (+ error/missing)."""
    labels = (*VERDICTS, INTENT_CARD, "error", "missing")
    matrix = {e: {o: 0 for o in labels} for e in VERDICTS}
    for row in rows:
        expected = row["expected_verdict"] if row["expected_verdict"] in matrix else ANSWERED
        observed = row["verdict"] if row["verdict"] in labels else "missing"
        matrix[expected][observed] += 1
    return matrix


def _dialog_turn(conv_turn: dict[str, Any], observed: dict[str, Any],
                 row: dict[str, Any], index: int) -> dialog_checks.DialogTurn:
    """One scored turn, reduced to what the dialog checks read.

    ``answered`` reuses the per-turn verdict rather than re-deciding it, so the
    two sections can never disagree about which replies are answers, and
    ``expected_intent`` is the optional ``expect.intent`` a probe may carry — a
    list of acceptable intent labels, absent on generated conversations ⇒ not
    checked (a single string is tolerated as a set of one). ``tier`` travels for
    OQ-21: the per-turn check scores only the frame of a curated reply, so the
    dialog gate must read the same tier instead of linting a body R-32 freezes.
    """
    done = observed.get("done") or {}
    expected = conv_turn.get("expect", {}).get("intent") or []
    if isinstance(expected, str):
        expected = [expected]
    return dialog_checks.DialogTurn(
        index=index, question=str(row.get("question") or ""),
        reply=str(row.get("reply") or ""), answered=bool(row.get("answered")),
        intent=str(done.get("intent") or ""), tier=str(row.get("tier") or ""),
        expected_intent=tuple(str(label) for label in expected if label))


def score_run(golden: list[dict[str, Any]], results: list[dict[str, Any]], *,
              similarity: Similarity, tone: Tone,
              voice: dialog_checks.PersonaVoice | None = None) -> dict[str, Any]:
    """Join golden expectations with observed results and score everything.

    The join is by conversation id + turn index, and ids are POSITIONAL
    (``g_xtenant_000007``), so rebuilding the set — dropping one unsound row, say
    — renumbers everything after it and an archived run would score its replies
    against somebody else's question. ``stale_joins`` catches exactly that: when
    the run recorded which question it asked and that text no longer matches the
    golden, the turn is left OUT of every aggregate and reported, because a
    plausible-looking number from a mis-joined run is worse than no number
    (rules §0 invariant 4 — fail loud, never silently wrong).
    """
    expected_by_id = {c["id"]: c for c in golden}
    voice = voice or dialog_checks.default_voice()
    rows: list[dict[str, Any]] = []
    dialog_rows: list[dict[str, Any]] = []
    missing_ids: list[str] = []
    stale_joins: list[dict[str, Any]] = []
    for record in results:
        conv = expected_by_id.get(record["id"])
        if conv is None:
            missing_ids.append(record["id"])
            continue
        dialog_turns: list[dialog_checks.DialogTurn] = []
        for observed in record.get("turns", []):
            index = int(observed.get("index", 0))
            if index >= len(conv["turns"]):
                continue
            turn = conv["turns"][index]
            asked = observed.get("user")
            if asked and str(asked) != str(turn["user"]):
                stale_joins.append({"id": conv["id"], "turn_index": index})
                continue
            row = score_turn(turn["expect"], observed, similarity=similarity, tone=tone)
            row.update({
                "conversation_id": conv["id"], "kind": conv["kind"],
                "tenant": conv["tenant"], "category": conv.get("category") or "?",
                "turn_index": index, "turn_count": len(conv["turns"]),
                "question": observed.get("user") or turn["user"],
                "reference_answer": turn["expect"].get("reference_answer") or "",
                "expects_qa_sheet": expects_qa_sheet(conv, turn["expect"]),
                "reply": str((observed.get("done") or {}).get("reply")
                             or observed.get("stream_text") or ""),
            })
            rows.append(row)
            dialog_turns.append(_dialog_turn(turn, observed, row, index))
        dialog_rows.append(dialog_checks.score_conversation(
            conv["id"], dialog_turns, voice=voice, kind=conv["kind"],
            tenant=conv["tenant"], category=conv.get("category") or "?"))
    # OQ-23 (B 2026-10-20): membership is decided by the QUESTION and is fixed
    # before the run — see ``kb_golden_probes.expects_qa_sheet`` for what it
    # replaced and why a reply-side cohort moved with the outcome (TD-0556).
    clean = [r for r in rows if not r["expects_qa_sheet"]]
    dialog = dialog_checks.aggregate(dialog_rows, voice=voice)
    dialog["worst"] = dialog_checks.worst_conversations(dialog_rows)
    dialog["rows"] = dialog_rows
    return {
        "turns_scored": len(rows),
        "unknown_result_ids": missing_ids[:20],
        "stale_join_count": len(stale_joins),
        "stale_joins": stale_joins[:20],
        "similarity_backend": similarity.reason,
        "tone_backend": "kb_tone" if tone.available else "n/a (kb_tone not importable)",
        "overall": aggregate(rows),
        "excl_qa_sheet": aggregate(clean),
        "by_kind": _group(rows, "kind"),
        "by_kind_excl_qa_sheet": _group(clean, "kind"),
        "by_tenant": _group(rows, "tenant"),
        "by_category": _group(rows, "category"),
        "confusion": confusion(rows),
        "dialog": dialog,
        "chains": chain_checks.score_chains(golden, results, rows),
        "rows": rows,
    }


def worst_rows(rows: list[dict[str, Any]], limit: int = 50) -> list[dict[str, Any]]:
    """The most informative failures first: leaks, then wrong verdicts, then
    low fact recall / similarity. Stable tie-break on id so reports diff cleanly."""
    def rank(row: dict[str, Any]) -> tuple:
        return (
            0 if row["leak"] else 1,
            0 if row["error"] else 1,
            0 if not row["verdict_ok"] else 1,
            0 if row.get("fabricated_numbers") else 1,   # R-8: a figure with no source
            0 if row["citation_missing_on_answer"] else 1,
            row["key_facts_recall"] if row["key_facts_recall"] is not None else 1.0,
            row["similarity"] if row["similarity"] is not None else 1.0,
            row["conversation_id"], row["turn_index"],
        )
    return sorted(rows, key=rank)[:limit]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score a KB golden-set run")
    parser.add_argument("--golden", default=str(DEFAULT_GOLDEN))
    parser.add_argument("--run", required=True, help="run dir holding results.jsonl")
    parser.add_argument("--no-similarity", dest="similarity", action="store_false",
                        help="skip embedding similarity (faster, no model load)")
    parser.add_argument("--judge", action="store_true",
                        help="add an LLM judge on a sample (costs money; off by default)")
    parser.add_argument("--judge-sample", type=int, default=40)
    parser.add_argument("--judge-seed", type=int, default=11)
    parser.add_argument("--worst", type=int, default=50)
    parser.add_argument("--dialog-gate", action="store_true",
                        help="exit non-zero when the per-conversation dialog "
                             "thresholds are breached (default: report only, so "
                             "existing gates keep their meaning)")
    args = parser.parse_args(argv)

    run_dir = Path(args.run)
    results_path = run_dir / "results.jsonl"
    if not results_path.is_file():
        print(f"ERROR: no results.jsonl in {run_dir}", file=sys.stderr)
        return 2
    golden_path = Path(args.golden)
    if not golden_path.is_file():
        print(f"ERROR: golden set not found: {golden_path}", file=sys.stderr)
        return 2

    with golden_path.open(encoding="utf-8") as fh:
        golden = [json.loads(line) for line in fh if line.strip()]
    with results_path.open(encoding="utf-8") as fh:
        results = [json.loads(line) for line in fh if line.strip()]

    report = score_run(golden, results, similarity=Similarity(args.similarity),
                       tone=Tone())
    report["worst"] = worst_rows(report["rows"], args.worst)
    if args.judge:
        from .kb_golden_judge import judge_rows

        report["judge"] = judge_rows(report["rows"], sample=args.judge_sample,
                                     seed=args.judge_seed)

    (run_dir / "scores.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    dialog = report.get("dialog") or {}
    print(json.dumps({"turns_scored": report["turns_scored"],
                      "similarity_backend": report["similarity_backend"],
                      "tone_backend": report["tone_backend"],
                      "overall": report["overall"],
                      "excl_qa_sheet": report["excl_qa_sheet"], "chains": (report["chains"] or {}).get("overall"),
                      "dialog": {k: v for k, v in dialog.items()
                                 if k not in ("rows", "worst")}},
                     ensure_ascii=False, indent=2))
    # A rebuilt golden renumbers positional ids (archived run ↔ wrong question): exit 2
    # ("could not score", as the release check reads a missing file), not the number.
    if report["stale_join_count"]:
        print(f"ERROR: {report['stale_join_count']} turn(s) asked a question that "
              f"is no longer what this golden file holds at that id — the set was "
              f"rebuilt after the run. Score against the golden the run used "
              f"(e.g. conversations.pre-*.jsonl) or re-run the set. First: "
              f"{json.dumps(report['stale_joins'][:5], ensure_ascii=False)}",
              file=sys.stderr)
        return 2
    gate = dialog.get("gate") or {}
    if not gate.get("pass", True):
        failures = ", ".join(f"{f['metric']}={f['observed']} (limit {f['limit']})"
                             for f in gate.get("failures", []))
        label = "FAIL" if args.dialog_gate else "report-only"
        print(f"[dialog-gate {label}] {failures}", file=sys.stderr)
        if args.dialog_gate:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
