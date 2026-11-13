#!/usr/bin/env python3
"""T-20 legacy-name gate (R-2b) — 0 v2 identifiers left in the shipped source.

Called by ``scripts/lint-guardrails.sh`` in both modes (whole-repo for CI, staged for
the pre-commit hook). Kept as a separate file, not inlined in the shell script,
because the token list, the allowlist and the excluded trees must come from the ONE
source of truth — ``contracts/naming-map.json`` — and re-typing them in bash would
fork it (the exact failure the map exists to prevent).

What it checks
--------------
1. **No v2 identifier** (``agent*`` / ``archetype*`` / ``agentops`` family, in snake,
   UPPER and Camel shapes) in ``services/`` + ``apps/`` code & config files.
2. **No SQL rename** in ``services/runtime/migrations*`` — AgentOS v3 creates a fresh
   database with the final names, so a rename statement there means someone
   reintroduced the in-place-upgrade path B-P0-1 closed.

What is allowed (and why each exists)
-------------------------------------
* every ``keep`` token + ``env_carve_out`` + ``metric_carve_out`` from the map
  (``user_agent``, ``AgentCard``, ``agentic_enrich``, ``AGENTOPS_VAULT_KEY``, …);
* every tree in the map's ``exclude_paths``
  (``services/runtime/migrations*`` DDL, ``services/runtime/etl_v2/**`` whose SOURCE
  names are v2 by definition, ``docs/**``). The legacy FE tree was also excluded
  there until TD-0407 deleted it from this repo; the now-inert glob stays in
  ``contracts/naming-map.json`` until that map is pruned (TD-0412).
* vendored / generated / cache trees (``node_modules``, ``.venv``, ``dist``,
  ``__pycache__``, lock files, ``contracts/generated``);
* Markdown — prose, same rationale as the map's ``docs/**`` exclusion;
* any single line carrying ``naming-ignore`` — the escape hatch for a deliberate
  historical reference ("v2 called this ``agent_id``"), which MUST carry a reason on
  the same line. This mirrors the existing ``# guardrail-ignore`` convention.

Usage:  legacy_name_gate.py [--staged file1 file2 ...]
Exit 0 = clean, 1 = findings printed (one per line, ``path:line: [token] text``).
"""
from __future__ import annotations

import fnmatch
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
MAP = ROOT / "contracts" / "naming-map.json"

CODE_EXTS = {
    ".py", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".json", ".yaml", ".yml",
    ".sql", ".sh", ".rs", ".toml", ".html", ".css",
}

# Structural exclusions on top of the map's ``exclude_paths``: third-party or
# machine-generated, so not this repo's naming to fix.
VENDOR_PARTS = (
    "/node_modules/", "/.venv/", "/__pycache__/", "/.pytest_cache/", "/.ruff_cache/",
    "/dist/", "/build/", "/contracts/generated/", "/.mypy_cache/",
)
VENDOR_NAMES = ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "Cargo.lock")

IGNORE_MARKER = "naming-ignore"

# v2 identifier shapes. ``snake`` uses the map's own boundary rule (a non-alnum on
# both sides) so ``agentic``/``agentos``/``user_agent`` cannot match ``agent``.
SNAKE_TOKENS = (
    "agent_type_proposals", "agent_type_proposal", "agent_types", "agent_type",
    "agent_specs", "agent_spec", "agent_recordings", "agent_invocations",
    "agent_invocation", "agent_archetypes", "agent_ids", "agent_id",
    "agents", "agent", "archetypes", "archetype",
    "AGENT_TYPE_PROPOSALS", "AGENT_TYPES", "AGENT_TYPE", "AGENT_SPECS", "AGENT_SPEC",
    "AGENT_SCHEMA", "AGENT_RECORDINGS", "AGENT_INVOCATIONS", "AGENT_IDS", "AGENT_ID",
    "AGENTS", "AGENT", "ARCHETYPES", "ARCHETYPE",
    "agentops", "AGENTOPS", "agentId", "agentName", "agentSpec",
)
CAMEL_TOKENS = ("Agents", "Agent", "Archetypes", "Archetype", "AgentOps")

