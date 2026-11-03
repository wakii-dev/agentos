"""Server-side redaction of feedback text (spec platform-feedback R-7, AD-8).

Second layer behind the client's ``redact.ts``: the ONE platform ``Redactor`` runs on
the description, every reply and every free-text string inside the context before
anything is stored. The token map is dropped — nothing here is ever un-redacted.
Same non-LLM use as ``runtime/memory/typed_store._MEMORY_REDACTION``.

What is masked (``FEEDBACK_REDACTION``): contact and identifier data — emails, VN
phones, CCCD / MST / invoice numbers, employee codes, keyword-led account / national
ids / passports (regex layer) and card numbers + non-VN phone / email shapes (NER
layer). What is NOT masked: person names (``mask_names=False``). Feedback text is
made of UI labels ("Bấm Lưu", "Màn Hình Phê Duyệt Hóa Đơn"), which every name rule
(Title-Case run, NER PERSON) reads as a person and destroys irreversibly; the report
is useless to the AI team without them (review pass 1, finding 1).

Context: a CLOSED schema first, then redaction by value (review pass 3, finding 2).
:func:`validate_context_shape` (422 on anything else) admits exactly the keys the
browser client's ``collectContext()`` produces — ``url``, ``route``, ``timestamp``,
``user_agent``, ``locale``, ``app_build`` (strings), ``viewport`` (``{"w", "h"}``,
ints ``0..100000``) and ``console`` (≤ 50 objects of exactly ``level`` ∈
``error|warn``, ``message``, ``at`` — strings). So no caller-chosen dict key and no
number other than the two viewport ints is ever stored; every stored text is a
string value the redactor sees.

Then every string goes through the same contact-only policy — with names off, a
browser string or a UI path comes out unchanged, while a CCCD in an HR path or an
email in a query is masked (review pass 2, finding 1). Kept as sent:

* ``app_build`` / ``locale`` — a string of :data:`SAFE_TOKEN` (letters, digits,
  ``. _ -``, ≤ 200 chars, e.g. ``index-AbC123.js``, ``vi-VN``). Any other string
  under these keys is redacted like free text.
* ``viewport`` — exactly ``{"w": int, "h": int}``.

System ids in ``url`` / ``route`` (R-17, AD-31): a PATH segment that is exactly a
:data:`SAFE_ID` — a UUID, or a known id prefix + lowercase hex — is kept verbatim (the
redactor read the last 12-digit group of a UUID as a CCCD). Every other byte — scheme,
host, the other segments, query, fragment — still goes through the contact-only
policy, so a CCCD in an HR path or an email in a query is still masked. Mechanism
(:func:`_shield_ids`): each safe segment is swapped for one private-use character
(U+E000+i, inert to every redactor rule), the WHOLE string is redacted in the same
single call as before, then each placeholder is swapped back. The id text never enters
the redactor (no double mask) and the redactor still sees the string as one piece (no
lost cross-segment context). A string that already holds a private-use character is
redacted unshielded (old behaviour), so a placeholder can never be forged. Bare
numeric segments (``/runs/0123456789``) are NOT safe ids — a 10/12-digit number is
indistinguishable from an MST / CCCD — and stay masked. Mirrored by ``redact.ts``.

Failure direction: a redactor error propagates (the route answers 500) so an
unredacted text is never written — no try/except here on purpose. The NER layer is
NOT mandatory (``ner_required=False``): when the optional model is unavailable the
regex layer above still runs and only card numbers / non-VN phone shapes go
unmasked; making it mandatory would turn every report into a 500 and lose the bug
report itself.
"""
from __future__ import annotations

import re
from typing import Any

from services.runtime.ai.redactor import RedactionPolicy, Redactor

from . import MAX_CONSOLE_ENTRIES, FeedbackValidationError

FEEDBACK_REDACTION = RedactionPolicy(
    domain="platform",
    feature="feedback.intake",
    mask_identity=True,
    mask_names=False,
    use_presidio_ner=True,
    ner_required=False,
)

#: A value that cannot carry a sentence, a contact or a separator-joined id list.
SAFE_TOKEN = re.compile(r"[A-Za-z0-9._\-]{1,200}")
#: Keys kept as sent when the value is a :data:`SAFE_TOKEN` string.
TOKEN_FIELDS = frozenset({"app_build", "locale"})
#: Top-level keys that must hold a string (redacted like any other string).
STRING_FIELDS = frozenset({"url", "route", "timestamp", "user_agent", *TOKEN_FIELDS})
#: The ONLY top-level keys a context may carry (the client's ``collectContext()``).
CONTEXT_FIELDS = frozenset({*STRING_FIELDS, "viewport", "console"})
#: Exact keys of one ``console[]`` entry, and its allowed levels.
CONSOLE_ENTRY_FIELDS = frozenset({"level", "message", "at"})
CONSOLE_LEVELS = frozenset({"error", "warn"})
#: Upper bound of a viewport side (px).
MAX_VIEWPORT_PX = 100_000

#: Prefixes of ids the runtime mints as ``<prefix>_<hex>`` and the Portal puts in a path
#: (``run_``/``appr_`` store, ``wf_``/``wfv_`` workflows, ``sess_`` sessions, ``fb_``/``fba_``/
#: ``fbe_`` feedback, ``skl_`` skills, ``wk_`` workforce, ``conv_`` kb-chat, ``rec_``
#: recordings). Conservative on purpose: an unknown shape is masked, never kept.
SAFE_ID_PREFIXES = ("run", "wf", "wfv", "sess", "fb", "fba", "fbe", "appr", "skl", "wk",
                    "conv", "rec")
