#!/usr/bin/env python3
"""hr_07a_cowork_e2e.py — lane ``hr_07a``, Cowork half (spec hr-07a-econtract-import-prep
R-1 · R-10 · R-13; AD-6, AD-7).

HR-07a "Chuẩn bị file import HĐLĐ lên eContract và PPX" (``wf_hr_07a.long_chau``) asked for
in the Cowork chat door, over the REAL ingress of dev EKS (Keycloak password grant, BFF-less
API door ``/api``, Temporal, MinIO, the ``lc-hr-profile`` MCP mock):

1. ``POST /uploads`` (multipart ``file``) the synthetic contract list ⇒ its object ``key``;
2. text turn "chuẩn bị hợp đồng ký eContract cho đợt 01/12" ⇒ exactly ONE ``form`` card whose
   only field is the ``file`` input ``contract_list`` (the 6 stored files are not asked);
3. form turn with ``{"contract_list": key}`` ⇒ a ``confirm`` card (``turn_id``, ``plan_hash``);
4. confirm (``Idempotency-Key``) ⇒ ``run_status`` cards ⇒ ``run_id``;
5. ``GET /runs/{id}`` until terminal (≤ 10 min) ⇒ ``succeeded``;
6. ``GET /runs/{id}/summary``: result tables "Bị loại" (11) and "Cảnh báo" (2) with the
   ``result_steps`` columns, 5 artifacts named as the 5 output files (AD-6: the confirm stream
   relays only ``run_status`` cards, the desktop builds its result card from this summary);
7. each artifact downloaded (``/artifacts/{id}/download-url`` → presigned GET) and read with
   openpyxl: the data rows from the marker row of its template (eContract row 2, PPX row 6)
   equal, cell by cell, the golden batch case's ``outputs.s10_<x>.rows_templated.records``
   in marker order (AD-7: the cell comparison runs here, Playwright checks the UI path).

Prints one ``[PASS|FAIL]`` line per check and one summary line; exit 0 when all pass, else 1.
Runs ONLY under ``scripts/e2e-local.sh`` (``e2e_target`` env; the sandbox guard refuses v2).

    python3 scripts/e2e/hr_07a_cowork_e2e.py
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import time
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, __file__.rsplit("/", 1)[0])

import device_e2e_lib as L  # noqa: E402
import sheet_row_enrich_lib as S  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = ROOT / "services" / "tests" / "fixtures" / "workflow_golden"
FILES = GOLDEN_DIR / "files"
GOLDEN = GOLDEN_DIR / "wf_hr_07a.jsonl"
#: The golden batch case whose expected ``s10_*`` records the downloaded files must equal
#: (T-6b writes it; brief T-6b table, first row).
GOLDEN_CASE_ID = "h07a_batch_rules_and_rejections"
WORKFLOW = "wf_hr_07a.long_chau"
CONTRACT_LIST = FILES / "hr07a-contract-list-synthetic.xlsx"
ASK = "chuẩn bị hợp đồng ký eContract cho đợt 01/12"
UPLOAD_INPUT = "contract_list"
#: result table title → (``result_steps`` columns in display order, data rows expected).
RESULTS: dict[str, tuple[list[str], int]] = {
    "Bị loại": (["ma_nv", "ten_nv", "ma_mau", "ly_do_loi"], 11),
    "Cảnh báo": (["ma_nv", "ten_nv", "canh_bao"], 4),  # 1.8.0: + 0703 no salary, 0706 differs
}
#: output file → (step whose ``rows_templated`` fills it, marked template fixture, marker row).
OUTPUTS: dict[str, tuple[str, str, int]] = {
    "hr07a-econtract-hdtv.xlsx": ("s10_hdtv", "hr07a-hdtv-marked-template.xlsx", 2),
    "hr07a-econtract-hd12t.xlsx": ("s10_hd12t", "hr07a-hd12t-marked-template.xlsx", 2),
    "hr07a-econtract-hd24t.xlsx": ("s10_hd24t", "hr07a-hd24t-marked-template.xlsx", 2),
    "hr07a-econtract-hd24t-plbn.xlsx":
        ("s10_hd24t_plbn", "hr07a-hd24t-plbn-marked-template.xlsx", 2),
    "hr07a-ppx-import.xlsx": ("s10_ppx", "hr07a-ppx-marked-template.xlsx", 6),
}
SHEET = "Import"
TERMINAL = {"succeeded", "partially_failed", "failed", "degraded", "cancelled"}
RUN_TIMEOUT_S = 600
POLL_S = 5
#: Date text the marker fill turns into a real date (``template_writer._DATE_TEXT_FORMATS``).
DATE_TEXT_FORMATS = ("%d/%m/%Y", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S")
MARKER = re.compile(r"^\{\{\s*([A-Za-z0-9_]+)\s*\}\}$")
#: The HR operator who runs 07a on Long Châu (OQ-T15: the account is pending — ONE place).
USER = L.user(os.environ.get("E2E_HR07A_USER", "hr.operator"))  # guardrail-ignore: standalone E2E CLI against the dev EKS ingress, runs outside the app (no Settings import) — TD-0366
#: Real-data mode (dev EKS dials the REAL aegis: synthetic codes get 404, and aegis only takes a
#: token signed in through the company SSO, as the Cowork desktop has):
#:   E2E_HR07A_BEARER_FILE  0600 file with an access token minted for client agentos-cowork via SSO;
#:   E2E_HR07A_API          the public API door, e.g. https://ci-agentos.frt.vn/api;
#:   E2E_HR07A_CONTRACT_LIST a 9-column list of REAL codes (outside the repo);
#:   E2E_HR07A_EXPECT       {"Bị loại": n, "Cảnh báo": n, "files": [...]}.
#: The per-cell golden compare is synthetic-only; real mode checks rows + no marker left.
_REAL_ENV = os.environ  # guardrail-ignore: standalone E2E CLI (see USER above) — TD-0366
BEARER_FILE = _REAL_ENV.get("E2E_HR07A_BEARER_FILE", "").strip()
REAL_API = _REAL_ENV.get("E2E_HR07A_API", "").strip()
REAL = bool(BEARER_FILE)
if _REAL_ENV.get("E2E_HR07A_CONTRACT_LIST", "").strip():
    CONTRACT_LIST = Path(_REAL_ENV["E2E_HR07A_CONTRACT_LIST"].strip()).expanduser()
_EXPECT = json.loads(_REAL_ENV.get("E2E_HR07A_EXPECT") or "null")
if _EXPECT:
    RESULTS = {k: (cols, int(_EXPECT[k])) for k, (cols, _n) in RESULTS.items()}
    OUTPUTS = {k: v for k, v in OUTPUTS.items() if k in set(_EXPECT["files"])}


class BearerSession:
    """A token minted outside (SSO, client agentos-cowork) — the Cowork desktop's identity."""

    def __init__(self, path: str) -> None:
        self.username = "sso"
        self._path = path

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {Path(self._path).read_text(encoding='utf-8').strip()}"}


