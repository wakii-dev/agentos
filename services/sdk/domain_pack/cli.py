"""Domain Pack SDK — CLI.

Commands:
  agentos-pack scaffold <name> --vertical=<v>
  agentos-pack validate <path>
  agentos-pack submit-for-review <path> [--api-url=<url>] [--token=<jwt>]

Standalone offline tool: stdlib + filesystem only (no third-party deps).
``scaffold`` / ``validate`` never touch the network. ``submit-for-review``
validates offline first, then POSTs the manifest to the AgentOS review endpoint
using ``urllib.request`` (the env var ``AGENTOS_API_URL`` is the API base URL,
mirrored by ``Settings.api_url`` on the API side; auth via ``--token`` or
``AGENTOS_TOKEN``). It fails loud on a network / 4xx / 5xx error — it never
prints a fake success.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from .core import DomainPack
from .validators import validate_pack

# API base URL for ``submit-for-review`` (R-D2). Declared in the API service's
# ``Settings.api_url`` too; this offline CLI reads the env directly to stay
# dependency-free (importing the API config would pull FastAPI/pydantic in).
_DEFAULT_API_URL = "http://localhost:8000"
_REVIEW_PATH = "/domain-packs/review"


def scaffold(name: str, vertical: str, output_dir: str = ".") -> Path:
    """Create a stub domain pack directory."""
    pack_dir = Path(output_dir) / name
    pack_dir.mkdir(parents=True, exist_ok=True)

    pack = DomainPack(
        name=name,
        version="0.1.0",
        vertical=vertical,
        description=f"{name} domain pack",
        redactor={"patterns": [], "entity_types": ["PII"]},
        templates=[{"nodes": [], "edges": []}],
        detectors=[],
        transformers=[],
        reports=[],
        rbac_roles=[f"{name}_viewer", f"{name}_editor", f"{name}_admin"],
        metadata={"author": "auto-scaffold", "vertical": vertical},
    )

    manifest = pack_dir / "pack.json"
    manifest.write_text(json.dumps(pack.to_dict(), indent=2, ensure_ascii=False))

    # Create stub files
    (pack_dir / "__init__.py").write_text(f'"""Domain pack: {name}."""\n')
    (pack_dir / "detectors.py").write_text(f'"""Detectors for {name}."""\n')
    (pack_dir / "transformers.py").write_text(f'"""Transformers for {name}."""\n')
    (pack_dir / "reports.py").write_text(f'"""Reports for {name}."""\n')

    return pack_dir


def validate(path: str) -> list[str]:
    """Validate a domain pack at the given path."""
    pack_path = Path(path)
    manifest = pack_path / "pack.json" if pack_path.is_dir() else pack_path
    if not manifest.exists():
        return [f"pack.json not found at {manifest}"]

    data = json.loads(manifest.read_text())
    pack = DomainPack.from_dict(data)
    errors = validate_pack(pack)
    return [f"{e.field}: {e.message}" for e in errors]


def _load_manifest(path: str) -> dict:
    """Read the pack manifest dict from a pack dir or a pack.json path."""
    pack_path = Path(path)
    manifest = pack_path / "pack.json" if pack_path.is_dir() else pack_path
    return json.loads(manifest.read_text())


def submit_for_review(path: str, *, api_url: str, token: str) -> str:
    """POST a validated pack manifest to the review endpoint; return the server
    review id. Raises ``RuntimeError`` on a network / non-2xx response (the caller
    turns this into a non-zero exit + clear message — never a fake success)."""
    manifest = _load_manifest(path)
    pack_name = str(manifest.get("name") or Path(path).name)
    payload = json.dumps({"pack_name": pack_name, "pack_manifest": manifest}).encode("utf-8")

    url = api_url.rstrip("/") + _REVIEW_PATH
    req = urllib.request.Request(url, data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8")
        except Exception:
            detail = ""
        raise RuntimeError(f"review endpoint returned HTTP {exc.code}: {detail or exc.reason}")
    except urllib.error.URLError as exc:
        raise RuntimeError(f"could not reach review endpoint at {url}: {exc.reason}")

    review_id = body.get("id")
    if not review_id:
        raise RuntimeError(f"review endpoint returned no review id: {body}")
    return str(review_id)


def main() -> None:
    parser = argparse.ArgumentParser(prog="agentos-pack")
    sub = parser.add_subparsers(dest="command")

    sc = sub.add_parser("scaffold")
    sc.add_argument("name")
    sc.add_argument("--vertical", default="general")
    sc.add_argument("--output-dir", default=".")

    val = sub.add_parser("validate")
    val.add_argument("path")

    sfr = sub.add_parser("submit-for-review")
    sfr.add_argument("path")
    sfr.add_argument("--api-url", default=None,
                     help="API base URL (default: $AGENTOS_API_URL or http://localhost:8000)")
    sfr.add_argument("--token", default=None,
                     help="Bearer token (default: $AGENTOS_TOKEN)")

    args = parser.parse_args()

    if args.command == "scaffold":
        out = scaffold(args.name, args.vertical, args.output_dir)
        print(f"✅ Scaffolded domain pack at: {out}")
    elif args.command == "validate":
        errors = validate(args.path)
        if errors:
            print("❌ Validation errors:")
            for e in errors:
                print(f"  - {e}")
            sys.exit(1)
        else:
            print("✅ Pack is valid")
    elif args.command == "submit-for-review":
        errors = validate(args.path)
        if errors:
            print("❌ Cannot submit — fix validation errors first:")
            for e in errors:
                print(f"  - {e}")
            sys.exit(1)
        api_url = args.api_url or os.environ.get("AGENTOS_API_URL") or _DEFAULT_API_URL  # guardrail-ignore: standalone operator CLI, runs outside the app (no Settings import) — TD-0366
        token = args.token or os.environ.get("AGENTOS_TOKEN", "")  # guardrail-ignore: standalone operator CLI, runs outside the app (no Settings import) — TD-0366
        try:
            review_id = submit_for_review(args.path, api_url=api_url, token=token)
        except RuntimeError as exc:
            print(f"❌ Submit failed: {exc}")
            sys.exit(1)
        print(f"✅ Pack submitted for review (id: {review_id})")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
