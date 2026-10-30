"""byot_portal.py — the teach_byot lane's own login portal, IN-CLUSTER (GitLab #1601).

O-5 (spec ``docs/specs/v3-teach-byot.html``) needs a shift whose fetch step replays a SERVER
browser recording, so the replay's session read can park the shift ``awaiting_login``. The
recordings dev EKS mirrors from CI replay real company portals; this site is the lane's
deterministic stand-in: the SAME simulated web system ``sites.py`` gives the teach_recorded
lanes (login form + captcha stub, a work page with a date form, a download), served on a
ClusterIP Service so the recording browser (browser pool) and the replay (worker) reach it.

Deployed by ``infra/eks/byot-mock-portal.yaml`` (ConfigMap = this file + ``sites.py`` +
``byot_portal.json`` + the export file), on the ``mcp-mock`` image: python 3.12, stdlib only.
One difference from ``sites.py``: a signed-out request for the work page is redirected to
``/login`` (see :func:`make_handler`).
Debug/control routes are the ones ``sites.py`` documents (``/__debug/jars``,
``/__control/reset``…). Passwords/captcha are made-up fixture values (byot_portal.json).

    python byot_portal.py --host 0.0.0.0 --port 8000 [--config byot_portal.json]
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import sites  # noqa: E402 - sibling module, mounted next to this file


def site_state(config: dict, root: Path) -> sites.SiteState:
    """The portal as a ``sites.SiteState`` (one account; work page + export as sites.py)."""
    account = config["account"]
    return sites.SiteState(
        name="byot", title=config["title"], captcha=config["captcha"],
        accounts={account["code"]: sites.Account(account["code"], account["password"],
                                                 root / account["file"])},
        work_path=config["work_path"], export_path=config["export_path"])


def make_handler(state: sites.SiteState) -> type[BaseHTTPRequestHandler]:
    """``sites.make_handler`` + what a real portal does that the teach_recorded sites do not
    need: an unauthenticated request for the work page / export is REDIRECTED to ``/login``
    (sites.py renders the form in place, keeping the URL). The platform's session probe
    judges a login by the settled URL (``success_pattern`` = the work path), so a portal
    that never bounces would read every stale cookie as alive."""
    base = sites.make_handler(state)

    class Handler(base):  # type: ignore[misc, valid-type]
        def do_GET(self) -> None:  # noqa: N802 — http.server API
            path = urllib.parse.urlsplit(self.path).path
            if path in (state.work_path, state.export_path):
                sid = sites._cookies(self.headers.get("Cookie")).get(f"{state.name}_sid", "")
                with state.lock:
                    signed_in = sid in state.sessions
                if not signed_in:
                    self.send_response(302)
                    self.send_header("Location", "/login")
                    self.send_header("Content-Length", "0")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return
            super().do_GET()

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--config", default=str(HERE / "byot_portal.json"))
    args = parser.parse_args()
    config_path = Path(args.config)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    state = site_state(config, config_path.parent)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(state))
    print(f"byot portal on {args.host}:{args.port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
