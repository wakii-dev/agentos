"""External MCP gateway T-11 — the adapter's own limits, all from profile DATA
(``servers/vendor-rest/vr_limits.py``; spec mcp-external-gateway R-9):

* a bucket per tool class (read / write), per vendor account when the profile says so;
* per-recipient pacing (WhatsApp: one message per 6 s to one number), recipient kept hashed;
* vendor usage headers (Meta ``X-Business-Use-Case-Usage``) as retry/backoff hints for
  READS only — a write is never delayed into a retry and never repeated;
* quotas per tenant / per account over a sliding window;
* every limit waits or refuses BEFORE a request leaves; a bad limit block stops start-up.

Driven by a fake clock (sleep advances it) and the fake vendor built from the fixtures.
"""
from __future__ import annotations

import asyncio
import copy
import json
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "connectors" / "agentos-mcps-template" / "servers" / "vendor-rest"
                       / "tests"))

import fake_vendor as fv  # noqa: E402
from agentos_mcp_sdk.contract import ToolFailure  # noqa: E402
from vr_engine import IDEMPOTENCY_HEADER, TENANT_HEADER  # noqa: E402
from vr_profile import ProfileError  # noqa: E402
from vr_registry import build_engines, load_pairs  # noqa: E402

from services.runtime.tools.vendor_profiles import (  # noqa: E402
    VendorProfileRefused,
    validate_profile,
)

TOKEN = "SAMPLE-VENDOR-TOKEN-0011"
BUC = "X-Business-Use-Case-Usage"


class Clock:
    """A monotonic clock that only moves when the code sleeps (or the test says so)."""

    def __init__(self) -> None:
        self.now, self.waits = 1000.0, []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.waits.append(round(seconds, 3))
        target = self.now + seconds
        await asyncio.sleep(0)  # let concurrent callers run, as a real sleep would
        self.now = max(self.now, target)


def _h(*, account: str | None = "ACCT-MOCK-1", idem: str | None = None,
       tenant: str | None = "fptshop") -> dict[str, str]:
    h = {"x-vendor-token": TOKEN}
    if tenant is not None:
        h[TENANT_HEADER] = tenant
    if account:
        h["x-vendor-account"] = account
    if idem:
        h[IDEMPOTENCY_HEADER] = idem
    return h


def _profiles(key: str, edit=None) -> dict:
    profile = copy.deepcopy(fv.load(key)[0])
    if edit:
        edit(profile)
    return profile


def _engines(key: str, edit=None):
    profile, clock = _profiles(key, edit), Clock()
    transport, vendors = fv.fake_all((key,))
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as apps:
        (Path(tmp) / f"{key}.json").write_text(json.dumps(profile), encoding="utf-8")
        (Path(apps) / key).mkdir()
        (Path(apps) / key / "app_key").write_text(fv.SAMPLE_APP_KEY, encoding="utf-8")
        (Path(apps) / key / "app_secret").write_text(fv.SAMPLE_APP_SECRET, encoding="utf-8")
        engines = build_engines(load_pairs(tmp, fv.FIXTURE_DIR), environment="ci",
                                allowed_hosts=frozenset({fv.host_of(key)}),
                                overrides={key: f"https://{fv.host_of(key)}"},
                                app_credentials_dir=apps, inner_transport=transport,
                                sleep=clock.sleep, clock=clock)
    return engines[key], vendors[key], clock


def _run(coro_factory):
    return asyncio.run(coro_factory())


def _answer(vendor, tool, status=200, headers=None, json_body=None):
    vendor._http[tool] = {"default": {"status": status, "headers": headers or {},
                                      "json": json_body if json_body is not None else {}}}


# ── per-tool-class buckets ──────────────────────────────────────────────────


