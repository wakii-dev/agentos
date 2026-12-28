"""Automated checks for Option A: single-spine SF1 isolation + RAI fail-safe."""
from __future__ import annotations

import asyncio
import json
import socket
import urllib.error
from unittest.mock import patch

import unittest
from fastapi import HTTPException

from services.api import rai_mcp, sf1_mcp


class SingleSpineSf1Tests(unittest.TestCase):
    def test_no_team_chat_tools_in_sf1_catalog(self) -> None:
        names = {t["name"] for t in sf1_mcp.TOOL_CATALOG}
        for forbidden in ("rooms.list", "rooms.get", "messages.list", "room.create", "chat.send", "sql.exec"):
            self.assertNotIn(forbidden, names)
        for required in ("tickets.list", "tickets.timeline", "gates.list", "rai.status", "bots.list"):
            self.assertIn(required, names)

    def test_validate_client_id_blocks_traversal(self) -> None:
        for bad in ("", "../etc", "org/a", "org\\b", ".hidden"):
            with self.assertRaises(ValueError):
                sf1_mcp.validate_client_id(bad)
        self.assertEqual(sf1_mcp.validate_client_id("org_demo_fpt"), "org_demo_fpt")

    def test_cross_tenant_denied(self) -> None:
        claims = {"sub": "user@alpha.local", "role": "member"}
        with patch.object(sf1_mcp, "org_role", return_value=""):
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(sf1_mcp.dispatch_sf1_tool("tickets.list", {"orgId": "org_beta"}, claims))
            self.assertEqual(ctx.exception.status_code, 403)

    def test_chat_only_bot_filter(self) -> None:
        agents = [
            {"id": "c1", "kind": "chat"},
            {"id": "c2"},
            {"id": "t1", "kind": "terminal"},
            {"id": "a1", "kind": "automation"},
        ]
        filtered = sf1_mcp._filter_chattable_agents(agents)
        self.assertEqual([a["id"] for a in filtered], ["c1", "c2"])


class RaiFailSafeTests(unittest.TestCase):
    def setUp(self) -> None:
        rai_mcp._CONFIG_CACHE.clear()
        rai_mcp._HEALTH_CACHE.clear()

    def test_url_validation_blocks_insecure_and_metadata(self) -> None:
        self.assertEqual(rai_mcp.validate_mcp_url("https://rai.frt.vn/mcp/"), "https://rai.frt.vn/mcp")
        self.assertEqual(rai_mcp.validate_mcp_url("http://127.0.0.1:9999/mcp"), "http://127.0.0.1:9999/mcp")
        for bad in ("http://evil.example.com/mcp", "https://169.254.169.254/latest", "ftp://rai.frt.vn/mcp"):
            with self.assertRaises(ValueError):
                rai_mcp.validate_mcp_url(bad)

    def test_missing_jwt_fails_safe_without_deadlock(self) -> None:
        with patch.dict("os.environ", {"AGENTOS_RAI_MCP_JWT": "", "RAI_MCP_JWT": ""}, clear=False), \
             patch.object(rai_mcp, "read_brain", return_value=None), \
             patch.object(rai_mcp, "_safe_audit_rai"):
            res = asyncio.run(rai_mcp.fetch_rai_guidance("org_a", "tk_1", "shape", "spec"))
            self.assertFalse(res["available"])
            self.assertEqual(res["status"], "not_configured")
            self.assertFalse(res["deadlocked"])
            self.assertEqual(res["touchpoint"], "b3_shape")

    def test_401_expired_jwt_and_timeout_and_500_fail_safe(self) -> None:
        def raise_401(*_a, **_k):
            raise urllib.error.HTTPError("https://rai.frt.vn/mcp", 401, "Unauthorized", {}, None)  # type: ignore[arg-type]

        def raise_timeout(*_a, **_k):
            raise socket.timeout("timed out")

        def raise_500(*_a, **_k):
            raise urllib.error.HTTPError("https://rai.frt.vn/mcp", 500, "Server Error", {}, None)  # type: ignore[arg-type]

        with patch.dict("os.environ", {"AGENTOS_RAI_MCP_JWT": "dummy-test-token"}, clear=False), \
             patch.object(rai_mcp, "read_brain", return_value=None), \
             patch.object(rai_mcp, "_safe_audit_rai"):
            for fn, expected in ((raise_401, "auth_expired"), (raise_timeout, "timeout"), (raise_500, "upstream_error")):
                res = asyncio.run(rai_mcp.fetch_rai_guidance("org_a", "tk_2", "build", "spec", http_call=fn))
                self.assertFalse(res["available"])
                self.assertEqual(res["status"], expected)
                self.assertFalse(res["deadlocked"])

    def test_escalate_policy_marks_escalate_without_deadlock(self) -> None:
        cfg = {"enabled": True, "mcpUrl": "https://rai.frt.vn/mcp", "timeoutS": 3.0, "fallbackPolicy": "escalate"}
        with patch.dict("os.environ", {"AGENTOS_RAI_MCP_JWT": "dummy-test-token"}, clear=False), \
             patch.object(rai_mcp, "read_brain", return_value=cfg), \
             patch.object(rai_mcp, "_safe_audit_rai"):
            def fail_net(*_a, **_k):
                raise urllib.error.URLError("dns failed")

            res = asyncio.run(rai_mcp.fetch_rai_guidance("org_esc", "tk_3", "quality_gate", "spec", http_call=fail_net))
            self.assertFalse(res["available"])
            self.assertEqual(res["status"], "unreachable")
            self.assertTrue(res["escalate"])
            self.assertFalse(res["deadlocked"])

    def test_valid_response_returns_guidance_and_hides_token_in_status(self) -> None:
        secret = "super-secret-jwt-value-xyz"

        def ok_call(*_a, **_k):
            return {"jsonrpc": "2.0", "id": "1", "result": {"guidance": "Check edge cases for auth."}}

        with patch.dict("os.environ", {"AGENTOS_RAI_MCP_JWT": secret}, clear=False), \
             patch.object(rai_mcp, "read_brain", return_value=None), \
             patch.object(rai_mcp, "_safe_audit_rai"):
            res = asyncio.run(rai_mcp.fetch_rai_guidance("org_ok", "tk_4", "shape", "spec", http_call=ok_call))
            self.assertTrue(res["available"])
            self.assertEqual(res["status"], "ok")
            self.assertIn("edge cases", res["guidance"])
            st = rai_mcp.public_rai_status("org_ok")
            self.assertTrue(st["tokenConfigured"])
            self.assertNotIn(secret, json.dumps(st))


if __name__ == "__main__":
    unittest.main()
