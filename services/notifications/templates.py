"""Template loading + rendering cho notification service.
Tải template + render tin nhắn notification.
"""

from __future__ import annotations

import logging
from pathlib import Path
from string import Formatter

import yaml

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Template Loading / Tải template
# ---------------------------------------------------------------------------

_TEMPLATES_PATH = Path(__file__).resolve().parent / "templates" / "defaults.yaml"
_templates_cache: dict[str, str] | None = None


def _load_templates() -> dict[str, str]:
    """Tải templates từ YAML (có cache). Load templates from YAML (cached)."""
    global _templates_cache
    if _templates_cache is not None:
        return _templates_cache
    try:
        with _TEMPLATES_PATH.open("r", encoding="utf-8") as f:
            _templates_cache = yaml.safe_load(f) or {}
    except Exception as exc:
        logger.warning("notification_templates_load_failed", extra={"error": str(exc)})
        _templates_cache = {}
    return _templates_cache


def reload_templates() -> None:
    """Buộc tải lại templates từ YAML. Force reload templates."""
    global _templates_cache
    _templates_cache = None


# ---------------------------------------------------------------------------
# Safe Formatter / Formatter an toàn
# ---------------------------------------------------------------------------


class _SafeFormatter(Formatter):
    """Formatter trả về chuỗi rỗng cho key thiếu. Missing keys → empty string."""

    def get_value(self, key, args, kwargs):  # type: ignore[override]
        if isinstance(key, str):
            return kwargs.get(key, "")
        return super().get_value(key, args, kwargs)


_formatter = _SafeFormatter()
_MAX_LEN = 2000
_TRUNCATION_SUFFIX = "… (truncated)"


# ---------------------------------------------------------------------------
# Render / Render template
# ---------------------------------------------------------------------------


def render_template(event_type: str, data: dict) -> str:
    """Render tin nhắn từ template.

    Resolution order: DB override → YAML → custom fallback.
    Missing keys → empty string. Output ≤ 2000 chars.
    """
    from services.notifications.recipients import _load_template_from_db

    # 1. Try DB override
    template = _load_template_from_db(event_type)

    # 2. Fallback to YAML
    if template is None:
        templates = _load_templates()
        template = templates.get(event_type)

    # 3. Fallback to custom
    if template is None:
        template = data.get("message", str(data)) if data else ""
        if not template:
            return ""

    # Render with safe formatter
    try:
        rendered = _formatter.format(template, **data)
    except Exception:
        rendered = template

    rendered = rendered.strip()

    # Truncate if needed
    if len(rendered) > _MAX_LEN:
        cut = _MAX_LEN - len(_TRUNCATION_SUFFIX)
        rendered = rendered[:cut] + _TRUNCATION_SUFFIX

    return rendered
