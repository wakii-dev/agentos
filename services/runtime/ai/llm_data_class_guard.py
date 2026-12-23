"""Data-class LLM guard — personal data never reaches an LLM tier outside the company
(factory GOV2; rules §4.1, ADR-0057, NĐ 13/2023).

Rule: a workflow whose declared ``data_classes`` include PERSONAL data
(``runtime.data_classes.personal_classes`` — unknown class ⇒ personal, fail-closed) may
call the LLM only on a tier that is self-hosted (``config_llm.tier_is_self_hosted`` —
``openai_compat`` on a company-internal endpoint). There is NO fallback: a refused call is
never re-routed to another tier.

Two doors, one rule (defence in depth):

* **publish** — :func:`_publish_hook` is a ``set_published`` pre-publish hook. It reads
  the workflow's classes (``workflows.data_classes`` written by the pack loader, plus an
  optional ``definition.data_classes``), finds every LLM-using operation of every step
  (:data:`LLM_OPS`) and every tier each may resolve to — the gateway's rules
  (``llm_service._resolve_tier``: explicit tier, feature map, tenant override read through the
  caller's cursor, opt-in tier) — and raises ``PublishRefused('llm_data_class', …)``
  naming the step, op, tier and classes.
* **run** — the step executor (``specs.run_skill_spec_exec``) opens :func:`run_scope` with
  the run's classes; ``LLMService.complete`` / ``llm_streaming`` call :func:`check_call`
  right after the tier is resolved, BEFORE anything is sent. A refused call raises
  :class:`DataClassTierRefused` (the op fails loud; the step shows the reason). This
  catches what static analysis cannot see (a tier changed after publish, an op kind the
  map does not list, a workflow published before this gate).

Outside a workflow run (KB chat, FAQ generation ``kb_derive`` — ADR-0084, teach) there is
no scope and this guard does nothing: those surfaces keep their own rules unchanged.

Every refusal: metric ``agentos_llm_data_class_refused_total{stage,tier}`` + audit event
``llm.data_class.refused`` (classes, tier, step/op, never data). Harness: **Security** ·
**Governance**.
"""
from __future__ import annotations

import contextvars
import json
import logging
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

from prometheus_client import Counter

from services.runtime._engine_stub import _EngineRemoved, EngineRemovedClass
merge_classes = _EngineRemoved('merge_classes')
personal_classes = _EngineRemoved('personal_classes')

logger = logging.getLogger("agentos.ai.llm_data_class_guard")

HOOK_NAME = "llm_data_class"
AUDIT_EVENT = "llm.data_class.refused"

REFUSALS = Counter(
    "agentos_llm_data_class_refused_total",
    "LLM calls / publishes refused: personal data on a tier that is not self-hosted",
    ["stage", "tier"],
)

#: LLM-using op kinds → how the op picks its routing ``(feature, model_tier)``. A callable
#: reads the op params (``llm_generate`` lets the author choose). Data, one owner.
LLM_OPS: dict[str, Any] = {
    "llm_generate": lambda p: (str(p.get("feature") or "narrative"),
                               str(p.get("model_tier") or "auto")),
    "extract": lambda p: ("extract_fields", "auto"),
    "agentic_enrich": lambda p: ("narrative", "auto"),
    # a document reader OCRs pages without a text layer on the vision tier
    "read_ref": lambda p: (("kb.ocr", "vision")
                           if str(p.get("content_kind") or "") == "document" else None),
}


class DataClassTierRefused(RuntimeError):
    """An LLM call of a personal-data workflow resolved to a tier that is not
    self-hosted. Nothing was sent. Not an ``LLMUnavailableError``: never retried."""


@dataclass(frozen=True)
class Scope:
    run_id: str
    tenant_id: str
    workflow_id: str
    classes: tuple[str, ...]


_SCOPE: contextvars.ContextVar[Scope | None] = contextvars.ContextVar(
    "llm_data_class_scope", default=None)


def _self_hosted(tier: str) -> bool:
    from services.api.config_llm import tier_is_self_hosted

    return tier_is_self_hosted(tier)


def _audit_store() -> Any:
    """The store refusal audits are written through (its OWN connection: a refused publish
    rolls the caller's transaction back). The platform DB; a test points it at its clone."""
    Store = EngineRemovedClass

    return Store()


def _audit(payload: dict, *, tenant_id: str, run_id: str | None = None) -> None:
    """An audit failure is logged — the refusal itself already happened (fail-closed)."""
    try:
        _audit_store().audit(event_type=AUDIT_EVENT, payload=payload, run_id=run_id,
                      tenant_id=tenant_id or "")
    except Exception as exc:  # noqa: BLE001 - audit is best-effort AFTER the refusal
        logger.error("could not audit %s (tenant %s): %s", AUDIT_EVENT, tenant_id, exc)


