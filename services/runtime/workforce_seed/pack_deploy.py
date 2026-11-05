"""``${deploy.<name>}`` — install-time facts about the DEPLOYMENT a pack is installed in.

GitLab #1852: a pack step that must differ between the CI and the production AgentOS
(e.g. which log retention row of a registry table applies) references the deployment as
DATA — ``${deploy.env}`` — instead of fixing a value per pack copy. ``${tenant.<name>}``
(``pack_v2.tenant_params``) varies per TENANT, not per deployment, so it cannot carry this.

* ``env`` = the deployment TIER of ``AGENTOS_ENVIRONMENT`` as classified by the ONE
  vocabulary owner (``services.api.config_environments.classify_environment``):
  ``production`` | ``staging`` | ``ci`` | ``development`` | ``unknown``. The raw variable is
  never used, so ``prod``/``production`` (or ``uat``/``staging``) bind to the same value.
* Bound at install (``loader.seed_worker_pack``), in workflow ``definition`` + ``triggers``
  only — the same scope as ``${tenant.*}``; it never reaches the run DSL.
* Fail loud: an unknown ``${deploy.<name>}`` is refused at load. A deployment whose
  environment classifies as ``unknown`` (a typo, a new tier) binds ``unknown`` — it is NOT
  refused at install (that would stop every pack of the deployment): the PACK's data decides
  (a registry with no ``unknown`` row ⇒ the workflow concludes fail-loud at run time, e.g.
  ams-log-trace ``env_unknown``). Orchestrator decision, stage 2 of #1852.

Pure except :func:`current_deploy_params` (reads the environment via the config owner).
"""
from __future__ import annotations

import copy
import re
from typing import Any

from .pack_v2 import KIND_LIBRARY, PackShapeError, pack_kind, pack_workflows

DEPLOY_REF = re.compile(r"\$\{deploy\.([^}]*)\}")
#: Every ``${deploy.<name>}`` a pack may use.
DEPLOY_PARAM_NAMES: tuple[str, ...] = ("env",)


def deploy_params(environment: str | None) -> dict[str, str]:
    """``{name: value}`` for a deployment whose ``AGENTOS_ENVIRONMENT`` is ``environment``
    (pure). An unrecognised value binds the tier ``unknown`` (never guessed as another tier)."""
    from services.api.config_environments import classify_environment

    return {"env": classify_environment(environment or "")}


def current_deploy_params() -> dict[str, str]:
    """:func:`deploy_params` of THIS process (``config_infra.get_deploy_environment``)."""
    from services.api.config_infra import get_deploy_environment

    return deploy_params(get_deploy_environment())


def _refs(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(_refs(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(_refs(v) for v in value)) if value else set()
    return set(DEPLOY_REF.findall(value)) if isinstance(value, str) else set()


def _scope(wf: dict) -> dict:
    return {"triggers": wf.get("triggers"), "definition": wf.get("definition")}


def check_deploy_refs(pack: dict) -> None:
    """Load-time: every ``${deploy.<name>}`` in a workflow names a known parameter."""
    for wf in pack_workflows(pack):
        unknown = sorted(_refs(_scope(wf)) - set(DEPLOY_PARAM_NAMES))
        if unknown:
            raise PackShapeError(f"workflow {wf.get('id')!r}: unknown deployment parameter(s) "
                                 f"{unknown} (known: {list(DEPLOY_PARAM_NAMES)})")


def bind_deploy_params(value: Any, params: dict[str, str], where: str) -> Any:
    """``value`` with every ``${deploy.<name>}`` replaced by ``params[name]`` (pure)."""
    if isinstance(value, dict):
        return {k: bind_deploy_params(v, params, where) for k, v in value.items()}
    if isinstance(value, list):
        return [bind_deploy_params(v, params, where) for v in value]
    if not isinstance(value, str):
        return value

    def _sub(match: re.Match) -> str:
        name = match.group(1)
        if name not in params:
            raise PackShapeError(f"{where}: ${{deploy.{name}}} has no value in this "
                                 "deployment")
        return params[name]

    return DEPLOY_REF.sub(_sub, value)


def deploy_view(pack: dict, params: dict[str, str]) -> dict:
    """The pack with ``${deploy.*}`` bound in every workflow (pure; input not mutated).
    A pack with no reference — or a library pack, which has no workflow (#1864) — is
    returned as is."""
    if pack_kind(pack) == KIND_LIBRARY:
        return pack
    workflows = pack_workflows(pack)
    if not any(_refs(_scope(wf)) for wf in workflows):
        return pack
    view = copy.deepcopy(pack)
    for wf in pack_workflows(view):
        where = f"workflow {wf.get('id')!r}"
        for key in ("definition", "triggers"):
            if wf.get(key):
                wf[key] = bind_deploy_params(wf[key], params, where)
    return view


__all__ = ["DEPLOY_PARAM_NAMES", "DEPLOY_REF", "bind_deploy_params", "check_deploy_refs",
           "current_deploy_params", "deploy_params", "deploy_view"]
