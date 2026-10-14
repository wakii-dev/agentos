"""One shared redaction map for an entire chat turn."""
from __future__ import annotations

import json
from typing import Any

from .redactor import RedactionPolicy, Redactor, TokenMap


class TurnRedaction:
    def __init__(self, policy: RedactionPolicy, tenant_id: str) -> None:
        self._redactor = Redactor()
        self._policy = policy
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
