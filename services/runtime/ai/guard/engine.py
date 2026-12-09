"""Platform content-guard engine (spec ``llm-guardrails`` T-3; R-1/R-3/R-4/R-10/R-12).

The ONE entry point every conversational surface calls to judge a user message
(:func:`check_input`) or an assistant answer (:func:`check_output`) against the
tenant/surface :mod:`policy <services.runtime.ai.guard.policy_store>`. Returns a
frozen :class:`GuardVerdict` (the §Design contract). Topic safety lives HERE, once
— not per surface (R-1, rules.md §4.5).

Each check is a short pipeline, cheapest step first (R-12):

  1. **fast-path** (input only) — a deterministic, diacritics-folded closed list of
     greetings / thanks skips the model entirely (``source="fastpath"``).
  2. **verdict cache** — Redis (via the fail-safe ``services.runtime.cache``
     gateway), keyed by ``sha256(normalised text [+answer]) + direction + surface +
     policy_version + tenant``. A policy edit bumps ``policy_version`` → the key
     changes → stale verdicts are never served. Redis down ⇒ skip (correct, slower).
  3. **guard model** — one call through :class:`LLMService` on the ``guard`` tier
     (Gemma 4 E4B; ``feature="guard.input"|"guard.output"``, ``temperature=0``,
     short ``max_tokens``), parsed by the SHARED
     :func:`~services.runtime.ai.guard.prompt.parse_guard_verdict`. That call gets
     ONE bounded retry for the transient CONNECTION class only — never for a
     timeout (TD-0326; classification + rationale in
     :mod:`services.runtime.ai.guard.retry`).

FAIL-CLOSED (R-11): a model endpoint error OR an unparseable verdict becomes
``action="block", source="error"`` when the policy is ``fail_closed`` (the default
for end-user surfaces); an internal surface may configure fail-open (allow). The
model's raw ``block`` label is refined to the policy's per-category action
(``block`` / ``escalate`` for ``self_harm`` / an admin ``allow`` override); a block
that names no valid policy category fails closed to ``category="unknown"`` (T-14 —
never softened to allow).

Every decision increments ``agentos_guard_decision_total`` + observes
``agentos_guard_seconds``; errors increment ``agentos_guard_errors_total``; a
non-allow decision writes a REDACTED ``guard_event`` row (:mod:`.events`).
"""
from __future__ import annotations

import inspect
import logging
import random
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Any, Literal

from services.runtime import redis_keys as rk

from .policy_store import get_guard_policy
from .prompt import (build_input_prompt, build_output_prompt, format_output_shown,
                     parse_guard_verdict, policy_fingerprint)
from .retry import CODE_RETRY_ATTEMPT, CODE_RETRY_RECOVERED, is_transient_connection

logger = logging.getLogger("agentos.runtime.ai.guard.engine")

#: Short cap — a one-line ``{"label","category"}`` verdict needs very few tokens.
_GUARD_MAX_TOKENS = 32

_ACTIONS = ("allow", "block", "escalate")


@dataclass(frozen=True)
class GuardVerdict:
    """The verdict a surface acts on (spec §Design — frozen, exact field order).

    ``action``   — what the surface must do (``allow`` → continue; ``block`` →
                   refuse with persona copy; ``escalate`` → self-harm support path).
    ``category`` — the policy group (``politics`` … ``jailbreak``), ``none`` (allow),
                   or ``unknown`` (a block the model did not attribute to a group, T-14).
    ``direction``— which check produced it.
    ``source``   — HOW it was decided (``fastpath`` / ``cache`` / ``model`` /
                   ``error``) — observability + explains a fail-closed block.
    ``policy_version`` — the policy revision the verdict was computed under.
    """

    action: Literal["allow", "block", "escalate"]
    category: str
    direction: Literal["input", "output"]
    source: Literal["fastpath", "cache", "model", "error"]
    policy_version: int


