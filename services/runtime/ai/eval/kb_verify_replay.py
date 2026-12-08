"""Replay the number-grounding check over saved golden runs (#2835 V, rules G7).

    python -m services.runtime.ai.eval.kb_verify_replay --run <run_dir> [--run <run_dir> …]

A change to :func:`kb_number_grounding.ungrounded_numbers` touches EVERY answer, so
it is measured before it ships: each ANSWERED turn of a golden run is re-checked
with the rule as it was (:func:`ungrounded_pinned`, a pinned copy) and as it is
now, against the FULL text of the chunks the turn cited — the same corpus
``verify_answer`` joins, not the truncated ``snippet`` a run saves.

Output: every ``pass→hold`` and ``hold→pass`` flip with its strict-correct flag
(from the run's ``scores.json``: verdict as expected, no key fact missing, no
leak). Exit ``1`` when a flip would hurt — any ``hold→pass`` (the gate got
weaker), or a ``pass→hold`` on a turn that is strict-correct or has no score (a
right answer would now be refused); ``2`` on an input error; ``0`` otherwise.

Limits, stated rather than hidden: a run does not save the turn's tool numbers,
so a calculator total reads "hold" under BOTH rules (never a flip); a turn the
gate refused left no answer text to replay; a cited chunk that no longer exists
makes its turn ``unreplayable`` (counted, never passed silently).

Chunk text is read READ-ONLY from the dev cluster (``SET TRANSACTION READ ONLY``,
one ``SELECT``, rollback) by a plain ``psycopg`` script piped into the api pod — it
never imports an application module there (importing one runs the api boot path
against the shared DB, RC #2835 §8). Golden runs only: it reads ``kb_chunk`` by the
ids a golden run cited, never conversation tables.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai.kb_verify_text import strip_markers

ANSWERED = "answered"
PASS_TO_HOLD, HOLD_TO_PASS = "pass→hold", "hold→pass"
DEV_CONTEXT, NAMESPACE = "eks-agentos-dev", "agentos"
DEFAULT_KUBECONFIG = str(Path.home() / ".kube" / "agentos-eks-dev.yaml")
FETCH_TIMEOUT_S = 120

#: Runs INSIDE the api pod, on the pod's own DSN — not in this process. It must not
#: import application code (boot side effects), so it reads the one variable itself.
_POD_SCRIPT = '''
import json, os, sys
import psycopg
ids = [int(a) for a in sys.argv[1:]]
with psycopg.connect(os.environ["AGENTOS_DB_URL"]) as conn:  # guardrail-ignore: pod-side script, no app import allowed (RC #2835 §8)
    with conn.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute("SELECT id, text FROM kb_chunk WHERE id = ANY(%s)", (ids,))
        rows = cur.fetchall()
    conn.rollback()
json.dump({str(i): t for i, t in rows}, sys.stdout)
'''


class ReplayError(RuntimeError):
    """An input the replay cannot judge from (missing file, unreachable cluster)."""


def ungrounded_pinned(text: str, source: str) -> tuple[str, ...]:
    """``ungrounded_numbers`` as it was on ``ci`` before #2835 V (no tool numbers):
    ordinals stripped from the answer only. PINNED — never "fix" this copy; it is
    the baseline the new rule is compared with."""
    claims = grounding.claim_set(grounding.strip_list_ordinals(text))
    return tuple(sorted(claims - grounding.claim_set(source)))


def answered_turns(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every ANSWERED, cited turn of a run — single-turn records and multi-turn
    conversations alike — as ``{key, question, reply, chunk_ids, tier}``."""
    out: list[dict[str, Any]] = []
    for record in results:
        ident = str(record.get("id") or record.get("conversation_id") or "")
        for position, turn in enumerate(record.get("turns") or [record]):
            done = turn.get("done") or {}
            ids = [int(c["chunk_id"]) for c in done.get("citations") or []
                   if isinstance(c, dict) and c.get("chunk_id") is not None]
            if done.get("verdict") != ANSWERED or not ids:
                continue
            out.append({
                "key": (ident, int(turn.get("index", position))),
                "question": str(turn.get("user") or turn.get("question") or ""),
                "reply": str(done.get("reply") or ""), "chunk_ids": ids,
                "tier": done.get("tier"),
            })
    return out


def strict_correct(scores: dict[str, Any]) -> dict[tuple[str, int], bool]:
    """``(id, turn index) → strict-correct`` from a run's ``scores.json`` rows."""
    return {
        (str(row.get("conversation_id") or row.get("id") or ""),
         int(row.get("turn_index") or 0)):
        bool(row.get("verdict_match")) and not row.get("key_facts_missing")
        and not row.get("leak")
        for row in scores.get("rows") or []
    }


