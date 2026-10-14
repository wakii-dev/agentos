"""Generate the committed FE expression-language artifact from the runtime SoT."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.runtime.specs.expr_engine import EXPRESSION_LANGUAGE_ARTIFACT  # noqa: E402


TARGET = ROOT / "services" / "ui" / "src" / "generated" / "exprVocabulary.json"


def main() -> None:
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(
        json.dumps(EXPRESSION_LANGUAGE_ARTIFACT, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
