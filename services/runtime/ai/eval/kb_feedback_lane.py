"""The ``feedback_regression`` lane (R-16 lane A, T-18, OQ-18).

    python -m services.runtime.ai.eval.kb_feedback_lane \
        --out tmp/release-2026-10-20 --dsn "$AGENTOPS_TEST_PG_URL" \
        [--baseline <previous feedback-regression-scores.json>]

Writes ``feedback-regression-scores.json`` into ``--out``, which is the report
``eval/thresholds.yaml`` gates at ``case_pass_rate >= 0.90`` and
``regressed_cases <= 0``.

**What lane A is.** ``services/tests/fixtures/kb_feedback_regression/cases.yaml``
is the governed corpus T-2 built from real 👎 turns: for each rated turn it keeps
the *error class*, re-expressed on the tracked synthetic documents, and never the
transcript (a real turn copied in would drag PII into git AND score green while
the class stayed broken). That file has only ever been *shape-checked*
(``test_kb_feedback_regression_fixture.py``); this module is the lane that RUNS
it, which is the half its header assigns to T-18.

**One dialect, not two.** The cases reuse the ``kb_golden_synth`` vocabulary
exactly, so they are loaded as a :class:`~.kb_golden_synth_pack.Pack` whose
scopes, documents and retrieval rows come from ``kb_golden_synth/`` and whose
``cases`` are the feedback ones. Running them is then :func:`kb_golden_synth.run_case`
— the same grader, the same ``expect`` keys, the same deterministic composer. No
second checker exists to disagree with the first.

**Regression, not noise.** ``case_pass_rate`` is a share with a floor because a
few cases are still ``blocked_on_corpus`` and excluded. ``regressed_cases`` has no
"acceptable" level: a case that passed in ``--baseline`` and fails now is a
regression by definition. Without a baseline the field is ``None`` ⇒
NOT_CHECKABLE at the gate, never 0 — "first run, nothing to compare" must not be
written down as "no regression".

**Lane B is informational this wave** (OQ-18, B 2026-10-19): replaying the
redacted real turns through the ingress is tracked, not gated — n=17 scored turns
is too small a denominator, and a failure there can be an artefact of redaction
rather than of the answer. Its numbers are reported under ``lane_b_*`` keys and
``thresholds.yaml`` lists them as informational.

Deterministic and free: real Postgres, no model (``DeterministicComposer``), no
network (``AllowGuard`` doubles the content guard too).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

import yaml

from .kb_golden_synth import _embedding_backend, run_case, run_retrieval
from .kb_golden_synth_guard import AllowGuard, OfflineComplete
from .kb_golden_synth_pack import (
    DEFAULT_PACK_DIR,
    CaseSpec,
    DeterministicComposer,
    Pack,
    TurnSpec,
    load_pack,
    seed,
)
from services.runtime.migrations.kb_entity_layer import backfill_scope_tree

#: The governed corpus. Tracked, synthetic, PII-clean — see its header.
CASES_PATH = (Path(__file__).resolve().parents[3] / "tests" / "fixtures"
              / "kb_feedback_regression" / "cases.yaml")

#: Cases that count toward the gate. ``blocked_on_corpus`` ones are excluded by
#: the fixture's own contract so they can neither inflate nor deflate the rate.
STATUS_ACTIVE = "active"

REPORT_NAME = "feedback-regression-scores.json"


#: The ONLY embedding backend the tracked baselines were graded under (v2 ran the
#: lane with ``*_EMBEDDING_BACKEND=mock``). Under a real model the vector leg puts
#: different chunks in the admitted pool — e.g. an in-scope document that is part
#: of an open ``kb_conflict`` — so the same corpus scores differently and a
#: baseline diff would report an ENVIRONMENT change as ``regressed_cases``.
REQUIRED_EMBEDDING_BACKEND = "mock"


class CorpusError(ValueError):
    """The corpus is unusable — a typo must stop the lane, not relax it."""


class LaneEnvironmentError(ValueError):
    """The lane would run under a configuration its baselines were not graded in."""


def require_baseline_embedding() -> str:
    """Fail loud unless the resolved embedding backend is the baselines' one.

    Deterministic-and-free is this lane's contract (module header); a real
    embedding makes it neither, and silently grading against a mock-made baseline
    turns an environment difference into a "regression" (S4, 2026-10-22)."""
    backend = _embedding_backend()
    if backend != REQUIRED_EMBEDDING_BACKEND:
        raise LaneEnvironmentError(
            f"embedding backend is {backend!r}; the feedback lane and its baselines "
            f"are graded under {REQUIRED_EMBEDDING_BACKEND!r} — set "
            f"AGENTOS_EMBEDDING_BACKEND={REQUIRED_EMBEDDING_BACKEND}")
    return backend


# ── loading ─────────────────────────────────────────────────────────────────


def load_corpus(path: Path | str = CASES_PATH) -> dict[str, Any]:
    """The raw corpus document. Shape is enforced by its own contract test."""
    path = Path(path)
    if not path.is_file():
        raise CorpusError(f"feedback regression corpus missing: {path}")
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(doc, dict) or not doc.get("cases"):
        raise CorpusError(f"{path.name}: expected a non-empty 'cases:' list")
    return doc


def active_cases(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Only ``status: active`` cases — the GATED set.

    A case the synthetic corpus cannot express yet carries
    ``status: blocked_on_corpus`` + an ``open_question``; counting it would make
    the gate a statement about fixture coverage instead of about behaviour.
    """
    return [case for case in (doc.get("cases") or [])
            if str(case.get("status") or STATUS_ACTIVE) == STATUS_ACTIVE]


