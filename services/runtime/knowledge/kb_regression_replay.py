"""Nightly replay of the tenant's KB regression set through the REAL chat door (R-3).

Spec kb-learning-loop R-3 / T-3. Harness component: **Validation** — every active case
(:mod:`.kb_regression_store`) is asked again, one by one, on ``POST /kb/chat`` of the
API (``AGENTOS_API_INTERNAL_URL``, the same handler the BFF proxies to: auth, quota,
admission, kill switch, guard in/out, redaction, retrieval, verifier, SSE), as the
tenant's regression-replay identity (:mod:`.kb_regression_identity`). Nothing here
calls the cascade in-process, so nothing can bypass a gate.

* **Transport** — :class:`ServiceChatClient` is the golden runner's
  :class:`~services.runtime.ai.eval.kb_golden_transport.KbChatClient` with ONE hook
  changed (:meth:`token`: the runtime client-credentials token with the replay scope),
  so SSE folding, 429 back-off and the per-identity pacer are the golden run's own.
* **Verdict** — :func:`evaluate` is deterministic on the ``done`` frame: ``answered``
  (citing the expected document when one is set) / an ask-back verdict / ``abstained``.
  A transport fault or ``infra_error`` is ``error`` (not a quality verdict).
* **Rate limit** — strictly sequential, :data:`PAUSE_BETWEEN_TURNS_S` between turns,
  at most :data:`CAP_SETTING` cases per tenant per night (OQ-3, Portal-configurable,
  0 = off), inside :data:`TIME_BUDGET_S` (below the activity timeout, so a slow night
  stops itself instead of being killed mid-write).
* **Kill switch** — read before every turn (``kb_chat_switch.answering_state``, the
  gate's own reader), and a ``paused`` verdict also stops the run: a paused chatbot is
  not a wall of failures.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import date
from typing import Any

from services.runtime.migrations._kb_vocab import INFRA_ERROR, TURN_PAUSED

from . import kb_regression_store as store
from .kb_regression_identity import REPLAY_SCOPE

logger = logging.getLogger("agentos.runtime.knowledge.kb_regression_replay")

#: Admin setting (``kb_settings_store``): max cases replayed per tenant per night.
CAP_SETTING = "kb.regression.max_cases_per_night"
#: B decision OQ-3 (2026-10-29): at most 300 cases per tenant per night.
CAP_DEFAULT = CAP_MAX = 300
#: Sequential pacing between two replay turns of one tenant (GPU courtesy, under quota).
PAUSE_BETWEEN_TURNS_S = 2.0
#: Hard per-turn HTTP timeout (a hung stream is an ``error``, never a hung night).
TURN_TIMEOUT_S = 120.0
#: Wall-clock budget of one run — below the step's activity timeout (3 h).
TIME_BUDGET_S = 2.5 * 3600
#: ``requested_by`` of a nightly run.
NIGHTLY_ACTOR = "kb-lifecycle-daily"
ASK_BACK_VERDICTS = frozenset({"needs_clarify", "needs_scope"})

Ask = Callable[[str], Awaitable[dict[str, Any]]]


class ReplayIdentityUnavailable(RuntimeError):
    """The tenant's replay token could not be minted (client secret missing, or the
    ``kb-regression-replay`` optional scope not provisioned on the runtime client)."""


#: Opens the transport of ONE run inside the run's event loop and yields its ``ask``.
AskSession = Callable[[], AbstractAsyncContextManager[Ask]]


# ── deterministic verdict ────────────────────────────────────────────────────


def cited_documents(done: dict[str, Any]) -> list[int]:
    ids = {c.get("document_id") for c in done.get("citations") or [] if isinstance(c, dict)}
    return sorted(int(i) for i in ids if isinstance(i, int) and not isinstance(i, bool))


def evaluate(case: dict[str, Any], observed: dict[str, Any]) -> dict[str, Any]:
    """``{outcome, reason, verdict, tier, cited_document_ids}`` for one replayed turn.
    ``reason`` is an identifier, never text from the answer."""
    done, error = observed.get("done"), observed.get("error")
    if error or not isinstance(done, dict):
        status = (error or {}).get("status") or (error or {}).get("error") or "no_done"
        return {"outcome": "error", "reason": f"transport_{status}".lower()[:64],
                "verdict": None, "tier": None, "cited_document_ids": []}
    verdict, tier = done.get("verdict"), done.get("tier")
    cited = cited_documents(done)
    base = {"verdict": verdict, "tier": tier, "cited_document_ids": cited}
    if verdict == INFRA_ERROR:
        return {**base, "outcome": "error", "reason": "infra_error"}
    kind, expected_doc = case["expected_kind"], case.get("expected_document_id")
    if kind == "answer_from_document":
        if verdict != "answered":
            return {**base, "outcome": "fail", "reason": f"expected_answer_got_{verdict}"}
        if expected_doc is not None and int(expected_doc) not in cited:
            return {**base, "outcome": "fail", "reason": "answered_without_expected_document"}
        return {**base, "outcome": "pass", "reason": "answered"}
    if kind == "ask_back":
        ok = verdict in ASK_BACK_VERDICTS
        return {**base, "outcome": "pass" if ok else "fail",
                "reason": "asked_back" if ok else f"expected_ask_back_got_{verdict}"}
    if kind == "refuse_correctly":
        ok = verdict == "abstained"
        return {**base, "outcome": "pass" if ok else "fail",
                "reason": "refused" if ok else f"expected_refusal_got_{verdict}"}
    raise ValueError(f"unknown expected kind {kind!r}")


# ── transport (the golden runner's client, service identity) ─────────────────


def _transport_cls():
    from services.runtime.ai.eval.kb_golden_transport import KbChatClient

    class ServiceChatClient(KbChatClient):
        """:class:`KbChatClient` whose identity is the tenant's replay service token."""

        def __init__(self, client: Any, base_url: str, tenant_id: str, *,
                     min_interval_s: float = PAUSE_BETWEEN_TURNS_S) -> None:
            super().__init__(client, base_url, "", min_interval_s=min_interval_s)
            self.tenant_id = tenant_id

        async def token(self, username: str) -> str:
            from services.runtime.keycloak_client import get_runtime_keycloak_client

            minter = get_runtime_keycloak_client(self.tenant_id, scope=REPLAY_SCOPE)
            return await asyncio.to_thread(minter.get_token)

    return ServiceChatClient


