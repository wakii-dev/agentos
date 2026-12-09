"""Config homes used by lint-guardrails and the Python SoT checks."""

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_CONFIG_HOMES = frozenset((_REPO_ROOT / "scripts/config-homes.txt").read_text(
    encoding="utf-8"
).splitlines())


def is_config_home(path: Path) -> bool:
    return path.relative_to(_REPO_ROOT).as_posix() in _CONFIG_HOMES
