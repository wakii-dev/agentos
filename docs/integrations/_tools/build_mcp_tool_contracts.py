#!/usr/bin/env python3
"""Build the per-system MCP tool contract spec for the teams that expose FRT systems on aegis.

ADR-0095: every MCP call from AgentOS to an internal system goes through aegis. The MCP team
asked for a contract precise enough to build each tool once: this document gives, per system
(ordered by the date the onboarding plan needs it) and per tool, the input/output tables, which
workflow step calls it and which output fields later steps read, example request/response,
error cases, idempotency, file behaviour and the acceptance call.

    .venv/bin/python docs/integrations/_tools/build_mcp_tool_contracts.py [--out PATH]

Output (default): ``docs/integrations/mcp-tool-contracts.html`` — self-contained, light/dark,
printable. Everything is derived (``_mcp_contracts_model``): systems/tools/levels from the
catalog via ``build_mcp_requirements.build_model()``, contracts from
``tools/mcp_mock/fixtures/``, usage from the AMS/HR worker packs, dates from
``docs/project/factory-onboarding-plan.html``. Deterministic: same inputs ⇒ same bytes.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for p in (ROOT / "docs" / "specs" / "_tools", HERE, ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import _mcp_contracts_html as view  # noqa: E402
import _mcp_contracts_model as model  # noqa: E402

OUT = ROOT / "docs" / "integrations" / "mcp-tool-contracts.html"


def render() -> tuple[str, dict]:
    m = model.build()
    return view.render(m), m.totals


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    text, totals = render()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(json.dumps(totals, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
