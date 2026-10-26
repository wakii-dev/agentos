"""The adapter's own limits for one vendor profile — all DATA from ``rate_limit``
(contracts/schemas/vendor-profile.schema.json, spec mcp-external-gateway R-9 / T-11).

Every check runs BEFORE a byte is sent and either waits (never past ``max_wait_s``) or
refuses with ``upstream_rate_limited``; nothing here ever sends or repeats a request.

* ``requests_per_s`` / ``burst``  one bucket for the whole profile (this process);
* ``classes.{read,write}``       an extra bucket per tool class, ``scope`` ``server``
  (one per profile) or ``account`` (one per vendor account, e.g. per shop);
* ``per_recipient``              at least ``min_interval_s`` between two calls of the
  listed tools to the same recipient (the value of argument ``arg``) of one account;
  the recipient is kept only as a SHA-256 digest;
* ``usage_headers``              vendor usage headers whose JSON carries a "time to
  regain access" field: a hint seen on ANY answer holds the next READS of that account
  until it passes, and lengthens the wait before a read retry. Writes ignore the hints
  (a write is never delayed into a retry, never repeated);
* ``quotas``                     at most ``limit`` vendor requests per ``window_s``
  (sliding) per ``tenant`` or per ``account``, for ``read`` / ``write`` / ``all`` tools.

Generic: no vendor is named; a profile that references what does not exist (an unknown
tool, an account scope without ``auth.account_header``) stops start-up.
"""
from __future__ import annotations

import hashlib
import json
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from agentos_mcp_sdk.contract import ToolFailure
from prometheus_client import Counter
from vr_profile import Profile, ProfileError, ToolMap

Sleep = Callable[[float], Awaitable[None]]
Clock = Callable[[], float]

CLASSES = ("read", "write")
SCOPES = ("server", "account")
QUOTA_SCOPES = ("tenant", "account")
QUOTA_CLASSES = ("read", "write", "all")
WAIT_UNITS = {"s": 1.0, "min": 60.0}
#: Bound on the in-memory keyed state (buckets, pacing slots, quota windows, hints).
MAX_KEYS = 10_000
_MAX_HEADER_BYTES = 16_384
_MAX_DEPTH = 8

LIMITED = Counter("agentos_mcp_external_adapter_limited_total",
                  "Calls held (waited) or refused by the adapter's own limits, before any "
                  "vendor request", ["vendor", "tool", "limit", "outcome"])
USAGE_HINTS = Counter("agentos_mcp_external_adapter_usage_hints_total",
                      "Vendor usage headers that asked to slow down (time to regain access)",
                      ["vendor"])


def _refuse(vendor: str, tool: str, limit: str) -> ToolFailure:
    LIMITED.labels(vendor, tool, limit, "refused").inc()
    return ToolFailure("upstream_rate_limited",
                       f"Hãng {vendor}: đã chạm giới hạn gọi ({limit}) — thử lại sau.")


class _Keyed(OrderedDict):
    """An LRU dict bounded by :data:`MAX_KEYS` (oldest key dropped first)."""

    def touch(self, key: Any, default: Callable[[], Any]) -> Any:
        if key not in self:
            self[key] = default()
            while len(self) > MAX_KEYS:
                self.popitem(last=False)
        self.move_to_end(key)
        return self[key]


class TokenBucket:
    """``rate`` tokens/s up to ``burst``. A call reserves its token at once (the balance
    may go negative = queued callers), so concurrent callers never overshoot; a wait past
    ``max_wait_s`` is refused and the reservation returned."""

    def __init__(self, rate: float, burst: int, *, clock: Clock = time.monotonic) -> None:
        self.rate, self.cap = float(rate), float(burst)
        self._tokens, self._clock, self._at = self.cap, clock, clock()

    def reserve(self, max_wait_s: float) -> float | None:
        """Seconds to wait before sending, or ``None`` (refused, nothing reserved)."""
        now = self._clock()
        self._tokens = min(self.cap, self._tokens + (now - self._at) * self.rate)
        self._at = now
        self._tokens -= 1
        if self._tokens >= 0:
            return 0.0
        wait = -self._tokens / self.rate
        if wait > max_wait_s:
            self._tokens += 1
            return None
        return wait


@dataclass(frozen=True)
class _BucketRule:
    rate: float
    burst: int
    scope: str


@dataclass(frozen=True)
class _Quota:
    name: str
    scope: str
    tool_class: str
    limit: int
    window_s: float


@dataclass(frozen=True)
class _UsageHeader:
    header: str
    wait_field: str
    unit_s: float