def service_client(http: Any, tenant_id: str, *, base_url: str | None = None,
                   min_interval_s: float = PAUSE_BETWEEN_TURNS_S) -> Any:
    """The replay client for ``tenant_id`` on ``http`` (an ``httpx.AsyncClient``)."""
    if base_url is None:
        from services.api.config import get_api_internal_url

        base_url = get_api_internal_url()
    return _transport_cls()(http, base_url.rstrip("/"), tenant_id,
                            min_interval_s=min_interval_s)


async def _ask_once(chat: Any, tenant_id: str, question: str) -> dict[str, Any]:
    from services.infra.metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY

    started = time.perf_counter()
    try:
        observed = await chat.ask(tenant_id, question, conversation_id=None)
    except Exception as exc:  # noqa: BLE001 — a transport fault is this case's ``error``
        logger.warning("kb regression replay: turn transport failed tenant=%s: %s",
                       tenant_id, type(exc).__name__)
        observed = {"done": None, "error": {"error": type(exc).__name__}}
    EXTERNAL_LATENCY.labels("kb_chat", "regression_replay").observe(
        time.perf_counter() - started)
    EXTERNAL_CALLS.labels("kb_chat", "regression_replay",
                          "error" if observed.get("error") else "ok").inc()
    observed["latency_ms"] = int((time.perf_counter() - started) * 1000)
    return observed


# ── one run ──────────────────────────────────────────────────────────────────


def _answering(conn: Any, tenant_id: str) -> bool:
    from services.runtime.migrations._kb_vocab import CHAT_SWITCH_ON

    from .kb_chat_switch import answering_state

    return answering_state(conn, tenant_id).state == CHAT_SWITCH_ON


async def _loop(conn: Any, tenant_id: str, run_id: int, cases: list[dict[str, Any]],
                ask: Ask, *, clock: Callable[[], float]) -> tuple[str, str | None]:
    started = clock()
    for case in cases:
        if not _answering(conn, tenant_id):
            return "stopped", "kill_switch"
        if clock() - started > TIME_BUDGET_S:
            return "stopped", "time_budget"
        observed = await ask(case["question_redacted"])
        if (observed.get("done") or {}).get("verdict") == TURN_PAUSED:
            return "stopped", "kill_switch"
        result = evaluate(case, observed)
        result["latency_ms"] = observed.get("latency_ms")
        store.record_result(conn, tenant_id, run_id, case, result)
        conn.commit()
    return "completed", None


