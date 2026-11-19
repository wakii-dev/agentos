"""#2327 prod hardening, app side (audit #2325 H-4, H-27, H-28).

* H-4: production serves no Swagger UI / ReDoc / openapi.json (404); other tiers keep them,
  and ``services/api/app.py`` builds its FastAPI from ``api_docs_kwargs()``.
* H-27: an ``AwaitingLoginError`` logs (``str``) a name-free sentence, never the username nor a
  hash of it; the park log line too. The person still reads their name (``user_message``) on
  the inbox task and on the step's error row (``step_error_text``).
* H-28: the Presidio engine is built at process start (api lifespan + worker prewarm), so the
  first redaction of a new pod is not the one paying for spaCy.
"""
from __future__ import annotations

import ast
import logging
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api.config_environments import API_DOCS_OFF, api_docs_kwargs
from services.runtime.operations.base import AwaitingLoginError
from services.runtime.session_runner_gate import raise_awaiting_login
from services.runtime.workflow_step_policy import step_error_text

ROOT = Path(__file__).resolve().parents[2]
DOC_PATHS = ("/docs", "/redoc", "/openapi.json")


@pytest.mark.parametrize("env", ["production", "prod", "PRODUCTION "])
def test_production_serves_no_api_schema(env: str) -> None:
    assert api_docs_kwargs(env) == API_DOCS_OFF
    client = TestClient(FastAPI(**api_docs_kwargs(env)))
    for path in DOC_PATHS:
        assert client.get(path).status_code == 404, (env, path)


@pytest.mark.parametrize("env", ["development", "ci", "staging"])
def test_other_tiers_keep_the_schema(env: str) -> None:
    assert api_docs_kwargs(env) == {}
    client = TestClient(FastAPI(**api_docs_kwargs(env)))
    assert client.get("/openapi.json").status_code == 200


def test_app_builds_fastapi_from_api_docs_kwargs() -> None:
    """The one FastAPI() of services/api/app.py takes ``**api_docs_kwargs()`` — dropping it
    would re-publish the schema in production."""
    tree = ast.parse((ROOT / "services" / "api" / "app.py").read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "FastAPI"]
    assert len(calls) == 1
    spread = [k.value for k in calls[0].keywords if k.arg is None]
    assert [ast.unparse(v) for v in spread] == ["api_docs_kwargs()"]


@pytest.mark.parametrize("message", [None, "Anh/chị nguyen.van.a chưa đăng ký PAT Jira."])
def test_awaiting_login_logs_no_username_and_the_step_row_keeps_it(caplog, message) -> None:
    person = "nguyen.van.a"
    with pytest.raises(AwaitingLoginError) as info:
        raise_awaiting_login(on_behalf_of=person, source_system="portal",
                             target_url="https://portal.example/login", message=message)
    exc = info.value
    # What the person reads (inbox, awaiting_login status, step row): their name, as before.
    assert person in exc.user_message and step_error_text(exc) == exc.user_message
    if message:
        assert exc.user_message == message
    # What Temporal logs: no name, no hash/handle of it — the system and address only.
    assert person not in str(exc) and "user#" not in str(exc)
    assert "portal" in str(exc) and "https://portal.example/login" in str(exc)
    logger = logging.getLogger("test.h27")
    with caplog.at_level(logging.ERROR, logger="test.h27"):
        try:
            raise exc
        except AwaitingLoginError:
            logger.exception("activity failed")
    assert person not in caplog.text


def test_step_error_text_is_str_for_every_other_error() -> None:
    assert step_error_text(ValueError("boom")) == "boom"


@pytest.mark.asyncio
async def test_park_log_line_names_no_username(caplog) -> None:
    from services.runtime import session_resume

    class _Store:
        def set_run_status(self, *a, **k):
            pass

        def audit(self, *a, **k):
            pass

    async def _task(**_k):
        return "task_1"

    person = "tran.thi.b"
    import services.runtime.human_inbox as inbox
    mp = pytest.MonkeyPatch()
    mp.setattr(session_resume, "_pending_task_for_step", lambda *a, **k: None)
    mp.setattr(inbox, "create_task", _task)
    try:
        with caplog.at_level(logging.INFO, logger=session_resume.logger.name):
            got = await session_resume.park_login_wait(
                _Store(), run_id="r1", tenant_id="t", step_id="s1", on_behalf_of=person,
                source_system="portal", target_url=None, message="m")
    finally:
        mp.undo()
    assert got == "task_1"
    assert "parked awaiting_login" in caplog.text
    assert person not in caplog.text and "task=task_1" in caplog.text


def test_prewarm_builds_the_engine(monkeypatch) -> None:
    from services.runtime.ai import redactor_ner

    calls = []
    monkeypatch.setattr(redactor_ner, "_engine", lambda: calls.append(1) or object())
    assert redactor_ner.prewarm() is True
    assert calls == [1]


def test_prewarm_never_raises_it_logs_counts_and_keeps_the_lazy_path(monkeypatch, caplog) -> None:
    """A broken presidio/spaCy install must not crash-loop the api: ERROR + metric, and the
    lazy build on first use stays (nothing latched by the prewarm)."""
    from services.runtime.ai import redactor_ner
    from services.runtime.ai.metrics import NER_PREWARM

    def _boom():
        raise RuntimeError("spacy model corrupt")

    redactor_ner.reset_state()
    before = NER_PREWARM.labels(outcome="error")._value.get()
    monkeypatch.setattr(redactor_ner, "_engine", _boom)
    with caplog.at_level(logging.ERROR, logger=redactor_ner.logger.name):
        assert redactor_ner.prewarm() is False
    assert NER_PREWARM.labels(outcome="error")._value.get() == before + 1
    assert "NER engine prewarm failed" in caplog.text
    assert redactor_ner.unavailable_reason() == ""  # not latched: first use retries


def test_worker_prewarm_builds_the_ner_engine(monkeypatch) -> None:
    import importlib

    from services.runtime import worker_activities
    from services.runtime.ai import redactor_ner

    calls = []
    monkeypatch.setattr(redactor_ner, "prewarm", lambda: calls.append(1) or True)
    monkeypatch.setattr(importlib, "import_module", lambda _m: None)
    worker_activities._prewarm_heavy_imports()
    assert calls == [1]


def test_api_lifespan_builds_the_ner_engine(monkeypatch) -> None:
    import services.api.app as app_mod
    from services.runtime.ai import redactor_ner

    calls = []
    monkeypatch.setattr(redactor_ner, "prewarm", lambda: calls.append(1) or True)
    with TestClient(app_mod.app):
        pass
    assert calls == [1]
