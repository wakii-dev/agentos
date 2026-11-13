"""Build ``cases_v2.json`` from ``cases.json`` (spec teach-compose-v2 T-1a, D-11).

Independent-author tool (rules §7.3): it never imports the composer, analyzer or IR code.
It copies every v1 case unchanged and adds ONLY:

* ``samples[i].rows``   — synthetic, PII-free rows (≥ 5) matching ``samples[i].columns``;
* ``answers``           — scripted answers to the clarifying questions a careful assistant
                          would ask, keyed ``{"match": {"reason", "about"}, "text"}`` (D-11);
* ``expect.executable`` — the expected outcome of running the described rules on the
                          sample rows, computed here by plain Python (no pandas, no repo code)
                          so every number is hand-checkable.

Run:  python services/tests/fixtures/teach_compose_golden/tools/build_cases_v2.py [--check]
``--check`` rebuilds in memory and exits 1 when the committed ``cases_v2.json`` differs.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GOLDEN = HERE.parent
V1 = GOLDEN / "cases.json"
V2 = GOLDEN / "cases_v2.json"


sys.path.insert(0, str(HERE))  # sibling modules; works under `python -I` too

import _v2_cases_a as _a  # noqa: E402
import _v2_cases_b as _b  # noqa: E402
from _v2_helpers import as_dicts  # noqa: E402

BUILDERS = {
    name: getattr(mod, name)
    for mod in (_a, _b)
    for name in dir(mod)
    if name.startswith("tc") and callable(getattr(mod, name))
}
assert len(BUILDERS) == 23, sorted(BUILDERS)


def build() -> dict:
    v1 = json.loads(V1.read_text(encoding="utf-8"))
    out = copy.deepcopy(v1)
    out["version"] = 2
    out["about"] = (
        v1["about"] + " v2 (spec teach-compose-v2 T-1a, D-11): adds samples[].rows, answers and "
        "expect.executable only; ids and every v1 expect field are unchanged. Independent author A."
    )
    for case in out["cases"]:
        rows, answers, exe = BUILDERS[case["id"][:4]](case)
        assert len(rows) == len(case["samples"]), case["id"]
        for sample, sample_rows in zip(case["samples"], rows):
            as_dicts(sample["columns"], sample_rows)  # shape check
            assert len(sample_rows) >= 5, (case["id"], sample["file"])
            sample["rows"] = sample_rows
        case["answers"] = answers
        case["expect"]["executable"] = {"pending_after_answers": 0, **exe}
    return out


def dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def main(argv: list[str]) -> int:
    text = dump(build())
    if "--check" in argv:
        same = V2.is_file() and V2.read_text(encoding="utf-8") == text
        print("cases_v2.json up to date" if same else "cases_v2.json is STALE — rebuild")
        return 0 if same else 1
    V2.write_text(text, encoding="utf-8")
    print(f"wrote {V2}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