def test_ext_t11_the_write_bucket_is_separate_from_reads_and_per_account():
    """tiktok-shop: write 1 rps / burst 3 per shop (T-1). Three writes go at once, the
    fourth waits 1 s; another shop is not slowed; reads keep their own bucket."""
    engine, vendor, clock = _engines("tiktok-shop")

    async def go():
        for i in range(4):
            await engine.call("send_cs_message", {"conversation_id": "C-1", "text": "x"},
                              _h(account="SHOP-A", idem=f"k-{i}"))
        waits_a = list(clock.waits)
        await engine.call("send_cs_message", {"conversation_id": "C-1", "text": "x"},
                          _h(account="SHOP-B", idem="k-b"))
        for _ in range(3):
            await engine.call("get_order_detail", {"order_id": "O-1"}, _h(account="SHOP-A"))
        return waits_a

    waits_a = _run(go)
    assert waits_a == [1.0]
    assert clock.waits == [1.0]  # neither shop B nor the reads waited
    assert len(vendor.requests) == 8


def test_ext_t11_concurrent_callers_queue_instead_of_overshooting():
    """The bucket reserves at once: 5 concurrent writes on one shop = 3 now, then 1 s, 2 s."""
    engine, vendor, clock = _engines("tiktok-shop")

    async def go():
        await asyncio.gather(*(engine.call(
            "send_cs_message", {"conversation_id": "C-1", "text": "x"},
            _h(account="SHOP-A", idem=f"c-{i}")) for i in range(5)))

    _run(go)
    assert sorted(clock.waits) == [1.0, 2.0] and len(vendor.requests) == 5


def test_ext_t11_a_class_bucket_wait_past_the_cap_is_refused_before_any_request():
    def edit(p):
        p["rate_limit"]["classes"]["write"] = {"requests_per_s": 0.01, "burst": 1,
                                               "scope": "account"}
    engine, vendor, _ = _engines("tiktok-shop", edit)

    async def go():
        await engine.call("send_cs_message", {"conversation_id": "C", "text": "x"},
                          _h(idem="a"))
        with pytest.raises(ToolFailure) as exc:
            await engine.call("send_cs_message", {"conversation_id": "C", "text": "x"},
                              _h(idem="b"))
        return exc.value

    err = _run(go)
    assert err.code == "upstream_rate_limited" and len(vendor.requests) == 1


# ── per-recipient pacing ────────────────────────────────────────────────────


def test_ext_t11_one_message_per_six_seconds_to_one_recipient():
    engine, vendor, clock = _engines("meta-whatsapp")
    to = "84900000000"

    async def go():
        await engine.call("send_text", {"to": to, "text": "a"}, _h(idem="1"))
        await engine.call("send_text", {"to": "84900000001", "text": "b"}, _h(idem="2"))
        await engine.call("send_template", {"to": to, "template_name": "t",
                                            "language_code": "vi", "consent_ref": "CONSENT-1"},
                          _h(idem="3"))

    _run(go)
    assert clock.waits == [6.0]  # only the 2nd message to the same number waited
    assert len(vendor.requests) == 3
    # the recipient is never kept in clear
    assert to not in repr(dict(engine.limits._next_slot))


def test_ext_t11_pacing_past_the_cap_is_refused_and_nothing_is_sent():
    def edit(p):
        p["rate_limit"]["per_recipient"]["min_interval_s"] = 60
    engine, vendor, _ = _engines("meta-whatsapp", edit)

    async def go():
        await engine.call("send_text", {"to": "84900000000", "text": "a"}, _h(idem="1"))
        with pytest.raises(ToolFailure) as exc:
            await engine.call("send_text", {"to": "84900000000", "text": "b"}, _h(idem="2"))
        return exc.value

    err = _run(go)
    assert err.code == "upstream_rate_limited" and len(vendor.requests) == 1


# ── vendor usage headers: hints for READS only ──────────────────────────────


def _buc(minutes: float) -> str:
    return json.dumps({"BIZ-1": [{"type": "pages", "call_count": 97, "total_cputime": 20,
                                  "total_time": 30,
                                  "estimated_time_to_regain_access": minutes}]})


def test_ext_t11_a_usage_hint_holds_the_next_reads_but_not_writes():
    """A 200 that says "regain access in 1 min" (> max_wait 10 s): the next READ is
    refused without a request; a WRITE still goes (never delayed by a hint)."""
    engine, vendor, clock = _engines("meta-pages")

    async def go():
        _answer(vendor, "list_posts", headers={BUC: _buc(1)}, json_body={"data": []})
        await engine.call("list_posts", {}, _h())
        with pytest.raises(ToolFailure) as exc:
            await engine.call("list_posts", {}, _h())
        reads_after = len(vendor.requests)
        await engine.call("reply_comment", {"comment_id": "CMT-1", "text": "x"}, _h(idem="w"))
        other = await engine.call("list_posts", {}, _h(account="ACCT-OTHER"))
        clock.now += 61
        await engine.call("list_posts", {}, _h())
        return exc.value, reads_after, other

    err, reads_after, _ = _run(go)
    assert err.code == "upstream_rate_limited"
    assert reads_after == 1               # the held read made no request
    assert len(vendor.requests) == 4      # write + other account + read after the hold
    assert clock.waits == []