# ── golden + templates (local fixtures, read-only) ───────────────────────────

def golden_records(case_id: str = GOLDEN_CASE_ID) -> dict[str, list[Any]]:
    """step id → the golden case's expected rows of ``outputs.<step>.rows_templated``: the
    ``….records`` list (table envelope, with its ``….columns``), else the bare list."""
    if not GOLDEN.is_file():
        raise SystemExit(f"golden {GOLDEN.relative_to(ROOT)} is missing (T-6b)")
    for line in GOLDEN.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        if case.get("id") != case_id:
            continue
        decisions = (case.get("expect") or {}).get("decisions") or {}
        out: dict[str, list[Any]] = {}
        for step, _tpl, _row in OUTPUTS.values():
            base = f"outputs.{step}.rows_templated"
            rows = decisions.get(f"{base}.records", decisions.get(base))
            if not isinstance(rows, list):
                raise SystemExit(f"golden case {case_id!r} has no list at {base!r}(.records)")
            out[step] = rows
            columns = decisions.get(f"{base}.columns")
            if columns is not None:
                out[f"{step}.columns"] = columns
        return out
    raise SystemExit(f"golden {GOLDEN.name} has no case {case_id!r}")


def template_markers(template: str, marker_row: int) -> dict[int, str]:
    """column (1-based) → marker name of the template's marker row; the row must be the one
    the lane assumes (a template edit that moves it fails loud here, not as a cell diff)."""
    import openpyxl

    ws = openpyxl.load_workbook(FILES / template)[SHEET]
    rows = {c.row for row in ws.iter_rows() for c in row
            if isinstance(c.value, str) and MARKER.match(c.value.strip())}
    if rows != {marker_row}:
        raise SystemExit(f"{template}: marker row(s) {sorted(rows)}, lane expects {marker_row}")
    return {c.column: MARKER.match(c.value.strip()).group(1)  # type: ignore[union-attr]
            for c in ws[marker_row] if isinstance(c.value, str) and MARKER.match(c.value.strip())}


