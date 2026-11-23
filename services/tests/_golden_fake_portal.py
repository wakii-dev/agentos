"""Generic double of a web PORTAL's JSON API for the offline golden engine (HR-07b T-9).

A ``fetch`` op on the live capability ``portal_session_api`` reads a portal's own API with
the runner's saved login session. Offline the REAL activity runs — path / ``{column}``
slots / ``rows_path`` / per-row mode / Set-Cookie merge — with only its three seams faked:
the catalog row (the origin of the step's ``refresh_url``, as a pack declares its portal),
the session (one fresh synthetic JWT carrying ``ui.login`` / ``ui.orgIn`` claims), the
browser refresh (never reached: no answer is a 401) and the HTTP transport, which answers
from the GOLDEN CASE. The golden declares the double as a mock server
(``golden_config.mock_servers["portal-session"]``) and a case seeds it with
``mock.records["portal-session"] = [{"path": "/app/…", "body": <JSON>}]`` (``POST
/__records`` after ``/__reset``, exactly like MCP records). A path no record answers is a
404 (the activity fails loud ``http_404``). Every GET is counted as a call
``portal-session.<portal>`` so a conclusion can cite the portal as its evidence.
Not modelled: token expiry / refresh, pagination beyond what a record holds (one body per
path, every page; a full page is the activity's ``max_pages`` rule).
"""
from __future__ import annotations

import asyncio
import base64
import copy
import json
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest import mock

#: The mock-server key a golden uses for portal APIs read with a session.
PORTAL_STORE = "portal-session"
ACCESS = "portal_session_api"
RUNNER = "golden.runner@example.test"


def live_portal_ops(spec: dict) -> list[dict]:
    return [op for op in spec.get("operations") or []
            if op.get("kind") == "fetch" and (op.get("params") or {}).get("source") == "live"
            and (op.get("params") or {}).get("access_method") == ACCESS]


def _jwt() -> str:
    def seg(obj: dict) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")
    claims = {"exp": int(time.time() + 3600), "ui": {"login": RUNNER, "orgIn": ["ORG-MOCK"]}}
    return f"{seg({'alg': 'none', 'typ': 'JWT'})}.{seg(claims)}.c2ln"


class _Sessions:
    """The runtime session seam: catalog row, own key, read (fresh token), write."""

    def __init__(self, token_cookie: str, refresh_url: str) -> None:
        from urllib.parse import urlsplit

        self.token_cookie = token_cookie
        parts = urlsplit(refresh_url)  # the catalog row a pack declares (R-21): same origin
        self.origin, self.host = f"{parts.scheme}://{parts.netloc}", parts.hostname or ""

    def portal(self, slug: str, *, tenant_id: str) -> dict:
        return {"source_system": slug, "display_name": slug,
                "login_url": f"{self.origin}/app/login"}

    def session_key(self, store: Any, *, tenant_id: str, owner: str, source_system: str) -> str:
        return f"sess-golden-{source_system}"

    def read(self, key: str, *, chain: str | None, on_behalf_of: str | None) -> dict:
        host = self.host
        cookie = {"name": self.token_cookie, "value": _jwt(), "domain": host, "path": "/"}
        return {"storage_state": {"cookies": [cookie], "origins": []},
                "credential_generation": 1}

    def write(self, *args: Any, **kwargs: Any) -> dict:
        raise AssertionError("golden portal double: no session write expected offline")


class _Audit:
    def audit(self, **_event: Any) -> None:
        return None


class PortalStore:
    """Control surface (``reset`` / ``seed_records`` / ``stats``) + the read. One per golden
    engine; state is per case (``/__reset``)."""

    def __init__(self, server_key: str = PORTAL_STORE) -> None:
        self.server_key = server_key
        self.reset()

    def reset(self) -> None:
        self._bodies: dict[str, Any] = {}
        self._calls: dict[str, int] = {}

    def set_mode(self, qualified: str, mode: str) -> None:
        raise ValueError(f"{self.server_key} has no fixture modes ({qualified}={mode})")

    def seed_records(self, records: Any) -> int:
        if not isinstance(records, list) or not records:
            raise ValueError(f"{self.server_key} records must be a non-empty list")
        for i, rec in enumerate(records):
            if not (isinstance(rec, dict) and str(rec.get("path") or "").startswith("/")
                    and "body" in rec):
                raise ValueError(f"{self.server_key} record [{i}] needs path (/…) + body")
            self._bodies[str(rec["path"])] = copy.deepcopy(rec["body"])
        return len(self._bodies)

    def stats(self) -> dict[str, Any]:
        return {"calls": dict(self._calls), "modes": {}, "idempotency_keys": [],
                "writes": [], "records": len(self._bodies)}

    def _answer(self, portal: str):
        import httpx

        def handler(request: httpx.Request) -> httpx.Response:
            key = f"{self.server_key}.{portal}"
            self._calls[key] = self._calls.get(key, 0) + 1
            if request.url.path not in self._bodies:
                return httpx.Response(404, json={"error": "not found"})
            return httpx.Response(200, json=self._bodies[request.url.path])
        return handler

    def fetch_data(self, *, run_id: str, step_id: str, spec: dict, inputs: dict,
                   tenant: str | None) -> dict:
        """``{op id: DataFrame}`` for every ``portal_session_api`` op of ``spec``."""
        import httpx
        import pandas as pd

        from services.runtime.activities import portal_session_api as psa
        from services.runtime.specs.live_capabilities import validate_live_config
        from services.runtime.tools import http_gateway

        async def pinned(client, url, *, trusted, allow_public_http):
            return "203.0.113.10"

        async def no_refresh(*_a: Any, **_k: Any) -> None:
            return None

        out = {}
        for op in live_portal_ops(spec):
            _, params = validate_live_config(ACCESS, op["params"].get("params"))
            handler = self._answer(str(params["portal"]))
            ctx = {"run_id": run_id, "task_id": step_id, "store": _Audit(),
                   "tenant_id": tenant or "golden",
                   "inputs": {**inputs, "initiator": RUNNER, "_run_chain": tenant or "golden"}}
            with mock.patch.object(http_gateway, "_resolve_pinned", pinned), \
                    ThreadPoolExecutor(1) as pool:  # the golden runner already owns a loop
                result = pool.submit(asyncio.run, psa.portal_session_api(
                    ctx, run_id=run_id, fetch={"params": params},
                    _client_factory=lambda h=handler: httpx.AsyncClient(
                        transport=httpx.MockTransport(h)),
                    _session_api=_Sessions(str(params["token_cookie"]), str(params["refresh_url"])),
                    _refresh=no_refresh)).result()
            out[op["id"]] = pd.DataFrame(result["records"])
        return out

    def run_step(self, engine: Any, run: dict, step: dict, spec: dict, vars_: dict) -> dict:
        """The step on the REAL interpreter, its portal ops answered by :meth:`fetch_data`."""
        from services.runtime.executor import _resolve_value
        from services.tests._golden_fake_engine import _interpret

        data = _resolve_value(step.get("inputs") or {}, vars_, fail_loud=True)
        fetched = self.fetch_data(run_id=run["run_id"], step_id=step["id"], spec=spec,
                                  inputs=data, tenant=engine.tenant)
        return _interpret(spec, data, run["run_id"], step["id"],
                          {**engine.extra, "fetch_data": fetched})


__all__ = ["PORTAL_STORE", "PortalStore", "live_portal_ops"]