def test_ext_t11_a_short_usage_hint_is_waited_out_by_the_next_read():
    engine, vendor, clock = _engines("meta-pages")

    async def go():
        _answer(vendor, "list_posts", headers={BUC: _buc(0.1)}, json_body={"data": []})
        await engine.call("list_posts", {}, _h())
        await engine.call("list_posts", {}, _h())

    _run(go)
    assert clock.waits == [6.0] and len(vendor.requests) == 2


def test_ext_t11_a_read_retry_waits_the_longer_of_retry_after_and_the_usage_hint():
    engine, vendor, clock = _engines("meta-pages")
    _answer(vendor, "list_posts", status=429, headers={"Retry-After": "1", BUC: _buc(0.05)},
            json_body={"error": {"code": 4}})

    async def go():
        with pytest.raises(ToolFailure) as exc:
            await engine.call("list_posts", {}, _h())
        return exc.value

    err = _run(go)
    assert err.code == "upstream_rate_limited"
    assert clock.waits == [3.0, 3.0] and len(vendor.requests) == 3


def test_ext_t11_a_write_is_never_retried_whatever_the_usage_hint_says():
    engine, vendor, clock = _engines("meta-pages")
    _answer(vendor, "reply_comment", status=429, headers={"Retry-After": "1", BUC: _buc(0.01)},
            json_body={"error": {"code": 4}})

    async def go():
        with pytest.raises(ToolFailure) as exc:
            await engine.call("reply_comment", {"comment_id": "CMT-1", "text": "x"},
                              _h(idem="w1"))
        return exc.value

    err = _run(go)
    assert err.code == "upstream_rate_limited"
    assert len(vendor.requests) == 1 and clock.waits == []


@pytest.mark.parametrize("raw", ["not json", "[1, 2", json.dumps({"x": "soon"}), "x" * 20000])
def test_ext_t11_an_unreadable_usage_header_is_ignored(raw):
    engine, vendor, clock = _engines("meta-pages")
    _answer(vendor, "list_posts", headers={BUC: raw}, json_body={"data": []})

    async def go():
        await engine.call("list_posts", {}, _h())
        await engine.call("list_posts", {}, _h())

    _run(go)
    assert clock.waits == [] and len(vendor.requests) == 2


# ── quotas per tenant / account per window ──────────────────────────────────


def _acme_quota(limit=2):
    def edit(p):
        p["rate_limit"]["quotas"] = [{"name": "replies_per_day", "scope": "tenant",
                                      "class": "write", "limit": limit, "window_s": 86400}]
    return edit


def test_ext_t11_a_tenant_quota_refuses_before_sending_and_frees_after_the_window():
    engine, vendor, clock = _engines("acme-social", _acme_quota())
    args = {"mention_id": "M-1", "text": "x"}

    async def go():
        await engine.call("reply_mention", args, _h(account=None, idem="1"))
        await engine.call("reply_mention", args, _h(account=None, idem="2"))
        with pytest.raises(ToolFailure) as exc:
            await engine.call("reply_mention", args, _h(account=None, idem="3"))
        refused_at = len(vendor.requests)
        await engine.call("reply_mention", args, _h(account=None, idem="4", tenant="long_chau"))
        await engine.call("list_mentions", {}, _h(account=None))  # reads are not counted
        clock.now += 86401
        await engine.call("reply_mention", args, _h(account=None, idem="5"))
        return exc.value, refused_at

    err, refused_at = _run(go)
    assert err.code == "upstream_rate_limited" and refused_at == 2
    assert len(vendor.requests) == 5