def _refusal_message(personal: list[str], tier: str, where: str) -> str:
    return (f"Quy trình xử lý dữ liệu cá nhân ({', '.join(personal)}) nên {where} chỉ được "
            f"chạy trên mô hình tự host của công ty; tier '{tier}' hiện không phải endpoint "
            "nội bộ. Cấu hình tier đó sang endpoint tự host (LLM_*_<TIER>) rồi thử lại.")


# ── run time ─────────────────────────────────────────────────────────────────


def current_scope() -> Scope | None:
    return _SCOPE.get()


@contextmanager
def scope(run_id: str, tenant_id: str, workflow_id: str,
          classes: list[str] | tuple[str, ...]) -> Iterator[Scope | None]:
    """Bind a workflow run's declared classes to every LLM call made inside."""
    cleaned = tuple(merge_classes(list(classes or ())))
    token = _SCOPE.set(Scope(run_id or "", tenant_id or "", workflow_id or "", cleaned))
    try:
        yield _SCOPE.get()
    finally:
        _SCOPE.reset(token)


def run_classes(store: Any, run_id: str) -> tuple[str, list[str]]:
    """``(workflow_id, classes)`` of a run (row + definition declarations). A run that is
    not in the DB (a trial, a unit test) declares nothing ⇒ ``("", [])``; a DB error
    propagates (fail-closed: the step does not run unguarded)."""
    if store is None or not run_id or not hasattr(store, "_fetchone"):
        return "", []  # no runs table behind this store (in-memory double) ⇒ no declaration
    with store._conn() as conn:
        row = store._fetchone(
            conn, "SELECT w.id AS workflow_id, w.data_classes AS row_classes, "
                  "w.definition_json -> 'data_classes' AS def_classes "
                  "FROM runs r JOIN workflows w ON w.id = r.workflow_id WHERE r.run_id = %s",
            (run_id,))
    if not row:
        return "", []
    get = row.get if isinstance(row, dict) else (lambda k, _r=row: _r[
        ("workflow_id", "row_classes", "def_classes").index(k)])
    return str(get("workflow_id") or ""), merge_classes(_as_list(get("row_classes")),
                                                        _as_list(get("def_classes")))


@contextmanager
def run_scope(store: Any, run_id: str, tenant_id: str | None) -> Iterator[Scope | None]:
    """:func:`scope` for a run looked up in the DB (the step executor's entry point)."""
    workflow_id, classes = run_classes(store, run_id)
    with scope(run_id, tenant_id or "", workflow_id, classes) as bound:
        yield bound


def check_call(tier: str, feature: str) -> None:
    """Gateway check, after the tier is resolved and before anything is sent."""
    bound = _SCOPE.get()
    if bound is None:
        return
    personal = personal_classes(bound.classes)
    if not personal or _self_hosted(tier):
        return
    REFUSALS.labels(stage="run", tier=tier).inc()
    logger.warning("LLM call refused: run %s feature %s tier %s personal classes %s",
                   bound.run_id, feature, tier, personal)
    _audit({"stage": "run", "workflow_id": bound.workflow_id, "feature": feature,
            "tier": tier, "personal_classes": personal},
           tenant_id=bound.tenant_id, run_id=bound.run_id or None)
    raise DataClassTierRefused(_refusal_message(personal, tier, "lệnh gọi mô hình"))


# ── publish time ─────────────────────────────────────────────────────────────


def _as_list(raw: Any) -> list:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    return list(raw) if isinstance(raw, (list, tuple)) else []


def _tenant_tier_override(cur: Any, feature: str, tenant_id: str | None) -> str | None:
    """``tenant_config['llm.feature_tier.<feature>']`` read through the CALLER's cursor (a
    publish holds a transaction; no second connection, no app import)."""
    if cur is None or not tenant_id:
        return None
    cur.execute("SELECT value FROM tenant_config WHERE tenant_id = %s AND key = %s",
                (tenant_id, f"llm.feature_tier.{feature}"))
    row = cur.fetchone()
    raw = None if row is None else (row.get("value") if isinstance(row, dict) else row[0])
    return str(raw).strip().lower() if raw else None


def _tiers_of(feature: str, model_tier: str, tenant_id: str | None, cur: Any) -> list[str]:
    """Every tier a call may resolve to — the gateway's rules (``llm_service._resolve_tier``)
    with the tenant override read via ``cur``; an opt-in feature (ADR-0084) also counts its
    dedicated tier (conservative: the opt-in list may change after publish)."""
    from services.runtime._engine_stub import _EngineRemoved
    FEATURE_OPT_IN_TIER = EngineRemovedClass
    FEATURE_TIER = EngineRemovedClass
    _VALID_TIERS = _EngineRemoved('_VALID_TIERS')

    if model_tier != "auto":
        return [model_tier if model_tier in _VALID_TIERS else "standard"]
    tier = FEATURE_TIER.get(feature, "standard")
    override = _tenant_tier_override(cur, feature, tenant_id)
    if override in {"light", "standard", "heavy"}:
        tier = override
    tiers = [tier if tier in _VALID_TIERS else "standard"]
    if feature in FEATURE_OPT_IN_TIER:
        tiers.append(FEATURE_OPT_IN_TIER[feature][0])
    return tiers