def _bucket_rule(raw: Any, where: str) -> _BucketRule:
    if not isinstance(raw, Mapping) or not raw.get("requests_per_s") or not raw.get("burst"):
        raise ProfileError(f"{where}: needs requests_per_s > 0 and burst >= 1")
    scope = raw.get("scope", "server")
    if scope not in SCOPES:
        raise ProfileError(f"{where}.scope must be one of {SCOPES}")
    return _BucketRule(float(raw["requests_per_s"]), int(raw["burst"]), scope)


class Limits:
    """All limits of one profile. One instance per engine (per server_key, per process)."""

    def __init__(self, profile: Profile, *, max_wait_s: float, sleep: Sleep,
                 clock: Clock = time.monotonic) -> None:
        self.vendor, self._max_wait = profile.server_key, max_wait_s
        self._sleep, self._clock = sleep, clock
        rl, key = profile.rate_limit, profile.server_key
        has_account = bool(profile.auth.get("account_header"))

        def need_account(scope: str, where: str) -> None:
            if scope == "account" and not has_account:
                raise ProfileError(f"{key}.rate_limit.{where}: scope 'account' needs "
                                   "auth.account_header")

        self._global = TokenBucket(rl["requests_per_s"], int(rl.get("burst") or 1),
                                   clock=clock) if rl.get("requests_per_s") else None
        self._classes: dict[str, _BucketRule] = {}
        for cls, raw in (rl.get("classes") or {}).items():
            if cls not in CLASSES:
                raise ProfileError(f"{key}.rate_limit.classes: {cls!r} is not one of {CLASSES}")
            self._classes[cls] = _bucket_rule(raw, f"{key}.rate_limit.classes.{cls}")
            need_account(self._classes[cls].scope, f"classes.{cls}")
        self._buckets: _Keyed = _Keyed()

        pacing = rl.get("per_recipient")
        self._pace_tools: frozenset[str] = frozenset()
        if pacing is not None:
            tools = pacing.get("tools") if isinstance(pacing, Mapping) else None
            if not tools or not set(tools) <= set(profile.tools):
                raise ProfileError(f"{key}.rate_limit.per_recipient.tools must name profile "
                                   f"tools (have {sorted(profile.tools)})")
            if not pacing.get("arg") or float(pacing.get("min_interval_s") or 0) <= 0:
                raise ProfileError(f"{key}.rate_limit.per_recipient needs arg and "
                                   "min_interval_s > 0")
            self._pace_tools, self._pace_arg = frozenset(tools), str(pacing["arg"])
            self._pace_s = float(pacing["min_interval_s"])
        self._next_slot: _Keyed = _Keyed()

        self._usage: list[_UsageHeader] = []
        for i, raw in enumerate(rl.get("usage_headers") or []):
            unit = raw.get("wait_unit", "s")
            if unit not in WAIT_UNITS or not raw.get("header") or not raw.get("wait_field"):
                raise ProfileError(f"{key}.rate_limit.usage_headers[{i}] needs header, "
                                   f"wait_field and wait_unit in {sorted(WAIT_UNITS)}")
            self._usage.append(_UsageHeader(str(raw["header"]), str(raw["wait_field"]),
                                            WAIT_UNITS[unit]))
        self._held_until: _Keyed = _Keyed()

        self._quotas: list[_Quota] = []
        for i, raw in enumerate(rl.get("quotas") or []):
            q = _Quota(str(raw.get("name") or f"quota_{i}"), raw.get("scope"),
                       raw.get("class", "all"), int(raw.get("limit") or 0),
                       float(raw.get("window_s") or 0))
            if q.scope not in QUOTA_SCOPES or q.tool_class not in QUOTA_CLASSES or \
                    q.limit < 1 or q.window_s <= 0:
                raise ProfileError(f"{key}.rate_limit.quotas[{i}]: scope in {QUOTA_SCOPES}, "
                                   f"class in {QUOTA_CLASSES}, limit >= 1, window_s > 0")
            need_account(q.scope, f"quotas[{i}]")
            self._quotas.append(q)
        if len({q.name for q in self._quotas}) != len(self._quotas):
            raise ProfileError(f"{key}.rate_limit.quotas: names must be unique")
        self._windows: _Keyed = _Keyed()

    # ── before a request ─────────────────────────────────────────────────────
    async def admit(self, tm: ToolMap, args: Mapping[str, Any], *, account: str | None,
                    tenant: str) -> None:
        """Wait for, or refuse, one vendor request of ``tm``. Raises before any send."""
        cls = "write" if tm.write else "read"
        if not tm.write:
            await self._wait(tm, "usage_hint", self._hint_wait(account))
        if tm.name in self._pace_tools:
            await self._wait(tm, "pacing", self._pace(account, args))
        rule = self._classes.get(cls)
        if rule is not None:
            scope_key = (cls, account or "") if rule.scope == "account" else (cls,)
            bucket = self._buckets.touch(
                scope_key, lambda: TokenBucket(rule.rate, rule.burst, clock=self._clock))
            await self._wait(tm, f"{cls}_bucket", bucket.reserve(self._max_wait))
        if self._global is not None:
            await self._wait(tm, "bucket", self._global.reserve(self._max_wait))
        self._take_quota(tm, cls, account=account, tenant=tenant)

    async def _wait(self, tm: ToolMap, limit: str, wait: float | None) -> None:
        if wait is None:
            raise _refuse(self.vendor, tm.name, limit)
        if wait > 0:
            LIMITED.labels(self.vendor, tm.name, limit, "waited").inc()
            await self._sleep(wait)

    def _pace(self, account: str | None, args: Mapping[str, Any]) -> float | None:
        recipient = args.get(self._pace_arg)
        if not isinstance(recipient, (str, int)) or not str(recipient).strip():
            raise ToolFailure("invalid_arguments",
                              f"Hãng {self.vendor}: thiếu người nhận ({self._pace_arg}).")
        digest = hashlib.sha256(str(recipient).strip().encode("utf-8")).hexdigest()
        key, now = (account or "", digest), self._clock()
        slot = max(now, self._next_slot.get(key, now))
        if slot - now > self._max_wait:
            return None
        self._next_slot.touch(key, lambda: now)
        self._next_slot[key] = slot + self._pace_s
        return slot - now

    def _take_quota(self, tm: ToolMap, cls: str, *, account: str | None, tenant: str) -> None:
        now, hits = self._clock(), []
        for q in self._quotas:
            if q.tool_class not in ("all", cls):
                continue
            owner = tenant if q.scope == "tenant" else (account or "")
            if not owner:
                raise ToolFailure("invalid_arguments",
                                  f"Hãng {self.vendor}: thiếu {q.scope} cho hạn mức {q.name}.")
            window: deque = self._windows.touch((q.name, owner), deque)
            while window and window[0] <= now - q.window_s:
                window.popleft()
            if len(window) >= q.limit:
                raise _refuse(self.vendor, tm.name, f"quota:{q.name}")
            hits.append(window)
        for window in hits:  # all-or-nothing: a refused quota consumes none
            window.append(now)

    # ── after an answer ──────────────────────────────────────────────────────
    def hint_s(self, resp: Any) -> float | None:
        """Largest "time to regain access" of the declared usage headers, in seconds."""
        if resp is None or not self._usage:
            return None
        best: float | None = None
        for uh in self._usage:
            raw = resp.headers.get(uh.header)
            if not raw or len(raw) > _MAX_HEADER_BYTES:
                continue
            try:
                doc = json.loads(raw)
            except ValueError:
                continue  # a hint is advisory: an unreadable one is ignored
            for value in _find(doc, uh.wait_field, 0):
                seconds = value * uh.unit_s
                best = seconds if best is None else max(best, seconds)
        return best

    def observe(self, resp: Any, account: str | None) -> float | None:
        """Record a usage hint of any answer; returns it (seconds) when > 0."""
        hint = self.hint_s(resp)
        if hint is None or hint <= 0:
            return None
        USAGE_HINTS.labels(self.vendor).inc()
        until = self._clock() + hint
        key = account or ""
        self._held_until.touch(key, lambda: until)
        self._held_until[key] = max(self._held_until[key], until)
        return hint

    def _hint_wait(self, account: str | None) -> float | None:
        until = self._held_until.get(account or "")
        wait = 0.0 if until is None else max(0.0, until - self._clock())
        return None if wait > self._max_wait else wait


def _find(doc: Any, field: str, depth: int) -> list[float]:
    """Every numeric value of ``field`` anywhere in ``doc`` (bounded depth)."""
    if depth > _MAX_DEPTH:
        return []
    out: list[float] = []
    if isinstance(doc, dict):
        for k, v in doc.items():
            if k == field and isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
                out.append(float(v))
            else:
                out.extend(_find(v, field, depth + 1))
    elif isinstance(doc, list):
        for v in doc:
            out.extend(_find(v, field, depth + 1))
    return out


__all__ = ["CLASSES", "LIMITED", "Limits", "MAX_KEYS", "TokenBucket", "USAGE_HINTS"]
