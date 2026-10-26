#!/usr/bin/env bash
# Rebuild docs/project/factory-onboarding-plan.{html,xlsx} from the finished packs + the HR/AMS checklist.
set -euo pipefail
T="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$T/../../../.." && pwd)"
python3 "$T/extract.py" "$ROOT" "$T/workflows.json"
python3 "$T/plan.py" > /dev/null
python3 "$T/render.py"
"$ROOT/.venv/bin/python" "$T/xlsx.py"
rm -f "$T/workflows.json" "$T/plan.json"
