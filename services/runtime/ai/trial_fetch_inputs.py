"""Resolve Mode-B trial inputs through the production Fetch boundaries."""
from __future__ import annotations

from typing import Any

from .sample_source_binding import bind_upload_inputs, samples_from_upload_bindings


class TrialFetchInputMissing(ValueError):
    """A real trial cannot resolve a required Fetch-owned user input."""

    def __init__(self, *, skill_id: str, skill_name: str, op_id: str, input_name: str):
        super().__init__(input_name)
        self.skill_id = skill_id
        self.skill_name = skill_name
        self.op_id = op_id
        self.input_name = input_name


def _missing_url_input(spec: dict, inputs: dict[str, Any]) -> TrialFetchInputMissing | None:
    for op in spec.get("operations") or []:
        if not isinstance(op, dict) or op.get("kind") != "fetch":
            continue
        params = op.get("params") or {}
        if params.get("source") != "url":
            continue
        raw_url = str(params.get("url") or "").strip()
        if raw_url.startswith("${") and raw_url.endswith("}"):
            input_name = raw_url[2:-1]
            if inputs.get(input_name):
                continue
            return TrialFetchInputMissing(
                skill_id=str(spec.get("skill_id") or ""),
                skill_name=str(spec.get("name") or spec.get("skill_id") or "skill"),
                op_id=str(op.get("id") or "fetch"), input_name=input_name,
            )
    return None


def _binding_ref(binding: Any) -> str | None:
    if not isinstance(binding, dict):
        return None
    value = binding.get("key") or binding.get("path")
    return str(value) if value else None


def _upload_refs(
    spec: dict, bindings: dict[str, Any], *, allow_single_legacy_fallback: bool,
    slot_by_input: dict[str, str] | None = None,
) -> dict[str, str]:
    declarations = [
        item for item in spec.get("inputs") or []
        if isinstance(item, dict) and item.get("source") == "upload" and item.get("name")
    ]
    out: dict[str, str] = {}
    for item in declarations:
        name = str(item["name"])
        ref = _binding_ref(bindings.get(name))
        if ref is None and slot_by_input:
            # AD-5: the binding is keyed by the Portal's SLOT id (``upload_1``) while the
            # input is named after the business source — resolve through the deterministic
            # file↔source link instead of guessing (``sample_source_binding``).
            slot = slot_by_input.get(name)
            if slot:
                ref = _binding_ref(bindings.get(slot))
        if ref:
            out[name] = ref
    # A single upload declaration + a single bound file is unambiguous. This
    # covers older sessions whose binding key used the friendly source label.
    if allow_single_legacy_fallback and len(declarations) == 1 and not out and len(bindings) == 1:
        ref = _binding_ref(next(iter(bindings.values())))
        if ref:
            out[str(declarations[0]["name"])] = ref
    return out


def _scalar_test_inputs(spec: dict, bindings: dict[str, Any]) -> dict[str, str]:
    declared = {
        str(item.get("name")) for item in spec.get("inputs") or []
        if isinstance(item, dict) and item.get("source") == "user" and item.get("name")
    }
    resolved: dict[str, str] = {}
    for binding in bindings.values():
        if not isinstance(binding, dict):
            continue
        name = str(binding.get("input_name") or "")
        value = binding.get("value")
        if name in declared and isinstance(value, str) and value.strip():
            resolved[name] = value.strip()
    return resolved


async def resolve_trial_fetch_inputs(
    skill_specs: list[dict], *, upload_bindings: dict[str, Any] | None,
    run_id: str, tenant_id: str, store: Any,
    test_input_bindings: dict[str, Any] | None = None,
) -> tuple[dict[str, dict], dict[str, dict]]:
    """Return ``(real_inputs_by_skill, fetch_data_by_skill)`` for Mode B.

    Uploads use the same object-store materializer as production. URL, API and
    generic live Fetch ops use their production resolvers. Browser recordings
    remain owned by ``trial_runner`` because they also need its replay-failure
    classification and session binding.
    """
    from services.runtime.activities.api_fetch import resolve_api_fetch_data
    from services.runtime.activities.document_fetch import resolve_document_fetch_data
    from services.runtime.activities.live_resolver import resolve_live_fetch_data
    from services.runtime.activities.price import resolve_price_fetch_data
    from services.runtime.specs.upload_data import materialize_upload_inputs

    bindings = upload_bindings if isinstance(upload_bindings, dict) else {}
    scalar_bindings = test_input_bindings if isinstance(test_input_bindings, dict) else {}
    # AD-5: ONE deterministic file↔source link for the whole call (the bindings are keyed
    # by the Portal's slot id, the inputs by the business source name).
    slot_by_input = {
        name: sample.slot_id for name, sample in bind_upload_inputs(
            skill_specs, samples_from_upload_bindings(bindings),
        ).items()
    }
    upload_declaration_count = sum(
        1
        for spec in skill_specs if isinstance(spec, dict)
        for item in (spec.get("inputs") or [])
        if isinstance(item, dict) and item.get("source") == "upload" and item.get("name")
    )
    real_inputs: dict[str, dict] = {}
    fetch_by_skill: dict[str, dict] = {}
    for spec in skill_specs:
        if not isinstance(spec, dict):
            continue
        skill_id = str(spec.get("skill_id") or "")
        if not skill_id:
            continue
        scalar_inputs = _scalar_test_inputs(spec, scalar_bindings)
        missing = _missing_url_input(spec, scalar_inputs)
        if missing is not None:
            raise missing
        inputs = _upload_refs(
            spec, bindings,
            allow_single_legacy_fallback=upload_declaration_count == 1,
            slot_by_input=slot_by_input,
        )
        inputs.update(scalar_inputs)
        if inputs:
            inputs = materialize_upload_inputs(
                spec, inputs, store=store, run_id=run_id, step_id=skill_id,
                tenant_id=tenant_id,
            )
            real_inputs[skill_id] = inputs
        resolved: dict = {}
        resolver_kwargs = {
            "run_id": run_id, "task_id": skill_id, "inputs": inputs,
            "store": store, "tenant_id": tenant_id,
        }
        resolved = await resolve_price_fetch_data(
            spec, resolved, run_id=run_id, task_id=skill_id,
            inputs=inputs, store=store,
        )
        resolved = await resolve_api_fetch_data(spec, resolved, **resolver_kwargs)
        resolved = await resolve_document_fetch_data(spec, resolved, **resolver_kwargs)
        resolved = await resolve_live_fetch_data(spec, resolved, **resolver_kwargs)
        fetch_data = resolved.get("fetch_data") or {}
        if fetch_data:
            fetch_by_skill[skill_id] = dict(fetch_data)
    return real_inputs, fetch_by_skill


__all__ = ["TrialFetchInputMissing", "resolve_trial_fetch_inputs"]
