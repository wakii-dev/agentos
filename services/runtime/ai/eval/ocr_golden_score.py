"""Deterministic scorer of an OCR golden run (spec ocr-core-quality R-1, R-7, R-9).

    python -m services.runtime.ai.eval.ocr_golden_score --golden <golden dir> --run <run dir> \
        [--partition v1|added]

Reads the golden (:func:`.ocr_golden_data.load_golden`, ``review.jsonl`` applied unless
``--no-review``) and ``results.jsonl`` (:mod:`.ocr_golden_run`), writes ``scores.json`` and
**exits 1 when any R-7 gate fails** (2 on a usage / golden error), like
:mod:`.guard_bakeoff`. Pure and free: no network, no model, no clock — the same inputs give
a byte-identical ``scores.json``.

Only label values with ``status == "agreed"`` (two Opus passes agree, or the review
settled them) enter a denominator; disputed / dropped / undecidable rows never do.

KPIs (spec §KPI):

* **K1** accepted precision — pack fields of the images that read fields on the image:
  correct / (correct + wrong + fabricated). A value is ACCEPTED when ``data`` carries it
  (``validate_extraction_result`` nulls every unverified value);
* **K2** identifier silent-wrong — accepted wrong values on a field whose label kind is
  an order / payment identifier (:data:`.ocr_golden_norm.IDENTIFIER_KINDS`);
* **K3** coverage — correct / labels with a value; ``order_code`` reported and gated
  apart. An image whose OCR failed (so production never read its fields) or that the run
  did not record counts its labelled values as held, never as absent;
* **K4** OCR recall — agreed generic fields readable in the OCR text
  (:func:`.ocr_golden_norm.in_text`), all images; the RSA desktop screen apart;
* **K6** cap / degenerate left — images whose LAST ``kb.ocr`` call stopped at the token
  cap (a retry that got under it resolves the image), and images whose final text still
  holds a degenerate run (:data:`CELL_RUN`, :data:`CHAR_RUN`);
* **K7** total model time per image (every call: OCR, retries, extract) p50 / p95 —
  REPORTED, never gated (B 2026-12-08, OQ-5).

The report always says "chưa có held-out độc lập" (OQ-4): the 82 images are both the
tuning set and the gate.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .ocr_golden_data import (
    DEFAULT_PARTITION, PARTITIONS, Golden, GoldenError, items_file, load_golden,
)
from .ocr_golden_norm import DATE_KINDS, IDENTIFIER_KINDS, cer, in_text, norm

#: R-7 gates — the ONE place they are declared (spec ocr-core-quality R-7 + KPI table;
#: values from the S1 proposal, baseline.md §4). ``*_min`` ⇒ value >= limit, ``*_max`` ⇒
#: value <= limit. K7 is not here on purpose (reported only, OQ-5).
THRESHOLDS: dict[str, float] = {
    "k1_accepted_precision_min": 0.98,
    "k2_identifier_silent_wrong_max": 0,
    "k3_coverage_min": 0.90,
    "k3_order_code_coverage_min": 0.85,
    "k4_ocr_recall_min": 0.92,
    "k4_rsa_recall_min": 0.90,
    "k6_cap_left_max": 0,
    "k6_degenerate_left_max": 0,
}
#: metric (in ``metrics``) → threshold key
GATES: tuple[tuple[str, str], ...] = (
    ("k1_accepted_precision", "k1_accepted_precision_min"),
    ("k2_identifier_silent_wrong", "k2_identifier_silent_wrong_max"),
    ("k3_coverage", "k3_coverage_min"),
    ("k3_order_code_coverage", "k3_order_code_coverage_min"),
    ("k4_ocr_recall", "k4_ocr_recall_min"),
    ("k4_rsa_recall", "k4_rsa_recall_min"),
    ("k6_cap_left", "k6_cap_left_max"),
    ("k6_degenerate_left", "k6_degenerate_left_max"),
)
#: The RSA desktop order screen — the label ``doc_type`` K4 reports apart (RCA L1).
RSA_DOC_TYPE = "rsa_order_detail"
#: Empty table cells in a row: ≥ 40 is the S1 "lặp ô" measure (baseline.md §2, R-4).
CELL_RUN = re.compile(r"(\|\s*){40,}")
#: One non-space character repeated ≥ 200 times (S1: ``-`` × 47 304 in one token). A
#: markdown table rule is a few dozen at most.
CHAR_RUN = re.compile(r"(\S)\1{199,}")
OCR_FEATURE = "kb.ocr"
HELDOUT_NOTE = "chưa có held-out độc lập (OQ-4): ảnh golden vừa chọn tham số vừa làm cổng"
#: Partition ``added`` (R-8: images no parameter was chosen on) counts as an independent
#: held-out from this many scored images on (spec §Design, OQ-4: "đủ ≥ 20 ảnh").
HELDOUT_PARTITION = "added"
HELDOUT_MIN_IMAGES = 20


def heldout_note(golden: Golden) -> str:
    """What ``scores.json`` says about held-out for this golden (thresholds unchanged)."""
    n = len(golden.labels)
    if golden.partition == HELDOUT_PARTITION and n >= HELDOUT_MIN_IMAGES:
        return (f"held-out độc lập: {HELDOUT_PARTITION} ({n} ảnh, không dùng chọn tham số)")
    return HELDOUT_NOTE


def ocr_cap() -> int:
    from services.runtime.knowledge.pdf_ocr import OCR_MAX_TOKENS_PER_PAGE

    return int(OCR_MAX_TOKENS_PER_PAGE)


def load_results(run_dir: Path) -> dict[str, dict[str, Any]]:
    path = run_dir / "results.jsonl"
    if not path.is_file():
        raise FileNotFoundError(f"no results.jsonl in {run_dir} (run ocr_golden_run)")
    out: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue  # torn last line of a killed run — that image scores as not run
        if isinstance(record, dict) and record.get("key"):
            out[record["key"]] = record
    return out


def _ratio(num: float, den: float) -> float | None:
    return round(num / den, 4) if den else None


def quantile(values: list[float], f: float) -> float | None:
    """Nearest-rank quantile (the S1 definition, so p50 / p95 stay comparable)."""
    xs = sorted(values)
    return round(xs[min(len(xs) - 1, max(0, int(round(f * len(xs))) - 1))], 2) if xs else None


def kind_group(kind: str) -> str:
    if kind in IDENTIFIER_KINDS:
        return "code"
    return "datetime" if kind in DATE_KINDS else kind


def extract_cell(gold: Any, pred: Any, status: str | None) -> str:
    if gold is None:
        return "fabricated" if pred is not None else "true_null"
    if pred is None:
        return "held"
    if pred == gold:
        return "correct"
    return "silent_wrong_verified" if status == "verified" else "silent_wrong"


#: Every extraction cell, always present in a summary (a zero is a measurement too).
CELLS = ("correct", "held", "silent_wrong", "silent_wrong_verified", "fabricated",
         "true_null", "disputed_skip")


def summarize_cells(c: Counter) -> dict[str, Any]:
    wrong = c["silent_wrong"] + c["silent_wrong_verified"]
    return {**{name: c[name] for name in CELLS},
            "accepted_precision": _ratio(c["correct"], c["correct"] + wrong + c["fabricated"]),
            "coverage": _ratio(c["correct"], c["correct"] + c["held"] + wrong)}


def _ocr_image(key: str, label: dict, record: dict | None, cap: int) -> dict[str, Any]:
    text = (record or {}).get("ocr_text") or ""
    calls = [c for c in (record or {}).get("calls") or [] if c.get("feature") == OCR_FEATURE]
    fields = [f for f in label.get("fields") or [] if f.get("status") == "agreed"]
    hits = [(kind_group(f["kind"]), in_text(f["kind"], f["value_norm"], text)) for f in fields]
    row = {"key": key, "doc_type": label.get("doc_type"), "workflow": label.get("workflow"),
           "not_run": record is None, "ocr_error": (record or {}).get("ocr_error"),
           "ocr_calls": len(calls), "cap_calls": sum((c.get("out") or 0) >= cap for c in calls),
           "cap_left": bool(calls) and (calls[-1].get("out") or 0) >= cap,
           "cell_run": bool(CELL_RUN.search(text)), "char_run": bool(CHAR_RUN.search(text)),
           "recall_hits": sum(h for _, h in hits), "recall_total": len(hits),
           "model_ms": sum(c.get("latency_ms") or 0 for c in (record or {}).get("calls") or [])}
    if text and label.get("full_text"):
        row["cer"] = round(cer(text, label["full_text"]), 4)
    return {"row": row, "hits": hits, "ocr_ms": [c["latency_ms"] for c in calls
                                                 if c.get("latency_ms")]}


def score(golden: Golden, results: dict[str, dict[str, Any]], *, cap: int) -> dict[str, Any]:
    rows, ocr_ms = [], []
    by_group: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    by_doc: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    by_wf: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    cells: dict[str, Counter] = defaultdict(Counter)
    cells_doc: dict[str, Counter] = defaultdict(Counter)
    identifier_wrong = 0
    for key in sorted(golden.labels):
        label, record = golden.labels[key], results.get(key)
        image = _ocr_image(key, label, record, cap)
        rows.append(image["row"])
        ocr_ms += image["ocr_ms"]
        wf = str(label.get("workflow") or "").split(".")[0]
        for group, hit in image["hits"]:
            for bucket in (by_group[group], by_doc[str(label.get("doc_type"))],
                           by_wf[f"{wf}|{group}"]):
                bucket[0] += hit
                bucket[1] += 1
        if not (label.get("pack_fields") and golden.items[key].get("pack_workflow")):
            continue
        extraction = (record or {}).get("extraction") or {}
        data, evidence = extraction.get("data") or {}, extraction.get("evidence") or {}
        for name, gold in sorted(label["pack_fields"].items()):
            if gold.get("status") != "agreed":
                cells[name]["disputed_skip"] += 1
                continue
            cell = extract_cell(gold["value_norm"], norm(gold["kind"], data.get(name)),
                                (evidence.get(name) or {}).get("status"))
            cells[name][cell] += 1
            cells_doc[str(label.get("doc_type"))][cell] += 1
            if cell.startswith("silent_wrong") and gold["kind"] in IDENTIFIER_KINDS:
                identifier_wrong += 1
    every = sum(cells.values(), Counter())
    extract_all = summarize_cells(every)
    order_code = summarize_cells(cells.get("order_code", Counter()))
    recall = [sum(v[0] for v in by_group.values()), sum(v[1] for v in by_group.values())]
    rsa = by_doc.get(RSA_DOC_TYPE, [0, 0])
    totals = [r["model_ms"] for r in rows if not r["not_run"] and r["model_ms"]]
    cers = [r["cer"] for r in rows if "cer" in r]
    metrics = {
        "k1_accepted_precision": extract_all["accepted_precision"],
        "k2_identifier_silent_wrong": identifier_wrong,
        "k3_coverage": extract_all["coverage"],
        "k3_order_code_coverage": order_code["coverage"],
        "k4_ocr_recall": _ratio(*recall),
        "k4_rsa_recall": _ratio(*rsa),
        "k6_cap_left": sum(r["cap_left"] for r in rows),
        "k6_degenerate_left": sum(r["cell_run"] or r["char_run"] for r in rows),
        "k6_cap_calls": sum(r["cap_calls"] for r in rows),
        "k7_image_model_ms_p50": quantile(totals, .5),
        "k7_image_model_ms_p95": quantile(totals, .95),
        "ocr_call_ms_p50": quantile(ocr_ms, .5), "ocr_call_ms_p95": quantile(ocr_ms, .95),
        "cer_p50": quantile(cers, .5),
        "cer_mean": round(statistics.mean(cers), 4) if cers else None,
        "images": len(rows), "images_not_run": sum(r["not_run"] for r in rows),
        "ocr_errors": dict(sorted(Counter(str(r["ocr_error"]).split(":")[0] for r in rows
                                          if r["ocr_error"]).items())),
        "recall_fields": recall, "rsa_recall_fields": list(rsa),
    }
    gates = []
    for metric, key in GATES:
        limit, value = THRESHOLDS[key], metrics[metric]
        minimum = key.endswith("_min")
        ok = value is not None and (value >= limit if minimum else value <= limit)
        gates.append({"metric": metric, "op": ">=" if minimum else "<=", "threshold": limit,
                      "value": value, "pass": ok})
    return {
        "golden_sha256": golden.sha256, "review": golden.review,
        "partition": golden.partition, "heldout": heldout_note(golden),
        "metrics": metrics, "thresholds": THRESHOLDS, "gates": gates,
        "passed": all(g["pass"] for g in gates),
        "recall_by_group": {k: [*v, _ratio(*v)] for k, v in sorted(by_group.items())},
        "recall_by_doc_type": {k: [*v, _ratio(*v)] for k, v in sorted(by_doc.items())},
        "recall_by_workflow_group": {k: [*v, _ratio(*v)] for k, v in sorted(by_wf.items())},
        "extract_all": extract_all,
        "extract_by_field": {k: summarize_cells(v) for k, v in sorted(cells.items())},
        "extract_by_doc_type": {k: summarize_cells(v) for k, v in sorted(cells_doc.items())},
        "images": rows,
    }


def check_run_golden(run_dir: Path, golden: Golden) -> dict[str, Any]:
    """The run's ``run.json``: it must be of this partition (a ``run.json`` without one is a
    v1 run, made before partitions) and its items file this golden's (else exit 2)."""
    meta_path = run_dir / "run.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    if meta:
        ran_partition = meta.get("partition") or DEFAULT_PARTITION
        if ran_partition != golden.partition:
            raise GoldenError(f"the run was made on partition {ran_partition!r}, "
                              f"scored on {golden.partition!r}")
    name = items_file(golden.partition)
    ran = (meta.get("golden_sha256") or {}).get(name)
    if ran and ran != golden.sha256[name]:
        raise GoldenError(f"the run was made on another golden ({name} sha256 differs)")
    return meta


