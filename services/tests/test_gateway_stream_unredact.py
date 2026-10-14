"""Golden tests for gateway.stream_unredact — tail-buffer redaction over a stream.

Covers T-1.1 / AC-8.2 (teams-new-ai-native-redesign): a sentinel «NAME_n» may be
CUT BETWEEN two stream chunks; the tail-buffer must restore it at EVERY cut
position, flush certainly-clean text promptly, and fail closed (same contract as
ToolCallOutcome.leftover_tokens) when a complete sentinel cannot be resolved.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.gateway import LeftoverSentinelError, stream_unredact
from services.runtime.ai.redactor import TokenMap


NAME_VALUE = "Alice Nguyen"  # synthetic placeholder, not real PII


def _token_map() -> tuple[TokenMap, str]:
    tm = TokenMap()
    token = tm.get_or_create("NAME", NAME_VALUE)  # «NAME_1»
    return tm, token


# ── Golden: sentinel cut at every position between two chunks ────────────────


def test_sentinel_restored_at_every_cut_position():
    tm, token = _token_map()
    full = f"greetings {token}, how are you?"
    start = full.index(token)
    expected = full.replace(token, NAME_VALUE)

    # Cut INSIDE the sentinel at every internal position (both halves non-empty).
    for cut in range(start + 1, start + len(token)):
        chunks = [full[:cut], full[cut:]]
        out = "".join(stream_unredact(chunks, tm))
        assert out == expected, f"failed at cut={cut} chunks={chunks!r}"


def test_sentinel_restored_with_char_by_char_stream():
    tm, token = _token_map()
    full = f"hello {token} bye"
    out = "".join(stream_unredact(list(full), tm))
    assert out == f"hello {NAME_VALUE} bye"


def test_sentinel_split_across_three_chunks():
    tm, token = _token_map()
    # «NAME_1» spread over three chunks: «NA | ME_ | 1» tail
    chunks = ["sum: «NA", "ME_", "1» done"]
    out = "".join(stream_unredact(chunks, tm))
    assert out == f"sum: {NAME_VALUE} done"


# ── Sentinel at the end-of-stream boundary ───────────────────────────────────


def test_sentinel_at_final_boundary_flushed_at_eof():
    tm, token = _token_map()
    chunks = ["total «NAME_1", "»"]
    out = list(stream_unredact(chunks, tm))
    assert "".join(out) == f"total {NAME_VALUE}"


def test_sentinel_exactly_at_stream_end():
    tm, token = _token_map()
    out = "".join(stream_unredact(["report for ", token], tm))
    assert out == f"report for {NAME_VALUE}"


def test_incomplete_sentinel_prefix_at_eof_flushes_raw():
    tm, _ = _token_map()
    # Never closed — not a resolvable sentinel; emitted as-is at EOF (no PII inside).
    out = "".join(stream_unredact(["tail «NAME"], tm))
    assert out == "tail «NAME"


# ── Pass-through behaviour ───────────────────────────────────────────────────


def test_no_sentinel_passes_through_promptly():
    tm, _ = _token_map()
    # No « anywhere → every chunk flushes immediately, 1:1 (no buffering lag).
    assert list(stream_unredact(["hello ", "world"], tm)) == ["hello ", "world"]


def test_non_sentinel_guillemet_prose_passes_through():
    tm, _ = _token_map()
    # Lowercase after « — not a sentinel prefix → flows through unchanged.
    chunks = ["he said «hel", "lo» to everyone"]
    assert "".join(stream_unredact(chunks, tm)) == "he said «hello» to everyone"


def test_long_uppercase_run_after_guillemet_flushes_past_tail_cap():
    tm, _ = _token_map()
    # Looks sentinel-ish (« + uppercase, never closed) but exceeds the 32-char
    # window → must flush rather than buffer forever.
    text = "«" + "A" * 40
    out = "".join(stream_unredact([text, " end"], tm))
    assert out == text + " end"


def test_multiple_sentinels_restored():
    tm = TokenMap()
    t1 = tm.get_or_create("NAME", "Alice Nguyen")
    t2 = tm.get_or_create("NAME", "Bob Tran")
    chunks = [f"from {t1} ", f"to {t2}", " done"]
    out = "".join(stream_unredact(chunks, tm))
    assert out == "from Alice Nguyen to Bob Tran done"


def test_empty_chunks_are_skipped():
    tm, token = _token_map()
    out = "".join(stream_unredact(["", token[:3], "", token[3:], ""], tm))
    assert out == NAME_VALUE


# ── Fail-closed: leftover sentinel (existing leftover_tokens contract) ────────


def test_unknown_complete_sentinel_fails_closed():
    tm, _ = _token_map()  # map only knows NAME_1
    with pytest.raises(LeftoverSentinelError) as ei:
        list(stream_unredact(["bad «NAME_9» here"], tm))
    assert ei.value.leftover == ["«NAME_9»"]


def test_unknown_sentinel_split_across_chunks_fails_closed():
    tm, _ = _token_map()
    with pytest.raises(LeftoverSentinelError):
        list(stream_unredact(["x «NAME_", "9» y"], tm))


def test_cross_tenant_token_fails_closed():
    # A token registered in tenant B's map does not resolve through tenant A's
    # map (G6 tenant scoping) — the sentinel survives unredact → fail closed.
    tm_a = TokenMap(tenant_id="tenant_a")
    tm_b = TokenMap(tenant_id="tenant_b")
    token = tm_b.get_or_create("NAME", NAME_VALUE)
    with pytest.raises(LeftoverSentinelError):
        list(stream_unredact([f"hi {token}"], tm_a))


# ── Clean text before a failing sentinel is still emitted first ──────────────


def test_clean_prefix_emitted_before_fail_closed():
    tm, token = _token_map()
    received = []
    gen = stream_unredact([f"ok {token} ", "then «NAME_9» boom"], tm)
    with pytest.raises(LeftoverSentinelError):
        for part in gen:
            received.append(part)
    # The first chunk was certainly clean and already flushed/restored.
    assert "".join(received).startswith(f"ok {NAME_VALUE} ")
    # The unresolved sentinel itself was never emitted.
    assert "«NAME_9»" not in "".join(received)
