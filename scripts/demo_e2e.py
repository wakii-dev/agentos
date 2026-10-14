"""End-to-end demo driver: exercises the 6 Acceptance Criteria against the live stack.

Login goes through Keycloak (Direct Access Grants), then all API calls hit the
deployed FastAPI via the agentops ingress. Run after `infra/helm/bootstrap/install-all.sh`.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx


ROOT = Path(__file__).resolve().parent.parent


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--api-host", default="agentops.test",
                   help="API ingress host (default: agentops.test)")
    p.add_argument("--api-url", default="http://127.0.0.1",
                   help="API base URL (default: http://127.0.0.1 for local kind ingress)")
    p.add_argument("--api-host-header", default=None,
                   help="Optional Host header for API ingress routing")
    p.add_argument("--keycloak-host", default="keycloak.test",
                   help="Keycloak ingress host (default: keycloak.test)")
    p.add_argument("--keycloak-url", default="http://127.0.0.1",
                   help="Keycloak base URL (default: http://127.0.0.1 for local kind ingress)")
    p.add_argument("--keycloak-host-header", default=None,
                   help="Optional Host header for Keycloak ingress routing")
    p.add_argument("--realm", default="ho-agentops")
    p.add_argument("--client-id", default="agentops-web")
    p.add_argument("--username", default="finance.lead")
    p.add_argument("--password", default="demo")
    p.add_argument("--approver-username", default="finance.approver")
    p.add_argument("--approver-password", default="demo")
    return p.parse_args()


def keycloak_token(keycloak_host: str, realm: str, client_id: str,
                    username: str, password: str, *,
                    keycloak_url: str | None = None,
                    host_header: str | None = None) -> str:
    base_url = (keycloak_url or f"http://{keycloak_host}").rstrip("/")
    url = f"{base_url}/realms/{realm}/protocol/openid-connect/token"
    data = {
        "grant_type": "password",
        "client_id": client_id,
        "username": username,
        "password": password,
    }
    if host_header is None and _is_loopback_url(keycloak_url):
        host_header = keycloak_host
    headers = {"Host": host_header} if host_header else None
    r = httpx.post(url, data=data, headers=headers, timeout=30.0)
    r.raise_for_status()
    return r.json()["access_token"]


def main() -> int:
    args = parse_args()
    out_dir = ROOT / "docs" / "verification"
    out_dir.mkdir(parents=True, exist_ok=True)
    log: list[str] = []

    def record(label: str, ok: bool, detail: str = "") -> None:
        mark = "PASS" if ok else "FAIL"
        line = f"[{mark}] {label}{' — ' + detail if detail else ''}"
        log.append(line)
        print(line)

    api_base = (args.api_url or f"http://{args.api_host}").rstrip("/")

    # AC1 — login through Keycloak
    try:
        access_token = keycloak_token(
            args.keycloak_host, args.realm, args.client_id,
            args.username, args.password,
            keycloak_url=args.keycloak_url,
            host_header=args.keycloak_host_header,
        )
        record("AC1 login (Keycloak)", bool(access_token),
               f"user={args.username}")
    except Exception as exc:
        record("AC1 login (Keycloak)", False, str(exc))
        return 1

    headers = {"Authorization": f"Bearer {access_token}"}
    api_host_header = args.api_host_header
    if api_host_header is None and _is_loopback_url(args.api_url):
        api_host_header = args.api_host
    if api_host_header:
        headers["Host"] = api_host_header
    client = httpx.Client(base_url=api_base, headers=headers, timeout=60.0)

    # AC2 — open template
    try:
        r = client.get("/api/workflows/finance.tax_reconciliation.v1")
        r.raise_for_status()
        wf = r.json()
        record("AC2 open template", wf.get("id") == "finance.tax_reconciliation.v1",
               f"id={wf.get('id')}, steps={len(wf.get('steps', []))}")
    except Exception as exc:
        record("AC2 open template", False, str(exc))
        return 1

    # Ensure sample data files exist locally
    sample_dir = ROOT / "sample_data"
    if not (sample_dir / "CQT_File1_HDDT.xlsx").exists():
        sample_dir.mkdir(exist_ok=True)
        sys.path.insert(0, str(ROOT))
        from services.tests.fixtures.generate_mock_data import generate_mock_data
        generate_mock_data(output_dir=str(sample_dir))

    # AC3 — upload files + start run
    def upload(path: Path) -> str:
        with open(path, "rb") as fh:
            r = client.post("/api/uploads", files={"file": (path.name, fh)})
        r.raise_for_status()
        return r.json()["path"]

    cqt1 = upload(sample_dir / "CQT_File1_HDDT.xlsx")
    cqt2 = upload(sample_dir / "CQT_File2_MTT.xlsx")
    bi = upload(sample_dir / "BI_FPTShop.csv")

    preview_req = {"cqt_files": [cqt1, cqt2], "bi_file": bi, "row_limit": 50}
    r = client.post("/api/uploads/preview", json=preview_req)
    r.raise_for_status()
    preview = r.json()
    preview_ok = (
        bool(preview.get("detected", {}).get("cqt_files"))
        and bool(preview.get("detected", {}).get("bi_file"))
        and bool(preview.get("transformed", {}).get("cqt", {}).get("sample"))
        and bool(preview.get("transformed", {}).get("bi", {}).get("sample"))
    )
    record("AC3 preview mapping", preview_ok,
           f"cqt_rows={preview.get('transformed', {}).get('cqt', {}).get('row_count')} "
           f"bi_rows={preview.get('transformed', {}).get('bi', {}).get('row_count')}")

    inputs = {
        "chain": "fptshop",
        "tu_ngay": "07/05/2026",
        "den_ngay": "07/05/2026",
        "cqt_files": [cqt1, cqt2],
        "bi_file": bi,
    }
    r = client.post("/api/runs", json={"workflow_id": "finance.tax_reconciliation.v1",
                                       "inputs": inputs})
    r.raise_for_status()
    run_id = r.json()["run_id"]
    record("AC3 run started", bool(run_id), run_id)

    # Poll until awaiting_approval / succeeded / failed
    run = None
    for _ in range(240):
        time.sleep(0.5)
        r = client.get(f"/api/runs/{run_id}")
        if r.status_code != 200:
            continue
        run = r.json()
        if run["status"] in ("awaiting_approval", "succeeded", "failed"):
            break
    print(f"  run status after wait: {run and run.get('status')}")

    # AC4 — 3 reports as artifacts
    r = client.get(f"/api/runs/{run_id}/artifacts")
    r.raise_for_status()
    artifacts = r.json()
    names = {a["name"] for a in artifacts}
    expect = {"DS_HD_Lech", "HD_CQT_Loi", "HD_BCBH_Loi"}
    missing = expect - names
    record("AC4 reports generated", not missing,
           f"got={sorted(names)} missing={sorted(missing)}")

    # AC5 — approval gate
    r = client.get("/api/approvals", params={"status": "pending"})
    r.raise_for_status()
    pending = [a for a in r.json() if a["run_id"] == run_id]
    if pending:
        appr_id = pending[0]["approval_id"]
        # Switch to approver token
        appr_token = keycloak_token(
            args.keycloak_host, args.realm, args.client_id,
            args.approver_username, args.approver_password,
            keycloak_url=args.keycloak_url,
            host_header=args.keycloak_host_header,
        )
        appr_headers = {"Authorization": f"Bearer {appr_token}"}
        if api_host_header:
            appr_headers["Host"] = api_host_header
        appr_client = httpx.Client(base_url=api_base, headers=appr_headers, timeout=60.0)
        rd = appr_client.post(f"/api/approvals/{appr_id}/decide",
                              json={"status": "approved", "comment": "demo approve"})
        record("AC5 approval task created+decided", rd.status_code == 200,
               f"approval_id={appr_id} status={rd.status_code}")
        for _ in range(120):
            time.sleep(0.5)
            r = client.get(f"/api/runs/{run_id}")
            if r.status_code == 200 and r.json()["status"] in ("succeeded", "failed"):
                break
    else:
        # Look for the approval step record (guard-skipped is still ok)
        r = client.get(f"/api/runs/{run_id}")
        run = r.json()
        approval_step = next((s for s in run.get("steps", [])
                              if s.get("step_type") == "approval"), None)
        record("AC5 approval gate present", bool(approval_step),
               f"step_present={bool(approval_step)}")

    # AC6 — correlated audit
    r = client.get("/api/audit", params={"run_id": run_id, "limit": 500})
    r.raise_for_status()
    audit = r.json()
    has_run = any(e["event_type"].startswith("run.") for e in audit)
    has_step = any(e["event_type"].startswith("step.") for e in audit)
    has_art = any(e["event_type"] == "artifact.created" for e in audit)
    record("AC6 correlated audit", has_run and has_step and has_art,
           f"events={len(audit)}")

    # Evidence
    r = client.get(f"/api/runs/{run_id}")
    final_run = r.json() if r.status_code == 200 else {}
    evidence = {
        "run_id": run_id,
        "status": final_run.get("status"),
        "artifacts": artifacts,
        "audit_count": len(audit),
        "results": log,
    }
    (out_dir / "demo_e2e_result.json").write_text(
        json.dumps(evidence, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    (out_dir / "acceptance-evidence.md").write_text(
        "# Acceptance Evidence\n\n" + "\n".join(f"- {line}" for line in log) +
        "\n\nFull JSON: `demo_e2e_result.json`\n",
        encoding="utf-8",
    )
    print(f"\nWrote {out_dir / 'acceptance-evidence.md'} and {out_dir / 'demo_e2e_result.json'}")
    return 0 if all("PASS" in line for line in log) else 2


def _is_loopback_url(url: str | None) -> bool:
    if not url:
        return False
    host = urlparse(url).hostname
    return host in {"127.0.0.1", "localhost", "::1"}


if __name__ == "__main__":
    raise SystemExit(main())