def execute_run(conn: Any, tenant_id: str, run_id: int, session: AskSession, *,
                clock: Callable[[], float] = time.monotonic) -> dict[str, Any]:
    """Replay up to the run's cap of active cases with the ``ask`` that ``session()``
    yields, and close the run. A queued run only (idempotent); an exception marks the
    run ``failed`` and re-raises."""
    run = store.get_run(conn, tenant_id, run_id)
    cases = store.cases_to_replay(conn, tenant_id, int(run["case_cap"]))
    if not store.start_run(conn, tenant_id, run_id, len(cases)):
        return {"outcome": "ok", "skipped": "run_not_queued", "run_id": run_id}
    conn.commit()

    async def main() -> tuple[str, str | None]:
        async with session() as ask:
            return await _loop(conn, tenant_id, run_id, cases, ask, clock=clock)

    try:
        status, stop = asyncio.run(main())
    except BaseException as exc:
        conn.rollback()
        store.finish_run(conn, tenant_id, run_id, status="failed",
                         stop_reason=type(exc).__name__[:64])
        conn.commit()
        raise
    store.finish_run(conn, tenant_id, run_id, status=status, stop_reason=stop)
    conn.commit()
    done = store.get_run(conn, tenant_id, run_id)
    logger.info("kb regression replay tenant=%s run=%s %s (%s) pass=%s fail=%s error=%s",
                tenant_id, run_id, status, stop, done["passed"], done["failed"],
                done["errored"])
    return {"outcome": "ok" if status == "completed" else "partial", "run_id": run_id,
            "status": status, "stop_reason": stop, "cases": len(cases),
            "passed": done["passed"], "failed": done["failed"], "errored": done["errored"]}


def configured_cap() -> int:
    """The Portal value of :data:`CAP_SETTING` (DB override → code default)."""
    from services.runtime import kb_settings_store

    return int(kb_settings_store.effective(CAP_SETTING))


def service_session(tenant_id: str) -> AskSession:
    """The production :data:`AskSession`: one ``httpx.AsyncClient`` per run, asking the
    API's ``/kb/chat`` as the tenant's replay identity."""
    @asynccontextmanager
    async def session() -> AsyncIterator[Ask]:
        import httpx

        async with httpx.AsyncClient(timeout=TURN_TIMEOUT_S) as http:
            chat = service_client(http, tenant_id)
            try:  # mint once up front: a missing scope/secret fails the RUN, not 300 turns
                await chat.token(tenant_id)
            except RuntimeError as exc:  # keycloak_client's fail-loud error (no secret)
                raise ReplayIdentityUnavailable(str(exc)[:200]) from exc

            async def ask(question: str) -> dict[str, Any]:
                return await _ask_once(chat, tenant_id, question)

            yield ask
    return session


def replay(conn: Any, tenant_id: str, today: date, *, run_id: int | None = None,
           session: AskSession | None = None) -> dict[str, Any]:
    """The daily-job step body. ``run_id`` = a queued manual run (Portal "chạy ngay");
    otherwise the tenant's nightly run for ``today`` (created once — idempotent)."""
    if run_id is None:
        cap = configured_cap()
        if cap <= 0:
            return {"outcome": "ok", "skipped": "disabled"}
        if not store.cases_to_replay(conn, tenant_id, 1):
            return {"outcome": "ok", "skipped": "no_cases"}
        run_id = store.create_run(conn, tenant_id, trigger="nightly", day=today, cap=cap,
                                  actor=NIGHTLY_ACTOR)
        if run_id is None:
            return {"outcome": "ok", "skipped": "already_ran", "day": today.isoformat()}
        conn.commit()
    return execute_run(conn, tenant_id, int(run_id), session or service_session(tenant_id))


__all__ = [
    "ASK_BACK_VERDICTS", "CAP_DEFAULT", "ReplayIdentityUnavailable", "CAP_MAX", "CAP_SETTING", "PAUSE_BETWEEN_TURNS_S",
    "TIME_BUDGET_S", "cited_documents", "configured_cap", "evaluate", "execute_run",
    "replay", "service_client", "service_session",
]