def replay(turns: list[dict[str, Any]], chunks: dict[int, str],
           correct: dict[tuple[str, int], bool]) -> dict[str, Any]:
    """Old vs new verdict of every turn; ``flips`` lists only the ones that moved."""
    flips: list[dict[str, Any]] = []
    counts = {"turns": len(turns), "unreplayable": 0, "pass_both": 0, "hold_both": 0,
              PASS_TO_HOLD: 0, HOLD_TO_PASS: 0}
    for turn in turns:
        missing = [cid for cid in turn["chunk_ids"] if cid not in chunks]
        if missing:
            counts["unreplayable"] += 1
            continue
        source = " \n ".join(chunks[cid] for cid in turn["chunk_ids"])
        reply = strip_markers(turn["reply"])  # as verify_answer: a [c:id] is not a claim
        old = ungrounded_pinned(reply, source)
        new = grounding.ungrounded_numbers(reply, source)
        if bool(old) == bool(new):
            counts["hold_both" if new else "pass_both"] += 1
            continue
        flip = PASS_TO_HOLD if new else HOLD_TO_PASS
        counts[flip] += 1
        flips.append({
            "id": turn["key"][0], "turn_index": turn["key"][1], "flip": flip,
            "strict_correct": correct.get(turn["key"]), "tier": turn["tier"],
            "tokens": list(new or old), "chunk_ids": turn["chunk_ids"],
            "question": turn["question"],
        })
    return {"counts": counts, "flips": flips}


def blocking(flips: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flips that fail the gate. A ``pass→hold`` whose strict flag is unknown (the
    turn has no score row) blocks too: unknown is not "known to be wrong"."""
    return [f for f in flips
            if f["flip"] == HOLD_TO_PASS or f["strict_correct"] is not False]


def fetch_chunks(ids: list[int], *, kubeconfig: str) -> dict[int, str]:
    """Full text of ``ids`` from THE dev cluster (rules G13: the one context, not a
    parameter), read-only (see module docstring)."""
    if not ids:
        return {}
    command = ["kubectl", "--kubeconfig", kubeconfig, "--context", DEV_CONTEXT, "-n", NAMESPACE,
               "exec", "-i", "deploy/agentos-api", "-c", "api", "--", "python", "-",
               *[str(i) for i in ids]]
    try:
        done = subprocess.run(command, input=_POD_SCRIPT, capture_output=True, text=True,
                              timeout=FETCH_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReplayError(f"chunk fetch did not run: {exc}") from exc
    if done.returncode != 0:
        raise ReplayError(f"chunk fetch failed ({done.returncode}): {done.stderr.strip()[-400:]}")
    try:
        return {int(k): str(v or "") for k, v in json.loads(done.stdout).items()}
    except (ValueError, AttributeError) as exc:
        raise ReplayError(f"chunk fetch returned no JSON: {exc}") from exc


def load_run(run_dir: Path) -> tuple[list[dict[str, Any]], dict[tuple[str, int], bool]]:
    """Answered turns + strict flags of one run. A run with no ``scores.json`` still
    replays, with every strict flag unknown — so any ``pass→hold`` in it blocks."""
    results_path, scores_path = run_dir / "results.jsonl", run_dir / "scores.json"
    if not results_path.is_file():
        raise ReplayError(f"{run_dir}: no results.jsonl")
    results = [json.loads(line) for line in
               results_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not scores_path.is_file():
        print(f"NOTE {run_dir.name}: no scores.json — strict flags unknown", file=sys.stderr)
        return answered_turns(results), {}
    return answered_turns(results), strict_correct(
        json.loads(scores_path.read_text(encoding="utf-8")))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay KB number grounding, old vs new")
    parser.add_argument("--run", action="append", required=True, help="golden run dir")
    parser.add_argument("--chunks-json", default=None,
                        help="offline {chunk_id: text} file instead of the cluster read")
    parser.add_argument("--kubeconfig", default=DEFAULT_KUBECONFIG)
    parser.add_argument("--out", default=None, help="write the JSON report here")
    args = parser.parse_args(argv)
    try:
        runs = {name: load_run(Path(name)) for name in args.run}
        wanted = sorted({cid for turns, _ in runs.values() for t in turns
                         for cid in t["chunk_ids"]})
        if args.chunks_json:
            raw = json.loads(Path(args.chunks_json).read_text(encoding="utf-8"))
            chunks = {int(k): str(v or "") for k, v in raw.items()}
        else:
            chunks = fetch_chunks(wanted, kubeconfig=args.kubeconfig)
    except (ReplayError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    report: dict[str, Any] = {"chunks_wanted": len(wanted), "chunks_found": len(chunks),
                              "runs": {}}
    failing: list[dict[str, Any]] = []
    for name, (turns, correct) in runs.items():
        result = replay(turns, chunks, correct)
        report["runs"][name] = result  # the path as given: two runs may share a dir name
        failing += blocking(result["flips"])
        print(f"{Path(name).name}: " + " · ".join(
            f"{k}={v}" for k, v in result["counts"].items()))
        for flip in result["flips"]:
            print(f"  {flip['flip']} {flip['id']}#{flip['turn_index']} "
                  f"strict_correct={flip['strict_correct']} tier={flip['tier']} "
                  f"tokens={flip['tokens']} chunks={flip['chunk_ids']}")
    report["blocking"] = len(failing)
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
    print(f"blocking flips: {len(failing)}")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
