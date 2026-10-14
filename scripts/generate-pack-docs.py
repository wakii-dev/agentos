#!/usr/bin/env python3
"""Generate documentation from domain pack metadata.

Usage: python scripts/generate-pack-docs.py <pack_name>
Output: docs/domain-packs/<pack_name>.md
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

# Ensure project root is in path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def generate_docs(pack_name: str) -> str:
    """Generate markdown docs for a domain pack."""
    pack_dir = Path(f"services/domain/{pack_name}")
    if not pack_dir.exists():
        print(f"Error: pack directory not found: {pack_dir}", file=sys.stderr)
        sys.exit(1)

    # Try to import core module
    lines = [f"# Domain Pack: {pack_name}", ""]
    try:
        mod = importlib.import_module(f"services.domain.{pack_name}.core")
        # Find config class
        for attr_name in dir(mod):
            obj = getattr(mod, attr_name)
            if hasattr(obj, "__dataclass_fields__") and "chain_id" in getattr(obj, "__dataclass_fields__", {}):
                instance = obj()
                lines.append(f"**Chain ID**: `{instance.chain_id}`")
                lines.append(f"**Display Name**: {getattr(instance, 'display_name', pack_name)}")
                lines.append(f"**Domain**: {getattr(instance, 'domain', 'unknown')}")
                lines.append("")
                if hasattr(instance, "get_rules"):
                    lines.append("## Rules")
                    lines.append("")
                    for k, v in instance.get_rules().items():
                        lines.append(f"- **{k}**: `{v}`")
                break
    except ImportError:
        lines.append(f"*Auto-generated from `{pack_dir}`*")

    # List modules
    lines.extend(["", "## Modules", ""])
    for f in sorted(pack_dir.glob("*.py")):
        if f.name == "__init__.py":
            continue
        lines.append(f"- `{f.name}`")

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/generate-pack-docs.py <pack_name>")
        sys.exit(1)

    pack_name = sys.argv[1]
    md = generate_docs(pack_name)

    out_dir = Path("docs/domain-packs")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{pack_name}.md"
    out_path.write_text(md)
    print(f"✅ Generated: {out_path}")


if __name__ == "__main__":
    main()