def dumps(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score an OCR golden run (R-1, R-7)")
    parser.add_argument("--golden", required=True, type=Path, help="local golden dir")
    parser.add_argument("--run", required=True, type=Path, help="run dir (results.jsonl)")
    parser.add_argument("--no-review", action="store_true",
                        help="score on the S1 labels even when review.jsonl is present")
    parser.add_argument("--partition", choices=sorted(PARTITIONS), default=DEFAULT_PARTITION,
                        help="the golden partition the run was made on (default v1)")
    args = parser.parse_args(argv)
    try:
        golden = load_golden(args.golden, use_review=not args.no_review,
                             partition=args.partition)
        meta = check_run_golden(args.run, golden)
        results = load_results(args.run)
    except (GoldenError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    report = score(golden, results, cap=ocr_cap())
    report["run"] = {k: meta.get(k) for k in ("run_id", "partition", "input", "started",
                                              "finished")}
    (args.run / "scores.json").write_text(dumps(report), encoding="utf-8")
    (args.run / "scores.json").chmod(0o600)
    m = report["metrics"]
    for gate in report["gates"]:
        print(f"[score] {'PASS' if gate['pass'] else 'FAIL'} {gate['metric']}={gate['value']}"
              f" (need {gate['op']} {gate['threshold']})", file=sys.stderr)
    print(f"[score] K7 model ms/ảnh p50 {m['k7_image_model_ms_p50']} p95 "
          f"{m['k7_image_model_ms_p95']} (không chặn) · images {m['images']} · not run "
          f"{m['images_not_run']} · ocr errors {m['ocr_errors']}", file=sys.stderr)
    print(f"[score] partition {golden.partition} · review: {report['review']} · "
          f"{report['heldout']}", file=sys.stderr)
    print(f"[score] {'PASSED' if report['passed'] else 'FAILED'}", file=sys.stderr)
    return 0 if report["passed"] else 1


__all__ = ["CELL_RUN", "CHAR_RUN", "GATES", "HELDOUT_MIN_IMAGES", "HELDOUT_NOTE",
           "HELDOUT_PARTITION", "RSA_DOC_TYPE", "THRESHOLDS", "check_run_golden",
           "extract_cell", "heldout_note", "load_results", "main", "quantile", "score", "summarize_cells"]

if __name__ == "__main__":
    sys.exit(main())
