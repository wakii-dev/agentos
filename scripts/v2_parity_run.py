#!/usr/bin/env python3
"""Prove every migrated v2 use case runs on v3 (spec v3-v2-parity R-6 / P-6).

For each kept use case with a run on v2: copy the inputs of its latest (preferably
succeeded) v2 run from the v2 object store into the v3 store under the SAME key, start
the workflow on v3 through the ingress (real auth, real Temporal), wait for it, and
compare every report it produces with the report the v2 run produced — sheet by sheet,
cell by cell (after normalising number formatting). One line per use case:

    [PASS] <workflow>  v2 run <id> succeeded → v3 run <id> succeeded, 2/2 reports identical
    [FAIL] <workflow>  <reason>

    source ~/.agentos/etl.env && python scripts/v2_parity_run.py --cases /tmp/gap/parity-cases.json

Exit 0 only when every case whose v2 run SUCCEEDED passes; v2 runs that had failed on v2
are reported (did v3 do better?) but cannot fail the gate.
"""
from __future__ import annotations

import argparse
import io
import json
import ssl
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

HOST, PORT = "agentos.test", 8443
TENANT_USER = {"fptshop": "finance.lead", "long_chau": "admin.platform"}
#: Who answers the run's approval barrier (never the initiator: separation of duties).
TENANT_APPROVER = {"fptshop": "finance.approver", "long_chau": "lc.approver"}
TERMINAL = {"succeeded", "failed", "cancelled", "degraded"}
_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE  # local kind ingress only (self-signed)


def _req(method: str, path: str, token: str | None = None, body: dict | None = None, raw=False):
    import http.client

    conn = http.client.HTTPSConnection("127.0.0.1", PORT, context=_CTX, timeout=120)
    headers = {"Host": HOST, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    conn.request(method, "/api" + path, body=json.dumps(body) if body is not None else None, headers=headers)
    res = conn.getresponse()
    data = res.read()
    if raw:
        return res.status, data
    try:
        return res.status, json.loads(data or b"null")
    except ValueError:
        return res.status, data.decode(errors="replace")[:300]


def _token(user: str) -> str:
    status, body = _req("POST", "/auth/login", body={"username": user, "password": "demo"})
    if status != 200:
        raise SystemExit(f"login {user} → {status}")
    return body["access_token"]


def _sheets(blob: bytes, name: str) -> dict[str, list[list[str]]]:
    import pandas as pd

    def norm(v) -> str:
        if v is None or (isinstance(v, float) and v != v):
            return ""
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v).strip()

    if name.lower().endswith(".csv"):
        frames = {"csv": pd.read_csv(io.BytesIO(blob), header=None, dtype=object)}  # guardrail-ignore: parity check compares the RAW cell grid of two reports; csv_io header detection would hide differences
    else:
        frames = pd.read_excel(io.BytesIO(blob), sheet_name=None, header=None, dtype=object)  # guardrail-ignore: same — raw grid, every sheet
    return {k: [[norm(v) for v in row] for row in df.itertuples(index=False)] for k, df in frames.items()}


def _compare(v2_blob: bytes, v3_blob: bytes, name: str) -> str | None:
    a, b = _sheets(v2_blob, name), _sheets(v3_blob, name)
    if set(a) != set(b):
        return f"sheets differ {sorted(a)} vs {sorted(b)}"
    for sheet in a:
        if len(a[sheet]) != len(b[sheet]):
            return f"{sheet}: {len(a[sheet])} rows on v2 vs {len(b[sheet])} on v3"
        for i, (ra, rb) in enumerate(zip(a[sheet], b[sheet])):
            if ra != rb:
                return f"{sheet} row {i + 1}: v2={ra[:6]} v3={rb[:6]}"
    return None