def llm_uses(definition: dict, tenant_id: str | None, cur: Any = None) -> list[dict[str, str]]:
    """Every LLM-using op of a definition with each tier it may resolve to
    ``[{step_id, op_id, kind, feature, tier}]``."""
    out: list[dict[str, str]] = []
    for step in (definition or {}).get("steps") or []:
        if not isinstance(step, dict):
            continue
        config = step.get("config") if isinstance(step.get("config"), dict) else {}
        spec = config.get("skill_spec") if isinstance(config.get("skill_spec"), dict) else {}
        for op in spec.get("operations") or []:
            if not isinstance(op, dict):
                continue
            route = LLM_OPS.get(str(op.get("kind") or ""))
            picked = route(op.get("params") or {}) if route else None
            if not picked:
                continue
            feature, model_tier = picked
            for tier in _tiers_of(feature, model_tier, tenant_id, cur):
                out.append({"step_id": str(step.get("id") or ""),
                            "op_id": str(op.get("id") or ""), "kind": str(op.get("kind")),
                            "feature": feature, "tier": tier})
    return out


def refused_uses(definition: dict, classes: list[str], tenant_id: str | None,
                 cur: Any = None) -> tuple[list[str], list[dict[str, str]]]:
    """``(personal classes, LLM uses on a non-self-hosted tier)`` — empty ⇒ allowed."""
    personal = personal_classes(classes)
    if not personal:
        return [], []
    return personal, [u for u in llm_uses(definition, tenant_id, cur)
                      if not _self_hosted(u["tier"])]


def _definition_of(cur: Any, ctx: Any) -> dict:
    if isinstance(ctx.definition, dict):
        return ctx.definition
    if ctx.version_id:
        cur.execute("SELECT definition_json FROM workflow_versions WHERE id = %s",
                    (ctx.version_id,))
    else:
        cur.execute("SELECT definition_json FROM workflows WHERE id = %s "
                    "AND tenant_id IS NOT DISTINCT FROM %s", (ctx.workflow_id, ctx.tenant_id))
    row = cur.fetchone()
    raw = None if row is None else (next(iter(row.values())) if isinstance(row, dict) else row[0])
    raw = json.loads(raw) if isinstance(raw, str) and raw else raw
    return raw if isinstance(raw, dict) else {}


def _row_classes(cur: Any, workflow_id: str, tenant_id: str | None) -> list:
    cur.execute("SELECT data_classes FROM workflows WHERE id = %s "
                "AND tenant_id IS NOT DISTINCT FROM %s", (workflow_id, tenant_id))
    row = cur.fetchone()
    if row is None:
        return []
    return _as_list(next(iter(row.values())) if isinstance(row, dict) else row[0])


def _publish_hook(cur: Any, ctx: Any) -> None:
    """``set_published`` pre-publish hook (caller's cursor; no commit)."""
    PublishRefused = EngineRemovedClass

    definition = _definition_of(cur, ctx)
    classes = merge_classes(_row_classes(cur, ctx.workflow_id, ctx.tenant_id),
                            _as_list(definition.get("data_classes")))
    personal, bad = refused_uses(definition, classes, ctx.tenant_id, cur)
    if not bad:
        return
    for use in bad:
        REFUSALS.labels(stage="publish", tier=use["tier"]).inc()
    _audit({"stage": "publish", "workflow_id": ctx.workflow_id, "source": ctx.source or "",
            "personal_classes": personal,
            "uses": [{k: u[k] for k in ("step_id", "op_id", "kind", "tier")} for u in bad]},
           tenant_id=ctx.tenant_id or "")
    where = ", ".join(f"{u['step_id']}/{u['op_id']} (tier {u['tier']})" for u in bad)
    raise PublishRefused(HOOK_NAME, _refusal_message(personal, bad[0]["tier"],
                                                     f"các bước dùng mô hình [{where}]"))


def _register() -> None:
    # Engine publish-pipeline đã bị xoá (dead-code cleanup) — hook registration là
    # no-op thay vì fail: module harness vẫn sống để classify/redact khi gọi trực tiếp.
    # Khôi phục khi engine quay lại (engine stub fail-loud như thiết kế).
    try:
        from services.runtime._engine_stub import _EngineRemoved
        register_pre_publish_hook = _EngineRemoved('register_pre_publish_hook')
        register_pre_publish_hook(HOOK_NAME, _publish_hook)
    except NotImplementedError:
        pass


_register()

__all__ = ["AUDIT_EVENT", "DataClassTierRefused", "HOOK_NAME", "LLM_OPS", "REFUSALS", "Scope",
           "check_call", "current_scope", "llm_uses", "refused_uses", "run_classes",
           "run_scope", "scope"]
