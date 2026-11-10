"""Mask declared text fields of a tool answer's items — AT THE HUB, before anything is stored.

Harness (rules §0): **Security** at the **Tool** door, sibling of ``mcp_keep_items``. Some READ
fields are free text a system wrote and may quote a person or leak a credential: the error message
of a failed request (spec ams-log-trace-worker R-22, #1879). The answer goes on to the audit, the
activity result (Temporal history) and the step output, so a later table step cannot mask it
"before it is stored". The read op DECLARES the fields (``params.redact_items``, data in the
library definition) and the hub masks them, right after the output contract check.

Shape: ``{"field": "hits", "keys": ["message", "detail"]}`` — the array of the answer, the item
keys holding a text or a list of texts. What leaves the hub, for a declared key:

* a text, or a list of texts (at most :data:`MAX_LIST_ITEMS`): masked by the ONE platform
  ``Redactor`` (NER layer required), an internal address and a bare ``84`` mobile masked too;
* ``null``: as it came;
* a credential-shaped text (``tools/secret_patterns``, a secret in a URL query): the key is DROPPED;
* a redactor fault: the key is DROPPED, never the raw text;
* any other value (object, number, a list holding one): the key is DROPPED. An empty
  ``output_schema`` skips the contract check, so this module does not rely on it.

The array itself: an item that is not an object is removed; a ``field`` that is neither absent,
``null`` nor a list is removed. A drop never fails the call: one bad line must not cost the other
lines. Every drop counts in ``agentos_mcp_item_field_dropped_total{reason}``; the value is never
logged. The token map is dropped: nothing here is ever un-redacted. A bad declaration fails the
build (:func:`problems`).
"""
from __future__ import annotations

import logging
import re
from typing import Any

from prometheus_client import Counter

from .secret_patterns import secret_pattern_name

logger = logging.getLogger(__name__)

ITEM_FIELD_DROPPED = Counter(
    "agentos_mcp_item_field_dropped_total",
    "Declared tool answer fields dropped at the hub instead of being masked.", ["reason"])

#: ``params`` key of an MCP read op and input key of the compiled ``mcp_call`` step.
REDACT_ITEMS_KEY = "redact_items"
#: Longest text read: a longer one is cut BEFORE masking, so no raw tail survives.
MAX_TEXT = 10_000
#: Most texts kept from one list value: masking is NER, about 40 ms a text.
MAX_LIST_ITEMS = 20

#: A secret carried by a URL query, of any length (``secret_patterns`` needs 20+ characters).
_SECRET_IN_QUERY = re.compile(
    r"(?i)[?&][a-z0-9_-]*(?:token|api[_-]?key|secret|signature|password|passwd|pwd|credential)"
    r"[a-z0-9_-]*=[^&\s]+")
_OCTET = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"
#: An RFC 1918 address with its port. MASKED, not dropped: "connect ECONNREFUSED <host>" still tells
#: a support person what failed; only the address must not reach the reply or a Jira comment (rules
#: P7). A money amount is the look-alike, hence the currency look-ahead.
_PRIVATE_IP = re.compile(
    rf"(?<![\d.])(?:10\.{_OCTET}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.{_OCTET}\.{_OCTET}"
    r"(?::\d{1,5})?(?![\d.])(?!\s*(?:đ|đồng|vnd|vnđ)\b)", re.IGNORECASE)
INTERNAL_HOST_TOKEN = "«INTERNAL_HOST»"
#: A Vietnamese mobile written with its country code and no "+": one ungrouped run, exactly 84 +
#: [35789] + 8 digits. HERE ONLY, on a tool's error message: the shared redactor must keep reading
#: grouped amounts and codes as they are (issue on ``redactor_patterns.is_vn_phone``).
_BARE_84_MOBILE = re.compile(r"(?<![\w.,+/-])84[35789]\d{8}(?!\w|[.,/-]\d)")
PHONE_TOKEN = "«PHONE_NUMBER»"


class _Dropped(Exception):
    """The value must not leave the hub; ``reason`` labels the metric."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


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

    cut = text[:MAX_TEXT]
    if secret_pattern_name(cut) or _SECRET_IN_QUERY.search(cut):
        raise _Dropped("secret")
    policy = RedactionPolicy(domain="platform", feature="tools.mcp_redact_items",
                             mask_identity=True, use_presidio_ner=True, ner_required=True)
    try:
        masked = str(Redactor().redact(_PRIVATE_IP.sub(INTERNAL_HOST_TOKEN, cut), policy)[0])
    except Exception as exc:  # noqa: BLE001 - fail-closed: never the raw text
        logger.warning("mcp_redact_items: redactor fault: %s", type(exc).__name__)
        raise _Dropped("redactor_fault") from exc
    return _BARE_84_MOBILE.sub(PHONE_TOKEN, masked)


def _masked_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        return _mask(value)
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return [_mask(v) for v in value[:MAX_LIST_ITEMS]]
    raise _Dropped("shape")


def _masked_item(item: dict, keys: list[str]) -> dict:
    out = dict(item)
    for key in keys:
        if key not in out:
            continue
        try:
            out[key] = _masked_value(out[key])
        except _Dropped as dropped:
            ITEM_FIELD_DROPPED.labels(dropped.reason).inc()
            del out[key]
    return out


def redact_at_hub(output: Any, declared: Any) -> Any:
    """``output`` with the declared item fields masked; no declaration ⇒ the same object.
    Sync (NER): the hub runs it off the event loop."""
    if not declared or not isinstance(output, dict):
        return output
    field, keys = declared["field"], declared["keys"]
    if field not in output or output[field] is None:
        return output
    items = output[field]
    if not isinstance(items, list):
        ITEM_FIELD_DROPPED.labels("shape").inc()
        return {k: v for k, v in output.items() if k != field}
    kept = [_masked_item(i, keys) for i in items if isinstance(i, dict)]
    if len(kept) != len(items):
        ITEM_FIELD_DROPPED.labels("shape").inc(len(items) - len(kept))
    return {**output, field: kept}


__all__ = ["ITEM_FIELD_DROPPED", "MAX_LIST_ITEMS", "REDACT_ITEMS_KEY", "problems", "redact_at_hub"]
