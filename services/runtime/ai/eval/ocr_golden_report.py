"""OCR golden report + run-vs-run compare + the K5 operational query (ocr-core-quality R-1/R-9).

    python -m services.runtime.ai.eval.ocr_golden_report --run <run_dir>
    python -m services.runtime.ai.eval.ocr_golden_report --compare <runA> <runB>
    python -m services.runtime.ai.eval.ocr_golden_report --k5 --out <file.json> [--days 30]

Reads ``scores.json`` (:mod:`.ocr_golden_score`). ``--run`` writes ``report.html`` (gates,
KPIs, recall per screen type, extraction per field; counts only — never OCR text or label
values). ``--compare`` writes ``compare.html`` into run B and prints every metric delta plus
the correct-field delta per screen type (R-2: no screen may lose more than one field), so a
change is judged by its diff (rules G7). Reuses the KB golden stylesheet.

``--k5`` runs :data:`K5_SQL` — the share of AMS runs whose image OCR step ran (a step of the
published version whose ``config.skill_ref`` — the stored shape; ``skill_ref`` in a pack
file — is ``document_text_extract``; a ``for_each`` item row ``<id>[n]`` counts) and that were
held for a person because an image was not read with certainty (W2 decision
``read_unconfirmed``; W2/W3/W4 ``ocr_unread`` counted only as a NON-EMPTY ARRAY: step
outputs also carry an ``ocr_unread`` OBJECT, 396 rows on dev 2026-12-08). It runs on a
read-only, autocommit, statement-timeout session (:class:`.ocr_golden_sandbox.ReadOnlyStore`)
and needs the DB, so it runs in a Job like the runner.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .kb_golden_report_css import CSS
from .ocr_golden_score import HELDOUT_NOTE

#: metric → (label, format, higher is better?)
METRICS: tuple[tuple[str, str, str, bool], ...] = (
    ("k1_accepted_precision", "K1 Độ đúng field được chấp nhận", "pct", True),
    ("k2_identifier_silent_wrong", "K2 Mã định danh sai-chấp nhận", "int", False),
    ("k3_coverage", "K3 Độ phủ", "pct", True),
    ("k3_order_code_coverage", "K3 Độ phủ order_code", "pct", True),
    ("k4_ocr_recall", "K4 Recall OCR", "pct", True),
    ("k4_rsa_recall", "K4 Recall OCR màn RSA", "pct", True),
    ("k6_cap_left", "K6 Ảnh còn chạm cap", "int", False),
    ("k6_degenerate_left", "K6 Ảnh còn lặp", "int", False),
    ("k6_cap_calls", "Lời gọi OCR chạm cap (không chặn)", "int", False),
    ("k7_image_model_ms_p50", "K7 ms model/ảnh p50 (không chặn)", "int", False),
    ("k7_image_model_ms_p95", "K7 ms model/ảnh p95 (không chặn)", "int", False),
    ("cer_p50", "CER p50 (không chặn)", "num", False),
    ("images_not_run", "Ảnh chưa chạy", "int", False),
)
#: Correct fields a screen type may lose against the previous run (spec R-2).
MAX_FIELDS_LOST_PER_DOC_TYPE = 1

K5_SQL = r"""
WITH ams AS (
  SELECT r.run_id, split_part(r.workflow_id, '.', 1) AS wf, r.workflow_version_id
  FROM runs r
  WHERE r.workflow_id LIKE 'wf\_ams\_%%' ESCAPE '\'
    AND r.started_at >= now() - make_interval(days => %(days)s)
), ocr_runs AS (
  SELECT DISTINCT a.run_id, a.wf
  FROM ams a
  JOIN workflow_versions v ON v.id = a.workflow_version_id
  CROSS JOIN LATERAL jsonb_path_query(v.definition_json,
       '$.steps[*] ? (@.config.skill_ref.skill_id == "document_text_extract"
                      || @.skill_ref.skill_id == "document_text_extract").id') AS sid(id)
  JOIN run_steps s ON s.run_id = a.run_id
                  AND split_part(s.step_id, '[', 1) = (sid.id #>> '{}')
  WHERE s.status <> 'skipped'
), held AS (
  SELECT o.run_id, o.wf,
    bool_or(jsonb_path_exists(s.outputs_json,
            '$.** ? (@.check_id == "read_unconfirmed")')) AS read_unconfirmed,
    bool_or(EXISTS (SELECT 1 FROM jsonb_path_query(s.outputs_json, '$.**.ocr_unread') u(v)
                    WHERE CASE WHEN jsonb_typeof(v) = 'array'
                               THEN jsonb_array_length(v) > 0 ELSE false END))
      AS ocr_unread
  FROM ocr_runs o JOIN run_steps s ON s.run_id = o.run_id
  GROUP BY o.run_id, o.wf
)
SELECT coalesce(wf, 'ALL') AS workflow,
       (SELECT count(*) FROM ams) AS ams_runs,
       (SELECT count(*) FROM ams WHERE workflow_version_id IS NULL) AS ams_runs_no_version,
       count(*) AS runs_with_image_ocr,
       count(*) FILTER (WHERE read_unconfirmed) AS read_unconfirmed,
       count(*) FILTER (WHERE ocr_unread) AS ocr_unread,
       count(*) FILTER (WHERE read_unconfirmed OR ocr_unread) AS held
FROM held
GROUP BY ROLLUP (wf)
ORDER BY wf NULLS LAST
"""
K5_TIMEOUT = "120s"


def _fmt(value: Any, kind: str) -> str:
    if value is None:
        return "—"
    if kind == "pct":
        return f"{float(value) * 100:.1f}%"
    return f"{value:.3f}" if kind == "num" else str(value)


def _page(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="vi"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head>"
            f'<body><div class="wrap"><h1>{html.escape(title)}</h1>{body}</div></body></html>')


def _table(head: list[str], rows: list[list[Any]]) -> str:
    th = "".join(f"<th>{html.escape(h)}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>"
                 for r in rows)
    return f'<div class="card"><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def render(report: dict[str, Any], *, title: str) -> str:
    gate_by_metric = {g["metric"]: g for g in report["gates"]}
    cards = []
    for key, label, kind, _ in METRICS:
        gate = gate_by_metric.get(key)
        tone = "" if gate is None else (" ok" if gate["pass"] else " bad")
        need = f" · cần {gate['op']} {_fmt(gate['threshold'], kind)}" if gate else ""
        cards.append(f'<div class="kpi{tone}"><div class="v">'
                     f'{_fmt(report["metrics"].get(key), kind)}</div>'
                     f'<div class="k">{html.escape(label + need)}</div></div>')
    verdict = ('<span class="good-t">ĐẠT</span>' if report["passed"]
               else '<span class="bad-t">TRƯỢT</span>')
    run = report.get("run") or {}
    recall = [[k, v[0], v[1], _fmt(v[2], "pct")] for k, v in report["recall_by_doc_type"].items()]
    fields = [[k, _fmt(v["accepted_precision"], "pct"), _fmt(v["coverage"], "pct"),
               v.get("correct", 0), v.get("silent_wrong_verified", 0), v.get("held", 0),
               v.get("fabricated", 0), v.get("disputed_skip", 0)]
              for k, v in report["extract_by_field"].items()]
    body = (f'<p class="sub">run {html.escape(str(run.get("run_id")))} · partition '
            f'{html.escape(str(report.get("partition") or "v1"))} · input '
            f'{html.escape(str(run.get("input")))} · review '
            f'{html.escape(json.dumps(report["review"], ensure_ascii=False))} · {verdict}</p>'
            f'<p class="note">{html.escape(report.get("heldout") or HELDOUT_NOTE)}</p>'
            f'<div class="kpis">{"".join(cards)}</div>'
            f"<h2>Recall OCR theo loại màn</h2>"
            + _table(["Loại màn", "Đọc được", "Field", "Recall"], recall)
            + "<h2>Extract theo trường</h2>"
            + _table(["Trường", "Độ đúng", "Độ phủ", "Đúng", "Sai-chấp nhận", "Giữ", "Bịa",
                      "Lệch nhãn (loại)"], fields)
            + f'<p class="note">Lỗi OCR: {html.escape(json.dumps(report["metrics"]["ocr_errors"]))}'
            "</p>")
    return _page(title, body)


def compare(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """``{metrics: [{metric, a, b, delta, better}], doc_types: [{doc_type, a, b, lost}]}``."""
    rows = []
    for key, _label, _kind, higher in METRICS:
        va, vb = a["metrics"].get(key), b["metrics"].get(key)
        delta = None if va is None or vb is None else round(vb - va, 4)
        rows.append({"metric": key, "a": va, "b": vb, "delta": delta,
                     "better": None if not delta else (delta > 0) == higher})
    docs = []
    ra, rb = a["recall_by_doc_type"], b["recall_by_doc_type"]
    for doc in sorted(set(ra) | set(rb)):
        ha, hb = (ra.get(doc) or [0])[0], (rb.get(doc) or [0])[0]
        docs.append({"doc_type": doc, "a": ha, "b": hb, "lost": max(0, ha - hb),
                     "over_limit": ha - hb > MAX_FIELDS_LOST_PER_DOC_TYPE})
    return {"metrics": rows, "doc_types": docs}


def render_compare(diff: dict[str, Any], *, name_a: str, name_b: str) -> str:
    labels = {key: (label, kind) for key, label, kind, _ in METRICS}
    rows = []
    for row in diff["metrics"]:
        label, kind = labels[row["metric"]]
        rows.append([label, _fmt(row["a"], kind), _fmt(row["b"], kind),
                     "" if row["delta"] is None else row["delta"],
                     "—" if row["better"] is None else ("tốt hơn" if row["better"] else "kém hơn")])
    docs = [[d["doc_type"], d["a"], d["b"], d["lost"], "VƯỢT" if d["over_limit"] else ""]
            for d in diff["doc_types"]]
    body = (f'<p class="sub">{html.escape(name_a)} → {html.escape(name_b)}</p>'
            + _table(["Chỉ số", name_a, name_b, "Δ", ""], rows)
            + f"<h2>Field OCR đọc được theo loại màn (R-2: mất ≤ "
              f"{MAX_FIELDS_LOST_PER_DOC_TYPE})</h2>"
            + _table(["Loại màn", name_a, name_b, "Mất", ""], docs))
    return _page("So sánh golden OCR", body)


def _load(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "scores.json"
    if not path.is_file():
        raise FileNotFoundError(f"no scores.json in {run_dir} (run ocr_golden_score)")
    return json.loads(path.read_text(encoding="utf-8"))


def run_k5(days: int, store: Any = None) -> dict[str, Any]:
    """K5 rows per AMS workflow + an ``ALL`` row, on a read-only session."""
    from .ocr_golden_sandbox import ReadOnlyStore

    if store is None:
        from services.api.config import get_db_url

        store = ReadOnlyStore(get_db_url())
    store.assert_read_only()
    with store._conn() as con:
        store._exec(con, f"SET statement_timeout = '{K5_TIMEOUT}'")
        rows = con.execute(K5_SQL, {"days": int(days)}).fetchall()
    for row in rows:
        row["rate"] = round(row["held"] / row["runs_with_image_ocr"], 4) \
            if row["runs_with_image_ocr"] else None
    return {"executed_at": datetime.now(UTC).isoformat(timespec="seconds"), "days": days,
            "sql_sha256": hashlib.sha256(K5_SQL.encode()).hexdigest(), "rows": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OCR golden report / compare / K5")
    parser.add_argument("--run", type=Path)
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("RUN_A", "RUN_B"))
    parser.add_argument("--k5", action="store_true", help="run the K5 query (read only)")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        if args.k5:
            result = run_k5(args.days)
            text = json.dumps(result, ensure_ascii=False, indent=1, default=str) + "\n"
            if args.out:
                args.out.write_text(text, encoding="utf-8")
            print(text, end="")
            return 0
        if args.compare:
            dir_a, dir_b = args.compare
            diff = compare(_load(dir_a), _load(dir_b))
            out = args.out or dir_b / "compare.html"
            out.write_text(render_compare(diff, name_a=dir_a.name, name_b=dir_b.name),
                           encoding="utf-8")
            for row in diff["metrics"]:
                print(f"{row['metric']}: {row['a']} → {row['b']} (Δ {row['delta']})")
            for d in diff["doc_types"]:
                print(f"doc_type {d['doc_type']}: {d['a']} → {d['b']} field"
                      + (" — VƯỢT R-2" if d["over_limit"] else ""))
            print(str(out))
            return 0
        if not args.run:
            print("ERROR: pass --run <dir>, --compare <a> <b> or --k5", file=sys.stderr)
            return 2
        report = _load(args.run)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    out = args.out or args.run / "report.html"
    out.write_text(render(report, title=f"Golden OCR · {args.run.name}"), encoding="utf-8")
    print(str(out))
    return 0


__all__ = ["K5_SQL", "MAX_FIELDS_LOST_PER_DOC_TYPE", "METRICS", "compare", "main", "render",
           "render_compare", "run_k5"]

if __name__ == "__main__":
    sys.exit(main())
