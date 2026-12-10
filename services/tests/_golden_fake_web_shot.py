"""Offline double of the live capability ``web_page_screenshot`` for the golden engine
(GitLab #2895) — no browser, no network, no object store.

On the platform the activity (``activities/web_page_screenshot.py``) opens a public page in
the browser pool and stores a PNG. Offline the golden declares this double as a mock server
(``golden_config.mock_servers["web-page-shot"]``) and a case seeds it, after ``/__reset``,
exactly like MCP records::

    mock.records["web-page-shot"] = [
      {"url": "https://fptshop.com.vn/...", "row": {name, ref, filename, size_bytes, sha256,
                                                      url, status, title, clipped}},
      {"url": "https://ci-estore-v2.fptshop.com.vn/...", "error": "<why the page cannot be shot>"},
      {"row": {...}}                       # no ``url`` ⇒ answers any page not matched above
    ]

Reused from the platform, not re-implemented: the param validation
(``validate_live_config``), the file-name pattern, the URL rule (https + allowlist +
internal host — ``validate_page_url``) and ``${name}`` run-input resolution. A page with no
record is a test bug (``AssertionError``); an ``error`` record raises the activity's own
:class:`PageShotError`, so the step fails as it does on EKS. Every shot is counted as a call
``web-page-shot.<host>`` in ``__stats``.
"""
from __future__ import annotations

import copy
from typing import Any

WEB_SHOT_STORE = "web-page-shot"
ACCESS = "web_page_screenshot"
_ROW_KEYS = ("name", "ref", "filename", "size_bytes", "sha256", "url", "status", "title", "clipped")


def live_shot_ops(spec: dict) -> list[dict]:
    return [op for op in spec.get("operations") or []
            if op.get("kind") == "fetch" and (op.get("params") or {}).get("source") == "live"
            and (op.get("params") or {}).get("access_method") == ACCESS]


class WebShotStore:
    """Control surface (``reset`` / ``seed_records`` / ``stats``) + the read."""

    def __init__(self, server_key: str = WEB_SHOT_STORE) -> None:
        self.server_key = server_key
        self.reset()

    def reset(self) -> None:
        self._records: list[dict[str, Any]] = []
        self._calls: dict[str, int] = {}

    def set_mode(self, qualified: str, mode: str) -> None:
        raise ValueError(f"{self.server_key} has no fixture modes ({qualified}={mode})")

    def seed_records(self, records: Any) -> int:
        if not isinstance(records, list) or not records:
            raise ValueError(f"{self.server_key} records must be a non-empty list")
        for i, rec in enumerate(records):
            ok = isinstance(rec, dict) and (isinstance(rec.get("row"), dict) != isinstance(rec.get("error"), str))
            if not ok:
                raise ValueError(f"{self.server_key} record [{i}] needs exactly one of row (object) / error (text)")
            if isinstance(rec.get("row"), dict) and not set(_ROW_KEYS) <= set(rec["row"]):
                raise ValueError(f"{self.server_key} record [{i}] row needs {list(_ROW_KEYS)}")
            self._records.append(copy.deepcopy(rec))
        return len(self._records)

    def stats(self) -> dict[str, Any]:
        return {"calls": dict(self._calls), "modes": {}, "idempotency_keys": [], "writes": [],
                "records": len(self._records)}

    def _answer(self, url: str) -> dict[str, Any]:
        exact = [r for r in self._records if r.get("url") == url]
        generic = [r for r in self._records if not r.get("url")]
        found = (exact or generic or [None])[0]
        if found is None:
            raise AssertionError(f"{self.server_key}: no record answers {url!r} (seed mock.records)")
        return found

    def fetch_data(self, *, step_id: str, spec: dict, inputs: dict) -> dict:
        """``{op id: DataFrame}`` for every ``web_page_screenshot`` op of ``spec``."""
        import pandas as pd

        from services.runtime.activities import web_page_screenshot as wps
        from services.runtime.specs.live_capabilities import validate_live_config
        from services.api.config_infra import get_page_shot_allowed_hosts

        out = {}
        for op in live_shot_ops(spec):
            _, params = validate_live_config(ACCESS, op["params"].get("params"))
            url = wps.resolve_run_input(params["url"], inputs)
            wps.check_filename(wps.resolve_run_input(params["filename"], inputs))
            host = wps.validate_page_url(url, get_page_shot_allowed_hosts())
            self._calls[f"{self.server_key}.{host}"] = self._calls.get(f"{self.server_key}.{host}", 0) + 1
            answer = self._answer(url)
            if "error" in answer:
                raise wps.PageShotError("error", f"{host}: {answer['error']}")
            out[op["id"]] = pd.DataFrame([answer["row"]])
        return out

    def run_step(self, engine: Any, run: dict, step: dict, spec: dict, vars_: dict) -> dict:
        """The step on the REAL interpreter, its shot ops answered by :meth:`fetch_data`."""
        from services.runtime.executor import _resolve_value
        from services.tests._golden_fake_engine import _interpret

        data = _resolve_value(step.get("inputs") or {}, vars_, fail_loud=True)
        fetched = self.fetch_data(step_id=step["id"], spec=spec, inputs=data)
        return _interpret(spec, data, run["run_id"], step["id"],
                          {**engine.extra, "fetch_data": fetched})


__all__ = ["WEB_SHOT_STORE", "WebShotStore", "live_shot_ops"]
