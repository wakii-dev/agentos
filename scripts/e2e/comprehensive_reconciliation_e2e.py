#!/usr/bin/env python3
"""Comprehensive end-to-end regression for the invoice-reconciliation flow.

Reproduces a full "accountant" run against a live AgentOS cluster, end to end:

    login → upload requirement (.docx) → analyze → propose team
          → assert per-skill SOURCE SCOPING + multi-source reconcile
          → chat-edit a spec via directive → approve
          → trial (contract execution through the interpreter)
          → [--live] replay the CQT + BI recordings for a DATE RANGE (download only)
          → reconcile (with key_normalize) → record the result

It exists to catch REGRESSIONS in the bugs fixed on branch
``fix/multi-source-reconcile-scoping``:

  • multi-source reconcile collapse (left_ref == right_ref)
  • every skill inheriting ALL sources (incl. generated outputs)
  • unnormalized join key → false "missing" invoices

Run it after any change to the spec generator / team composer / reconcile op to
confirm the system still works.

Usage
-----
    # offline core only (deterministic; no cluster needed) — reconcile engine +
    # key_normalize on the committed golden tax fixtures:
    .venv/bin/python scripts/e2e/comprehensive_reconciliation_e2e.py --offline

    # full live flow against the cluster (real LLM, real API):
    .venv/bin/python scripts/e2e/comprehensive_reconciliation_e2e.py \
        --base-url http://agentops.test --user finance.lead --pass demo \
        --doc docs/requirements/af/fptshop/AI_Ready_DoiSoatHoaDon_L2_S.docx

    # also drive the live portal recordings for a date range (download only):
    .venv/bin/python scripts/e2e/comprehensive_reconciliation_e2e.py --live \
        --date-from 27/05/2026 --date-to 03/06/2026 \
        --cqt-skill skill_01_fetch_cqt --cqt-recording rec_1366b2d78df2 \
        --bi-skill  skill_02_fetch_bi  --bi-recording  rec_a2c7951a8b60

Exit code is non-zero if any phase assertion fails (CI-friendly).

SAFETY: the recording replays only NAVIGATE + DOWNLOAD reports. Nothing is written
back to any portal or source system — it is strictly read-only.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


# ── tiny result tracker ──────────────────────────────────────────────────────
class Phases:
    def __init__(self) -> None:
        self.rows: list[tuple[str, bool, str]] = []

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.rows.append((name, ok, detail))
        mark = "\033[1;32m✓\033[0m" if ok else "\033[1;31m✗\033[0m"
        print(f"  {mark} {name}" + (f" — {detail}" if detail else ""))
        return ok

    def summary(self) -> bool:
        passed = sum(1 for _, ok, _ in self.rows if ok)
        total = len(self.rows)
        print(f"\n{'='*60}\nRESULT: {passed}/{total} checks passed")
        for name, ok, detail in self.rows:
            if not ok:
                print(f"  FAILED: {name} — {detail}")
        return passed == total


# ── offline core: reconcile engine + key_normalize (deterministic) ───────────
def run_offline(ph: Phases) -> None:
    """Exercise the reconcile op (incl. key_normalize) through the interpreter on
    committed synthetic fixtures — no cluster, fully deterministic."""
    import asyncio

    import pandas as pd

    sys.path.insert(0, str(REPO))
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.specs.validator import validate_skill_spec

    print("\n── OFFLINE: reconcile engine + key_normalize ──")

    # Two systems, same invoice, cosmetic key difference (zero-padded number).
    left = pd.DataFrame({"MAP": ["1C26MSA05614175", " 1c26msb00965139 ", "1C26MSC1"],
                         "TT": [100, 200, 300]})
    right = pd.DataFrame({"MAP": ["1C26MSA5614175", "1C26MSB965139", "1C26MSC1"],
                          "TT": [100, 250, 300]})

    def reconcile(key_normalize):
        params = {"left_ref": "cqt", "right_ref": "bi", "key": ["MAP"],
                  "compare_fields": ["TT"], "tolerance": 0, "on_mismatch": "flag"}
        if key_normalize:
            params["key_normalize"] = key_normalize
        spec = {"skill_id": "an_thao", "name": "An Thảo", "skill_type": "reconcile",
                "version": 1,
                "inputs": [{"name": "cqt", "type": "table"}, {"name": "bi", "type": "table"}],
                "outputs": [{"name": "kq", "type": "table"}],
                "operations": [{"id": "op_0_reconcile", "kind": "reconcile", "params": params}],
                "acceptance_criteria": [{"id": "AC-schema", "kind": "output_schema", "expect": "ok"}],
                "provenance": {"source_br": []}}
        ph.check(f"spec valid (key_normalize={bool(key_normalize)})", validate_skill_spec(spec).ok)
        out = asyncio.run(Interpreter().run_skill_spec(spec, {"cqt": left, "bi": right})).outputs["kq"]
        return out["_match"].value_counts().to_dict()

    raw = reconcile(None)
    norm = reconcile(["trim", "upper", "strip_leading_zeros"])
    # Without normalization the zero-padded / whitespace / case rows are false missings.
    ph.check("raw key → false missings present",
             raw.get("missing_left", 0) + raw.get("missing_right", 0) >= 2, str(raw))
    # With normalization those collapse: only the genuine amount mismatch remains.
    ph.check("key_normalize removes false missings",
             norm.get("missing_left", 0) == 0 and norm.get("missing_right", 0) == 0, str(norm))
    ph.check("key_normalize keeps real mismatch (200 vs 250)",
             norm.get("mismatch", 0) == 1 and norm.get("match", 0) == 2, str(norm))


# ── live flow against the cluster ────────────────────────────────────────────
def run_live(ph: Phases, args) -> None:
    import requests

    base = args.base_url.rstrip("/")
    s = requests.Session()

    def api(method, path, **kw):
        kw.setdefault("timeout", 300)
        return s.request(method, f"{base}{path}", **kw)

    print("\n── LIVE: cluster flow ──")

    # 1. login
    r = api("POST", "/api/auth/login", json={"username": args.user, "password": args.pw})
    tok = r.json().get("access_token") if r.ok else None
    ph.check("login", bool(tok), f"status={r.status_code}")
    if not tok:
        return
    s.headers["Authorization"] = f"Bearer {tok}"
    s.headers["accept-language"] = "vi"

    # 2. upload requirement → analysis
    doc = (REPO / args.doc) if not Path(args.doc).is_absolute() else Path(args.doc)
    with open(doc, "rb") as f:
        r = api("POST", "/api/teach/from-requirement",
                files={"file": (doc.name, f,
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"name": f"E2E regression {int(time.time())}"})
    ok = r.ok and r.json().get("ok")
    analysis = r.json().get("data", {}).get("analysis", {}) if ok else {}
    sid = r.json().get("data", {}).get("session_id") if ok else None
    ph.check("upload → analysis", bool(sid), f"domain={analysis.get('domain_detected')} "
             f"sources={len(analysis.get('data_sources', []))}")
    ph.check("analysis is finance with ≥2 sources",
             analysis.get("domain_detected") == "finance" and len(analysis.get("data_sources", [])) >= 2)
    if not sid:
        return

    # 3. propose → assert per-skill source scoping + multi-source reconcile
    r = api("POST", f"/api/teach/{sid}/propose")
    data = r.json().get("data", {}) if r.ok else {}
    skills = data.get("skills", [])
    ph.check("propose team", bool(skills), f"{len(skills)} skills")

    specs = [(a, a.get("skill_spec")) for a in skills if a.get("skill_spec")]
    # No skill input may be a pipeline-generated output ("sinh ra tự động …").
    gen_markers = ("sinh ra", "tự động trong quá trình", "phase 3")
    gen_names = {
        (sd.get("name") or "").lower()
        for sd in analysis.get("data_sources", [])
        if any(m in f"{sd.get('access_method','')} {sd.get('description','')}".lower() for m in gen_markers)
    }
    leaked = []
    recon_ok = True
    overscoped = []
    for a, spec in specs:
        for inp in spec.get("inputs", []):
            if any(g and g in (inp.get("name", "") or "").lower() for g in gen_names):
                leaked.append((a.get("id"), inp.get("name")))
        recons = [o for o in spec.get("operations", []) if o["kind"] == "reconcile"]
        for o in recons:
            p = o.get("params", {})
            if p.get("left_ref") == p.get("right_ref"):
                recon_ok = False
        # an upload/transform skill should be scoped to ONE source (not all of them)
        role = (a.get("skill_type") or "").lower()
        if role in ("transform", "form_upload", "upload", "fetch") and len(spec.get("inputs", [])) > 2:
            overscoped.append((a.get("id"), len(spec.get("inputs", []))))
    ph.check("no generated-output source leaked as an input", not leaked, str(leaked[:3]))
    ph.check("reconcile uses two DISTINCT refs (no self-reconcile)", recon_ok)
    ph.check("single-source skills not over-scoped", not overscoped, str(overscoped[:3]))

    # 4. directive chat-edit → approve
    r = api("POST", f"/api/teach/{sid}/directive",
            json={"directive": "Thêm một bước chuẩn hóa mã hóa đơn trước khi đối soát "
                               "để tránh lệch khóa do số 0 đứng đầu.", "scope": "graph"})
    d = r.json().get("data", {}) if r.ok else {}
    did = d.get("directive_id")
    ph.check("directive parsed (preview)", bool(did) and not d.get("validation_errors"),
             str(d.get("interpretation", ""))[:60])
    if did:
        r = api("POST", f"/api/teach/{sid}/directive/approve", json={"directive_id": did})
        ph.check("directive approved + applied", r.ok and r.json().get("data", {}).get("applied"))

    # 5. trial — the reconcile skill must execute (not error)
    r = api("POST", f"/api/teach/{sid}/trial", json={})
    tdata = r.json().get("data", {}) if r.ok else {}
    results = tdata.get("results", [])
    recon_res = [x for x in results if "reconcile" in (x.get("skill_id") or "")]
    ph.check("trial ran", bool(results), f"overall={tdata.get('overall_status')}")
    ph.check("reconcile skill did not error in trial",
             all(x.get("status") in ("pass", "warning") for x in recon_res), str(recon_res[:1]))

    # 6/7. optional live portal fetch + reconcile for the date range
    if args.live and args.cqt_recording and args.bi_recording:
        _live_fetch_and_reconcile(ph, api, args)


def _live_fetch_and_reconcile(ph: Phases, api, args) -> None:
    """Replay CQT + BI recordings for the date range (download only), reconcile."""
    import io

    import pandas as pd

    def fetch(skill, recording, label):
        r = api("POST", f"/api/skills/{skill}/recordings/{recording}/test-run",
                json={"dynamic_params": {"date_from": args.date_from, "date_to": args.date_to}},
                timeout=300)
        body = r.json() if r.ok else {}
        dls = body.get("downloads") or []
        ph.check(f"live fetch {label} ({args.date_from}–{args.date_to})",
                 body.get("status") == "success" and bool(dls),
                 f"status={body.get('status')} downloads={len(dls)} err={str(body.get('error'))[:80]}")
        frames = []
        for didx, dl in enumerate(dls):
            url = dl.get("download_url")
            if not url:
                continue
            fr = api("GET", url, timeout=120)
            if fr.ok:
                raw = fr.content
                # One file reader (D-1): same parser the runtime uses, so the
                # E2E sees exactly what a run would see (TD-0367).
                if str(REPO) not in sys.path:
                    sys.path.insert(0, str(REPO))
                from services.runtime.csv_io import read_csv_robust, read_excel_robust
                try:
                    frames.append(read_excel_robust(io.BytesIO(raw)))
                except Exception:
                    try:
                        frames.append(read_csv_robust(io.BytesIO(raw)))
                    except Exception:
                        pass
        return frames

    cqt = fetch(args.cqt_skill, args.cqt_recording, "CQT")
    bi = fetch(args.bi_skill, args.bi_recording, "BI")
    ph.check("downloaded at least one CQT + one BI file", bool(cqt) and bool(bi),
             f"cqt_files={len(cqt)} bi_files={len(bi)}")
    # The reconcile itself is covered by the offline core; downstream column
    # mapping is portal-format-specific and intentionally left to the live operator.


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="run only the deterministic reconcile core")
    ap.add_argument("--base-url", default="http://agentops.test")
    ap.add_argument("--user", default="finance.lead")
    ap.add_argument("--pass", dest="pw", default="demo")
    ap.add_argument("--doc", default="docs/requirements/af/fptshop/AI_Ready_DoiSoatHoaDon_L2_S.docx")
    ap.add_argument("--live", action="store_true", help="also replay portal recordings (download only)")
    ap.add_argument("--date-from", default="27/05/2026")
    ap.add_argument("--date-to", default="03/06/2026")
    ap.add_argument("--cqt-skill", default="skill_01_fetch_cqt")
    ap.add_argument("--cqt-recording", default="")
    ap.add_argument("--bi-skill", default="skill_02_fetch_bi")
    ap.add_argument("--bi-recording", default="")
    args = ap.parse_args()

    ph = Phases()
    run_offline(ph)
    if not args.offline:
        try:
            run_live(ph, args)
        except Exception as exc:  # surface, don't mask, a live failure
            ph.check("live flow completed without exception", False, repr(exc)[:160])

    return 0 if ph.summary() else 1


if __name__ == "__main__":
    raise SystemExit(main())
