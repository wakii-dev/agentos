#!/usr/bin/env python3
"""fptchat_stub.py — a stand-in for the FPT Chat bot API, in-cluster, kind only.

Spec ``docs/specs/teach-recorded-workflow-e2e.html`` R-13 / R-15 (Verification: "1 tin tới
stub FPT Chat; chạy lại không gửi trùng"). The local overlay points
``AGENTOS_FPTCHAT_BASE_URL`` of api + worker at this Service
(``infra/helm/agentos-{api,worker}/values-local.yaml``), so a local cluster can never
reach the real company chat — a lane counts what WOULD have been sent instead.

The contract is the one ``services/integrations/fptchat/client.py`` speaks:
``POST {base}/bot/<token>/send-message`` with ``{"text", "userEmails"?, "groupId"?}``,
answered ``{"result": {"messageId": …}}``. The token in the path is NEVER stored or
echoed (it may be a real secret on a developer's cluster).

Control routes (ClusterIP only, no Ingress — same containment as ``mcp-mock``):
``GET /__messages`` · ``POST /__reset`` · ``GET /healthz``.

Stdlib only: it runs on the ``mcp-mock:dev`` image with the script mounted from a
ConfigMap (``fptchat_stub.yaml``), so no image is built for it.
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_LOCK = threading.Lock()
_MESSAGES: list[dict] = []
_SEQ = [0]
#: The bot API's path tail this stub answers; anything else is a 404 (fail loud).
_SEND_SUFFIX = "/send-message"
_MAX_BODY = 256 * 1024


class Handler(BaseHTTPRequestHandler):
    server_version = "fptchat-stub/1"

    def log_message(self, fmt: str, *args) -> None:  # noqa: D401 — no request log:
        return  # the path carries the bot token, so it is never written anywhere

    def _json(self, code: int, body: dict) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802 — http.server API
        if self.path == "/healthz":
            self._json(200, {"status": "ok"})
        elif self.path == "/__messages":
            with _LOCK:
                self._json(200, {"messages": list(_MESSAGES)})
        else:
            self._json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802 — http.server API
        if self.path == "/__reset":
            with _LOCK:
                _MESSAGES.clear()
            self._json(200, {"reset": True})
            return
        if "/bot/" not in self.path or not self.path.endswith(_SEND_SUFFIX):
            self._json(404, {"error": "not_found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > _MAX_BODY:
            self._json(400, {"error": "bad_length"})
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except ValueError:
            self._json(400, {"error": "bad_json"})
            return
        if not isinstance(body, dict) or not isinstance(body.get("text"), str) \
                or not (body.get("userEmails") or body.get("groupId")):
            self._json(422, {"error": "text and userEmails|groupId required"})
            return
        with _LOCK:
            _SEQ[0] += 1
            message_id = f"stub-{_SEQ[0]}"
            _MESSAGES.append({"message_id": message_id, "at": time.time(),
                              "user_emails": list(body.get("userEmails") or []),
                              "group_id": body.get("groupId"), "text": body["text"]})
        self._json(200, {"success": True, "result": {"messageId": message_id}})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
