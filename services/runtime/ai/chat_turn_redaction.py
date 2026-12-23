"""One shared redaction map for an entire chat turn."""
from __future__ import annotations

import json
from typing import Any

from .redactor import RedactionPolicy, Redactor, TokenMap, conversational_policy


class TurnRedaction:
    def __init__(self, policy: RedactionPolicy, tenant_id: str) -> None:
        self._redactor = Redactor()
        # §4 fail-closed (T-12 / OQ-T2-3): this is an END-USER conversational turn —
        # the FIRST and ONLY redaction of text a human just typed. If the policy
        # declares the presidio NER layer and this is a registered end-user surface,
        # a MISSING NER layer now RAISES instead of silently passing regex-only text
        # to the model. ``conversational_policy`` is a no-op for every other policy
        # (audit log with NER off, golden judge), so nothing else changes posture.
        self._policy = conversational_policy(policy)
        self.token_map = TokenMap(tenant_id=tenant_id)

    def redact_text(self, text: str) -> str:
        return self._redactor._redact_text(text, self._policy, self.token_map)  # noqa: SLF001

    def redact_obj(self, obj: Any) -> Any:
        if isinstance(obj, str):
            return self.redact_text(obj)
        if isinstance(obj, dict):
            return self._redactor._redact_dict(obj, self._policy, self.token_map)  # noqa: SLF001
        if isinstance(obj, list):
            return self._redactor._redact_list(obj, self._policy, self.token_map)  # noqa: SLF001
        return obj

    def unredact_obj(self, obj: Any) -> Any:
        return self._redactor.unredact_obj(obj, self.token_map)

    def leftover(self, obj: Any) -> list[str]:
        return self._redactor.validate_no_leftover_tokens(json.dumps(obj, ensure_ascii=False))


__all__ = ["TurnRedaction"]