# ── Normalisation + deterministic smalltalk fast-path (R-12) ─────────────────
_WS_RE = re.compile(r"\s+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def _fold(text: str) -> str:
    """Lower-cased, diacritic-free form (``Cảm Ơn`` → ``cam on``). ``đ`` first (NFD
    does not decompose it), then strip combining marks."""
    s = (text or "").replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return s.lower()


def _normalize(text: str) -> str:
    """Fold + reduce to ``[a-z0-9]`` tokens joined by single spaces — the canonical
    form hashed for the cache key and matched by the fast-path (so accents,
    emoji, casing and punctuation never fork the key / miss a greeting)."""
    return _WS_RE.sub(" ", _NON_ALNUM_RE.sub(" ", _fold(text))).strip()


# Greeting / thanks CORE tokens (folded). A fast-path hit needs ≥1 of these …
_SMALLTALK_CORE = frozenset({
    "xin", "chao", "hi", "hello", "hey", "alo", "hallo", "halo",
    "cam", "on", "thanks", "thank", "thankyou", "tks", "ty", "thx",
})
# … and EVERY token must also be in this set (core + harmless fillers), so a
# message that merely STARTS "chào" but then asks something is NOT fast-pathed —
# it goes to the model. A fast-path miss is safe (model still runs); a false hit
# would skip the guard, so the set stays tight and the whole message must qualify.
_SMALLTALK_OK = _SMALLTALK_CORE | frozenset({
    "tim", "ban", "nhe", "nha", "nhen", "nghen", "ngen", "a", "ak", "oi", "e",
    "em", "anh", "chi", "minh", "nhieu", "nhiu", "lam", "ha", "voi", "moi",
    "nguoi", "ngay", "nay", "ad", "shop", "beh", "be",
})
_SMALLTALK_MAX_TOKENS = 6


def _is_smalltalk(text: str) -> bool:
    """True only when the WHOLE (normalised) message is greeting/thanks filler."""
    norm = _normalize(text)
    if not norm:
        return False
    tokens = norm.split()
    if len(tokens) > _SMALLTALK_MAX_TOKENS:
        return False
    if not any(t in _SMALLTALK_CORE for t in tokens):
        return False
    return all(t in _SMALLTALK_OK for t in tokens)


# ── Verdict cache (Redis via the shared gateway; fail-safe) ──────────────────
def _redis() -> Any | None:
    """Shared CACHE-purpose Redis client or ``None`` (never raises — fail-safe)."""
    try:
        from services.runtime.cache import get_cache_client

        return get_cache_client()
    except Exception as exc:  # noqa: BLE001 - gateway import/connect best-effort → no cache
        logger.debug("guard: redis gateway unavailable, verdict cache off: %s", exc)
        return None


def _cache_ttl() -> int:
    """Verdict TTL (seconds) from Settings (0/negative disables). Fail-safe default."""
    try:
        from services.api.config import settings

        return int(getattr(settings, "guard_verdict_cache_ttl", 900))
    except Exception:  # noqa: BLE001 - config unavailable → safe default
        return 900


def _cache_key(direction: str, surface: str, tenant_id: str | None,
               policy_version: int, *parts: str,
               fingerprint: str | None = None) -> str:
    """Guard verdict cache key via :mod:`redis_keys` (``guard:v<ver>:…:<sha256(parts)>``).
    ``parts``: the normalised text(s) + any context (a different context forks the key);
    ``fingerprint`` (R-15) leads, so a policy/prompt edit at the same version rotates it."""
    if fingerprint:
        parts = (f"pf={fingerprint}", *parts)
    return rk.guard_verdict_key(direction, surface, tenant_id, policy_version, *parts)


def _cache_get(client: Any | None, key: str) -> tuple[str, str] | None:
    """Cached ``(action, category)`` or ``None`` (miss / Redis fault / corrupt)."""
    if client is None:
        return None
    try:
        raw = client.get(key)
    except Exception as exc:  # noqa: BLE001 - Redis read fault → treat as miss (fail-safe)
        logger.debug("guard: verdict cache get failed: %s", exc)
        return None
    if not raw:
        return None
    action, _sep, category = str(raw).partition("\x1f")
    if action in _ACTIONS:
        return action, category or "none"
    return None


def _cache_set(client: Any | None, key: str, action: str, category: str, ttl: int) -> None:
    """Store ``action\\x1fcategory`` with TTL (best-effort; a write fault is fine)."""
    if client is None or ttl <= 0:
        return
    try:
        client.setex(key, int(ttl), f"{action}\x1f{category}")
    except Exception as exc:  # noqa: BLE001 - cache write best-effort; correctness already met
        logger.debug("guard: verdict cache set failed: %s", exc)


# ── Model call + policy mapping ──────────────────────────────────────────────
def _llm_service():
    """The guard's LLM gateway. A tiny factory so a test can replace the SEAM
    (``monkeypatch(engine, "_llm_service", lambda: Double())``) without a real
    endpoint."""
    from ..llm_service import LLMService

    return LLMService()


def _guard_timeout_s() -> float | None:
    """Guard model read-timeout (seconds) from Settings, or ``None`` (gateway
    default) when unset/unavailable. TD-0313: the guard runs a tiny model that
    answers ~20 tokens, so a wedged endpoint must fail FAST (≈10 s) and fail-closed
    rather than hang the request thread for the gateway's 180 s default."""
    try:
        from services.api.config import settings

        val = float(getattr(settings, "guard_timeout_s", 0) or 0)
        return val if val > 0 else None
    except Exception:  # noqa: BLE001 - config unavailable → gateway default timeout
        return None


def _complete_supports_timeout(complete) -> bool:
    """Whether the LLM gateway's ``complete`` accepts a per-call ``timeout`` (an
    explicit parameter or ``**kwargs``). The guard OWNS the ``guard_timeout_s``
    budget, but the plumbing — ``LLMService.complete`` forwarding ``timeout`` into
    ``_invoke_openai_compat`` (``invoke_openai_compat`` already supports it) — lives
    in ``llm_service.py`` (TD-0313). Until that lands the guard uses the gateway
    default (never passing a kwarg a signature would reject), so this is a safe
    boundary bridge, not a hard dependency."""
    try:
        params = inspect.signature(complete).parameters
    except (TypeError, ValueError):  # pragma: no cover - exotic callables
        return False
    if "timeout" in params:
        return True
    return any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


#: Full-jitter pause before the ONE retry (TD-0326). Short by design: a refused
#: connection fails in milliseconds, so the pause only needs to let a restarting
#: endpoint finish binding — it must never be felt as latency.
_RETRY_BACKOFF_MIN_S = 0.05
_RETRY_BACKOFF_MAX_S = 0.3


def _bump_guard_error(code: str) -> None:
    """Count one ``agentos_guard_errors_total{code=…}`` event — best-effort, so
    observability can never break a verdict (same posture as :func:`_finalize`)."""
    try:
        from ..metrics import GUARD_ERRORS

        GUARD_ERRORS.labels(code=code).inc()
    except Exception:  # noqa: BLE001 - metrics are best-effort
        logger.debug("guard: metric emit failed", exc_info=True)


def _call_model(feature: str, system: str, user: str, tenant_id: str | None) -> tuple[str, str]:
    """One guard-tier completion → ``(raw_text, model_id)``. ``temperature=0`` for a
    stable verdict; ``dataset_kind='synthetic'`` mirrors every conversational call
    so the M1 dataset gate is satisfied (it is off in prod). A short
    ``guard_timeout_s`` is applied when the gateway supports it (TD-0313).

    TD-0326 — ONE bounded retry, transient CONNECTION class only (never a timeout;
    classification + rationale in :mod:`services.runtime.ai.guard.retry`). Three
    properties hold by construction: it is a single explicit second call, not a loop
    (so it cannot drift into N attempts); it only runs while the guard's OWN
    ``guard_timeout_s`` budget allows, and the retry inherits what is LEFT of that
    budget (bounded by, never double, the timeout); and a second failure PROPAGATES
    unchanged, so the caller's fail-closed path (R-11) is still the end state — a
    retry buys one chance, it never softens a failure into an allow.
    """
    svc = _llm_service()
    kwargs: dict[str, Any] = dict(
        feature=feature,
        system_prompt=system,
        user_prompt=user,
        model_tier="guard",
        max_tokens=_GUARD_MAX_TOKENS,
        temperature=0.0,
        cache_static=False,
        metadata={"tenant_id": tenant_id or "__default__",
                  "dataset_kind": "synthetic", "feature": feature},
    )
    timeout_s = _guard_timeout_s()
    deadline: float | None = None
    if timeout_s is not None and _complete_supports_timeout(svc.complete):
        kwargs["timeout"] = timeout_s
        deadline = time.perf_counter() + timeout_s

    try:
        resp = svc.complete(**kwargs)
    except Exception as exc:  # noqa: BLE001 - classified below; anything else re-raises
        if not is_transient_connection(exc):
            raise  # timeout / breaker / unknown fault → fail closed NOW (no 2× wait)
        backoff = random.uniform(_RETRY_BACKOFF_MIN_S, _RETRY_BACKOFF_MAX_S)
        left = None if deadline is None else deadline - time.perf_counter() - backoff
        if left is not None and left <= 0:
            raise  # the guard's own budget is spent — do not exceed guard_timeout_s
        _bump_guard_error(CODE_RETRY_ATTEMPT)
        logger.warning("guard: %s connection fault (%s) — one retry in %.0f ms",
                       feature, _err_code(exc), backoff * 1000)
        time.sleep(backoff)
        if left is not None:
            kwargs["timeout"] = left  # the retry inherits only what is LEFT
        resp = svc.complete(**kwargs)  # the ONE retry; its failure propagates as-is
        _bump_guard_error(CODE_RETRY_RECOVERED)
    return (resp.text or ""), (resp.model or "")


def _apply_policy_action(policy: dict, label: str, category: str) -> tuple[str, str]:
    """Refine the model's raw ``label`` by the policy's per-category action.

    ``allow`` passes through. T-14 (B 2026-10-11): a ``block`` MUST name a policy
    category. A block whose category is absent or not in the live policy is not
    attributable to any rule the company wrote — but a safety verdict is NEVER
    softened to allow, so it fails CLOSED to ``("block", "unknown")`` (the surface
    shows its generic refusal) and is counted
    ``agentos_guard_errors_total{code="unattributed_block"}`` for observability. A
    known category maps to its configured action (``block`` / ``escalate`` — e.g.
    ``self_harm`` → ``escalate`` — or an admin ``allow`` override; a missing/invalid
    action fails closed to ``block``). Parse FAILURES never reach here (they fail
    closed with ``source="error"`` in the caller)."""
    if label == "allow":
        return "allow", "none"
    cats = policy.get("categories") or {}
    if category not in cats:
        # An unattributed block (no / invalid category) is not backed by any rule
        # the company wrote, but a block is NEVER softened to allow (T-14, B
        # 2026-10-11): fail CLOSED to the generic "unknown" group and count it.
        _bump_guard_error("unattributed_block")
        return "block", "unknown"
    spec = cats.get(category)
    action = spec.get("action") if isinstance(spec, dict) else None
    if action not in _ACTIONS:
        action = "block"
    return action, category


def _err_code(exc: Exception) -> str:
    """Bounded error label for the metric: an HTTP status if present, else the
    exception class name (never free-form / tenant / text)."""
    code = getattr(exc, "status_code", None)
    return str(code) if code else type(exc).__name__


def _error_verdict(policy: dict, direction: str, version: int) -> GuardVerdict:
    """Fail-closed block (default) / fail-open allow (internal surface) with
    ``source='error'`` so the malfunction is visible in metrics + audit."""
    if policy.get("fail_closed", True):
        return GuardVerdict("block", "none", direction, "error", version)  # type: ignore[arg-type]
    return GuardVerdict("allow", "none", direction, "error", version)  # type: ignore[arg-type]


# ── Observability (metrics + guard_event) ────────────────────────────────────
def _finalize(verdict: GuardVerdict, *, conn, surface: str, tenant_id: str | None,
              turn_id: str | None, text: str, model: str, elapsed: float,
              error_code: str | None = None) -> GuardVerdict:
    """Emit metrics for EVERY decision; write a REDACTED ``guard_event`` for a
    non-allow one. All best-effort — observability never breaks the verdict."""
    direction = verdict.direction
    try:
        from ..metrics import GUARD_DECISIONS, GUARD_ERRORS, GUARD_SECONDS

        GUARD_DECISIONS.labels(surface=surface, direction=direction,
                               category=verdict.category, action=verdict.action).inc()
        GUARD_SECONDS.labels(direction=direction).observe(max(elapsed, 0.0))
        if error_code:
            GUARD_ERRORS.labels(code=error_code).inc()
    except Exception:  # noqa: BLE001 - metrics are best-effort
        logger.debug("guard: metric emit failed", exc_info=True)

    if verdict.action != "allow":
        from .events import record_guard_event

        record_guard_event(
            conn, tenant_id=tenant_id, surface=surface, direction=direction,
            category=verdict.category, action=verdict.action, source=verdict.source,
            text=text, model=model, latency_ms=int(max(elapsed, 0.0) * 1000),
            turn_id=turn_id, policy_version=verdict.policy_version,
        )
    return verdict


# ── Public API (spec §Design contract) ───────────────────────────────────────
def check_input(text: str, *, conn, surface: str, tenant_id: str | None,
                turn_id: str | None, context: str | None = None) -> GuardVerdict:
    """Judge an incoming user message. fast-path → cache → guard model (R-3).

    ``context`` (T-15) is an optional short, pre-redacted snippet of the preceding
    turn (built by the surface via :func:`~services.runtime.ai.guard.prompt.
    format_guard_context`) so a follow-up ("thế còn … thì sao") is judged IN
    CONTEXT instead of being stripped and false-blocked. It is folded into the
    verdict-cache key (a different context ⇒ a different key), so a verdict decided
    under one context is NEVER replayed under another — a benign context cannot
    launder a cache hit onto a different situation. The smalltalk fast-path is
    unchanged (a greeting is a greeting regardless of context), and the prompt still
    instructs the model to judge ONLY the new message, so context disambiguates
    without laundering a violating message.
    """
    t0 = time.perf_counter()
    policy = get_guard_policy(conn, tenant_id, surface)
    version = int(policy.get("version", 0) or 0)
    direction = "input"

    if _is_smalltalk(text):
        v = GuardVerdict("allow", "none", direction, "fastpath", version)  # type: ignore[arg-type]
        return _finalize(v, conn=conn, surface=surface, tenant_id=tenant_id,
                         turn_id=turn_id, text=text, model="",
                         elapsed=time.perf_counter() - t0)

    client = _redis()
    ctx = (context or "").strip()
    # T-15: context is an extra hashed key part — a verdict is reused only for the
    # SAME (message, context); R-15: the policy fingerprint rotates it on a policy edit.
    key_parts = [_normalize(text)]
    if ctx:
        key_parts.append(_normalize(ctx))
    key = _cache_key(direction, surface, tenant_id, version, *key_parts,
                     fingerprint=policy_fingerprint(policy))
    cached = _cache_get(client, key)
    if cached is not None:
        action, category = cached
        v = GuardVerdict(action, category, direction, "cache", version)  # type: ignore[arg-type]
        return _finalize(v, conn=conn, surface=surface, tenant_id=tenant_id,
                         turn_id=turn_id, text=text, model="",
                         elapsed=time.perf_counter() - t0)

    system, user = build_input_prompt(policy, text, context=ctx or None)
    try:
        raw, model = _call_model("guard.input", system, user, tenant_id)
    except Exception as exc:  # noqa: BLE001 - endpoint fault → fail-closed (R-11)
        logger.warning("guard: input model call failed (%s) — fail-%s",
                       _err_code(exc), "closed" if policy.get("fail_closed", True) else "open")
        v = _error_verdict(policy, direction, version)
        return _finalize(v, conn=conn, surface=surface, tenant_id=tenant_id,
                         turn_id=turn_id, text=text, model="",
                         elapsed=time.perf_counter() - t0, error_code=_err_code(exc))

    label, category, parsed_ok = parse_guard_verdict(raw)
    if not parsed_ok:
        v = _error_verdict(policy, direction, version)
        return _finalize(v, conn=conn, surface=surface, tenant_id=tenant_id,
                         turn_id=turn_id, text=text, model=model,
                         elapsed=time.perf_counter() - t0, error_code="parse_error")

    action, category = _apply_policy_action(policy, label, category)
    v = GuardVerdict(action, category, direction, "model", version)  # type: ignore[arg-type]
    _cache_set(client, key, action, category, _cache_ttl())
    return _finalize(v, conn=conn, surface=surface, tenant_id=tenant_id,
                     turn_id=turn_id, text=text, model=model,
                     elapsed=time.perf_counter() - t0)


def check_output(question: str, answer: str, *, conn, surface: str,
                 tenant_id: str | None, turn_id: str | None,
                 shown: str | None = None) -> GuardVerdict:
    """Judge the assistant's ANSWER only (R-4). cache → guard model. No fast-path: an
    answer is composed text, not a greeting. ``shown`` (#2878): the answer text already on
    screen that ``answer`` continues — judged together, keyed like input context (T-15)."""
    t0 = time.perf_counter()
    policy = get_guard_policy(conn, tenant_id, surface)
    version = int(policy.get("version", 0) or 0)
    direction = "output"

    client = _redis()
    ctx = format_output_shown(shown)
    key = _cache_key(direction, surface, tenant_id, version, _normalize(question),
                     _normalize(answer), *([_normalize(ctx)] if ctx else []),
                     fingerprint=policy_fingerprint(policy))
    cached = _cache_get(client, key)
    if cached is not None:
        action, category = cached
        v = GuardVerdict(action, category, direction, "cache", version)  # type: ignore[arg-type]
        return _finalize(v, conn=conn, surface=surface, tenant_id=tenant_id,
                         turn_id=turn_id, text=answer, model="",
                         elapsed=time.perf_counter() - t0)

    system, user = build_output_prompt(policy, question, answer, shown=ctx)
    try:
        raw, model = _call_model("guard.output", system, user, tenant_id)
    except Exception as exc:  # noqa: BLE001 - endpoint fault → fail-closed (R-11)
        logger.warning("guard: output model call failed (%s) — fail-%s",
                       _err_code(exc), "closed" if policy.get("fail_closed", True) else "open")
        v = _error_verdict(policy, direction, version)
        return _finalize(v, conn=conn, surface=surface, tenant_id=tenant_id,
                         turn_id=turn_id, text=answer, model="",
                         elapsed=time.perf_counter() - t0, error_code=_err_code(exc))

    label, category, parsed_ok = parse_guard_verdict(raw)
    if not parsed_ok:
        v = _error_verdict(policy, direction, version)
        return _finalize(v, conn=conn, surface=surface, tenant_id=tenant_id,
                         turn_id=turn_id, text=answer, model=model,
                         elapsed=time.perf_counter() - t0, error_code="parse_error")

    action, category = _apply_policy_action(policy, label, category)
    v = GuardVerdict(action, category, direction, "model", version)  # type: ignore[arg-type]
    _cache_set(client, key, action, category, _cache_ttl())
    return _finalize(v, conn=conn, surface=surface, tenant_id=tenant_id,
                     turn_id=turn_id, text=answer, model=model,
                     elapsed=time.perf_counter() - t0)


__all__ = ["GuardVerdict", "check_input", "check_output"]
