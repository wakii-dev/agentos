"""A chat form's file field points at the workflow's saved SAMPLE file (spec
``docs/specs/run-input-sample-file.html`` R-5, AD-4; boundary "Thẻ chat ↔ client").

Harness component: **Context** — the person filling the form in chat (Portal Tím,
Cowork) can download the file the owner saved as the template to fill in, the same file
the Portal run form offers. The card builder (:mod:`.chat_card_form`) stays PURE: it only
copies :data:`SAMPLE_REF_KEY` of an input spec into the field's ``sample``. This module
is the one I/O step that puts the ref there, called by the surfaces that already hold a
connection and build a workflow form (``services/api/_intent_chat._missing_inputs``,
``surface_cowork.run_turn``) — the same shape as ``slot_options.with_choices``.

The ref carries ids only (``workflow_id``, ``input_name``, ``version``, ``filename``),
never a link: the client asks ``GET /workflows/{id}/stored-templates/{input}/versions/
{v}/download-url?role=sample`` with its own token when the person clicks.
"""
from __future__ import annotations

import logging
from typing import Any, Mapping

logger = logging.getLogger("agentos.runtime.ai.chat_card_samples")

#: Key of an input spec the form builder copies into a ``file`` field's ``sample``.
SAMPLE_REF_KEY = "sample_ref"


def _ref(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"workflow_id": str(row["workflow_id"]), "input_name": str(row["input_name"]),
            "version": int(row["version"]), "filename": str(row["filename"])}


def _latest_sample(conn: Any, *, tenant_id: str, workflow_id: str,
                   input_name: str) -> dict[str, Any] | None:
    """The newest saved sample of one input, or ``None`` — none saved, OR the read
    failed. A failed read must not cost the person the form (the sample is an aid, the
    run never reads it, R-3): it is logged at WARNING and the field goes out without a
    download. A savepoint keeps the caller's transaction usable after the failure."""
    from services.runtime.report_delivery import template_store
    from services.runtime.report_delivery.template_sample import ROLE_SAMPLE

    try:
        with conn.transaction():  # savepoint: a failed read must not abort the turn's tx
            return template_store.latest_in(conn, tenant_id=tenant_id,
                                            workflow_id=workflow_id,
                                            input_name=input_name, role=ROLE_SAMPLE)
    except Exception as exc:  # noqa: BLE001 — degrade to "no download", logged
        logger.warning("chat form %s/%s: sample file lookup failed, field sent without "
                       "a download: %s", workflow_id, input_name, exc)
        return None


def with_samples(definition: Mapping[str, Any], conn: Any, *, tenant_id: str,
                 workflow_id: str | None) -> dict[str, Any]:
    """``definition`` whose ``"sample": true`` file inputs with a saved sample (this
    tenant, newest active version) carry :data:`SAMPLE_REF_KEY`.

    No workflow id (not a workflow plan), no connection or no sample input ⇒ the
    definition unchanged and no query. An input without a saved sample gets no ref (the
    client shows no button — R-5).
    """
    from services.runtime.report_delivery.template_sample import is_sample_input

    inputs = definition.get("inputs") if isinstance(definition, Mapping) else None
    if not workflow_id or conn is None or not isinstance(inputs, list) \
            or not any(is_sample_input(i) for i in inputs):
        return dict(definition or {})
    out = []
    for item in inputs:
        row = _latest_sample(conn, tenant_id=tenant_id, workflow_id=str(workflow_id),
                             input_name=str(item["name"])) if is_sample_input(item) else None
        out.append({**item, SAMPLE_REF_KEY: _ref(row)} if row else item)
    return {**definition, "inputs": out}


__all__ = ["SAMPLE_REF_KEY", "with_samples"]
