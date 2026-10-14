"""Generate sample CQT + BI fixtures for the MVP demo.

Outputs to sample_data/ at the repo root.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.tests.fixtures.generate_mock_data import generate_mock_data  # noqa: E402


if __name__ == "__main__":
    out = ROOT / "sample_data"
    out.mkdir(parents=True, exist_ok=True)
    files = generate_mock_data(output_dir=str(out))
    for k, v in files.items():
        print(f"  {k}: {v}")
