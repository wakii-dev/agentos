"""Mask declared text fields of a tool answer's items — AT THE HUB, before anything is stored.

Harness (rules §0): **Security** at the **Tool** door, sibling of ``mcp_keep_items``. Some READ
fields are free text a system wrote and may quote a person: the error message of a failed request
(spec ams-log-trace-worker R-22, #1879). The answer goes on to the audit, the activity result
(Temporal history) and the step output, so a later table step cannot mask it "before it is
stored". The read op DECLARES the fields (``params.redact_items``, data in the library definition)
and the hub masks them with the ONE platform ``Redactor``, right after the output contract check.

Shape: ``{"field": "hits", "keys": ["message", "detail"]}`` — the array of the answer, the item
keys holding a text or a list of texts. Fail-CLOSED: the NER layer is required and any redactor
fault drops the key (never the raw text); the caller reads a missing value as it reads any other.
The token map is dropped: nothing here is ever un-redacted. A bad declaration fails the build.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

#: ``params`` key of an MCP read op and input key of the compiled ``mcp_call`` step.
REDACT_ITEMS_KEY = "redact_items"
#: Longest text read: a longer one is cut BEFORE masking, so no raw tail survives.
MAX_TEXT = 10_000


def problems(declared: Any) -> list[str]:
    """Why a declaration cannot run (``[]`` = fine)."""
    if not isinstance(declared, dict) or set(declared) != {"field", "keys"}:
        return [f"{REDACT_ITEMS_KEY} must be exactly {{field, keys}}"]
    issues = []
    if not isinstance(declared["field"], str) or not declared["field"]:
        issues.append(f"{REDACT_ITEMS_KEY}.field must be a name")
    keys = declared["keys"]
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k for k in keys):
        issues.append(f"{REDACT_ITEMS_KEY}.keys must be a non-empty list of names")
    return issues


def _mask(text: str) -> str:
    from ..ai.redactor import RedactionPolicy, Redactor

    policy = RedactionPolicy(domain="platform", feature="tools.mcp_redact_items",
                             mask_identity=True, use_presidio_ner=True, ner_required=True)
    return str(Redactor().redact(text[:MAX_TEXT], policy)[0])


def _masked_item(item: dict, keys: list[str]) -> dict:
    out = dict(item)
    for key in keys:
        value = out.get(key)
        try:
            if isinstance(value, str):
                out[key] = _mask(value)
            elif isinstance(value, list):
                out[key] = [_mask(v) if isinstance(v, str) else v for v in value]
        except Exception as exc:  # noqa: BLE001 - fail-closed: never the raw text
            logger.warning("mcp_redact_items: %s dropped: %s", key, type(exc).__name__)
            out.pop(key, None)
    return out


def redact_at_hub(output: Any, declared: Any) -> Any:
    """``output`` with the declared item fields masked; no declaration ⇒ the same object."""
    if not declared or not isinstance(output, dict):
        return output
    items = output.get(declared["field"])
    if not isinstance(items, list):
        return output
    return {**output, declared["field"]: [
        _masked_item(i, declared["keys"]) if isinstance(i, dict) else i for i in items]}


__all__ = ["REDACT_ITEMS_KEY", "problems", "redact_at_hub"]
