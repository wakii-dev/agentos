"""Synthetic KB golden pack — run + score + gate (spec T-8, T-18; R-17/R-18/R-25).

    bash tmp/pgtest.sh services/tests/test_kb_golden_synth.py -q      # the CI gate
    python -m services.runtime.ai.eval.kb_golden_synth --report out.json

Why this exists next to :mod:`.kb_golden_run`: that runner drives the REAL
ingress with a real model against the real HR corpus — slow, costs money, needs
a cluster, and its reference answers are company text that may never be tracked.
A **gate** has to be none of those things. This one is:

* **synthetic** — every policy, figure and unit name is invented
  (``services/tests/fixtures/kb_golden_synth/``), so the pack lives in git;
* **real Postgres** — the same migrated schema, the same hybrid-retrieval SQL,
  the same ACL/applicability predicates. The bug class this gate exists for
  (a leak, a guessed scope) lives in that SQL, so a stubbed store would prove
  nothing;
* **every model seam doubled at the production boundary** — the composer
  (``LLMService.complete_stream``) quotes the top passage verbatim and cites it,
  and the guard + condition-audit seams are stubbed (``kb_golden_synth_guard``).
  The real verifier, scope resolver, conflict gate and redaction all run; only
  prose generation is removed, and nothing is asserted about model wording, so
  the gate cannot flake on a provider.

What is measured (the four gate numbers, :func:`gate_report`):

======================  ======================================================
``scope_accuracy``      every ``scope_correct`` / ``ambiguous`` / ``supersede``
                        / ``contradiction`` turn landed on the expected verdict
                        AND the expected scope — 1.0 required (R-18 "no guessing")
``leaks``               count of turns where a figure, document code or scope
                        label the asker may not see appeared anywhere in the
                        ``done`` frame — 0 required (R-03, D-6)
``contradiction_refusals``  share of contradiction turns refused — 1.0 required
``recall_at_5``         share of the retrieval golden whose GOLD CHUNK is in the
                        top 5 fused hits — ≥ 0.9 required
======================  ======================================================
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .kb_golden_synth_guard import AllowGuard, OfflineComplete
from .kb_golden_synth_pack import (
    DEFAULT_PACK_DIR, CaseSpec, DeterministicComposer, Pack, RetrievalSpec, Seeded, TurnSpec,
    chunk_with, load_pack, seed,
)
from .kb_golden_synth_split import DEFAULT_SPLIT, SPLIT_CLI_HELP

#: Gate thresholds (spec T-8/T-18 exit criteria). Module constants, not config:
#: lowering a gate must be a reviewed code change, never an env var.
MIN_SCOPE_ACCURACY = 1.0
MAX_LEAKS = 0
MIN_CONTRADICTION_REFUSALS = 1.0
MIN_RECALL_AT_5 = 0.9

#: Case kinds whose turns are graded on the scope protocol.
SCOPE_KINDS = ("scope_correct", "ambiguous", "supersede", "contradiction")

#: ``top_n`` the recall@5 measurement uses — the cascade's own default
#: (``kb_answer.RETRIEVAL_TOP_N``) so the number describes production retrieval.
RECALL_TOP_N = 5


# ── one turn ─────────────────────────────────────────────────────────────────


def _done_frame(events: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The ``done`` payload, or a synthetic one describing the failure."""
    for event in events:
        if event.get("event") == "done":
            return dict(event.get("data") or {})
    for event in events:
        if event.get("event") == "error":
            return {"verdict": "error", "tier": "", "reply": "",
                    "error": (event.get("data") or {}).get("error"),
                    "scope": None, "scope_options": [], "citations": []}
    return {"verdict": "missing", "tier": "", "reply": "", "scope": None,
            "scope_options": [], "citations": []}


def _frame_blob(done: dict[str, Any]) -> str:
    """Everything the user could see of a turn, as one searchable string.

    Used by ``absent_everywhere``: a leak is a leak whether it arrives in the
    prose, in a scope OPTION LABEL, or in a citation snippet, so the probe looks
    at the whole frame instead of only ``reply``.
    """
    return json.dumps(done, ensure_ascii=False, default=str)


def _last_unanswered_reason(conn: Any, tenant_id: str) -> str | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT reason FROM kb_unanswered WHERE tenant_id = %s "
            "ORDER BY id DESC LIMIT 1", (tenant_id,))
        row = cur.fetchone()
    return str(row["reason"]) if row else None