def main() -> int:
    from services.infra.s3_client import get_s3_client, get_s3_client_for
    from services.api.config import settings
    from services.runtime.etl_v2.config import get_source_object_store

    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", required=True)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--out", default=str(Path.home() / ".agentos" / "parity"))
    args = ap.parse_args()

    src_cfg = get_source_object_store()
    src = get_s3_client_for(src_cfg.endpoint, src_cfg.access_key, src_cfg.secret_key, src_cfg.region)
    dst = get_s3_client()
    cases = json.loads(Path(args.cases).read_text())
    tokens: dict[str, str] = {}
    results, gate_ok = [], True
    for case in cases:
        wf, v2_status = case["workflow_id"], case["status"]
        inputs = case["inputs"] if isinstance(case["inputs"], dict) else json.loads(case["inputs"])
        tenant = inputs.get("chain") or "fptshop"
        line = {"workflow_id": wf, "v2_run": case["run_id"], "v2_status": v2_status}
        try:
            for value in inputs.values():
                if isinstance(value, str) and value.startswith("tenants/"):
                    obj = src.get_object(Bucket=src_cfg.bucket, Key=value)["Body"].read()
                    dst.put_object(Bucket=settings.s3_bucket, Key=value, Body=obj)
            token = tokens.setdefault(tenant, _token(TENANT_USER[tenant]))
            status, body = _req("POST", "/runs", token, {"workflow_id": wf,
                                                       "inputs": {k: v for k, v in inputs.items() if k != "chain"}})
            if status not in (200, 201, 202):
                raise RuntimeError(f"start run → HTTP {status}: {str(body)[:200]}")
            run_id = body.get("run_id") or body.get("id")
            line["v3_run"] = run_id
            deadline, run = time.time() + args.timeout, {}
            while time.time() < deadline:
                _, run = _req("GET", f"/runs/{run_id}", token)
                if isinstance(run, dict) and run.get("status") in TERMINAL:
                    break
                if isinstance(run, dict) and run.get("status") == "awaiting_approval":
                    # The v2 run was approved by a person; the replay approves as one.
                    approver = tokens.setdefault("approver:" + tenant, _token(TENANT_APPROVER[tenant]))
                    _, pending = _req("GET", "/approvals?status=pending", approver)
                    for row in pending or []:
                        if row.get("run_id") == run_id:
                            _req("POST", f"/approvals/{row['approval_id']}/decide", approver, {"status": "approved"})
                            line["approved"] = line.get("approved", 0) + 1
                time.sleep(5)
            line["v3_status"] = run.get("status") if isinstance(run, dict) else "unknown"
            if line["v3_status"] != "succeeded":
                raise RuntimeError(f"v3 run ended {line['v3_status']}: {str(run.get('error') if isinstance(run, dict) else run)[:240]}")
            _, arts = _req("GET", f"/runs/{run_id}/artifacts", token)
            by_name = {a.get("name"): a for a in (arts or [])}
            diffs, compared = [], 0
            for art in case.get("artifacts") or []:
                v2_path, name = art["path"], art["name"]
                if not name.lower().endswith((".xlsx", ".csv")) or "/browser/" in v2_path:
                    continue
                mine = by_name.get(name)
                if mine is None:
                    diffs.append(f"v3 không tạo báo cáo {name!r}")
                    continue
                v2_blob = src.get_object(Bucket=src_cfg.bucket, Key=v2_path)["Body"].read()
                # The download route answers 302 → a presigned URL; the bytes are the
                # object at the artifact's path in the v3 store, so read them there.
                v3_blob = dst.get_object(Bucket=settings.s3_bucket, Key=mine["path"])["Body"].read()
                compared += 1
                diff = _compare(v2_blob, v3_blob, name)
                if diff:
                    diffs.append(f"{name}: {diff}")
            if diffs:
                raise RuntimeError("; ".join(diffs))
            line["result"], line["detail"] = "PASS", f"{compared} báo cáo khớp v2"
        except Exception as exc:  # noqa: BLE001 — every case must be reported
            line["result"], line["detail"] = "FAIL", str(exc)[:400]
            if v2_status == "succeeded":
                gate_ok = False
        results.append(line)
        print(f"[{line['result']}] {wf} (v2 {v2_status}) → v3 {line.get('v3_status', '-')}: {line['detail']}", flush=True)
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    (out / f"parity-{int(time.time())}.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print("GATE", "PASS" if gate_ok else "FAIL")
    return 0 if gate_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