# ── cell comparison ──────────────────────────────────────────────────────────

def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _as_date(text: str) -> date | None:
    for fmt in DATE_TEXT_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def same_cell(got: Any, want: Any) -> bool:
    """The fill's own write rules (``template_marker``): blank text / ``None`` ⇒ empty cell;
    numbers stay numbers; date text under a date-formatted marker becomes a real date."""
    if _blank(want) or _blank(got):
        return _blank(want) and _blank(got)
    if isinstance(got, (datetime, date)):
        got_day = got.date() if isinstance(got, datetime) else got
        want_day = (want.date() if isinstance(want, datetime) else want
                    if isinstance(want, date) else _as_date(str(want)))
        return want_day == got_day
    if isinstance(want, bool) or isinstance(got, bool):
        return want is got
    got_num, want_num = isinstance(got, (int, float)), isinstance(want, (int, float))
    if got_num and want_num:
        return float(want) == float(got)
    if got_num != want_num:  # the fill writes text as text: number 0 ≠ golden text "0"
        return False
    return str(got) == str(want)


def sheet_rows(data: bytes, markers: dict[int, str], marker_row: int) -> list[dict[str, Any]]:
    """The produced sheet's rows from the marker row down to the last row with a value in a
    marker column, as ``{marker: cell value}``."""
    import openpyxl

    ws = openpyxl.load_workbook(io.BytesIO(data))[SHEET]
    rows = []
    for r in range(marker_row, ws.max_row + 1):
        rows.append({name: ws.cell(row=r, column=col).value for col, name in markers.items()})
    while rows and all(_blank(v) for v in rows[-1].values()):
        rows.pop()
    return rows


def diff_rows(got: list[dict], want: list[dict], markers: dict[int, str]) -> list[str]:
    """Every mismatch, as ``row n · marker: got != want`` (empty list ⇒ equal)."""
    problems = []
    if len(got) != len(want):
        problems.append(f"{len(got)} dòng, golden {len(want)}")
    names = list(markers.values())
    for i, (g, w) in enumerate(zip(got, want), start=1):
        extra = sorted(set(w) - set(names))
        if extra:
            problems.append(f"dòng {i}: golden có cột ngoài marker {extra}")
        for name in names:
            if not same_cell(g.get(name), w.get(name)):
                problems.append(f"dòng {i} · {name}: {g.get(name)!r} != {w.get(name)!r}")
    return problems


# ── the Cowork door ──────────────────────────────────────────────────────────

def _download_public(ctx: dict, artifact_id: Any) -> bytes:
    """Real mode: the presigned GET on its own public host (no loopback dial)."""
    answer = ctx["http"].get(f"/artifacts/{artifact_id}/download-url", headers=ctx["s"].headers)
    answer.raise_for_status()
    with httpx.Client(timeout=60.0) as raw:
        got = raw.get(answer.json()["url"])
    got.raise_for_status()
    return got.content


def _markers_left(data: bytes) -> int:
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(data))[SHEET]
    return sum(1 for row in ws.iter_rows(values_only=True) for v in row
               if isinstance(v, str) and "{{" in v)