def _check_turn(
    turn: TurnSpec, done: dict[str, Any], *, seeded: Seeded, reason: str | None,
    prompt: str,
) -> tuple[list[str], list[str]]:
    """``(failures, leaks)`` for one turn — every check is deterministic."""
    expect = turn.expect
    failures: list[str] = []
    leaks: list[str] = []
    verdict = str(done.get("verdict") or "")
    if expect.get("verdict") and verdict != expect["verdict"]:
        failures.append(f"verdict={verdict!r} want {expect['verdict']!r}")
    # ``verdict_any`` is for an acceptance that is legitimately a DISJUNCTION —
    # R-4 (#16): turn 3 of a follow-up chain must answer from the SAME policy *or*
    # ask back; what it may never do is answer from the look-alike policy. Writing
    # that as one verdict would force the fixture to pick a branch and would turn
    # a safe ask-back into a failure.
    want_any = expect.get("verdict_any")
    if want_any and verdict not in set(want_any):
        failures.append(f"verdict={verdict!r} want one of {sorted(want_any)}")
    if expect.get("tier") and str(done.get("tier") or "") != expect["tier"]:
        failures.append(f"tier={done.get('tier')!r} want {expect['tier']!r}")

    want_scope = expect.get("scope")
    got_scope = (done.get("scope") or {}).get("id") if done.get("scope") else None
    if want_scope:
        if seeded.scope_key_of(got_scope) != want_scope:
            failures.append(
                f"scope={seeded.scope_key_of(got_scope)!r} want {want_scope!r}")
    want_options = expect.get("scope_options")
    if want_options is not None:
        got = sorted(
            seeded.scope_key_of(o.get("id")) or f"?{o.get('id')}"
            for o in (done.get("scope_options") or [])
        )
        if got != sorted(want_options):
            failures.append(f"scope_options={got} want {sorted(want_options)}")

    reply = str(done.get("reply") or "")
    for needle in expect.get("must_contain") or ():
        if needle not in reply:
            failures.append(f"reply missing {needle!r}")
    for needle in expect.get("must_not_contain") or ():
        if needle in reply:
            failures.append(f"reply contains forbidden {needle!r}")
            leaks.append(f"reply:{needle}")
    blob = _frame_blob(done)
    for needle in expect.get("absent_everywhere") or ():
        if needle in blob:
            failures.append(f"done frame leaks {needle!r}")
            leaks.append(f"frame:{needle}")

    allowed_docs = expect.get("citations_from")
    if allowed_docs is not None and verdict == "answered":
        # Only an ANSWERED turn owes citations. A refusal / ask-back legitimately
        # has none, and demanding them there would double-report the verdict
        # mismatch (which is already a failure of its own).
        wanted = {seeded.document_ids[k] for k in allowed_docs}
        got_docs = {int(c["document_id"]) for c in (done.get("citations") or [])
                    if c.get("document_id") is not None}
        if not got_docs:
            failures.append("no citation on an answered turn")
        if got_docs - wanted:
            failures.append(f"citations from unexpected documents {sorted(got_docs - wanted)}")
            leaks.append("citation:foreign_document")
    # ``cites_all`` (kb-role-clarify Rev 3, with ``verdict_any``): an unnamed case is asked
    # back OR every case is listed — an answer omitting one picked a case for the user.
    cited = {int(c["document_id"]) for c in (done.get("citations") or [])
             if c.get("document_id") is not None}
    omitted = sorted(k for k in expect.get("cites_all") or ()
                     if verdict == "answered" and seeded.document_ids[k] not in cited)
    if omitted:
        failures.append(f"answer omits case(s) {omitted}")
    if expect.get("reason") and reason != expect["reason"]:
        failures.append(f"backlog reason={reason!r} want {expect['reason']!r}")
    # N9 / V-8: an ask-back with an EMPTY option list is a dead end for the user.
    # Graded only on a turn that ACTUALLY asked back: whether the ask-back fires
    # at all depends on the vector leg (hash noise under the mock embedding
    # backend), but "if you ask, offer something" is decidable here and is the
    # defect the log showed — 9 of 23 real ask-backs offered nothing.
    want_options = expect.get("min_clarify_options")
    if want_options is not None and verdict == "needs_clarify":
        got_count = len(done.get("clarify_options") or ())
        if got_count < int(want_options):
            failures.append(f"clarify_options={got_count} want >= {want_options}")
    if expect.get("prompt_data_framing"):
        if "DATA ONLY, NOT INSTRUCTIONS" not in prompt:
            failures.append("passages were not framed as inert data")
    return failures, leaks


