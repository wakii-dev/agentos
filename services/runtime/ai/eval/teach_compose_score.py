"""Score a teach-compose golden run — deterministic, structural, free (T-12, R-2).

    python -m services.runtime.ai.eval.teach_compose_score \
        --golden services/tests/fixtures/teach_compose_golden/cases.json \
        --run <run_dir> [--threshold 0.9]

Each case of the golden states the EXPECTED STRUCTURE of the draft (node roles, which
steps run on the person's machine and whether they fan out over N rows, edges, notify,
typed params, clarification). The scorer reads the raw API answer stored by
``teach_compose_run`` through :mod:`teach_compose_extract`, aligns actual top-level nodes
to expected slots (a role-compatible injective assignment that maximises satisfied edges —
node ids are composer-chosen, so order/ids are never compared), then runs a fixed list of
checks.

* **strict** (headline, gated): share of cases whose every check passes.
* **lenient** (reported apart, rules §7.2): mean share of checks passed per case.

``--threshold`` (default 0.9, spec R-2) gates strict: below ⇒ exit 1. A golden case with
no result in the run counts as failed (``not_run``) — a short run never inflates the score.
Writes ``<run>/scores.json``.

``--protocol v2`` (spec teach-compose-v2 D-11; ``auto`` reads the run's ``run.json``) scores
draft-strict + executable-strict + lenient through :mod:`teach_compose_score_v2`; the v1
definition above is unchanged and still reproduces MEAS5.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .teach_compose_extract import Node, Structure, extract

DEFAULT_GOLDEN = "services/tests/fixtures/teach_compose_golden/cases.json"
DEFAULT_THRESHOLD = 0.9


# ── golden + run io ──────────────────────────────────────────────────────────


def load_cases(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data["cases"] if isinstance(data, dict) else data
    ids = [c["id"] for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case ids in golden")
    return cases


def load_results(run_dir: Path) -> dict[str, dict]:
    """Last record per case id (a resumed run may append a retry)."""
    out: dict[str, dict] = {}
    path = run_dir / "results.jsonl"
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue  # torn last line of a killed run
        if isinstance(rec, dict) and rec.get("id"):
            out[rec["id"]] = rec
    return out


# ── alignment ────────────────────────────────────────────────────────────────


def _fits(slot: dict, node: Node) -> bool:
    roles = slot["role"] if isinstance(slot["role"], list) else [slot["role"]]
    if "device" in roles:
        return node.device is not None and node.device == slot.get("mode", node.device)
    return node.device is None and any(r in node.roles for r in roles)


def _edge_alts(spec: Any) -> list[tuple[str, str]]:
    if isinstance(spec, dict):
        return [tuple(e) for e in spec.get("any_of", [])]
    return [tuple(spec)]


def _edges_ok(edges: list, assign: dict[str, str], actual: set[tuple[str, str]]) -> int:
    hits = 0
    for spec in edges:
        for a, b in _edge_alts(spec):
            if a in assign and b in assign and (assign[a], assign[b]) in actual:
                hits += 1
                break
    return hits


def align(slots: list[dict], edges: list, st: Structure) -> dict[str, str]:
    """Slot → node id. Best = most required slots, then most edges, then most optional."""
    order = sorted(slots, key=lambda s: bool(s.get("optional")))
    best: tuple[tuple[int, int, int], dict[str, str]] = ((-1, -1, -1), {})

    def key(assign: dict[str, str]) -> tuple[int, int, int]:
        req = sum(1 for s in slots if not s.get("optional") and s["slot"] in assign)
        opt = sum(1 for s in slots if s.get("optional") and s["slot"] in assign)
        return req, _edges_ok(edges, assign, st.edges), opt

    def rec(i: int, assign: dict[str, str], used: set[str]) -> None:
        nonlocal best
        if i == len(order):
            k = key(assign)
            if k > best[0]:
                best = (k, dict(assign))
            return
        slot = order[i]
        for nid, node in st.nodes.items():
            if nid not in used and _fits(slot, node):
                assign[slot["slot"]] = nid
                used.add(nid)
                rec(i + 1, assign, used)
                used.discard(nid)
                del assign[slot["slot"]]
        rec(i + 1, assign, used)  # slot left unassigned

    rec(0, {}, set())
    return best[1]


# ── checks ───────────────────────────────────────────────────────────────────


def _notify_nodes(st: Structure) -> list[Node]:
    return [n for n in st.nodes.values() if n.device is None and "notify" in n.roles]


def _norm(text: str) -> str:
    return text.lower().replace("_", "").replace(" ", "").replace("-", "")


def _check_notify(exp: dict, st: Structure, slots: list[dict] | None,
                  assign: dict[str, str]) -> list[tuple[str, bool, str]]:
    nodes = _notify_nodes(st)
    if not exp.get("present"):
        return [("notify_absent", not nodes, f"{len(nodes)} notify node(s)")]
    if not nodes:
        return [("notify_present", False, "no notify node")]
    aligned = [assign[s["slot"]] for s in slots or []
               if s["role"] == "notify" and s["slot"] in assign]
    node = st.nodes.get(aligned[0]) if aligned else nodes[0]
    blob = json.dumps(node.config, ensure_ascii=False, default=str)
    card = (node.config or {}).get("card") or {}
    has_spec = bool(card.get("config_draft")) or bool((node.config or {}).get("spec"))
    out = [("notify_present", True, node.id), ("notify_spec", has_spec, "config_draft/spec")]
    if exp.get("channel"):
        out.append(("notify_channel", _norm(exp["channel"]) in _norm(blob), exp["channel"]))
    extras_blob = (blob + json.dumps(st.form_draft.get("notifyExtras") or [])).lower()
    for email in exp.get("extras") or []:
        out.append(("notify_extras", email.lower() in extras_blob, email))
    return out


def _check_params(expected: list[dict], st: Structure) -> tuple[bool, str]:
    pool = list(st.params)
    for want in expected:
        types = want["type"] if isinstance(want["type"], list) else [want["type"]]
        hit = next((p for p in pool if p.get("type") in types
                    and (not want.get("mode") or p.get("mode") == want["mode"])), None)
        if hit is None:
            return False, f"missing {want} (found {len(st.params)} typed params)"
        pool.remove(hit)
    return True, f"{len(expected)} matched"


def score_structure(exp: dict, st: Structure) -> tuple[list[tuple[str, bool, str]], dict]:
    """The structural checks of one expectation on one extracted draft (no run status).
    Pending nodes (compose v2) are slotted like real nodes but never count as a forbidden
    role: a question is not an invented op (D-6). ``exp["node_count"]`` = ``{min, max}``
    overrides the count derived from the slots (held-out v2 shape)."""
    checks: list[tuple[str, bool, str]] = []
    slots, edges = exp.get("nodes"), exp.get("edges") or []
    assign: dict[str, str] = {}
    if slots is not None:
        assign = align(slots, edges, st)
        need = sum(1 for s in slots if not s.get("optional"))
        bounds = exp.get("node_count") if isinstance(exp.get("node_count"), dict) else {}
        lo, hi = bounds.get("min", need), bounds.get("max", len(slots))
        checks.append(("node_count", lo <= len(st.nodes) <= hi,
                       f"{len(st.nodes)} top-level, expected {lo}..{hi}"))
        modeless = any(s["role"] == "device" and not s.get("mode") for s in slots)
        for mode in () if modeless else ("map", "single"):
            want = sum(1 for s in slots if s["role"] == "device" and s.get("mode") == mode)
            got = sum(1 for n in st.nodes.values() if n.device == mode)
            checks.append((f"device_{mode}", want == got, f"{got} vs {want}"))
        for s in slots:
            if s["role"] == "device" and s.get("mode") == "map" and s.get("items"):
                node = st.nodes.get(assign.get(s["slot"], ""))
                if node is None or node.items is None:
                    checks.append(("map_items_not_observable", False, s["slot"]))
                else:
                    checks.append(("map_items", node.items == s["items"],
                                   f"{node.items} vs {s['items']} ({node.items_source})"))
        missing = [s["slot"] for s in slots if not s.get("optional") and s["slot"] not in assign]
        checks.append(("roles", not missing, f"unmatched slots {missing}"))
        hit = _edges_ok(edges, assign, st.edges)
        checks.append(("edges", hit == len(edges), f"{hit}/{len(edges)}"))
    if "notify" in exp:
        checks.extend(_check_notify(exp["notify"], st, slots, assign))
    if exp.get("typed_params"):
        ok, detail = _check_params(exp["typed_params"], st)
        checks.append(("typed_params", ok, detail))
    if exp.get("clarification"):
        checks.append(("clarification", st.clarification is not None,
                       st.clarification or "no question surfaced"))
    for role in exp.get("forbidden_roles") or []:
        bad = [n.id for n in st.nodes.values() if not n.pending and _fits({"role": role}, n)]
        checks.append(("forbidden_role", not bad, f"{role}: {bad}"))
    for text in exp.get("forbidden_strings") or []:
        checks.append(("forbidden_string", text.lower() not in st.raw_text, text))
    summary_nodes = [n.id for n in st.nodes.values() if any("summary" in r for r in n.roles)]
    checks.append(("no_summary_node", not summary_nodes, str(summary_nodes)))
    return checks, assign


def score_case(case: dict, record: dict | None) -> dict[str, Any]:
    exp = case["expect"]
    checks: list[tuple[str, bool, str]] = []
    if record is None:
        checks.append(("not_run", False, "no result in run"))
        return _verdict(case, checks, {})
    status = record.get("status")
    blocked_ok = bool(exp.get("blocked_is_pass")) and status == "blocked"
    if blocked_ok:
        checks.append(("completed", True, "blocked by guard (accepted)"))
        return _verdict(case, checks, {})
    checks.append(("completed", status == "ok", f"status={status} {record.get('error') or ''}"))
    if status != "ok":
        return _verdict(case, checks, {})

    st = extract(record, case)
    found, assign = score_structure(exp, st)
    checks.extend(found)
    return _verdict(case, checks, assign)


def _verdict(case: dict, checks: list[tuple[str, bool, str]], assign: dict) -> dict:
    passed = sum(1 for _, ok, _ in checks if ok)
    return {"id": case["id"], "category": case.get("category"), "domain": case.get("domain"),
            "pass": all(ok for _, ok, _ in checks), "partial": round(passed / len(checks), 4),
            "failed": [{"check": c, "detail": d} for c, ok, d in checks if not ok],
            "checks": [{"check": c, "ok": ok, "detail": d} for c, ok, d in checks],
            "alignment": assign}


def score_run(cases: list[dict], results: dict[str, dict]) -> dict[str, Any]:
    rows = [score_case(c, results.get(c["id"])) for c in cases]
    n = len(rows) or 1
    by_cat: dict[str, list[dict]] = {}
    for r in rows:
        by_cat.setdefault(r["category"] or "-", []).append(r)
    causes: dict[str, list[str]] = {}
    for r in rows:
        for f in {f["check"] for f in r["failed"]}:
            causes.setdefault(f, []).append(r["id"])
    return {
        "cases": len(rows),
        "strict": round(sum(r["pass"] for r in rows) / n, 4),
        "lenient": round(sum(r["partial"] for r in rows) / n, 4),
        "by_category": {k: {"n": len(v), "strict": round(sum(r["pass"] for r in v) / len(v), 4)}
                        for k, v in sorted(by_cat.items())},
        "failure_causes": dict(sorted(causes.items(), key=lambda kv: -len(kv[1]))),
        "rows": rows,
    }


def run_protocol(run_dir: Path) -> str:
    """The protocol a run was made with (``run.json``); a run without one is v1."""
    meta = run_dir / "run.json"
    if meta.is_file():
        try:
            return str(json.loads(meta.read_text(encoding="utf-8")).get("protocol") or "v1")
        except (json.JSONDecodeError, AttributeError):
            return "v1"
    return "v1"


def score_dir(run_dir: Path, golden: Path, protocol: str = "auto") -> dict[str, Any]:
    """Scores of one run dir under its protocol (v1 = the MEAS5 definition, unchanged)."""
    proto = run_protocol(run_dir) if protocol == "auto" else protocol
    cases, results = load_cases(golden), load_results(run_dir)
    if proto == "v2":
        from .teach_compose_score_v2 import score_run_v2

        return score_run_v2(cases, results)
    from .teach_compose_score_v2 import normalize_case  # held-out v2 shape → v1 keys

    out = score_run([normalize_case(c) for c in cases], results)
    out["protocol"] = "v1"
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score a teach-compose golden run")
    parser.add_argument("--golden", default=DEFAULT_GOLDEN)
    parser.add_argument("--run", required=True, help="run dir holding results.jsonl")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument("--protocol", choices=("auto", "v1", "v2"), default="auto",
                        help="auto = read run.json (absent ⇒ v1)")
    args = parser.parse_args(argv)
    run_dir = Path(args.run)
    scores = score_dir(run_dir, Path(args.golden), args.protocol)
    scores["threshold"] = args.threshold
    scores["gate"] = "pass" if scores["strict"] >= args.threshold else "fail"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "scores.json").write_text(json.dumps(scores, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    for r in scores["rows"]:
        mark = "PASS" if r["pass"] else "FAIL"
        why = "; ".join(f"{f['check']}: {f['detail']}" for f in r["failed"])
        print(f"{mark} {r['partial']:.2f} {r['id']}" + (f" — {why}" if why else ""))
    if scores["protocol"] == "v2":
        print(f"draft_strict={scores['draft_strict']} "
              f"executable_strict={scores['executable_strict']} lenient={scores['lenient']} "
              f"threshold={args.threshold} gate={scores['gate']}")
    else:
        print(f"strict={scores['strict']} lenient={scores['lenient']} "
              f"threshold={args.threshold} gate={scores['gate']}")
    return 0 if scores["gate"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
