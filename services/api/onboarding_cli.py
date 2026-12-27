"""D1-P2 (tk_37e0947a30) thành phần 7 — CLI Onboarding pipeline: cấp client_id
(org) + project_id (repo mapping) + retention policy ghi org_settings; snippet
wakii.yaml in ra cho operator dán. Idempotent theo org name."""
from __future__ import annotations

import json
import time
import uuid
from typing import Any

from services.api.orgs import _exec, _rows


def provision_client(org_name: str, repo: str, *,
                     retention_days: int = 180, archive_dir: str = "") -> dict[str, Any]:
    """Cấp client_id (org mới) + project_id (repo mapping) + retention.
    Idempotent: org trùng name → trả org hiện có (không nhân bản)."""
    existing = _rows("SELECT id FROM organizations WHERE name=%s LIMIT 1", (org_name,))
    if existing:
        org_id = existing[0]["id"]
    else:
        org_id = f"org_{uuid.uuid4().hex[:12]}"
        _exec("INSERT INTO organizations (id, name, created_at) VALUES (%s,%s,%s)",
              (org_id, org_name, int(time.time() * 1000)))
    repo_row = _rows("SELECT id FROM repos WHERE name=%s LIMIT 1", (repo,))
    if not repo_row:
        _exec("INSERT INTO repos (id, name, url) VALUES (%s,%s,'')",
              (f"repo_{uuid.uuid4().hex[:8]}", repo))
    _exec("INSERT INTO org_settings (org_id, retention, updated_at) "
          "VALUES (%s,%s,%s) ON CONFLICT (org_id) DO NOTHING",
          (org_id, json.dumps({"task_days": retention_days, "archive_dir": archive_dir}),
           int(time.time() * 1000)))
    return {"clientId": org_id, "orgName": org_name, "projectRepo": repo,
            "retention": {"task_days": retention_days, "archive_dir": archive_dir}}


def wakii_yaml_snippet(client_id: str, repo: str, retention_days: int) -> str:
    return (f"# D1-P2 onboarding — client {client_id}\n"
            f"clients:\n  - id: {client_id}\n    repo: {repo}\n"
            f"    retention:\n      task_days: {retention_days}\n")


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser("onboarding-cli")
    ap.add_argument("--org-name", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--retention-days", type=int, default=180)
    a = ap.parse_args()
    print(json.dumps(provision_client(a.org_name, a.repo,
                                  retention_days=a.retention_days), ensure_ascii=False))
    print(wakii_yaml_snippet(a.org_name, a.repo, a.retention_days))
