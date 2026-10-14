"""Unit tests for ``agentic_enrich`` — the W7 per-row portal-status + LLM Note loop.

Runs the op against a LOCAL stand-in for the mock-portal (so the per-row HTTP lookup is
real) with the LLM auto-mocked (no API key in the test env → the op's fail-closed
"no-api-key" path), proving the loop iterates every row, records the fetched status, and
emits a Note column — without touching a real portal or a real LLM.
"""
from __future__ import annotations

import asyncio
import http.server
import threading

import pandas as pd
import pytest

from services.runtime.operations.agentic_enrich import execute
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine


def _start_status_server():
    """A tiny HTTP server: GET /order/<id>/status → a deterministic status for <id>."""
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            oid = self.path.split("/")[2] if self.path.startswith("/order/") else "x"
            body = ('{"order":"%s","status":"Da hoan tat - da thu tien"}' % oid).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _ctx():
    return OpContext(expr=ExprEngine(), extra={"_current_op_id": "op_enrich"})


def test_agentic_enrich_per_row_status_and_note():
    srv = _start_status_server()
    try:
        port = srv.server_address[1]
        df = pd.DataFrame({"order": ["A1", "A2", "A3"], "amount": ["10", "20", "30"]})
        out = asyncio.run(execute(
            {"key_column": "order",
             "status_url": f"http://127.0.0.1:{port}/order/{{key}}/status"},
            df, _ctx(),
        ))
        # The loop ran once per row: a fetched status column + a Note column, same row count.
        assert len(out) == 3
        assert "Trang_thai_portal" in out.columns and "Note" in out.columns
        assert all("Da hoan tat" in s for s in out["Trang_thai_portal"])
        # The LLM auto-mocked (no key) → every Note is the labelled simulation placeholder.
        assert all("MÔ PHỎNG" in n for n in out["Note"])
    finally:
        srv.shutdown()


def test_agentic_enrich_fail_soft_on_unreachable_portal():
    # A bad port → each lookup is a RECORDED note, never a chain crash.
    df = pd.DataFrame({"order": ["A1"]})
    out = asyncio.run(execute(
        {"key_column": "order", "status_url": "http://127.0.0.1:1/order/{key}/status"},
        df, _ctx(),
    ))
    assert len(out) == 1 and "lỗi tra cứu" in out["Trang_thai_portal"].iloc[0]


def test_agentic_enrich_requires_key_column_and_url_placeholder():
    df = pd.DataFrame({"order": ["A1"]})
    with pytest.raises(OperationError):
        asyncio.run(execute({"key_column": "missing", "status_url": "http://x/{key}"}, df, _ctx()))
    with pytest.raises(OperationError):
        asyncio.run(execute({"key_column": "order", "status_url": "http://x/no-placeholder"}, df, _ctx()))
