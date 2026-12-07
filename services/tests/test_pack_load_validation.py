"""Every shipped pack passes the param validation pack sync runs at load time (#1967, #1973).

The W1 pack was once REFUSED on CI after merge (an expression used ``.strip``/``.split``,
which the strict vocabulary bans) while every offline test was green — those tests only
evaluated expressions, they never ran the load-time check. This test runs exactly that
check — ``skill_library.apply_params`` on every library-backed step of every pack — and
also fails when a step names a library skill version no library pack ships (the other way
a pack sync stops: a bumped skill whose callers were not bumped). No database needed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"


def _library() -> dict[tuple[str, str], dict]:
    lib: dict[tuple[str, str], dict] = {}
    for f in sorted(PACKS.glob("library-*.json")):
        for sk in json.loads(f.read_text(encoding="utf-8")).get("skills", []):
            lib[(sk["skill_id"], sk["version"])] = sk["spec"]
    return lib


def _packs() -> list[Path]:
    return [f for f in sorted(PACKS.glob("*.json")) if not f.name.startswith("library-")]


@pytest.mark.parametrize("pack", _packs(), ids=lambda p: p.stem)
def test_pack_steps_pass_load_time_param_validation(pack: Path):
    from services.runtime.workforce_seed.pack_v2 import tenant_bound_workflows
    from services.runtime.workforce_seed.skill_library import apply_params

    lib = _library()
    data = json.loads(pack.read_text(encoding="utf-8"))
    problems = []
    for tenant, wf in tenant_bound_workflows(data, data.get("workflows", [])):
        for step in wf.get("definition", wf).get("steps", []):
            ref = step.get("skill_ref")
            if not ref:
                continue
            spec = lib.get((ref["skill_id"], ref["version"]))
            where = f"{wf['id']}/{step['id']}"
            if tenant:
                where = f"{tenant}/{where}"
            if spec is None:
                problems.append(f"{where}: no library ships {ref['skill_id']}@{ref['version']}")
                continue
            try:
                apply_params(spec, step.get("params") or {}, where)
            except Exception as exc:  # noqa: BLE001 - every refusal is listed, not the first
                problems.append(f"{where}: {exc}")
    assert not problems, "\n".join(problems)
