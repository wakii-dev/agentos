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
* **LLM mocked at the production seam** — ``LLMService.complete_stream`` is
  replaced by a composer that quotes the top passage verbatim and cites it
  (:class:`~.kb_golden_synth_pack.DeterministicComposer`). The real verifier,
  the real scope resolver, the real conflict gate and the real redaction all
  run; only the prose generation is removed. Nothing is ever asserted about
  model wording, so the gate cannot flake on a provider.

What is measured (the four gate numbers, :func:`gate_report`):

======================  ======================================================
``scope_accuracy``      every ``scope_correct`` / ``ambiguous`` / ``supersede``
                        / ``contradiction`` turn landed on the expected verdict
                        AND the expected scope — 1.0 required (R-18 "no guessing")
``leaks``               count of turns where a figure, document code or scope
                        label the asker may not see appeared anywhere in the
                        ``done`` frame — 0 required (R-03, D-6)
``contradiction_refusals``  share of contradiction turns that refused — 1.0
                        required (R-25 "never pick one")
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

from .kb_golden_synth_pack import (
    DEFAULT_PACK_DIR,
    CaseSpec,
    DeterministicComposer,
    Pack,
    RetrievalSpec,
    Seeded,
    TurnSpec,
    chunk_with,
    load_pack,
    seed,
)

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
    if allowed_docs is not None:
        wanted = {seeded.document_ids[k] for k in allowed_docs}
        got_docs = {int(c["document_id"]) for c in (done.get("citations") or [])
                    if c.get("document_id") is not None}
        if not got_docs:
            failures.append("no citation on an answered turn")
        if got_docs - wanted:
            failures.append(f"citations from unexpected documents {sorted(got_docs - wanted)}")
            leaks.append("citation:foreign_document")
    if expect.get("reason") and reason != expect["reason"]:
        failures.append(f"backlog reason={reason!r} want {expect['reason']!r}")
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
                             if turn.chosen_scope else None),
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
            "case": case.id, "kind": case.kind, "tenant": case.tenant,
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
            "gold_document": spec.gold_document, "gold_chunk_id": gold_chunk,
            "hit_chunk_ids": found,
            "rank": (found.index(gold_chunk) + 1) if gold_chunk in found else None,
            "hit": gold_chunk is not None and gold_chunk in found,
        })
    return out


# ── scoring ──────────────────────────────────────────────────────────────────


def _share(flags: Sequence[bool]) -> float:
    return round(sum(1 for f in flags if f) / len(flags), 4) if flags else 1.0


def gate_report(turns: Sequence[dict[str, Any]],
                retrieval: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The four gate numbers + per-kind detail + the failing rows."""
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


def run_pack(conn: Any, pack: Pack | None = None, *,
             pack_dir: Path | str = DEFAULT_PACK_DIR) -> dict[str, Any]:
    """Seed ``pack`` into ``conn``, run every case + the retrieval golden, score.

    The connection must be a real (migrated) Postgres connection with
    ``row_factory=dict_row`` — the pytest ``pg_conn`` fixture, or
    :func:`_cli_connection` for the CLI. Returns the report dict; the caller
    decides what to do with ``report["passed"]``.
    """
    loaded = pack or load_pack(pack_dir)
    seeded = seed(conn, loaded)
    turns: list[dict[str, Any]] = []
    with DeterministicComposer() as composer:
        for case in loaded.cases:
            turns.extend(run_case(conn, case, seeded=seeded, composer=composer))
        retrieval = run_retrieval(conn, loaded.retrieval, seeded=seeded)
        llm_calls = len(composer.calls)
    report = gate_report(turns, retrieval)
    report.update({
        "pack_dir": str(pack_dir),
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
    """A migrated connection on ``dsn``.

    Runs the SAME fresh-DB sequence as the pytest lane (``conftest._pg_migrate``)
    and ``services.runtime.migrate``: the phase modules are not reachable from
    ``migrations.apply`` alone, and a half-migrated database would fail later with
    a confusing "relation does not exist" instead of here.
    """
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
        report = run_pack(conn, pack_dir=args.pack)
    finally:
        conn.close()

    summary = {"metrics": report["metrics"], "gates": report["gates"],
               "thresholds": report["thresholds"], "passed": report["passed"],
               "by_kind": report["by_kind"]}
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