# Match the SQL CONSTRUCT, not the English word: the migration tree's own docstrings
# explain at length that v3 has "no rename", so a bare \bRENAME\b would flag 17
# lines of prose that exist precisely to document the invariant.
RENAME_SQL = re.compile(r"\bRENAME\s+(?:TO|COLUMN|CONSTRAINT)\b", re.IGNORECASE)
# pathlib's ``**`` matches DIRECTORIES, so the file pattern must be spelled out —
# "migrations/**" alone silently matched nothing and made this check vacuous.
MIGRATION_GLOBS = ("services/runtime/migrations/**/*.py", "services/runtime/migrations/*.py",
                   "services/runtime/migrations/**/*.sql", "services/runtime/migrations/*.sql",
                   "services/runtime/migrations_*.py", "services/runtime/migrate.py")


def _load_map() -> dict:
    return json.loads(MAP.read_text(encoding="utf-8"))


def _keeps(nmap: dict) -> list[str]:
    toks = [k["token"] for k in nmap.get("keep", [])]
    toks += nmap.get("env_carve_out", []) + nmap.get("metric_carve_out", [])
    toks += list(nmap.get("brand_tokens", {}).values())
    return sorted(set(toks), key=len, reverse=True)


def _excluded(rel: str, nmap: dict) -> bool:
    for part in VENDOR_PARTS:
        if part in "/" + rel:
            return True
    if pathlib.Path(rel).name in VENDOR_NAMES:
        return True
    for entry in nmap.get("exclude_paths", []):
        glob = entry["glob"] if isinstance(entry, dict) else entry
        if fnmatch.fnmatch(rel, glob) or fnmatch.fnmatch(rel, glob.rstrip("*") + "*"):
            return True
    return False


def _scanner(keeps: list[str]) -> re.Pattern[str]:
    parts = ["(?P<keep>" + "|".join(re.escape(k) for k in keeps) + ")"]
    parts += ["(?P<snake>(?<![A-Za-z0-9])(?:" +
              "|".join(re.escape(t) for t in SNAKE_TOKENS) + ")(?![A-Za-z0-9]))"]
    parts += ["(?P<camel>(?:" + "|".join(re.escape(t) for t in CAMEL_TOKENS) + "))"]
    return re.compile("|".join(parts))


def _candidate_files(staged: list[str] | None, nmap: dict) -> list[str]:
    if staged is not None:
        rels = staged
    else:
        rels = []
        for root in ("services", "apps"):
            base = ROOT / root
            if not base.exists():
                continue
            for p in base.rglob("*"):
                if p.is_file():
                    rels.append(str(p.relative_to(ROOT)))
    out = []
    for rel in rels:
        if pathlib.Path(rel).suffix not in CODE_EXTS:
            continue
        if not (rel.startswith("services/") or rel.startswith("apps/")):
            continue
        if _excluded(rel, nmap):
            continue
        if (ROOT / rel).is_file():
            out.append(rel)
    return sorted(out)


def check_names(staged: list[str] | None) -> list[str]:
    nmap = _load_map()
    rx = _scanner(_keeps(nmap))
    findings: list[str] = []
    for rel in _candidate_files(staged, nmap):
        try:
            text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if IGNORE_MARKER in line:
                continue
            for m in rx.finditer(line):
                if m.lastgroup == "keep":
                    continue
                findings.append(f"{rel}:{lineno}: [{m.group(0)}] {line.strip()[:120]}")
                break
    return findings


def check_migration_renames() -> list[str]:
    findings: list[str] = []
    targets: list[pathlib.Path] = []
    for glob in MIGRATION_GLOBS:
        targets.extend(ROOT.glob(glob))
    for p in sorted(set(targets)):
        if not p.is_file() or p.suffix not in {".py", ".sql"}:
            continue
        rel = str(p.relative_to(ROOT))
        for lineno, line in enumerate(p.read_text(encoding="utf-8",
                                                  errors="replace").splitlines(), 1):
            if IGNORE_MARKER in line:
                continue
            if RENAME_SQL.search(line):
                findings.append(f"{rel}:{lineno}: [RENAME] {line.strip()[:120]}")
    return findings


def main(argv: list[str]) -> int:
    staged: list[str] | None = None
    if "--staged" in argv:
        rest = argv[argv.index("--staged") + 1:]
        staged = rest or _git_staged()
    names = check_names(staged)
    renames = check_migration_renames() if staged is None else [
        f for f in check_migration_renames()
        if staged and any(f.startswith(s + ":") for s in staged)
    ]
    for f in names + renames:
        print(f)
    return 1 if (names or renames) else 0


def _git_staged() -> list[str]:
    try:
        out = subprocess.run(
            ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
            cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    return [line for line in out.splitlines() if line]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
