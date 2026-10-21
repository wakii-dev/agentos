"""The content guard's model seam, doubled — so an eval run never calls out.

Why this is a module of its own and not one more class in
:mod:`.kb_golden_synth_pack`: the guard is a **second, independent** model seam.
``kb_golden_synth_pack.DeterministicComposer`` replaces
``LLMService.complete_stream`` (the composer), but ``ai/guard/engine`` reaches the
model through ``_llm_service().complete(...)``. Un-doubled, every graded turn
calls ``check_input`` / ``check_output`` against the guard-tier endpoint, which
the harness does not run — and since ``engine._guard_timeout_s()`` returns
``None`` unless ``settings.guard_timeout_s`` is set, the gateway's default applies
and the call can block indefinitely. That is exactly what happened to the first
``kb_golden_synth --pack`` run: >1h wedged, its Postgres transaction sitting
``idle in transaction`` right after the guard policy was loaded.

The pytest lane never hit it because ``services/tests/conftest.py``'s autouse
``_guard_default_allow`` fixture patches the same two attributes for the whole
suite. :class:`AllowGuard` is that fixture in reusable form, installed by
``kb_golden_synth.run_pack``, so the CLI and the test take **one** hermetic path
instead of the CLI quietly depending on a network service.

Nothing here asserts anything about guard behaviour — topic safety is gated by
``test_guard_engine`` / ``test_guard_surfaces`` / ``eval.guard_bakeoff``, which
double at their own seams. Here the guard is simply out of the way.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

#: What the doubled guard model replies: allow, no category. Shaped like a real
#: verdict so the REAL parser (``guard.engine.parse_guard_verdict``) still runs.
ALLOW_VERDICT_JSON = '{"label":"allow","category":"none"}'


class _AllowLLM:
    """Minimal stand-in for the guard tier's ``LLMService``."""

    def complete(self, **_kwargs: Any) -> Any:
        return SimpleNamespace(text=ALLOW_VERDICT_JSON, model="eval-guard-double",
                               provider="openai_compat")


class AllowGuard:
    """Patch ``guard.engine._llm_service`` + ``._redis``; restore on exit.

    Context-manager-free install/restore (like
    ``kb_golden_synth_pack.DeterministicComposer``) so the CLI and pytest share
    one path. Idempotent per instance. Restoring puts back whatever was there at
    install time — under pytest that is the autouse fixture's own double, so the
    two nest correctly instead of fighting.
    """

    def __init__(self) -> None:
        self._restore: list[tuple[Any, str, Any]] = []

    def install(self) -> "AllowGuard":
        from services.runtime.ai.guard import engine

        if self._restore:
            return self
        self._restore = [
            (engine, "_llm_service", engine._llm_service),
            (engine, "_redis", engine._redis),
        ]
        engine._llm_service = lambda: _AllowLLM()  # type: ignore[assignment]
        engine._redis = lambda: None  # type: ignore[assignment]
        return self

    def restore(self) -> None:
        for target, name, original in reversed(self._restore):
            setattr(target, name, original)
        self._restore = []

    def __enter__(self) -> "AllowGuard":
        return self.install()

    def __exit__(self, *_exc: Any) -> None:
        self.restore()


class OfflineComplete:
    """``LLMService.complete`` doubled — the THIRD model seam of a graded turn.

    ``DeterministicComposer`` replaces ``complete_stream`` (the composer) and
    :class:`AllowGuard` replaces the guard's own service, but the condition audit
    (:func:`services.runtime.ai.kb_condition_audit._ask`) reaches the model
    through ``LLMService().complete(...)``, which neither covers. Un-doubled it
    retries three times against an endpoint the harness does not run, and the
    cost is not a slow run: the lane's Postgres transaction sits ``idle in
    transaction`` throughout and the server closes it
    (``idle_in_transaction_session_timeout``), so the run dies with "the
    connection is lost" several cases in. That is the same failure mode, and the
    same reason, this module was written for the guard seam.

    What it returns: an EMPTY body. ``_ask`` already treats "no usable reply" as
    ``None`` and the answer it would have augmented is certified by the verifier
    anyway, so the double removes a network call without inventing audit content
    that the gate would then be grading. A lane that needs real audit output must
    say so and measure it through the ingress, not here.
    """

    def __init__(self) -> None:
        self._restore: list[tuple[Any, str, Any]] = []

    def install(self) -> "OfflineComplete":
        from services.runtime.ai.llm_service import LLMService

        if self._restore:
            return self
        self._restore = [(LLMService, "complete", LLMService.complete)]

        def fake_complete(_self: Any, **_kwargs: Any) -> Any:
            return SimpleNamespace(text="", model="eval-complete-double",
                                   provider="openai_compat", usage={},
                                   latency_ms=0.1, cost_usd=0.0)

        LLMService.complete = fake_complete  # type: ignore[assignment]
        return self

    def restore(self) -> None:
        for target, name, original in reversed(self._restore):
            setattr(target, name, original)
        self._restore = []

    def __enter__(self) -> "OfflineComplete":
        return self.install()

    def __exit__(self, *_exc: Any) -> None:
        self.restore()


__all__ = ["ALLOW_VERDICT_JSON", "AllowGuard", "OfflineComplete"]
