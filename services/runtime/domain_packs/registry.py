"""Domain-pack file registry (spec §Design — load_pack_files / iter_packs).

Reads every ``*.json`` in the pack directory (default ``infra/domain_packs`` at
the repo root), parses + validates each into a ``DomainPack``. A bad / malformed
file is LOGGED and SKIPPED — it never raises, so one broken pack can never break
the others (or boot).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from .schema import DomainPack, DomainPackError, parse

logger = logging.getLogger("agentops.domain_packs")

# Repo root: services/runtime/domain_packs/registry.py → up 3 → repo root.
_REPO_ROOT = Path(__file__).resolve().parents[3]
# Built-in packs ship INSIDE the package (next to this file) so they are always
# present in the deployed image (the Dockerfile copies ``services/`` only, not
# ``infra/``). This is the default load location.
_BUILTIN_DIR = Path(__file__).resolve().parent / "builtin"


def _resolve_dir(dir: str | Path) -> Path:
    """Resolve a pack dir: an absolute path is used as-is; a relative path is taken
    relative to the repo root (so ``"infra/domain_packs"`` works from anywhere)."""
    p = Path(dir)
    return p if p.is_absolute() else (_REPO_ROOT / p)


def load_pack_files(dir: str | Path | None = None) -> list[DomainPack]:
    """Load + validate every ``*.json`` pack in ``dir`` (default: the bundled
    built-in dir that ships in the image).

    A file that fails to read / parse / validate is logged and skipped (never
    raises). Returns the successfully-loaded packs, sorted by slug for a stable
    apply order."""
    base = _BUILTIN_DIR if dir is None else _resolve_dir(dir)
    if not base.is_dir():
        logger.info("domain-pack dir not found, no packs to load: %s", base)
        return []
    packs: list[DomainPack] = []
    for path in sorted(base.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.error("domain-pack file unreadable/invalid JSON, skipping %s: %s",
                         path.name, exc)
            continue
        try:
            packs.append(parse(raw))
        except DomainPackError as exc:
            logger.error("domain-pack descriptor invalid, skipping %s: %s",
                         path.name, exc)
            continue
        except Exception as exc:  # noqa: BLE001 - a bad file must never crash boot
            logger.error("domain-pack failed to load, skipping %s: %s",
                         path.name, exc)
            continue
    return sorted(packs, key=lambda p: p.slug)


def iter_packs(dir: str | Path | None = None):
    """Iterate the loaded packs (thin generator over ``load_pack_files``)."""
    yield from load_pack_files(dir)


def load_all_packs(external_dir: str | Path | None = None) -> list[DomainPack]:
    """Built-in packs (always, in-image) + an optional external dir (ops-mounted
    ConfigMap of ``*.json``). Deduplicated by slug — a built-in wins over an
    external pack of the same slug. Stable order by slug."""
    by_slug: dict[str, DomainPack] = {}
    for pack in load_pack_files(None):  # built-in
        by_slug[pack.slug] = pack
    if external_dir:
        for pack in load_pack_files(external_dir):
            by_slug.setdefault(pack.slug, pack)  # built-in precedence
    return sorted(by_slug.values(), key=lambda p: p.slug)