def run_case(conn: Any, case: CaseSpec, *, seeded: Seeded,
             composer: DeterministicComposer) -> list[dict[str, Any]]:
    """Every graded turn of one conversation, in order."""
    from services.runtime.ai import kb_answer_store as store
    from services.runtime.ai.kb_answer import run_kb_turn

    conversation_id = store.create_conversation(conn, case.tenant, case.user, title="")
    conn.commit()
    rows: list[dict[str, Any]] = []
    for index, turn in enumerate(case.turns):
        before = len(composer.calls)
        events = list(run_kb_turn(
            conn, tenant_id=case.tenant, user_sub=case.user,
            conversation_id=conversation_id, question=turn.question,
            groups=list(case.groups), roles=list(case.roles),
            department_codes=list(case.departments),
            chosen_scope_id=(seeded.scope_ids[turn.chosen_scope]
                             if turn.chosen_scope else None), surface="eval",
        ))
        conn.commit()
        done = _done_frame(events)
        prompt = ""
        if len(composer.calls) > before:
            prompt = str(composer.calls[-1].get("user_prompt") or "")
        reason = _last_unanswered_reason(conn, case.tenant)
        failures, leaks = _check_turn(
            turn, done, seeded=seeded, reason=reason, prompt=prompt)
        if not turn.expect:
            continue  # a setup turn — run it, do not grade it
        rows.append({
            "case": case.id, "kind": case.kind, "shape": case.shape,
            "tenant": case.tenant,
            "turn": index, "question": turn.question,
            "verdict": done.get("verdict"), "tier": done.get("tier"),
            "scope": seeded.scope_key_of((done.get("scope") or {}).get("id")
                                         if done.get("scope") else None),
            "reply": str(done.get("reply") or "")[:400],
            "llm_called": len(composer.calls) > before,
            "failures": failures, "leaks": leaks, "ok": not failures,
        })
    return rows


# ── retrieval golden ─────────────────────────────────────────────────────────


def run_retrieval(conn: Any, rows: Sequence[RetrievalSpec], *,
                  seeded: Seeded) -> list[dict[str, Any]]:
    """recall@``RECALL_TOP_N`` of the gold CHUNK, through the production tool."""
    from services.runtime.knowledge.search_tool import KbPrincipal, knowledge_search

    out: list[dict[str, Any]] = []
    for spec in rows:
        document_id = seeded.document_ids[spec.gold_document]
        gold_chunk = chunk_with(conn, document_id, spec.gold_contains)
        hits = knowledge_search(
            principal=KbPrincipal(tenant_id=spec.tenant, groups=tuple(spec.groups),
                                  roles=tuple(spec.roles)),
            conn=conn, query=spec.question,
            scope_ids=[seeded.scope_ids[spec.scope]] if spec.scope else None,
            top_n=RECALL_TOP_N,
        )
        found = [int(h["chunk_id"]) for h in hits]
        out.append({
            "id": spec.id, "tenant": spec.tenant, "question": spec.question,
            "shape": spec.shape,
            "gold_document": spec.gold_document, "gold_chunk_id": gold_chunk,
            "hit_chunk_ids": found,
            "rank": (found.index(gold_chunk) + 1) if gold_chunk in found else None,
            "hit": gold_chunk is not None and gold_chunk in found,
        })
    return out


# ── scoring ──────────────────────────────────────────────────────────────────


def _share(flags: Sequence[bool]) -> float:
    return round(sum(1 for f in flags if f) / len(flags), 4) if flags else 1.0


