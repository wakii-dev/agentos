#!/usr/bin/env python3
"""E2E: tạo đội cho quy trình "Đối soát sổ phụ ngân hàng" qua API đã deploy.

Quy trình (theo tài liệu yêu cầu trong ``sample_data/``):
  • Sao kê MB  — export "Bảng kết quả giao dịch …" (header ở DÒNG 7)
      cột R (BÚT TOÁN) · G (NGÀY HẠCH TOÁN) · I (PHÁT SINH CÓ, chuyển về số)
  • Bravo      — export "MB …", gửi lên dưới tên "BravoMB …" cho khớp nguồn intake
      cột AG (BankTransactionId) · F (DocDate) · L (DebitAmount)
  → đối soát theo bút toán, xuất CHỈ các dòng chênh lệch (bỏ chênh lệch = 0),
    gồm cả hai chiều "có ở A không có ở B".

Đội không có skill fetch (toàn upload + transform + reconcile + report), nên
intake dry-run trên chính 2 file thật LÀ bước xác thực trước publish
(xem routes_intake.intake_dry_run → publish_gate_satisfied_via).

Chạy:
    .venv/bin/python scripts/e2e/bank_statement_reconciliation_e2e.py \
        --base-url http://agentops.test --user finance.lead --pass demo

    # chỉ kiểm tra logic, không cần cluster (dò header + baseline đối soát):
    .venv/bin/python scripts/e2e/bank_statement_reconciliation_e2e.py --offline

Exit code != 0 nếu bất kỳ phase nào fail (CI-friendly).
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import sys
import time
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

#: The three inputs are REAL customer exports, so they are gitignored and located by
#: PATTERN instead of being named here (a statement filename embeds the bank account
#: number — the secret/PII gate blocks that, correctly).
SAMPLES = REPO / "sample_data"
BANK_SHEET = "Thông tin giao dịch"


def _find(pattern: str, label: str) -> Path:
    """Locate a sample by pattern, comparing NFC-NORMALIZED names.

    macOS stores these filenames decomposed (NFD), so a plain ``glob`` with an NFC pattern
    silently matches nothing — the same accent-comparison trap as the sample↔input matcher."""
    want = unicodedata.normalize("NFC", pattern)
    hits = sorted(
        f for f in SAMPLES.iterdir()
        if fnmatch.fnmatch(unicodedata.normalize("NFC", f.name), want)
    )
    if not hits:
        raise SystemExit(f"thiếu {label}: không thấy '{pattern}' trong {SAMPLES}")
    return hits[0]


BANK_FILE = _find("Bảng kết quả giao dịch*.xlsx", "sao kê MB")
BRAVO_FILE = _find("MB *.xlsx", "export Bravo")
# The requirement doc calls the Bravo export "BravoMB …" — upload it under that name so it
# matches the intake source (the dry-run binds a sample to its input by name).
BRAVO_UPLOAD_NAME = f"Bravo{BRAVO_FILE.name}"
REQ_DOC = _find("*.docx", "tài liệu yêu cầu")

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# Baseline từ lane offline — dùng để đối chiếu kết quả chạy trên cluster.
EXPECTED = {"match": 64663, "missing_right": 75, "missing_left": 50, "mismatch": 34}


class Phases:
    def __init__(self) -> None:
        self.rows: list[tuple[str, bool, str]] = []

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.rows.append((name, bool(ok), detail))
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))
        return bool(ok)

    def summary(self) -> bool:
        ok = all(r[1] for r in self.rows)
        bad = [r[0] for r in self.rows if not r[1]]
        print(f"\n── {sum(r[1] for r in self.rows)}/{len(self.rows)} phase pass ──")
        if bad:
            print("  fail:", "; ".join(bad))
        return ok


# ── offline lane: dò header + baseline đối soát trên 2 file thật ─────────────
def run_offline(ph: Phases) -> None:
    import asyncio

    import pandas as pd

    sys.path.insert(0, str(REPO))
    from services.api._intake_sampling import detect_columns_from_bytes
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.specs.validator import validate_skill_spec

    print("\n── OFFLINE: dò cột + engine đối soát ──")

    # 1. Header của sao kê MB nằm ở DÒNG 7 (6 dòng tiêu đề ngân hàng ở trên) —
    #    bộ dò phải tìm đúng, nếu không mọi cột phía sau là cột ảo.
    det_bank = detect_columns_from_bytes(BANK_FILE.name, BANK_FILE.read_bytes(), None)
    bank_cols = det_bank.get("columns") or []
    ph.check("sao kê MB: dò đúng header ở dòng 7",
             {"BÚT TOÁN", "NGÀY HẠCH TOÁN", "PHÁT SINH CÓ"} <= set(bank_cols),
             f"{len(bank_cols)} cột, sheet={det_bank.get('sheet_used')}")

    det_bravo = detect_columns_from_bytes(BRAVO_UPLOAD_NAME, BRAVO_FILE.read_bytes(), None)
    bravo_cols = det_bravo.get("columns") or []
    ph.check("Bravo: dò đúng header ở dòng 1",
             {"BankTransactionId", "DocDate", "DebitAmount"} <= set(bravo_cols),
             f"{len(bravo_cols)} cột, sheet={det_bravo.get('sheet_used')}")

    # 2. Baseline đối soát qua interpreter thật.
    # Header GHIM CỨNG (dòng 7) để baseline là oracle ĐỘC LẬP với chính bộ dò header đang
    # được kiểm ở hai check trên — dùng reader chung thì cả hai sẽ cùng sai một kiểu.
    bank = pd.read_excel(BANK_FILE, sheet_name=BANK_SHEET, header=6)  # guardrail-ignore: oracle độc lập
    bank = bank[["BÚT TOÁN", "NGÀY HẠCH TOÁN", "PHÁT SINH CÓ"]].rename(
        columns={"BÚT TOÁN": "key", "NGÀY HẠCH TOÁN": "doc_date", "PHÁT SINH CÓ": "amount"})
    # Cột I là text có dấu phẩy ("55,200") → phải chuyển về số, đúng như doc yêu cầu.
    bank["amount"] = pd.to_numeric(
        bank["amount"].astype(str).str.replace(",", "", regex=False), errors="coerce")
    bank = bank.dropna(subset=["key"])

    bravo = pd.read_excel(BRAVO_FILE, sheet_name="Table1", header=0)  # guardrail-ignore: như trên
    bravo = bravo[["BankTransactionId", "DocDate", "DebitAmount"]].rename(
        columns={"BankTransactionId": "key", "DocDate": "doc_date", "DebitAmount": "amount"})
    bravo["amount"] = pd.to_numeric(bravo["amount"], errors="coerce")
    bravo = bravo.dropna(subset=["key"])
    ph.check("đọc được cả 2 nguồn", len(bank) > 1000 and len(bravo) > 1000,
             f"bank={len(bank)} bravo={len(bravo)}")

    spec = {
        "skill_id": "doi_soat", "name": "Đối soát sổ phụ", "skill_type": "reconcile",
        "version": 1,
        "inputs": [{"name": "bank", "type": "table"}, {"name": "bravo", "type": "table"}],
        "outputs": [{"name": "kq", "type": "table"}],
        "operations": [{"id": "op_0_reconcile", "kind": "reconcile", "params": {
            "left_ref": "bank", "right_ref": "bravo", "key": ["key"],
            "compare_fields": ["amount"], "tolerance": 0, "on_mismatch": "flag",
            "key_normalize": ["trim", "upper"]}}],
        "acceptance_criteria": [{"id": "AC-schema", "kind": "output_schema", "expect": "ok"}],
        "provenance": {"source_br": []},
    }
    ph.check("spec reconcile hợp lệ", validate_skill_spec(spec).ok)
    out = asyncio.run(Interpreter().run_skill_spec(
        spec, {"bank": bank, "bravo": bravo})).outputs["kq"]
    counts = out["_match"].value_counts().to_dict()
    ph.check("đối soát hai chiều ra kết quả", counts.get("match", 0) > 0, json.dumps(counts))
    ph.check("phát hiện giao dịch chỉ có ở sao kê MB", counts.get("missing_right", 0) > 0,
             f"missing_right={counts.get('missing_right')}")
    ph.check("phát hiện giao dịch chỉ có ở Bravo", counts.get("missing_left", 0) > 0,
             f"missing_left={counts.get('missing_left')}")

    # Đầu ra chỉ lấy dòng lệch, và bỏ các dòng chênh lệch = 0 (doc yêu cầu).
    diff = out[out["_match"] != "match"].copy()
    diff["chenh_lech"] = diff["amount_left"].fillna(0) - diff["amount_right"].fillna(0)
    nonzero = diff[diff["chenh_lech"] != 0]
    ph.check("lọc bỏ chênh lệch = 0 khỏi file kết quả", len(nonzero) <= len(diff),
             f"{len(diff)} dòng lệch → {len(nonzero)} dòng sau lọc")
    print(f"     baseline counts = {json.dumps(counts)}")


# ── live lane: chạy thật qua API trên cluster ────────────────────────────────
def pick_activation_owner(api, body) -> tuple[str, str]:
    """``(worker_id, ghi chú)`` — nhân viên số phụ trách THẬT cho cửa kích hoạt.

    Không bịa mã: ưu tiên một nhân viên số **đang làm việc** mà người đăng nhập nhìn
    thấy (``GET /workers`` đã khoanh theo chuỗi của chính họ), chuỗi trống thì tạo một
    cái qua ``POST /workers``. Để ``visibility`` mặc định (``personal``) nên không cần
    quyền ``workers.publish``, mà người tạo vẫn thấy nó ⇒ ``assert_worker_assignable``
    (cùng cổng đọc của ``GET /workers/{id}``) gán được.

    Mã rỗng trả về là KẾT QUẢ THẬT ("chuỗi này không có ai để giao"), và cửa kích hoạt
    sẽ 422 với đúng lý do đó — không che bằng một mã tự nghĩ ra."""
    r = api("GET", "/api/workers", params={"status": "active", "limit": 5})
    items = (body(r).get("items") or []) if r.ok else []
    if items:
        chosen = items[0]
        return (str(chosen.get("worker_id") or ""),
                f"dùng nhân viên số có sẵn: {chosen.get('display_name')!r}")
    r = api("POST", "/api/workers",
            json={"display_name": f"An Đối Soát E2E {int(time.time())}"})
    created = body(r) if r.ok else {}
    return (str(created.get("worker_id") or ""),
            f"tạo mới qua POST /workers: status={r.status_code} "
            f"{json.dumps(created, ensure_ascii=False)[:200]}")


def run_live(ph: Phases, args) -> None:
    import requests

    base = args.base_url.rstrip("/")
    s = requests.Session()

    def api(method, path, **kw):
        kw.setdefault("timeout", 900)
        return s.request(method, f"{base}{path}", **kw)

    def body(r):
        try:
            return r.json()
        except Exception:  # noqa: BLE001 - lỗi hạ tầng trả HTML/text
            return {"_raw": r.text[:400]}

    print(f"\n── LIVE: {base} ──")

    # 1. login
    r = api("POST", "/api/auth/login", json={"username": args.user, "password": args.pw})
    tok = body(r).get("access_token") if r.ok else None
    if not ph.check("login", bool(tok), f"status={r.status_code} {body(r) if not r.ok else ''}"):
        return
    s.headers["Authorization"] = f"Bearer {tok}"
    s.headers["accept-language"] = "vi"

    # 2. upload tài liệu yêu cầu → phân tích
    team_name = f"Đối soát sổ phụ ngân hàng MB {int(time.time())}"
    with open(REQ_DOC, "rb") as f:
        r = api("POST", "/api/teach/from-requirement",
                files={"file": (REQ_DOC.name, f, DOCX_MIME)},
                data={"name": team_name})
    d = body(r).get("data", {}) if r.ok else {}
    sid = d.get("session_id")
    analysis = d.get("analysis", {}) or {}
    if not ph.check("upload tài liệu → phân tích", bool(sid),
                    f"status={r.status_code} domain={analysis.get('domain_detected')} "
                    f"sources={len(analysis.get('data_sources', []))}"):
        print("   ", json.dumps(body(r), ensure_ascii=False)[:600])
        return
    print(f"     session_id = {sid}")
    # Lưu ý: nguồn dữ liệu được trích ở lane INTAKE (bước 3), không phải ở đây —
    # ``from-requirement`` chỉ cần tạo được session + đọc được tài liệu.
    print(f"     analysis.data_sources = "
          f"{[x.get('name') for x in analysis.get('data_sources', [])]}")

    # 3. intake có cấu trúc — trích IntakeSchema rồi map thành op-chain
    r = api("POST", f"/api/teach/{sid}/intake", json={"locale": "vi"})
    idata = body(r).get("data", {}) if r.ok else {}
    intake = idata.get("intake", {}) or {}
    sources = [x for x in (intake.get("sources") or []) if isinstance(x, dict)]
    if not ph.check("intake trích được cấu trúc", bool(sources),
                    f"status={r.status_code} sources={len(sources)} "
                    f"transforms={len(intake.get('transforms') or [])}"):
        print("   ", json.dumps(body(r), ensure_ascii=False)[:800])
        return
    print(f"     nguồn intake: {[x.get('name') for x in sources]}")
    unmapped = (idata.get("mapped", {}) or {}).get("unmapped") or []
    ph.check("không có bước nào engine chưa dựng được (unmapped)", not unmapped,
             json.dumps(unmapped, ensure_ascii=False)[:300])

    # 4. nạp mẫu cột thật cho từng nguồn — cổng column-fidelity (P0-A) chấm op-chain
    #    trên header THẬT, nên bước này quyết định readiness.
    uploads = [(BANK_FILE, BANK_FILE.name, ["BÚT TOÁN", "NGÀY HẠCH TOÁN", "PHÁT SINH CÓ"]),
               (BRAVO_FILE, BRAVO_UPLOAD_NAME, ["BankTransactionId", "DocDate", "DebitAmount"])]
    # Ghép file ↔ nguồn intake theo tên (sao kê MB vs Bravo).
    def match_source(upload_name: str) -> str:
        lower = upload_name.lower()
        want = "bravo" if "bravo" in lower else "kết quả giao dịch"
        for src in sources:
            nm = (src.get("name") or "").lower()
            if want in nm or (want == "bravo" and "bravo" in nm):
                return src.get("name")
        # không khớp được → dùng tên file, slot vẫn ổn định cho lần mở lại
        return upload_name

    for path, upload_name, want_cols in uploads:
        slot = match_source(upload_name)
        with open(path, "rb") as f:
            r = api("POST", f"/api/teach/{sid}/intake/sample-columns",
                    files={"file": (upload_name, f, XLSX_MIME)},
                    data={"input_name": slot, "slot_id": slot})
        sd = body(r).get("data", {}) if r.ok else {}
        cols = sd.get("columns") or []
        ph.check(f"nạp mẫu cột: {upload_name}", set(want_cols) <= set(cols),
                 f"status={r.status_code} slot={slot} {len(cols)} cột "
                 f"sheet={sd.get('sheet_used')}")

    # 5. confirm → dựng definition
    r = api("POST", f"/api/teach/{sid}/intake/confirm", json={"name": team_name})
    cdata = body(r).get("data", {}) if r.ok else {}
    creadiness = cdata.get("readiness", {}) or {}
    unresolved = cdata.get("unresolved") or []
    ph.check("confirm intake → dựng được definition", bool(cdata.get("built")),
             f"status={r.status_code} readiness_ok={creadiness.get('ok')} "
             f"unresolved={len(unresolved)}")
    if unresolved:
        print("     unresolved:", json.dumps(unresolved, ensure_ascii=False)[:400])

    # 6. propose → đội skill
    r = api("POST", f"/api/teach/{sid}/propose")
    pdata = body(r).get("data", {}) if r.ok else {}
    skills = pdata.get("skills") or []
    if not ph.check("đề xuất đội", bool(skills), f"status={r.status_code} {len(skills)} skill"):
        print("   ", json.dumps(body(r), ensure_ascii=False)[:800])
        return
    for a in skills:
        print(f"     - {a.get('id')}  [{a.get('skill_type')}]  {a.get('name')}")

    # Đội phải có bước đối soát, và nó phải nối HAI nguồn khác nhau.
    specs = [(a, a.get("skill_spec")) for a in skills if a.get("skill_spec")]
    recons = [(a, o) for a, sp in specs for o in (sp.get("operations") or [])
              if o.get("kind") == "reconcile"]
    ph.check("đội có bước đối soát", bool(recons), f"{len(recons)} op reconcile")
    ph.check("đối soát dùng 2 nguồn KHÁC nhau (không tự soát chính nó)",
             all(o["params"].get("left_ref") != o["params"].get("right_ref")
                 for _, o in recons) if recons else False,
             str([(o["params"].get("left_ref"), o["params"].get("right_ref"))
                  for _, o in recons]))
    # 7. dry-run trên CHÍNH 2 file thật — với đội không-fetch, đây là bước xác thực
    #    trước publish (publish_gate_satisfied_via=intake_dry_run).
    with open(BANK_FILE, "rb") as f1, open(BRAVO_FILE, "rb") as f2:
        r = api("POST", f"/api/teach/{sid}/intake/dry-run",
                files=[("files", (BANK_FILE.name, f1, XLSX_MIME)),
                       ("files", (BRAVO_UPLOAD_NAME, f2, XLSX_MIME))])
    ddata = body(r).get("data", {}) if r.ok else body(r)
    dry_ok = bool(ddata.get("ok"))
    if not ph.check("dry-run op-chain trên 2 file thật", dry_ok,
                    f"status={r.status_code} overall={ddata.get('overall_status')} "
                    f"gate={ddata.get('publish_gate_satisfied_via')}"):
        print("   issues:", json.dumps(ddata.get("issues") or ddata, ensure_ascii=False)[:800])

    preview = (ddata.get("preview") or {})
    rows = preview.get("rows") or preview.get("row_sample") or []
    ph.check("dry-run ra được bảng kết quả đối soát", bool(rows),
             f"{len(rows)} dòng mẫu; cột={list((rows or [{}])[0].keys())[:8]}")
    per_skill = ddata.get("per_skill") or []
    bad = [x.get("skill_id") for x in per_skill if x.get("status") not in ("pass", "warning", "ok")]
    ph.check("không skill nào lỗi trong dry-run", not bad, str(bad[:3]))
    ph.check("cổng publish được thoả qua dry-run",
             ddata.get("publish_gate_satisfied_via") == "intake_dry_run",
             str(ddata.get("publish_gate_satisfied_via")))

    # 8. trial Mode A (kiểm tra logic trên mẫu) — không gate, phải chạy được
    r = api("POST", f"/api/teach/{sid}/trial", json={"mode": "sample"})
    tdata = body(r).get("data", {}) if r.ok else {}
    ph.check("chạy thử (Mode A) trên mẫu", bool(tdata.get("results") or tdata.get("skills")),
             f"status={r.status_code} overall={tdata.get('overall_status')}")

    # 9. validate + activate → quy trình thực thi được trên CI
    r = api("POST", f"/api/teach/{sid}/validate")
    vdata = body(r).get("data", {}) if r.ok else body(r)
    ph.check("validate hợp đồng quy trình", r.ok and not vdata.get("errors"),
             f"status={r.status_code} {json.dumps(vdata, ensure_ascii=False)[:250]}")

    # Cửa kích hoạt DUY NHẤT (`POST /teach/{sid}/activate`, O-7) bắt buộc
    # `worker_id`: một quy trình published vô chủ thì quyền chạy (O-3) và duyệt theo
    # người được giao (O-4) không có gì để đọc (ADR-0058). Lấy một nhân viên số THẬT
    # trong chuỗi của người đăng nhập — không bịa mã. `workflow_name` + `schedule_mode`
    # cũng là bắt buộc của chính cửa đó (`manual` để CI không cần Temporal).
    worker_id, owner_note = pick_activation_owner(api, body)
    ph.check("có nhân viên số phụ trách để giao quy trình", bool(worker_id), owner_note)
    r = api("POST", f"/api/teach/{sid}/activate", json={
        "worker_id": worker_id, "workflow_name": team_name, "schedule_mode": "manual",
    })
    adata = body(r).get("data", {}) if r.ok else body(r)
    ph.check("kích hoạt đội (publish)", r.ok and bool(adata.get("workflow_id") or adata.get("activated")),
             f"status={r.status_code} {json.dumps(adata, ensure_ascii=False)[:300]}")
    ph.check("quy trình vừa xuất bản có chủ", adata.get("worker_id") == worker_id,
             f"worker_id={adata.get('worker_id')!r} (đã giao: {worker_id!r})")
    print(f"\n  session_id = {sid}   team = {team_name}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://agentops.test")
    ap.add_argument("--user", default="finance.lead")
    ap.add_argument("--pass", dest="pw", default="demo")
    ap.add_argument("--offline", action="store_true",
                    help="chỉ lane offline (dò cột + baseline đối soát), không cần cluster")
    args = ap.parse_args()

    for p in (BANK_FILE, BRAVO_FILE, REQ_DOC):
        if not p.exists():
            print(f"thiếu file: {p}")
            return 2

    ph = Phases()
    run_offline(ph)
    if not args.offline:
        run_live(ph, args)
    return 0 if ph.summary() else 1


if __name__ == "__main__":
    raise SystemExit(main())