#: A path segment kept verbatim (R-17). Hex only, so it cannot carry an email, a name or
#: a separator; at least one ``a-f`` letter, so an all-digit run (CCCD / MST / phone)
#: never qualifies even in a UUID or after a known prefix.
SAFE_ID = re.compile(
    r"(?=[0-9a-f-]*[a-f])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    rf"|(?:{'|'.join(SAFE_ID_PREFIXES)})_(?=[0-9a-f]*[a-f])[0-9a-f]{{6,64}}",
    re.IGNORECASE)
#: Keys whose value is a URL or router path (segment-level id shielding applies).
PATH_FIELDS = frozenset({"url", "route"})
#: RFC 3986 appendix B: optional ``scheme:`` + ``//authority``, then the path (group 1)
#: up to the first ``?`` / ``#``. Same expression as ``redact.ts`` (no ``ValueError``).
_PATH_SPAN = re.compile(r"(?:[A-Za-z][A-Za-z0-9+.\-]*:)?(?://[^/?#]*)?([^?#]*)")
#: Private-use plane used for placeholders (one code point per shielded segment).
_PUA_FIRST, _PUA_LAST = 0xE000, 0xF8FF
_PUA = re.compile("[\ue000-\uf8ff]")


def _shield_ids(value: str) -> tuple[str, list[str]]:
    """``value`` with each :data:`SAFE_ID` path segment swapped for a placeholder."""
    if _PUA.search(value):
        return value, []
    span = _PATH_SPAN.match(value)
    start, end = span.span(1)
    kept: list[str] = []
    segments = value[start:end].split("/")
    for i, seg in enumerate(segments):
        if SAFE_ID.fullmatch(seg) and _PUA_FIRST + len(kept) <= _PUA_LAST:
            segments[i] = chr(_PUA_FIRST + len(kept))
            kept.append(seg)
    return value[:start] + "/".join(segments) + value[end:], kept


def _unshield_ids(value: str, kept: list[str]) -> str:
    """Swap each placeholder of :func:`_shield_ids` back (one the redactor ate stays gone)."""
    if not kept:
        return value
    return _PUA.sub(lambda m: kept[ord(m.group(0)) - _PUA_FIRST], value)


def _px(value: Any) -> bool:
    return type(value) is int and 0 <= value <= MAX_VIEWPORT_PX


def is_viewport(value: Any) -> bool:
    """``{"w": int, "h": int}`` in ``0..100000`` and nothing else (bool is not an int)."""
    return (isinstance(value, dict) and set(value) == {"w", "h"}
            and all(_px(value[k]) for k in ("w", "h")))


def _is_console_entry(item: Any) -> bool:
    return (isinstance(item, dict) and set(item) == CONSOLE_ENTRY_FIELDS
            and item["level"] in CONSOLE_LEVELS
            and isinstance(item["message"], str) and isinstance(item["at"], str))


def _kept_as_sent(key: str, value: Any) -> bool:
    if key in TOKEN_FIELDS:
        return isinstance(value, str) and SAFE_TOKEN.fullmatch(value) is not None
    return key == "viewport" and is_viewport(value)


def validate_context_shape(context: dict[str, Any]) -> None:
    """Refuse (422) any key, type or console entry outside the client schema."""
    unknown = sorted(context.keys() - CONTEXT_FIELDS, key=str)
    if unknown:
        raise FeedbackValidationError(f"context có trường không hỗ trợ: {unknown[:5]}")
    for key in sorted(STRING_FIELDS & context.keys()):
        if not isinstance(context[key], str):
            raise FeedbackValidationError(f"context.{key} phải là chuỗi")
    if "viewport" in context and not is_viewport(context["viewport"]):
        raise FeedbackValidationError(
            'context.viewport phải có dạng {"w": số, "h": số} (0..100000)')
    console = context.get("console")
    if console is None:
        return
    if not isinstance(console, list) or len(console) > MAX_CONSOLE_ENTRIES:
        raise FeedbackValidationError(f"context.console tối đa {MAX_CONSOLE_ENTRIES} dòng")
    if not all(_is_console_entry(item) for item in console):
        raise FeedbackValidationError(
            'context.console[] phải có dạng {"level": "error"|"warn", "message": chuỗi, '
            '"at": chuỗi}')


def redact_text(text: str) -> str:
    """``text`` with contact / identifier data replaced by redaction tokens."""
    if not text:
        return text
    redacted, _token_map = Redactor().redact(text, FEEDBACK_REDACTION)
    return redacted


def redact_context(context: dict[str, Any]) -> dict[str, Any]:
    """The context with every string redacted except safe-shaped build/locale/viewport.

    ``url`` / ``route`` keep their :data:`SAFE_ID` path segments verbatim (R-17).
    """
    if not context:
        return {}
    free = {k: v for k, v in context.items() if not _kept_as_sent(k, v)}
    shielded: dict[str, list[str]] = {}
    for key in PATH_FIELDS & free.keys():
        if isinstance(free[key], str):
            free[key], shielded[key] = _shield_ids(free[key])
    redacted, _token_map = Redactor().redact(free, FEEDBACK_REDACTION)
    for key, kept in shielded.items():
        redacted[key] = _unshield_ids(redacted[key], kept)
    return {k: (redacted[k] if k in free else v) for k, v in context.items()}


__all__ = ["CONSOLE_ENTRY_FIELDS", "CONSOLE_LEVELS", "CONTEXT_FIELDS", "FEEDBACK_REDACTION",
           "MAX_VIEWPORT_PX", "PATH_FIELDS", "SAFE_ID", "SAFE_ID_PREFIXES", "SAFE_TOKEN",
           "STRING_FIELDS", "TOKEN_FIELDS", "is_viewport", "redact_context", "redact_text",
           "validate_context_shape"]