def as_pack(doc: dict[str, Any], *,
            pack_dir: Path | str = DEFAULT_PACK_DIR) -> tuple[Pack, list[dict[str, Any]]]:
    """``(pack whose cases are the feedback ones, those raw case dicts)``.

    The scopes/documents/retrieval rows are the ``kb_golden_synth`` pack's, because
    that is where the corpus' ``citations_from`` / ``scope`` keys point. Loading
    through :func:`load_pack` keeps every cross-reference validated by the loader
    that owns the dialect — a dangling document key fails loud here, not as a
    mysterious case failure later.
    """
    base = load_pack(pack_dir)
    raw = active_cases(doc)
    cases = tuple(
        CaseSpec(
            id=str(case["id"]), kind=str(case.get("error_class") or "feedback"),
            tenant=str(case["tenant"]), user=str(case["user"]),
            groups=tuple(str(g) for g in (case.get("groups") or ())),
            roles=tuple(str(r) for r in (case.get("roles") or ())),
            departments=tuple(str(d) for d in (case.get("departments") or ())),
            turns=tuple(
                TurnSpec(question=str(turn["question"]),
                         chosen_scope=turn.get("chosen_scope") or None,
                         expect=dict(turn.get("expect") or {}))
                for turn in case["turns"]),
        )
        for case in raw
    )
    if not cases:
        raise CorpusError("no active case in the corpus — nothing to certify")
    return Pack(base.scopes, base.documents, cases, base.retrieval,
                base.intent_examples), raw


# ── running ─────────────────────────────────────────────────────────────────


