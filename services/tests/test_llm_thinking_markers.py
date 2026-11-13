"""Gateway strips a model's reasoning-channel markers — BOTH provider paths (AD-6).

Spec: ``docs/specs/v3-teach-byot.html`` (AD-6) · handoff ``docs/_handoff/v3-fix-teach-done.md``.

What this pins. A self-hosted reasoning model emitted its channel control tokens into
the VISIBLE content and the leak was persisted into a chat transcript (real data from
the cluster, session ``ts_…``)::

    "<|channel>thought\\n<channel|><|channel>thought\\n<channel|>Em đã dựng xong đội …"

The fix lives in the GATEWAY (``llm_thinking_markers``, called by
``llm_openai_compat.invoke_openai_compat`` + ``llm_openai_compat_stream`` ), because
every feature funnels through it — a per-surface regex in ``routes_teams_chat`` would
be a consumer-side patch for a producer bug (rules §13.3.4). These tests therefore
assert through the two gateway entry points, not only the pure helper, so deleting the
gateway wiring — not just the helper — turns them red.

No model, no cluster: the HTTP layer is stubbed, so the suite stays deterministic.
"""
from __future__ import annotations

import json

import httpx
import pytest

from services.runtime.ai.llm_openai_compat import invoke_openai_compat
from services.runtime.ai.llm_openai_compat_stream import END_EVENT, stream_openai_compat
from services.runtime.ai.llm_thinking_markers import (
    ThinkingMarkerFilter,
    strip_thinking_markers,
)

#: The exact leak observed in production data (two unpaired channel pairs, then the answer).
LEAK = "<|channel>thought\n<channel|><|channel>thought\n<channel|>Em đã dựng xong đội ngũ AI."
ANSWER = "Em đã dựng xong đội ngũ AI."


# ── The deterministic transform ─────────────────────────────────────────────

@pytest.mark.parametrize(
    "raw,expected",
    [
        (LEAK, ANSWER),
        ("<think>kế hoạch nội bộ</think>Chào anh chị.", "Chào anh chị."),
        ("<THINK>x</THINK>Có 3 bước.", "Có 3 bước."),
        ("<thinking>a</thinking>\n\nKết quả: 5", "Kết quả: 5"),
        ("<reasoning>r</reasoning>ok", "ok"),
        # harmony-style: a non-final channel runs until the next control token.
        ("<|channel|>analysis<|message|>nội bộ<|end|><|channel|>final<|message|>Xong.", "Xong."),
        # an unpaired opener must NOT swallow the answer — drop the tag only.
        ("<think>Đang nghĩ… câu trả lời là 42", "Đang nghĩ… câu trả lời là 42"),
        ("<|channel>thought", ""),
    ],
)
def test_markers_are_removed_from_visible_text(raw: str, expected: str) -> None:
    assert strip_thinking_markers(raw) == expected


def test_text_without_markers_is_returned_byte_identical() -> None:
    """The common case must be untouched — including interior whitespace."""
    clean = "Dòng 1\n\n  Dòng 2 với <3 và a|b  "
    assert strip_thinking_markers(clean) is clean


def test_angle_text_that_is_not_a_control_token_is_kept() -> None:
    """A CLOSED control-word list: arbitrary ``<|x|>`` is real content, never stripped."""
    assert strip_thinking_markers("so sánh a <|b|> c") == "so sánh a <|b|> c"
    assert strip_thinking_markers("dùng <tag> nhé") == "dùng <tag> nhé"


# ── Streaming: a marker split across SSE chunks ─────────────────────────────

def test_stream_filter_holds_back_a_marker_split_across_deltas() -> None:
    f = ThinkingMarkerFilter()
    out = "".join([f.feed("<|chan"), f.feed("nel>thou"), f.feed("ght\n<chan"),
                   f.feed("nel|>Xin"), f.feed(" chào"), f.flush()])
    assert out == "Xin chào"


def test_stream_filter_never_emits_text_it_would_later_retract() -> None:
    """Nothing after an UNCLOSED opener may be emitted: if the closer arrives, that
    text was reasoning. Only ``flush`` (end of stream) releases it, as an orphan."""
    f = ThinkingMarkerFilter()
    assert f.feed("<think>") == ""
    assert f.feed("kế hoạch nội bộ") == ""        # still pending — could be a block
    assert f.feed("</think>Đáp án: 42") == "Đáp án: 42"
    assert f.flush() == ""


def test_stream_filter_releases_an_unclosed_block_as_an_orphan_on_flush() -> None:
    """A model that never closes its tag must not cost the user the answer."""
    f = ThinkingMarkerFilter()
    streamed = f.feed("<think>Đang nghĩ… câu trả lời là 42") + f.flush()
    assert streamed == "Đang nghĩ… câu trả lời là 42"


# ── The NAME a token absorbs (senior review 2026-10-18) ─────────────────────