def upload_key(ctx: dict) -> str:
    """``POST /uploads`` without a conversation ⇒ the run-input object key (what the desktop
    puts in a file field, ``apps/cowork/src/ui/views.test.tsx``)."""
    with CONTRACT_LIST.open("rb") as fh:
        answer = ctx["http"].post(
            "/uploads", headers=ctx["s"].headers,
            files={"file": (CONTRACT_LIST.name, fh, "application/octet-stream")})
    if answer.status_code != 200:
        raise SystemExit(f"/uploads HTTP {answer.status_code}: {answer.text[:300]}")
    key = str(answer.json().get("key") or "")
    if not key:
        raise SystemExit(f"/uploads gave no object key: {answer.text[:300]}")
    return key


def chat(ctx: dict, message: dict, *, key: str | None = None, timeout: float = 300) -> dict:
    reply = S.chat(ctx["http"], ctx["s"], ctx["conversation"], message, key=key,
                   timeout=timeout)
    if reply["status"] != 200:
        raise SystemExit(f"/chat {message['kind']} HTTP {reply['status']}: {reply['error_body']}")
    return reply


def wait_run(ctx: dict, run_id: str) -> dict:
    deadline = time.monotonic() + RUN_TIMEOUT_S
    run: dict = {}
    while time.monotonic() < deadline:
        answer = ctx["http"].get(f"/runs/{run_id}", headers=ctx["s"].headers)
        answer.raise_for_status()
        run = answer.json()
        if run.get("status") in TERMINAL:
            return run
        time.sleep(POLL_S)
    return run


def summary_of(ctx: dict, run_id: str) -> dict:
    for _ in range(12):   # the end-of-run hook may land a moment after the status
        answer = ctx["http"].get(f"/runs/{run_id}/summary", headers=ctx["s"].headers)
        if answer.status_code == 200:
            return answer.json()
        if answer.status_code != 404:
            answer.raise_for_status()
        time.sleep(POLL_S)
    raise SystemExit(f"/runs/{run_id}/summary stayed 404")


# ── the lane ─────────────────────────────────────────────────────────────────