def _case_rows(turns: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per-case roll-up: a case passes only when EVERY graded turn passed."""
    out: dict[str, dict[str, Any]] = {}
    for turn in turns:
        row = out.setdefault(str(turn["case"]), {
            "case": str(turn["case"]), "error_class": str(turn.get("kind") or ""),
            "turns": 0, "turns_passed": 0, "failures": []})
        row["turns"] += 1
        row["turns_passed"] += 1 if turn["ok"] else 0
        row["failures"].extend(f"#{turn['turn']}: {f}" for f in turn["failures"])
    for row in out.values():
        row["ok"] = row["turns_passed"] == row["turns"]
    return out


def _meta(raw: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """``case id -> {requirement, component, anchor}`` from the corpus.

    Carried into the report so a failing case names the harness component that
    owns it (``.kiro/steering/rules.md`` §0) and the ``path::symbol`` whose removal
    turns it red, without a reader opening the fixture.
    """
    return {str(case["id"]): {
        "requirement": str(case.get("requirement") or ""),
        "component": str(case.get("component") or ""),
        "anchor": str((case.get("red_when_reverted") or {}).get("anchor") or ""),
    } for case in raw}


def regressions(cases: dict[str, dict[str, Any]],
                baseline: dict[str, Any] | None) -> list[str] | None:
    """Cases that PASSED in ``baseline`` and fail now, or ``None`` with no baseline.

    ``None``, not ``[]``: "there is nothing to compare" reaches the gate as
    NOT_CHECKABLE, because reporting it as zero regressions would certify a
    comparison that never happened.
    """
    if baseline is None:
        return None
    was_ok = {str(row.get("case")): bool(row.get("ok"))
              for row in (baseline.get("cases") or [])}
    return sorted(case_id for case_id, row in cases.items()
                  if was_ok.get(case_id) and not row["ok"])


def aggregate(cases: dict[str, dict[str, Any]], regressed: list[str] | None,
              *, lane_b: dict[str, Any] | None = None) -> dict[str, Any]:
    """The report shape ``thresholds.yaml`` reads at ``metrics_at: overall``."""
    total = len(cases)
    passed = sum(1 for row in cases.values() if row["ok"])
    out: dict[str, Any] = {
        "cases": total,
        "cases_passed": passed,
        "case_pass_rate": round(passed / total, 4) if total else None,
        "regressed_cases": None if regressed is None else len(regressed),
        "regressed_case_ids": regressed,
        "turns": sum(row["turns"] for row in cases.values()),
        "turns_passed": sum(row["turns_passed"] for row in cases.values()),
    }
    # OQ-18: observed, never gated. Absent lane B ⇒ the keys are null, which the
    # gate reports as NOT_CHECKABLE in the informational block (it cannot fail).
    out["lane_b_turns_replayed"] = (lane_b or {}).get("turns_replayed")
    out["lane_b_case_pass_rate"] = (lane_b or {}).get("case_pass_rate")
    return out


def run_lane(conn: Any, *, path: Path | str = CASES_PATH,
             pack_dir: Path | str = DEFAULT_PACK_DIR,
             baseline: dict[str, Any] | None = None,
             lane_b: dict[str, Any] | None = None) -> dict[str, Any]:
    """Seed the corpus, run every active case, roll up to the gate metrics."""
    backend = require_baseline_embedding()  # before seeding embeds anything
    doc = load_corpus(path)
    pack, raw = as_pack(doc, pack_dir=pack_dir)
    seeded = seed(conn, pack)
    # Production links ``kb_scope.parent_id`` through the entity-layer migration,
    # which runs ONCE — before this harness inserts its catalogue — so the rows
    # ``seed`` just added keep ``parent_id`` NULL and the ancestor-chain retrieval
    # filter (``kb_topic_closure.retrieval_scope_ids``, R-3 / TD-0476) can never
    # reach a tenant-wide document. Re-run the SAME statement (the canonical
    # ``backfill_scope_tree`` — never a copy of the SQL) so this lane's R-3 case
    # (``ancestor_scope_reaches_tenant_wide``) is graded against the same 2-level
    # scope tree production has. Scoped to this lane, not the shared ``seed``: the
    # golden synth pack deliberately pins its mock gate to a pre-widening baseline
    # (``test_kb_golden_synth`` TD-0415), where the mock lexical leg + a widened
    # pool answers off-topic — unfaithful to production there, faithful here.
    backfill_scope_tree(conn)
    conn.commit()
    turns: list[dict[str, Any]] = []
    # All THREE model seams doubled, exactly as kb_golden_synth.run_pack does it:
    # the composer, the content guard and the non-stream ``complete`` the
    # condition audit uses, so the lane never reaches a network service.
    with AllowGuard(), OfflineComplete(), DeterministicComposer() as composer:
        for case in pack.cases:
            turns.extend(run_case(conn, case, seeded=seeded, composer=composer))
        retrieval = run_retrieval(conn, pack.retrieval, seeded=seeded)
        llm_calls = len(composer.calls)
    cases = _case_rows(turns)
    regressed = regressions(cases, baseline)
    return {
        "lane": "feedback_regression", "cases_file": str(path),
        "pack_dir": str(pack_dir), "embedding_backend": backend,
        "overall": aggregate(cases, regressed, lane_b=lane_b),
        "case_meta": _meta(raw),
        "cases": sorted(cases.values(), key=lambda row: str(row["case"])),
        "failures": [turn for turn in turns if not turn["ok"]],
        "retrieval_misses": [row for row in retrieval if not row["hit"]],
        "llm_calls": llm_calls,
        "turn_rows": turns,
    }


# ── CLI ─────────────────────────────────────────────────────────────────────


def _read_json(path: str) -> dict[str, Any] | None:
    if not path:
        return None
    text = Path(path).read_text(encoding="utf-8")
    return json.loads(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="R-16 lane A (feedback_regression)")
    parser.add_argument("--out", required=True,
                        help="evidence dir — the same one kb_release_check --run reads")
    parser.add_argument("--dsn", required=True,
                        help="postgresql:// DSN of a THROWAWAY database (it is "
                             "written to), e.g. --dsn \"$AGENTOPS_TEST_PG_URL\"")
    parser.add_argument("--cases", default=str(CASES_PATH))
    parser.add_argument("--pack", default=str(DEFAULT_PACK_DIR))
    parser.add_argument("--baseline", default="",
                        help="a previous feedback-regression-scores.json; without "
                             "it regressed_cases is null (NOT_CHECKABLE), never 0")
    parser.add_argument("--lane-b", default="",
                        help="optional lane B report (OQ-18: informational)")
    args = parser.parse_args(argv)

    if not args.dsn.startswith(("postgresql://", "postgres://")):
        print("ERROR: pass --dsn postgresql://… — Postgres-only by design, the "
              "cases are graded against the real store.", file=sys.stderr)
        return 2
    from .kb_golden_synth import _cli_connection  # refuses the live app DB (R-39)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    conn = _cli_connection(args.dsn)
    try:
        baseline = _read_json(args.baseline)
        report = run_lane(conn, path=Path(args.cases), pack_dir=Path(args.pack),
                          baseline=(baseline or {}).get("report", baseline),
                          lane_b=_read_json(args.lane_b))
    except (CorpusError, OSError, ValueError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    finally:
        conn.close()
    (out / REPORT_NAME).write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    overall = report["overall"]
    print(json.dumps(overall, ensure_ascii=False, indent=2))
    for row in report["cases"]:
        if not row["ok"]:
            meta = report["case_meta"].get(row["case"], {})
            print(f"[FAIL] {row['case']} ({meta.get('component')}/"
                  f"{meta.get('requirement')}): {'; '.join(row['failures'][:3])}",
                  file=sys.stderr)
    print(f"\n{out / REPORT_NAME}")
    # Usable as a step, not only as a producer of evidence read later (§7).
    rate, regressed = overall["case_pass_rate"], overall["regressed_cases"]
    return 0 if (rate is not None and rate >= 0.90 and regressed == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