def test_ext_t11_a_replayed_write_does_not_spend_quota():
    engine, vendor, _ = _engines("acme-social", _acme_quota(limit=1))
    args = {"mention_id": "M-1", "text": "x"}

    async def go():
        first = await engine.call("reply_mention", args, _h(account=None, idem="same"))
        again = await engine.call("reply_mention", args, _h(account=None, idem="same"))
        return first, again

    first, again = _run(go)
    assert first == again and len(vendor.requests) == 1


def test_ext_t11_a_tenant_quota_without_a_tenant_fails_closed():
    engine, vendor, _ = _engines("acme-social", _acme_quota())

    async def go():
        with pytest.raises(ToolFailure) as exc:
            await engine.call("reply_mention", {"mention_id": "M", "text": "x"},
                              _h(account=None, idem="1", tenant=None))
        return exc.value

    err = _run(go)
    assert err.code == "invalid_arguments" and vendor.requests == []


def test_ext_t11_an_account_quota_counts_per_account():
    def edit(p):
        p["rate_limit"]["quotas"] = [{"name": "reads_per_min", "scope": "account",
                                      "class": "read", "limit": 1, "window_s": 60}]
    engine, vendor, _ = _engines("meta-pages", edit)

    async def go():
        await engine.call("list_posts", {}, _h(account="PAGE-1"))
        await engine.call("list_posts", {}, _h(account="PAGE-2"))
        with pytest.raises(ToolFailure) as exc:
            await engine.call("list_posts", {}, _h(account="PAGE-1"))
        return exc.value

    assert _run(go).code == "upstream_rate_limited" and len(vendor.requests) == 2


# ── a bad limit block stops start-up (fail loud) ────────────────────────────


@pytest.mark.parametrize(("key", "edit", "match"), [
    ("meta-whatsapp", lambda p: p["rate_limit"]["per_recipient"].update(tools=["no_such"]),
     "per_recipient.tools"),
    ("acme-social", lambda p: p["rate_limit"].update(
        classes={"write": {"requests_per_s": 1, "burst": 1, "scope": "account"}}),
     "account_header"),
    ("acme-social", lambda p: p["rate_limit"].update(quotas=[
        {"name": "q", "scope": "account", "class": "all", "limit": 1, "window_s": 1}]),
     "account_header"),
    ("acme-social", lambda p: p["rate_limit"].update(quotas=[
        {"name": "q", "scope": "tenant", "class": "all", "limit": 1, "window_s": 1}] * 2),
     "unique"),
    ("meta-pages", lambda p: p["rate_limit"]["usage_headers"][0].update(wait_unit="hours"),
     "usage_headers"),
])
def test_ext_t11_a_limit_block_that_does_not_fit_the_profile_stops_start_up(key, edit, match):
    with pytest.raises(ProfileError, match=match):
        _engines(key, edit)


# ── the limits are data in the seeded profiles, valid against the schema ────


def test_ext_t11_seeded_profiles_carry_the_t1_limits_as_data():
    shop, wa, pages = (fv.load(k)[0]["rate_limit"]
                       for k in ("tiktok-shop", "meta-whatsapp", "meta-pages"))
    assert shop["classes"]["write"] == {"requests_per_s": 1, "burst": 3, "scope": "account"}
    assert wa["per_recipient"] == {"tools": ["send_template", "send_text"], "arg": "to",
                                   "min_interval_s": 6}
    assert pages["usage_headers"][0]["header"] == BUC
    for key in fv.ALL_VENDORS:
        validate_profile(fv.load(key)[0])


@pytest.mark.parametrize("edit", [
    lambda rl: rl.update(classes={"admin": {"requests_per_s": 1, "burst": 1}}),
    lambda rl: rl.update(per_recipient={"tools": ["send_text"], "arg": "to"}),
    lambda rl: rl.update(quotas=[{"name": "q", "scope": "user", "class": "all", "limit": 1,
                                  "window_s": 60}]),
    lambda rl: rl.update(usage_headers=[{"header": "X Bad", "wait_field": "w",
                                         "wait_unit": "s"}]),
])
def test_ext_t11_the_schema_refuses_a_malformed_limit_block(edit):
    profile = _profiles("meta-whatsapp")
    edit(profile["rate_limit"])
    with pytest.raises(VendorProfileRefused):
        validate_profile(profile)
