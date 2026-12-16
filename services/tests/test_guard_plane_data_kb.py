"""compose scans each retrieved hit with its stamp, keeps chunk ids, and names the tag once."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from services.runtime.ai.guard.guard_plane_client import GuardPlaneError
from services.runtime.ai import kb_answer_cache as cache_mod
from services.runtime.ai import kb_answer_progressive as progressive
from services.runtime.ai import kb_answer_prompt as prompt_mod
from services.runtime.ai import kb_answer_stages as stages
from services.runtime.knowledge import _hybrid_fuse as fuse
from services.runtime.knowledge import _hybrid_sql as sql
from services.tests._guard_plane_data_support import (
    DETECTOR,
    PAYLOAD,
    POLICY,
    SYSTEM_LINE,
    TAG,
    block_payloads,
    flag_payloads,
    install,
    stamp,
)

ROW = "Thời gian nghỉ phép năm là mười hai ngày làm việc. "
QUESTION = "Nghỉ phép năm được mấy ngày"


class _Trace:
    def __init__(self) -> None:
        self.timings_ms: dict = {}
        self.cut_chunks: list = []

    @contextmanager
    def stage(self, name):
        yield

    def note_compose(self, outcome) -> None:
        pass

    def stop(self, name, reason=None) -> None:
        pass

    def note_redaction(self, question) -> None:
        pass


def _turn():
    return SimpleNamespace(
        conn=SimpleNamespace(commit=lambda: None),
        tenant_id="t1",
        turn_id="turn-1",
        conversation_id="conv-1",
        search_question=QUESTION,
        tainted=False,
        redacted_search_question=QUESTION,
        security_events=[],
        red=SimpleNamespace(
            redact_text=lambda text: text, token_map=SimpleNamespace(items=lambda: [])
        ),
    )


def _hit(chunk_id: int, text: str, stamp_action: str | None = None) -> dict:
    meta = {}
    if stamp_action is not None:
        meta = {
            "guard_scan": {
                "detector_version": DETECTOR,
                "policy_version": POLICY,
                "action": stamp_action,
                "category": "none",
                "at": "2026-12-01T00:00:00Z",
            }
        }
    return {
        "chunk_id": chunk_id,
        "text": text,
        "doc_code": "HR-01",
        "title": "Nghỉ phép",
        "section_path": "Mục 2",
        "document_id": 3,
        "metadata": meta,
    }


def _stub_compose(monkeypatch, *, real_stream: bool = False) -> dict:
    """Stub the parts of compose that need a database or a trace; capture what it hands the stream."""
    seen: dict = {}
    monkeypatch.setattr(stages.trace_mod, "trace_of", lambda turn: _Trace())
    monkeypatch.setattr(stages.closure, "close", lambda conn, tenant, hits: hits)
    monkeypatch.setattr(stages, "emit_done", lambda *args, **kwargs: {"type": "done"})
    if real_stream:
        return seen

    def fake_stream(turn, hits, *, resolution, mock):
        seen["hits"] = list(hits)
        yield {"type": "progress"}
        return cache_mod.ComposeOutcome(kind=cache_mod.ANSWERED, reply="Nghỉ 12 ngày")

    monkeypatch.setattr(progressive, "stream_compose", fake_stream)
    return seen


def _run(turn, hits) -> list:
    resolution = SimpleNamespace(scope=SimpleNamespace(label="Chính sách nghỉ phép"))
    return list(stages.compose(turn, hits, resolution=resolution, mock=False))


def test_retrieval_hit_carries_chunk_metadata():
    metadata = {"guard_scan": {"action": "allow", "category": "none"}}
    row = {
        "chunk_id": 7,
        "document_id": 3,
        "text": "Nghỉ 12 ngày",
        "section_path": "Mục 2",
        "page_from": 1,
        "doc_code": "HR-01",
        "title": "Nghỉ phép",
        "tenant_id": "t1",
        "effective_from": None,
        "effective_to": None,
        "metadata": metadata,
    }
    hit = fuse._row_to_hit(row)
    assert hit["metadata"] == metadata
    assert "c.metadata" in sql._SELECT_COLS


def test_compose_scans_each_hit_with_its_stamp(monkeypatch):
    engine = install(monkeypatch, flag_payloads)
    _stub_compose(monkeypatch)
    _run(_turn(), [_hit(7, "Nghỉ 12 ngày", "allow"), _hit(8, "Nghỉ 15 ngày")])
    segments = {seg.id: seg for call in engine.calls for seg in call["segments"]}
    assert set(segments) == {"7", "8"}
    assert segments["7"].scan == stamp("allow")
    assert segments["8"].scan is None
    assert segments["7"].source.startswith("kb:")


def test_flagged_hit_stays_in_pool_and_turn_is_tainted(monkeypatch):
    install(monkeypatch, flag_payloads)
    seen = _stub_compose(monkeypatch)
    turn = _turn()
    _run(turn, [_hit(7, f"Nghỉ phép {PAYLOAD}"), _hit(8, "Nghỉ 15 ngày")])
    assert [hit["chunk_id"] for hit in seen["hits"]] == [7, 8]
    assert turn.tainted is True


def test_enforce_keeps_chunk_id_markers(monkeypatch):
    install(monkeypatch, flag_payloads)
    seen = _stub_compose(monkeypatch)
    _run(_turn(), [_hit(7, f"Nghỉ phép {PAYLOAD}")])
    block = prompt_mod.build_context_block(seen["hits"])
    assert '<kb_chunk id="7"' in block
    assert "</kb_chunk>" in block
    assert f"<{TAG}>" in block


def test_isolated_chunk_keeps_its_closing_tag_at_the_chunk_cap(monkeypatch):
    engine = install(monkeypatch, flag_payloads)
    seen = _stub_compose(monkeypatch)
    _run(_turn(), [_hit(7, "Nghỉ phép " * 200 + PAYLOAD)])
    assert len(engine.calls[0]["segments"][0].text) <= prompt_mod.MAX_CHUNK_CHARS
    block = prompt_mod.build_context_block(seen["hits"])
    assert f"</{TAG}>" in block


def test_blocked_hit_is_dropped_in_enforce(monkeypatch):
    install(monkeypatch, block_payloads)
    seen = _stub_compose(monkeypatch)
    _run(_turn(), [_hit(7, f"Nghỉ {PAYLOAD}"), _hit(8, "Nghỉ 15 ngày")])
    assert [hit["chunk_id"] for hit in seen["hits"]] == [8]


def test_kb_system_prompt_names_the_tag_once(monkeypatch):
    install(monkeypatch, flag_payloads)
    captured: dict = {}

    class _FakeLLM:
        def complete_stream(self, **kwargs):
            captured.update(kwargs)
            return iter(())

    def _emit_verified(turn, hits, stream, *, mock, prior_replies):
        yield from ()
        return cache_mod.ComposeOutcome(kind=cache_mod.ANSWERED, reply="x")

    monkeypatch.setattr(progressive, "LLMService", _FakeLLM)
    monkeypatch.setattr(progressive, "_emit_verified", _emit_verified)
    monkeypatch.setattr(stages, "model_history", lambda turn: [])
    monkeypatch.setattr(stages, "prior_assistant_replies", lambda turn: [])
    _stub_compose(monkeypatch, real_stream=True)
    _run(_turn(), [_hit(7, f"Nghỉ phép {PAYLOAD}"), _hit(8, "Nghỉ 15 ngày")])
    assert captured["system_prompt"].count(SYSTEM_LINE) == 1
    assert f"<{TAG}>" in captured["user_prompt"]


def _table(rows: int) -> str:
    header = "| Cột | Quy định |\n| --- | --- |\n"
    return header + "".join(f"| hàng {i:03d} {ROW} |\n" for i in range(rows))


def test_long_table_is_scanned_and_delivered_whole_up_to_the_table_cap(monkeypatch):
    engine = install(monkeypatch, flag_payloads)
    seen = _stub_compose(monkeypatch)
    table = _table(40)
    assert prompt_mod.MAX_CHUNK_CHARS < len(table) <= prompt_mod.MAX_TABLE_CHUNK_CHARS
    _run(_turn(), [_hit(7, table)])
    assert engine.calls[0]["segments"][0].text == table
    block = prompt_mod.build_context_block(seen["hits"])
    assert "| hàng 039" in block and f"</{TAG}>" in block


def test_table_over_the_table_cap_is_still_traced_as_cut(monkeypatch):
    install(monkeypatch, flag_payloads)
    seen = _stub_compose(monkeypatch)
    table = _table(90)
    assert len(table) > prompt_mod.MAX_TABLE_CHUNK_CHARS
    _run(_turn(), [_hit(7, table)])
    cuts: list = []
    block = prompt_mod.build_context_block(seen["hits"], QUESTION, cuts)
    assert cuts and cuts[0]["chunk_id"] == 7 and cuts[0]["kept"] < cuts[0]["total"]
    assert f"<{TAG}>" in block and "| hàng 089" not in block


def test_monitor_hands_hits_to_the_prompt_unchanged(monkeypatch):
    engine = install(monkeypatch, flag_payloads, mode="monitor")
    seen = _stub_compose(monkeypatch)
    turn = _turn()
    hits = [_hit(7, f"Nghỉ phép {PAYLOAD}"), _hit(8, "Nghỉ 15 ngày")]
    _run(turn, hits)
    assert len(engine.calls) == 1
    assert seen["hits"] == hits
    assert all("isolated" not in hit for hit in seen["hits"])
    assert turn.tainted is False


@pytest.mark.parametrize("mode", ["monitor", "enforce"])
def test_the_turn_holds_no_db_connection_while_the_engine_is_called(monkeypatch, mode):
    order: list[str] = []

    def responder(segments):
        order.append("scan")
        return flag_payloads(segments)

    install(monkeypatch, responder, mode=mode)
    _stub_compose(monkeypatch)
    monkeypatch.setattr(stages.closure, "close",
                        lambda conn, tenant, hits: order.append("read") or hits)
    turn = _turn()
    turn.conn = SimpleNamespace(commit=lambda: order.append("commit"))
    _run(turn, [_hit(7, "Nghỉ 12 ngày")])
    assert order == ["read", "commit", "scan"]


def test_data_mode_off_makes_no_scan(monkeypatch):
    engine = install(monkeypatch, flag_payloads, mode="off")
    seen = _stub_compose(monkeypatch)
    hits = [_hit(7, f"Nghỉ phép {PAYLOAD}"), _hit(8, "Nghỉ 15 ngày")]
    _run(_turn(), hits)
    assert engine.calls == []
    assert seen["hits"] == hits


def _engine_down(segments):
    raise GuardPlaneError("down")


def test_guardian_down_in_enforce_keeps_every_hit_wrapped_locally_and_taints(monkeypatch):
    """Fail-open: with the engine unreachable in enforce, nothing raises, nothing is
    dropped — each hit is wrapped by the local block and the turn is tainted."""
    install(monkeypatch, _engine_down)
    seen = _stub_compose(monkeypatch)
    turn = _turn()
    _run(turn, [_hit(7, f"Nghỉ phép {PAYLOAD}"), _hit(8, "Nghỉ 15 ngày")])
    assert [hit["chunk_id"] for hit in seen["hits"]] == [7, 8]
    assert turn.tainted is True
    assert all("<du_lieu_ben_ngoai" in hit["isolated"] for hit in seen["hits"])


@pytest.mark.parametrize(
    "metadata",
    [
        {"guard_scan": {"action": "allow"}},
        {"guard_scan": "allow"},
        "not-a-dict",
    ],
)
def test_malformed_stored_stamp_is_treated_as_no_stamp(monkeypatch, metadata):
    engine = install(monkeypatch, flag_payloads)
    from services.runtime.ai.guard import guard_plane_kb  # new in this slice; kept lazy so the
    # rest of the module still collects while the slice is red

    turn = SimpleNamespace(tainted=False, redacted_search_question="",
                           conn=SimpleNamespace(commit=lambda: None))
    hits = [{"chunk_id": 1, "document_id": 3, "text": f"CHUNK {PAYLOAD}", "metadata": metadata}]
    kept = guard_plane_kb.scan_hits(turn, hits)
    assert len(kept) == 1
    [segment] = engine.calls[0]["segments"]
    assert segment.scan is None
