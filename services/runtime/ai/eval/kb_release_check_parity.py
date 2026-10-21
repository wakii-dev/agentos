"""v2-parity rows for the declarative KB release gate (kb-v2-port T-18, spec §Verification).

The port's acceptance rule is "≥ v2's latest within ±1 point" (ADR-0057), per seed,
on the corpus v2 measured. A fixed floor in ``gates:`` cannot say that: v2's
numbers differ per seed (strict 0.9600 / 0.9699), and they only mean something for
the SAME golden file sampled with the SAME ``--limit`` and seed. So the baseline is
DATA in ``thresholds.yaml`` (``parity:``) and this module turns it into gate rows
that ``kb_release_check.evaluate_gate`` appends to the ordinary ones — one gate
file, one verdict, one exit code.

Which baseline applies is decided from the evidence, never guessed:
``run.json`` (written by ``kb_golden_run``) names the golden file, the seed and
the limit; the golden file's sha256 must equal the baseline's. Outcomes:

* sha matches, seed + limit declared ⇒ one PASS/FAIL row per metric, floor =
  v2 value − ``tolerance``;
* sha matches but the seed or limit is not one v2 measured ⇒ NOT_CHECKABLE (a
  release run on the parity corpus that cannot be compared must not pass quietly);
* ``run.json`` or the golden file is unreadable ⇒ NOT_CHECKABLE;
* sha matches no baseline (e.g. ``baseline_v1``, which v2 gated against its own
  wave-3 floor, not a parity number) ⇒ an informational row saying so.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

__all__ = ["ParityError", "parity_rows", "validate_parity"]

NOT_CHECKABLE = "NOT_CHECKABLE"


class ParityError(ValueError):
    """``parity:`` is malformed — a typo must stop the gate, not drop the check."""


def validate_parity(parity: Any, reports: Mapping[str, Any], where: str) -> None:
    """Fail loud on a ``parity:`` block the gate could not honour."""
    if parity is None:
        return
    if not isinstance(parity, Mapping) or not isinstance(parity.get("baselines"), list):
        raise ParityError(f"{where}: 'parity:' needs a 'baselines:' list")
    tol = parity.get("tolerance")
    if isinstance(tol, bool) or not isinstance(tol, (int, float)) or not 0 <= tol < 1:
        raise ParityError(f"{where}: parity.tolerance must be a number in [0, 1)")
    for base in parity["baselines"]:
        name = (base or {}).get("name") or "?"
        for key in ("name", "run_json", "golden_sha256", "limit", "seeds"):
            if not (base or {}).get(key):
                raise ParityError(f"{where}: parity baseline {name!r} lacks {key!r}")
        for seed, metrics in base["seeds"].items():
            for dotted in metrics or {}:
                section = str(dotted).split(".", 1)[0]
                if "." not in str(dotted) or section not in reports:
                    raise ParityError(
                        f"{where}: parity {name!r} seed {seed}: {dotted!r} is not "
                        f"<report>.<metric> with a declared report")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _blocked(name: str, detail: str) -> dict[str, Any]:
    return {"report": "parity", "file": "", "metric": name, "limit": "v2 parity",
            "observed": None, "status": NOT_CHECKABLE, "detail": detail}


def _baseline_rows(base: Mapping[str, Any], run_dir: Path, tolerance: float,
                   reports: Mapping[str, Any], loaded: Mapping[str, Any],
                   gate_row: Callable[..., dict[str, Any]]) -> tuple[list, list]:
    name = str(base["name"])
    run_json = run_dir / str(base["run_json"])
    try:
        meta = json.loads(run_json.read_text(encoding="utf-8"))
        golden = Path(str(meta["golden_file"]))
        sha = _sha256(golden)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [_blocked(name, f"cannot identify the run ({run_json.name} / golden "
                               f"file): {type(exc).__name__}")], []
    if sha != str(base["golden_sha256"]):
        return [], [{"report": "parity", "metric": name, "observed": sha[:12],
                     "reason": f"golden {golden.name} is not the corpus v2 measured "
                               f"(sha {str(base['golden_sha256'])[:12]}…) — no v2 "
                               f"number to hold this run to"}]
    seed, limit = meta.get("sample_seed"), meta.get("limit")
    seeds = {int(k): v for k, v in base["seeds"].items()}
    if limit != base["limit"] or seed not in seeds:
        return [_blocked(name, f"v2 measured seeds {sorted(seeds)} at --limit "
                               f"{base['limit']}; this run is seed {seed}, limit "
                               f"{limit}")], []
    rows = []
    for dotted, v2_value in sorted(seeds[seed].items()):
        section, metric = str(dotted).split(".", 1)
        floor = round(float(v2_value) - tolerance, 4)
        row = gate_row(section, f"{metric}_min", floor, loaded.get(section),
                       str((reports[section] or {}).get("path") or ""))
        row["detail"] = (row["detail"] + "; " if row["detail"] else "") + \
            f"v2 parity {name} seed {seed}: v2 {v2_value} − {tolerance}"
        rows.append(row)
    return rows, []


def parity_rows(run_dir: Path, thresholds: Mapping[str, Any],
                loaded: Mapping[str, Any],
                gate_row: Callable[..., dict[str, Any]]) -> tuple[list, list]:
    """``(gate rows, informational rows)`` for every declared parity baseline.

    ``gate_row`` is ``kb_release_check._gate_row`` (injected, so PASS/FAIL/
    NOT_CHECKABLE is decided by the ONE comparison the ordinary gates use).
    """
    parity = thresholds.get("parity") or {}
    rows: list[dict[str, Any]] = []
    info: list[dict[str, Any]] = []
    for base in parity.get("baselines") or []:
        got, notes = _baseline_rows(base, run_dir, float(parity["tolerance"]),
                                    thresholds["reports"], loaded, gate_row)
        rows += got
        info += notes
    return rows, info
