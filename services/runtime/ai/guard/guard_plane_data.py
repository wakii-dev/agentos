"""Scan untrusted data with the Guard Plane: off by default, never raises, never logs text."""
from __future__ import annotations

from services.runtime._engine_stub import _EngineRemoved
from services.runtime._engine_stub import EngineRemovedClass

import hashlib
import json
import logging
import threading
from typing import NamedTuple

from prometheus_client import Counter

string_leaves = _EngineRemoved('string_leaves')

DataSegment = EngineRemovedClass
DataVerdict = EngineRemovedClass
GuardPlaneClient = EngineRemovedClass
# escape_closing_tag là hàm string thuần (client_escape), không phải engine —
# nối thẳng bản thật thay cho stub (stub chỉ dành cho symbol engine đã xoá).
from services.runtime.ai.guard.guard_plane_client.client_escape import escape_closing_tag

logger = logging.getLogger("agentos.runtime.ai.guard.guard_plane_data")
data_log = logging.getLogger("guard_plane.data")

# Above the engine's largest deadline (2000 ms) plus its 50 ms grace.
_TIMEOUT_S = 2.1

_ERRORS = Counter(
    "agentos_guard_plane_data_errors",
    "Guard Plane data scans that failed, by hook and error code",
    ["hook", "code"],
)

_lock = threading.Lock()
_client: GuardPlaneClient | None = None
_warned: set[str] = set()


def segment_id(raw: str) -> str:
    """Cap an id at the engine's 64 bytes: a prefix plus a hash of the whole id."""
    if len(raw.encode()) <= 64:
        return raw
    head = raw.encode()[:51].decode(errors="ignore")
    return f"{head}~{hashlib.sha256(raw.encode()).hexdigest()[:12]}"


def get_client() -> GuardPlaneClient | None:
    """Build the client once, on first use, and only while a Guard Plane URL is set."""
    global _client
    from services.api.config import settings

    if not settings.guard_plane_url:
        return None
    if _client is None:
        with _lock:
            if _client is None:
                _client = GuardPlaneClient(
                    settings.guard_plane_url, settings.guard_plane_token, timeout_s=_TIMEOUT_S
                )
    return _client


def scan(
    hook: str, surface: str, segments: list[DataSegment], tainted: bool
) -> DataVerdict | None:
    """Return the engine's verdict, or None when off or unavailable (treat the text as unscanned)."""
    from services.api.config import settings

    mode = settings.guard_plane_memory_mode if hook == "memory_write" else settings.guard_plane_data_mode
    if mode == "off":
        return None
    try:
        client = get_client()
        if client is None:
            _ERRORS.labels(hook=hook, code="no_url").inc()
            return None
        verdict = client.check_data(surface=surface, hook=hook, segments=segments, tainted=tainted)
    except Exception as exc:
        code = getattr(exc, "code", type(exc).__name__)
        _ERRORS.labels(hook=hook, code=code).inc()
        if code not in _warned:
            _warned.add(code)
            logger.warning("guard plane data scan failed: %s", code)
        return None
    data_log.info(json.dumps({
        "event": "guard_plane.data", "hook": hook, "surface": surface,
        "action": verdict.action, "category": verdict.category,
        "detector_version": verdict.detector_version, "tainted": verdict.tainted,
        "segments": [{"id": s.id, "action": s.action, "scan_state": s.scan_state}
                     for s in verdict.segments],
    }))
    return verdict


BLOCKED_LINE = "[nội dung bên ngoài đã bị chặn]"


class Isolated(NamedTuple):
    texts: list[str]
    system_line: str
    tainted: bool
    blocked: frozenset[str]


def _local_block(text: str) -> str:
    """Wrap text the engine did not isolate, escaping any closing tag it carries."""
    from services.runtime.tools.mcp_provenance import untrusted_block

    return untrusted_block(escape_closing_tag(text, "du_lieu_ben_ngoai"))


def blocked_intake(security_events: list[str], redaction_report: dict) -> dict:
    """The extractor's error result for an upload the Guard Plane blocked."""
    return {"ok": False, "error": "INPUT_BLOCKED",
            "security_events": [*security_events, "guard_plane_blocked: upload"],
            "redaction_report": redaction_report}


def isolate(
    segments: list[DataSegment], hook: str, surface: str, tainted: bool = False
) -> Isolated:
    """Return what each segment should read as in a prompt: its own text unless enforcing."""
    from services.api.config import settings

    texts = [seg.text for seg in segments]
    mode = settings.guard_plane_data_mode
    if mode == "off" or not segments:
        return Isolated(texts, "", False, frozenset())
    verdict = scan(hook, surface, segments, tainted)
    if mode != "enforce":
        return Isolated(texts, "", False, frozenset())
    if verdict is None:
        return Isolated([_local_block(t) for t in texts], "", True, frozenset())
    results = {r.id: r for r in verdict.segments}
    out: list[str] = []
    blocked: set[str] = set()
    tainted = verdict.tainted
    for seg in segments:
        result = results.get(seg.id)
        if result is not None and result.action == "block":
            blocked.add(seg.id)
            out.append(BLOCKED_LINE)
        else:
            tainted = tainted or result is None or result.scan_state == "incomplete"
            out.append(result.isolated if result and result.isolated else _local_block(seg.text))
    line = verdict.isolation.system_line if verdict.isolation else ""
    return Isolated(out, line, tainted, frozenset(blocked))


def route_prompt(system_prompt: str, text: str, surface: str | None) -> tuple[str, str]:
    """In data enforce, isolate the prompt text through the engine and escape its closing tag.

    A blocked text raises ``PromptBlockedError``: a model asked about a placeholder would
    answer something plausible, and most callers would store it."""
    from services.api.config import settings

    if settings.guard_plane_data_mode != "enforce":
        return system_prompt, text
    if surface:
        got = isolate([DataSegment(surface, text, f"prompt:{surface}")], "retrieval", surface)
        text = got.texts[0]
        if got.system_line:
            system_prompt = f"{system_prompt}\n\n{got.system_line}"
        if got.blocked:
            from services.runtime.ai.llm_errors import PromptBlockedError

            logger.warning("guard plane blocked a prompt: surface=%s", surface)
            raise PromptBlockedError(f"guard_plane_blocked:{surface}")
    return system_prompt, escape_closing_tag(text, "user_document")


class MemoryWriteBlocked(Exception):
    """The Guard Plane blocked a memory write, or could not finish scanning it, in enforce."""


def memory_poison(worker_id: str, key: str, value: object) -> float:
    """Scan a memory write; return 1.0 when flagged, raise MemoryWriteBlocked in enforce on a block or no verdict."""
    from services.api.config import settings

    mode = settings.guard_plane_memory_mode
    if mode == "off":
        return 0.0
    text = value if isinstance(value, str) else "\n".join(string_leaves(value))
    source = f"memory:{worker_id}/{key}"
    verdict = scan("memory_write", "memory", [DataSegment(segment_id(source), text, source)], False)
    if mode != "enforce":
        return 0.0
    seg = verdict.segments[0] if verdict is not None and verdict.segments else None
    if seg is None or seg.scan_state == "incomplete" or seg.action == "block":
        raise MemoryWriteBlocked(source)
    return 0.0 if seg.action == "allow" else 1.0