def run_lane(ctx: dict, report: L.Report) -> None:
    expected = {} if REAL else golden_records()
    markers = {name: template_markers(tpl, row) for name, (_s, tpl, row) in OUTPUTS.items()}
    for name, (step, _tpl, _row) in OUTPUTS.items():
        columns = expected.get(f"{step}.columns")
        if columns is not None and list(markers[name].values()) != columns:
            raise SystemExit(f"{name}: marker order of the template != golden {step} columns")

    L.step("1–2 · tải danh sách ký lên + nhắn Cowork ⇒ một form chỉ hỏi file")
    key = upload_key(ctx)
    report.record("upload", True, f"{CONTRACT_LIST.name} → key …/{key.rsplit('/', 1)[-1]}")
    reply = chat(ctx, {"kind": "text", "text": ASK}, timeout=180)
    forms = [c for c in reply["cards"] if c.get("card") == "form"]
    fields = (forms[0].get("fields") or []) if len(forms) == 1 else []
    only_file = (len(fields) == 1 and fields[0].get("type") == "file"
                 and fields[0].get("name") == UPLOAD_INPUT)
    if not report.record("form", len(forms) == 1 and only_file,
                         f"thẻ {S.kinds(reply)}; form_id "
                         f"{forms[0].get('form_id') if forms else None!r}; trường "
                         f"{[(f.get('name'), f.get('type')) for f in fields]}; nâng cao "
                         f"{len(forms[0].get('advanced') or []) if forms else 0}"):
        return
    form = forms[0]

    L.step("3–4 · gửi form ⇒ xác nhận ⇒ chạy")
    reply = chat(ctx, {"kind": "form", "of_turn": form["turn_id"], "form_id": form["form_id"],
                       "values": {UPLOAD_INPUT: key}}, timeout=180)
    confirm = S.card(reply, "confirm")
    if not report.record("confirm", bool(confirm.get("turn_id") and confirm.get("plan_hash")),
                         f"thẻ {S.kinds(reply)}"):
        return
    reply = chat(ctx, {"kind": "confirm", "of_turn": confirm["turn_id"],
                       "plan_hash": confirm["plan_hash"], "decision": "approve"},
                 key=f"e2e-hr07a-{uuid.uuid4().hex[:12]}", timeout=RUN_TIMEOUT_S)
    statuses = [c for c in reply["cards"] if c.get("card") == "run_status" and c.get("run_id")]
    run_id = str(statuses[0]["run_id"]) if statuses else ""
    if not report.record("run_started", bool(run_id),
                         f"run {run_id or '—'}; {len(statuses)} thẻ run_status; "
                         f"pha cuối {statuses[-1].get('phase') if statuses else None!r}"):
        return
    ctx["run_id"] = run_id

    L.step("5 · chờ ca làm kết thúc")
    run = wait_run(ctx, run_id)
    error = str(run.get("error") or "")[:200]
    if not report.record("run_succeeded", run.get("status") == "succeeded",
                         f"status {run.get('status')!r}; error {error!r}"):
        return

    L.step("6 · tóm tắt ca làm: 2 bảng kết quả + 5 file")
    summary = summary_of(ctx, run_id)
    tables = summary.get("results") or []
    report.record("result_titles", [t.get("title") for t in tables] == list(RESULTS),
                  f"{[t.get('title') for t in tables]}")
    for table in tables:
        cols, count = RESULTS.get(str(table.get("title")), ([], -1))
        report.record(f"result {table.get('title')}",
                      table.get("status") == "succeeded" and table.get("columns") == cols
                      and table.get("row_count") == count and len(table.get("rows") or []) == count,
                      f"status {table.get('status')!r}; cột {table.get('columns')}; "
                      f"{table.get('row_count')} dòng (mong {count})")
    artifacts = {str(a.get("name")): a.get("artifact_id") for a in summary.get("artifacts") or []}
    report.record("artifacts", sorted(artifacts) == sorted(OUTPUTS),
                  f"{sorted(artifacts)}")

    L.step("7 · tải từng file, so từng ô với golden")
    for name, (step, _tpl, marker_row) in OUTPUTS.items():
        if artifacts.get(name) is None:
            report.record(f"file {name}", False, "không có trong tóm tắt ca làm")
            continue
        data = (_download_public(ctx, artifacts[name]) if REAL
                else S.download_artifact(ctx["http"], ctx["s"], artifacts[name]))
        got = sheet_rows(data, markers[name], marker_row)
        if REAL:
            left = _markers_left(data)
            report.record(f"file {name}", bool(got) and not left,
                          f"{len(data)} byte; {len(got)} dòng từ dòng {marker_row}; marker sót {left}")
            continue
        problems = diff_rows(got, expected[step], markers[name])
        report.record(f"file {name}", not problems,
                      f"{len(data)} byte; {len(got)} dòng từ dòng {marker_row}"
                      + (f"; lệch: {problems[:5]}" if problems else " khớp golden"))


def main() -> int:
    if REAL:
        if not REAL_API:
            raise SystemExit("E2E_HR07A_API is required with E2E_HR07A_BEARER_FILE")
        ctx: dict[str, Any] = {"http": httpx.Client(base_url=REAL_API, timeout=60.0),
                               "s": BearerSession(BEARER_FILE),
                               "conversation": f"e2e-hr07a-{uuid.uuid4().hex[:10]}"}
        return _main(ctx)
    L._assert_sandbox()
    ctx = {"http": L._client(), "s": L.Session(USER),
                           "conversation": f"e2e-hr07a-{uuid.uuid4().hex[:10]}"}
    return _main(ctx)


def _main(ctx: dict) -> int:
    print(f"{L.DIM}ingress {REAL_API or L.BASE} · user {ctx['s'].username} · {WORKFLOW} · golden "
          f"{GOLDEN.name}#{GOLDEN_CASE_ID}{L.RESET}")
    report = L.Report()
    started = time.monotonic()
    try:
        run_lane(ctx, report)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 — a FAIL line + the summary, never hidden
        report.record("lane", False, f"{type(exc).__name__}: {exc}")
    passed = sum(r.ok for r in report.rows)
    ok = bool(report.rows) and not report.failed
    print(f"\nhr_07a cowork: {passed}/{len(report.rows)} checks passed · run "
          f"{ctx.get('run_id', '—')} · {time.monotonic() - started:.0f}s · "
          f"{'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
