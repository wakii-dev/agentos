"""scripts/deploy/lib/converge_patch.py — the JSON patches deploy-prod.sh step 2 sends (#2723).

The wiring into ``deploy-prod.sh --apply`` is in ``test_deploy_prod_plan.py``.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[2] / "scripts" / "deploy"


def test_converge_patch_covers_every_content_field_of_every_object(tmp_path: Path) -> None:
    src = tmp_path / "r.json"
    src.write_text(json.dumps({"kind": "List", "items": [
        {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "c"},
         "data": {"K": "v"}, "binaryData": {"B": "eA=="}},
        {"apiVersion": "external-secrets.io/v1", "kind": "ExternalSecret",
         "metadata": {"name": "s"}, "spec": {"data": []}, "status": {"x": 1}}]}))
    helper = [sys.executable, "-I", str(DEPLOY / "lib/converge_patch.py")]
    res = subprocess.run([*helper, str(src), str(tmp_path)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    rows = [line.split("\t") for line in res.stdout.splitlines()]
    assert [r[:2] for r in rows] == [["ConfigMap", "c"], ["ExternalSecret.external-secrets.io", "s"]]
    assert json.loads(Path(rows[0][2]).read_text()) == [
        {"op": "add", "path": "/binaryData", "value": {"B": "eA=="}},
        {"op": "add", "path": "/data", "value": {"K": "v"}}]
    assert json.loads(Path(rows[1][2]).read_text()) == [
        {"op": "add", "path": "/spec", "value": {"data": []}}]
    # Fail loud, write nothing: an object with nothing to converge, or one without a name.
    for bad in ({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "c"}},
                {"apiVersion": "v1", "kind": "ConfigMap", "data": {}}):
        src.write_text(json.dumps(bad))
        out = tmp_path / "bad"
        out.mkdir(exist_ok=True)
        res = subprocess.run([*helper, str(src), str(out)], capture_output=True, text=True)
        assert res.returncode == 1 and "converge_patch" in res.stderr and not list(out.iterdir())