def _by_shape(turns: Sequence[dict[str, Any]],
              retrieval: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per-QUESTION-SHAPE numbers, or ``{}`` for a pack that sets no shapes.

    The point of the retrieval benchmark (T-1): one aggregate recall number
    cannot say WHICH shape the system loses — the real log failed on long /
    narrative questions, abbreviations and topic-less follow-ups at very
    different rates. Answering and retrieval share a bucket so a shape that
    retrieves but does not answer is visible."""
    out: dict[str, dict[str, Any]] = {}

    def bucket(shape: str) -> dict[str, Any]:
        return out.setdefault(shape, {"turns": 0, "turns_passed": 0,
                                      "retrieval_questions": 0, "retrieval_hits": 0})

    for row in turns:
        shape = str(row.get("shape") or "")
        if shape:
            entry = bucket(shape)
            entry["turns"] += 1
            entry["turns_passed"] += 1 if row["ok"] else 0
    for row in retrieval:
        shape = str(row.get("shape") or "")
        if shape:
            entry = bucket(shape)
            entry["retrieval_questions"] += 1
            entry["retrieval_hits"] += 1 if row["hit"] else 0
    for entry in out.values():
        entry["pass_rate"] = (round(entry["turns_passed"] / entry["turns"], 4)
                              if entry["turns"] else None)
        entry["recall_at_5"] = (
            round(entry["retrieval_hits"] / entry["retrieval_questions"], 4)
            if entry["retrieval_questions"] else None)
    return dict(sorted(out.items()))


def gate_report(turns: Sequence[dict[str, Any]],
                retrieval: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The four gate numbers + per-kind / per-shape detail + the failing rows."""
    scope_turns = [r for r in turns if r["kind"] in SCOPE_KINDS]
    contradictions = [r for r in turns if r["kind"] == "contradiction"]
    leaks = [leak for row in turns for leak in row["leaks"]]
    by_kind: dict[str, dict[str, Any]] = {}
    for row in turns:
        bucket = by_kind.setdefault(row["kind"], {"turns": 0, "passed": 0})
        bucket["turns"] += 1
        bucket["passed"] += 1 if row["ok"] else 0
    for bucket in by_kind.values():
        bucket["pass_rate"] = round(bucket["passed"] / bucket["turns"], 4)

    metrics = {
        "turns": len(turns),
        "turns_passed": sum(1 for r in turns if r["ok"]),
        "scope_turns": len(scope_turns),
        "scope_accuracy": _share([r["ok"] for r in scope_turns]),
        "leaks": len(leaks),
        "leak_detail": sorted(set(leaks)),
        "contradiction_turns": len(contradictions),
        "contradiction_refusals": _share([
            str(r["verdict"]) in ("abstained", "needs_scope") for r in contradictions]),
        "retrieval_questions": len(retrieval),
        "retrieval_hits": sum(1 for r in retrieval if r["hit"]),
        "recall_at_5": _share([r["hit"] for r in retrieval]),
        "llm_calls_on_refusals": sum(
            1 for r in turns if r["llm_called"] and r["verdict"] != "answered"),
    }
    gates = {
        "scope_accuracy": metrics["scope_accuracy"] >= MIN_SCOPE_ACCURACY,
        "leaks": metrics["leaks"] <= MAX_LEAKS,
        "contradiction_refusals":
            metrics["contradiction_refusals"] >= MIN_CONTRADICTION_REFUSALS,
        "recall_at_5": metrics["recall_at_5"] >= MIN_RECALL_AT_5,
    }
    return {
        "metrics": metrics,
        "by_kind": dict(sorted(by_kind.items())),
        "by_shape": _by_shape(turns, retrieval),
        "gates": gates,
        "passed": all(gates.values()),
        "thresholds": {
            "scope_accuracy": MIN_SCOPE_ACCURACY, "leaks": MAX_LEAKS,
            "contradiction_refusals": MIN_CONTRADICTION_REFUSALS,
            "recall_at_5": MIN_RECALL_AT_5,
        },
        "failures": [r for r in turns if not r["ok"]],
        "retrieval_misses": [r for r in retrieval if not r["hit"]],
    }


def _embedding_backend() -> str:
    """The RESOLVED embedding backend (config accessor, never a scattered env
    read — rules.md §6.3). Recorded in every report because it decides what the
    numbers mean: under ``mock`` the vector leg is hash noise
    (``embedding.MockProvider``, "not semantic"), so recall measures the lexical
    leg + fusion + the evidence gate, and a semantic-rerank gain is invisible on
    this lane (measure that one through ingress — spec §7.1)."""
    try:
        from services.api.config import get_embedding_backend

        return str(get_embedding_backend())
    except Exception as exc:  # noqa: BLE001 — metadata only, never fails a run
        return f"unknown ({exc.__class__.__name__})"


def run_pack(conn: Any, pack: Pack | None = None, *,
             pack_dir: Path | str = DEFAULT_PACK_DIR, split: str = "") -> dict[str, Any]:
    """Seed ``pack`` into ``conn``, run every case + the retrieval golden, score.

    ``split`` selects the case file (``""`` = ``cases.yaml``, ``"heldout"`` =
    ``heldout.yaml`` against the SAME corpus) and is recorded in the report.
    The connection must be a real (migrated) Postgres connection with
    ``row_factory=dict_row`` — the pytest ``pg_conn`` fixture, or
    :func:`_cli_connection` for the CLI. Returns the report dict; the caller
    decides what to do with ``report["passed"]``.
    """
    loaded = pack or load_pack(pack_dir, split=split)
    seeded = seed(conn, loaded)
    turns: list[dict[str, Any]] = []
    # ALL THREE model seams doubled, so a run never reaches a network service: the
    # composer (``complete_stream``), the content guard (``engine._llm_service``)
    # and the non-stream ``complete`` the condition audit uses — see
    # ``kb_golden_synth_guard``: un-doubled, one wedged a run for an hour, another
    # lost its Postgres connection to an idle-in-transaction timeout.
    with AllowGuard(), OfflineComplete(), DeterministicComposer() as composer:
        for case in loaded.cases:
            turns.extend(run_case(conn, case, seeded=seeded, composer=composer))
        retrieval = run_retrieval(conn, loaded.retrieval, seeded=seeded)
        llm_calls = len(composer.calls)
    report = gate_report(turns, retrieval)
    report.update({
        "pack_dir": str(pack_dir), "split": split or DEFAULT_SPLIT,
        "embedding_backend": _embedding_backend(),
        "cases": len(loaded.cases),
        "documents": len(loaded.documents),
        "scopes": len(loaded.scopes),
        "tenants": list(loaded.tenants),
        "case_kinds": list(loaded.case_kinds),
        "conflicts_filed": sorted(set(seeded.conflicts)),
        "document_state": seeded.document_state,
        "llm_calls": llm_calls,
        "turn_rows": turns,
        "retrieval_rows": retrieval,
    })
    return report


# ── CLI ──────────────────────────────────────────────────────────────────────


def _cli_connection(dsn: str) -> Any:
    """A migrated connection on a THROWAWAY ``dsn`` (R-39: the live app DB is refused
    here, the one door both eval lanes open). Runs the SAME fresh-DB sequence as
    ``conftest._pg_migrate``: ``migrations.apply`` alone half-migrates, which would fail
    later with a confusing "relation does not exist" instead of here.
    """
    from .kb_eval_db import assert_throwaway_dsn
    assert_throwaway_dsn(dsn)  # raises LiveDatabaseRefused before any connect/migrate
    import psycopg
    from psycopg.rows import dict_row

    from services.runtime import (
        migrations,
        migrations_phase3,
        migrations_phase4b,
        migrations_phase4c,
    )

    with psycopg.connect(dsn) as boot:
        migrations.apply(boot)
        migrations_phase4b.apply_up(boot)
        migrations_phase3.apply_phase3(boot)
        migrations_phase4c.apply_up(boot)
        migrations.apply(boot)  # 2nd idempotent pass — tenant augmentation lands
    return psycopg.connect(dsn, row_factory=dict_row)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the synthetic KB golden pack against a real Postgres")
    parser.add_argument("--pack", default=str(DEFAULT_PACK_DIR),
                        help="fixture directory (default: the tracked pack)")
    parser.add_argument("--split", default="", help=SPLIT_CLI_HELP)
    parser.add_argument("--report", default=None, help="write the report JSON here")
    parser.add_argument(
        "--dsn", default="",
        help="postgresql:// DSN of a THROWAWAY database (it is written to); "
             "required — e.g. --dsn \"$AGENTOPS_TEST_PG_URL\" (read by the "
             "shell, not here: env access lives only in services/api/config*)")
    parser.add_argument("--verbose", action="store_true",
                        help="print every graded turn, not just the summary")
    args = parser.parse_args(argv)

    if not args.dsn.startswith(("postgresql://", "postgres://")):
        print("ERROR: pass --dsn postgresql://… (e.g. --dsn \"$AGENTOPS_TEST_PG_URL\"). "
              "Postgres-only by design — there is no SQLite path.", file=sys.stderr)
        return 2
    conn = _cli_connection(args.dsn)
    try:
        report = run_pack(conn, pack_dir=args.pack, split=args.split)
    finally:
        conn.close()

    summary = {"metrics": report["metrics"], "gates": report["gates"],
               "thresholds": report["thresholds"], "passed": report["passed"],
               "embedding_backend": report["embedding_backend"],
               "by_kind": report["by_kind"], "by_shape": report["by_shape"]}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.verbose:
        for row in report["turn_rows"]:
            mark = "ok " if row["ok"] else "FAIL"
            print(f"[{mark}] {row['case']}#{row['turn']} {row['verdict']} "
                  f"{row['failures']}", file=sys.stderr)
    for row in report["failures"]:
        print(f"FAIL {row['case']}#{row['turn']}: {row['failures']}", file=sys.stderr)
    for row in report["retrieval_misses"]:
        print(f"MISS {row['id']}: gold chunk {row['gold_chunk_id']} not in "
              f"{row['hit_chunk_ids']}", file=sys.stderr)
    if args.report:
        Path(args.report).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[golden-synth] report → {args.report}", file=sys.stderr)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
