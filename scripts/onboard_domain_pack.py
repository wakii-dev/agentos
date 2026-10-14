#!/usr/bin/env python3
"""Onboard a domain pack: apply its DB SoT half + print the CODE-HALF checklist.

Usage::

    python -m scripts.onboard_domain_pack <slug>
    python -m scripts.onboard_domain_pack legal --dir infra/domain_packs

What it does
------------
1. Loads + validates the pack file ``infra/domain_packs/<slug>.json``.
2. Applies it (``apply_pack``) — idempotent + seed-only. This is the ONLY DB
   side effect; re-running is a no-op.
3. Prints the apply summary.
4. Prints the CODE-HALF CHECKLIST for any pack role NOT yet in
   ``auth.VALID_ROLES``: the exact ``VALID_ROLES`` lines, the realm role + group
   JSON to add to BOTH Keycloak realm files, and the ``domain_detected`` enum
   entry. Onboarding a FUTURE pack = drop a JSON + run this script + paste the
   printed snippets.

This script is import-safe (the ``main``/``onboard`` functions can be imported and
called) and has no DB side effects beyond ``apply_pack``.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any


def _find_pack(slug: str, dir: str | None):
    """Return the DomainPack for ``slug`` — searches the bundled built-in packs
    plus the optional external ``dir`` (built-in wins on slug collision)."""
    from services.runtime.domain_packs.registry import load_all_packs

    for pack in load_all_packs(external_dir=dir):
        if pack.slug == slug:
            return pack
    return None


def _code_half_checklist(pack) -> list[str]:
    """Build the code-half checklist lines for any pack role not yet in code.

    Returns the printable lines (empty list when every role is already in code)."""
    from services.api.auth import VALID_ROLES

    missing = [r for r in pack.roles if r not in VALID_ROLES]
    lines: list[str] = []
    if not missing:
        lines.append("CODE HALF: all pack roles already present in VALID_ROLES — "
                     "no code changes needed.")
        return lines

    lines.append("=" * 70)
    lines.append("CODE-HALF CHECKLIST — apply these by hand, then redeploy the API")
    lines.append("(the loader DROPS any role not in VALID_ROLES, so RBAC grants for "
                 "the roles below are SKIPPED until you do this).")
    lines.append("=" * 70)

    lines.append("")
    lines.append("1) services/api/auth.py — add to VALID_ROLES:")
    for r in missing:
        lines.append(f'        "{r}",')

    lines.append("")
    lines.append("2) infra/keycloak/realm-export.json AND "
                 "infra/keycloak/agentops-realm.template.json")
    lines.append("   roles.realm[] — add:")
    for r in missing:
        lines.append(f'      {{"name": "{r}"}},')
    lines.append("   groups[] — add (group name == role grants it):")
    for r in missing:
        lines.append(f'    {{"name": "{r}", "realmRoles": ["{r}"]}},')

    lines.append("")
    lines.append("3) services/runtime/ai/job_analyzer.py — domain_detected enum:")
    lines.append(f'   add "{pack.vertical}" to the ANALYSIS_TOOL_SCHEMA '
                 '"domain_detected" enum list.')

    lines.append("")
    lines.append("4) Re-run this script after the code-half is deployed so the "
                 "RBAC grants for the new roles are applied to the matrix.")
    return lines


def onboard(slug: str, dir: str | None = None) -> dict[str, Any]:
    """Apply the pack ``slug`` and return ``{"summary": ..., "checklist": [...]}``.

    Raises ``SystemExit`` (via the caller) when the pack is not found; here it
    raises ``KeyError`` so callers/tests can handle it programmatically."""
    pack = _find_pack(slug, dir)
    if pack is None:
        raise KeyError(slug)
    from services.runtime.domain_packs.loader import apply_pack

    summary = apply_pack(pack)
    checklist = _code_half_checklist(pack)
    return {"summary": summary, "checklist": checklist}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="onboard_domain_pack",
        description="Apply a domain pack + print its code-half checklist.")
    parser.add_argument("slug", help="pack slug (built-in or in --dir)")
    parser.add_argument("--dir", default=None,
                        help="optional external pack dir (built-ins always searched)")
    args = parser.parse_args(argv)

    try:
        result = onboard(args.slug, args.dir)
    except KeyError:
        print(f"ERROR: domain pack {args.slug!r} not found in {args.dir!r} "
              "(is the JSON present and valid?)", file=sys.stderr)
        return 2

    print(f"Applied domain pack {args.slug!r}:")
    print(json.dumps(result["summary"], indent=2, ensure_ascii=False))
    print()
    for line in result["checklist"]:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
