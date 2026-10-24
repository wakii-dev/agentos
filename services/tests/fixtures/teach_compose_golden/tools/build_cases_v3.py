"""Build + check ``cases_v3.json`` from ``cases_v2.json`` (spec teach-compose-v2 T-17a, D-27).

Independent author A3 (rules §7.3): read only the spec (R-17…R-25, D-27), this folder's
README / cases_v2.json / tools. It never imports the composer, IR, scorer or any repo code.
Every v2 case is copied unchanged and gets ONLY the D-27 fields:

* ``expected_result`` — the final file the person expects on the samples ({file, columns,
                        rows, keys}), computed here by plain Python from the sample rows;
* ``skills[]``        — one expected skill per stage ({ref, slot, match, expected_output,
                        corrections[], fallback}); ``expected_output`` is the skill's test
                        table on the sample, also computed here;
* ``add_missing`` · ``wiring`` (+ ``wiring_edges``) · ``exam_fallback`` · ``budget.k``.

Run:  python services/tests/fixtures/teach_compose_golden/tools/build_cases_v3.py [--check]
``--check`` rebuilds in memory, validates the format and the cross-checks against
``expect.executable`` of v2, and exits 1 when anything fails or the committed file is stale.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GOLDEN = HERE.parent
V2 = GOLDEN / "cases_v2.json"
V3 = GOLDEN / "cases_v3.json"

sys.path.insert(0, str(HERE))  # sibling modules; works under `python -I` too

import _v3_cases_a as _a  # noqa: E402
import _v3_cases_b as _b  # noqa: E402
from _v3_helpers import COMPARE, KINDS, OUTCOME, WHEN, fold  # noqa: E402

BUILDERS = {n: getattr(m, n) for m in (_a, _b) for n in dir(m)
            if re.fullmatch(r"tc\d\d", n) and callable(getattr(m, n))}
assert len(BUILDERS) == 23, sorted(BUILDERS)
FIELDS = ("expected_result", "skills", "add_missing", "wiring", "wiring_edges", "exam_fallback",
          "budget")


def build() -> dict:
    v2 = json.loads(V2.read_text(encoding="utf-8"))
    out = copy.deepcopy(v2)
    out["version"] = 3
    out["about"] = (
        v2["about"] + " v3 (spec teach-compose-v2 T-17a, D-27): adds expected_result, skills[] "
        "(expected_output, corrections, fallback), add_missing, wiring, wiring_edges, "
        "exam_fallback and budget.k for the simulated student; ids, expect and samples are "
        "unchanged. Independent author A3."
    )
    for case in out["cases"]:
        case.update(BUILDERS[case["id"][:4]](case))
    return out


def dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


# ── checks ───────────────────────────────────────────────────────────────────


def _strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def _check_table(t: dict, where: str, errs: list) -> None:
    if not t.get("columns") or not isinstance(t.get("rows"), list):
        errs.append(f"{where}: needs columns + rows")
        return
    for r in t["rows"]:
        if len(r) != len(t["columns"]):
            errs.append(f"{where}: row width {len(r)} != {len(t['columns'])}")


def _check_case(c: dict, v2c: dict, errs: list) -> None:
    cid = c["id"]
    for k in ("id", "expect", "samples", "answers", "description", "domain", "category"):
        if c.get(k) != v2c.get(k):
            errs.append(f"{cid}: {k} differs from cases_v2.json")
    for f in FIELDS:
        if f not in c:
            errs.append(f"{cid}: missing {f}")
    res = c["expected_result"]
    _check_table(res, f"{cid}.expected_result", errs)
    if not res.get("file") or not set(res["keys"]) <= set(res["columns"]):
        errs.append(f"{cid}: expected_result needs file and keys ⊆ columns")
    idx = [res["columns"].index(k) for k in res["keys"]]
    seen = [tuple(fold(r[i]) for i in idx) for r in res["rows"]]
    if len(seen) != len(set(seen)):
        errs.append(f"{cid}: expected_result keys are not unique")
    skills = c["skills"]
    refs = [s["ref"] for s in skills]
    if refs != [f"S{i}" for i in range(1, len(skills) + 1)]:
        errs.append(f"{cid}: refs must be S1..Sk in order, got {refs}")
    for s in skills:
        w = f"{cid}.{s['ref']}"
        kinds = s["match"]["kind"]
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if not set(kinds) <= KINDS or not s["match"]["keywords"]:
            errs.append(f"{w}: bad match {s['match']}")
        eo = s["expected_output"]
        _check_table(eo, f"{w}.expected_output", errs)
        if eo.get("compare") not in COMPARE:
            errs.append(f"{w}: compare must be one of {sorted(COMPARE)}")
        if eo.get("compare") == "key_outcome" and any(r[1] not in OUTCOME.values() for r in eo["rows"]):
            errs.append(f"{w}: key_outcome values must be {sorted(OUTCOME.values())}")
        if not s["fallback"] or any(x["when"] not in WHEN or not x["text"] for x in s["corrections"]):
            errs.append(f"{w}: fallback + corrections[{{when ∈ WHEN, text}}] required")
    outs = [s for s in skills if s["match"]["kind"] == "output"]
    if len(outs) != 1 or outs[0]["expected_output"]["rows"] != res["rows"] \
            or outs[0]["expected_output"]["columns"] != res["columns"]:
        errs.append(f"{cid}: exactly one output skill whose expected_output == expected_result")
    if [a["ref"] for a in c["add_missing"]] != refs:
        errs.append(f"{cid}: add_missing must cover every skill")
    used = set(re.findall(r"\{(S\d+)\}", c["wiring"]))
    if used != set(refs):
        errs.append(f"{cid}: wiring must name every skill exactly by {{Sn}}, got {sorted(used)}")
    for e in c["wiring_edges"]:
        for pair in (e["any_of"] if isinstance(e, dict) else [e]):
            if not set(pair) <= set(refs):
                errs.append(f"{cid}: wiring_edges ref outside skills {pair}")
    if c["budget"] != {"k": len(skills)} or not c["exam_fallback"]:
        errs.append(f"{cid}: budget.k == len(skills) and exam_fallback required")
    _cross_check_v2(c, errs)


def _cross_check_v2(c: dict, errs: list) -> None:
    """The v3 tables must agree with the independently written v2 ``expect.executable``."""
    exe = c["expect"]["executable"]
    by_slot = {s["slot"]: s for s in c["skills"]}
    cid = c["id"]
    for st in exe.get("steps", []):
        s = by_slot.get(st["slot"])
        if s is None:
            errs.append(f"{cid}: no skill for v2 slot {st['slot']}")
        elif len(s["expected_output"]["rows"]) != st["rows_after"]:
            errs.append(f"{cid}.{st['slot']}: {len(s['expected_output']['rows'])} rows, "
                        f"v2 says {st['rows_after']}")
    rec = exe.get("reconcile")
    if rec:
        rows = by_slot[rec["slot"]]["expected_output"]["rows"]
        got = {k: sum(1 for r in rows if r[1] == v) for k, v in OUTCOME.items()}
        want = {k: rec[k] for k in OUTCOME}
        if got != want:
            errs.append(f"{cid}: reconcile counts {got} != v2 {want}")
        bad = sorted(r[0] for r in rows if r[1] == OUTCOME["mismatched"])
        if bad != sorted(rec["mismatched_keys"]):
            errs.append(f"{cid}: mismatched keys {bad} != v2 {rec['mismatched_keys']}")
    for name in ("aggregate_values", "derived_values"):
        if name not in exe:
            continue
        want = exe[name]
        if name == "derived_values":
            (col, want), = want.items()
        for s in c["skills"]:
            eo = s["expected_output"]
            cols = eo["columns"]
            if name == "derived_values" and col not in cols:
                continue
            if name == "aggregate_values" and "aggregate" not in s["match"]["kind"]:
                continue
            if name == "derived_values":
                got = {r[0]: _num(r[cols.index(col)]) for r in eo["rows"]}
            elif len(cols) == 2:
                got = {r[0]: _num(r[1]) for r in eo["rows"]}
            else:
                got = {r[0]: {k: _num(v) for k, v in zip(cols[1:], r[1:])} for r in eo["rows"]}
            norm = {k: (_num(v) if not isinstance(v, dict) else {a: _num(b) for a, b in v.items()})
                    for k, v in want.items()}
            if got != norm:
                errs.append(f"{cid}.{s['ref']}: {name} {got} != v2 {norm}")
            break
        else:
            errs.append(f"{cid}: no skill carries v2 {name}")


# The T-20 gate (scripts/legacy_name_gate.py) does not scan this JSON's prose, so the
# builder mirrors it on every string it writes.
_LEGACY_WORD = re.compile(r"agent", re.I)  # naming-ignore: the word this check forbids


def check(data: dict) -> list[str]:
    errs: list[str] = []
    v2 = json.loads(V2.read_text(encoding="utf-8"))
    if len(data["cases"]) != 23 or [c["id"] for c in data["cases"]] != [c["id"] for c in v2["cases"]]:
        errs.append("need the same 23 ids as cases_v2.json, same order")
    for c, v2c in zip(data["cases"], v2["cases"]):
        _check_case(c, v2c, errs)
    hits = [s for s in _strings(data) if _LEGACY_WORD.search(s)]
    if hits:
        errs.append(f"v2 legacy word in JSON text (T-20 repo guardrail): {hits[:3]}")
    return errs


def main(argv: list[str]) -> int:
    data = build()
    errs = check(data)
    for e in errs:
        print("FAIL", e)
    text = dump(data)
    if "--check" in argv:
        same = V3.is_file() and V3.read_text(encoding="utf-8") == text
        print("cases_v3.json up to date" if same else "cases_v3.json is STALE — rebuild")
        if not errs and same:
            n = sum(len(c["skills"]) for c in data["cases"])
            print(f"OK: 23 cases, {n} skills, id/expect/samples ≡ cases_v2.json, "
                  "v2 executable cross-checks pass")
        return 0 if same and not errs else 1
    if errs:
        return 1
    V3.write_text(text, encoding="utf-8")
    print(f"wrote {V3}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