@pytest.mark.parametrize(
    "raw,expected",
    [
        # A harmony ROLE is control plane too: `<|start|>assistant` must go whole.
        ("<|start|>assistant<|channel|>final<|message|>Xong.", "Xong."),
        ("<|start|>assistant<|channel|>analysis<|message|>nội bộ<|end|>"
         "<|start|>assistant<|channel|>final<|message|>Đáp án.", "Đáp án."),
        # …but a token that absorbs NOTHING must not eat the first word of the answer:
        # `final`/`analysis` are CHANNEL names, they belong to `<|channel|>` only.
        ("<|message|>Final report: 12 dòng", "Final report: 12 dòng"),
        ("<|message|>Analysis of the ledger", "Analysis of the ledger"),
    ],
)
def test_a_token_absorbs_only_the_name_that_belongs_to_it(raw: str, expected: str) -> None:
    """Red when the channel-name / role-name lists are merged back into one: the merge
    both LEAKS ``assistant`` into the answer and EATS a leading "Final"/"Analysis"."""
    assert strip_thinking_markers(raw) == expected


def test_stream_does_not_garble_text_when_a_name_is_split_across_deltas() -> None:
    """``<|channel|>`` + ``"f"`` can still become ``final`` — a name the strip absorbs.

    Emitting the ``f`` and re-deriving the clean text one delta later moved the
    already-emitted prefix and the user read ``"fnswer here"``. Red when
    ``_unsettled_name_start`` is removed from ``_pending_from``.
    """
    f = ThinkingMarkerFilter()
    out = "".join([f.feed("<|channel|>f"), f.feed("inal<|message|>Answer here"), f.flush()])
    assert out == "Answer here"

    g = ThinkingMarkerFilter()
    role_split = "".join([g.feed("<|start|>assist"), g.feed("ant<|channel|>final"),
                          g.feed("<|message|>Rồi"), g.flush()])
    assert role_split == "Rồi"


def test_stream_emits_the_final_channel_answer_incrementally() -> None:
    """The ``final`` channel carries the ANSWER, so its marker is NOT a block opener.

    An opener that can never close (the block only drops analysis/thought/commentary)
    froze the filter at that index: every delta stayed pending and the whole answer
    arrived in one burst at ``flush``. Red when ``final`` returns to the block opener.
    """
    f = ThinkingMarkerFilter()
    assert f.feed("<|channel|>final<|message|>Xin ") == "Xin "
    assert f.feed("chào anh") == "chào anh"
    assert f.flush() == ""


# ── Through the BLOCKING gateway entry point ────────────────────────────────

def _blocking_response(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
              "usage": {"prompt_tokens": 7, "completion_tokens": 11}},
        # httpx refuses raise_for_status() on a response with no request attached.
        request=httpx.Request("POST", "http://endpoint/v1/chat/completions"),
    )


def test_blocking_gateway_returns_text_without_markers(monkeypatch) -> None:
    monkeypatch.setattr(
        httpx.Client, "post",
        lambda self, url, json=None, headers=None: _blocking_response(LEAK),
    )
    text, usage, _raw = invoke_openai_compat(
        base_url="http://endpoint/v1", model="m", system_prompt="s", user_prompt="u",
    )
    assert text == ANSWER
    assert usage["input_tokens"] == 7 and usage["output_tokens"] == 11


# ── Through the STREAMING gateway entry point ──────────────────────────────

class _FakeStream:
    """Minimal httpx streaming-response stand-in (same surface the gateway uses)."""

    def __init__(self, lines: list[str]) -> None:
        self._lines = lines
        self.status_code = 200

    def __enter__(self):  # noqa: D105
        return self

    def __exit__(self, *_exc):  # noqa: D105
        return False

    def read(self) -> bytes:
        return b""

    def raise_for_status(self) -> None:
        return None

    def iter_lines(self):
        yield from self._lines


def _sse(deltas: list[str]) -> list[str]:
    lines = [
        "data: " + json.dumps({"choices": [{"delta": {"content": d}}]}, ensure_ascii=False)
        for d in deltas
    ]
    lines.append("data: " + json.dumps(
        {"choices": [{"delta": {}, "finish_reason": "stop"}],
         "usage": {"prompt_tokens": 3, "completion_tokens": 5}}))
    lines.append("data: [DONE]")
    return lines


def test_streaming_gateway_emits_no_marker_in_deltas_or_final_text(monkeypatch) -> None:
    """Both halves matter: the DELTAS feed the SSE the user watches, the END text is
    what gets PERSISTED into the chat transcript (where the leak was found)."""
    deltas = ["<|chan", "nel>thought\n<chan", "nel|>", "Em đã dựng ", "xong đội ngũ AI."]
    monkeypatch.setattr(
        httpx.Client, "stream",
        lambda self, method, url, json=None, headers=None: _FakeStream(_sse(deltas)),
    )
    events = list(stream_openai_compat(
        base_url="http://endpoint/v1", model="m", system_prompt="s", user_prompt="u",
    ))
    streamed = "".join(e["text"] for e in events if e.get("type") == "text")
    end = next(e for e in events if e.get("type") == END_EVENT)
    assert "channel" not in streamed and "thought" not in streamed
    assert streamed == "Em đã dựng xong đội ngũ AI."
    assert end["text"] == streamed  # persisted text == what the user saw
    assert end["usage"]["output_tokens"] == 5
