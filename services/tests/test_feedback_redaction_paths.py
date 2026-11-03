"""R-17 / AD-31: system ids in ``context.url`` / ``route`` survive feedback redaction.

Pure (no PostgreSQL): runs the real ``Redactor`` with ``FEEDBACK_REDACTION``. Fake PII
is built by concatenation so the secret scanner never sees a literal.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.feedback.redaction import SAFE_ID, SAFE_ID_PREFIXES, redact_context

UUID = "550e8400-e29b-41d4-a716-" + "446655440000"
CCCD = "0791" + "23456789"          # 12 digits
MST = "0312" + "345678"             # 10 digits
PHONE = "09" + "12345678"
EMAIL = "nv.a" + "@" + "example.vn"
TOKEN = re.compile(r"«[A-Z_]+_\d+»")


def _route(value: str) -> str:
    return redact_context({"route": value})["route"]


def _url(value: str) -> str:
    return redact_context({"url": value})["url"]


@pytest.mark.parametrize("value", [
    f"/runs/{UUID}",
    f"/runs/{UUID.upper()}/audit",
    "/workflows/wf_0123456789ab",
    "/workflows/wf_0a1b2c3d",
    "/recording-studio/skl_0123456789ab/recordings/rec_abcdef012345/edit",
])
def test_safe_ids_in_route_kept_verbatim(value: str) -> None:
    assert _route(value) == value


def test_safe_ids_in_url_kept_with_host_and_plain_query() -> None:
    url = "https://h/x/fb_0123456789abcdef/attachments"
    assert _url(url) == url
    url = f"https://portal.example:8443/runs/{UUID}?tab=steps#log"
    assert _url(url) == url


def test_cccd_in_hr_path_still_masked() -> None:
    out = _route(f"/hr/nv/{CCCD}")
    assert CCCD not in out
    assert re.fullmatch(r"/hr/nv/«CCCD_\d+»", out)


@pytest.mark.parametrize("value", [f"/runs/{MST}", f"/runs/{CCCD}"])
def test_bare_numeric_id_not_on_allowlist(value: str) -> None:
    """A 10/12-digit segment is indistinguishable from MST / CCCD ⇒ still masked."""
    out = _route(value)
    assert value.rsplit("/", 1)[1] not in out
    assert TOKEN.search(out)


def test_email_in_query_and_fragment_masked_next_to_safe_id() -> None:
    out = _url(f"https://h/runs/{UUID}?owner={EMAIL}#to={EMAIL}")
    assert out.startswith(f"https://h/runs/{UUID}?owner=«EMAIL_ADDRESS_")
    assert EMAIL not in out


def test_safe_id_shape_inside_host_or_query_not_shielded() -> None:
    """Only PATH segments are shielded; the query keeps today's policy."""
    out = _url(f"https://h/a?run=x-{UUID}")
    assert "446655440000" not in out


@pytest.mark.parametrize("value", [
    f"/x/abc_{PHONE}",           # unknown prefix ⇒ whole segment is free text
    f"/x/run_{CCCD}",            # known prefix but all digits ⇒ not a safe id
    f"/x/run_{PHONE}",
    f"/x/{'0' * 8}-0000-0000-0000-{CCCD}",   # all-digit UUID shape
])
def test_digit_runs_dressed_as_ids_stay_masked(value: str) -> None:
    out = _route(value)
    digits = value.rsplit("_", 1)[-1].rsplit("-", 1)[-1]
    assert digits not in out
    assert TOKEN.search(out)


def test_prefix_only_matches_whole_segment() -> None:
    out = _route(f"/x/wf_0123456789ab{CCCD}x{EMAIL}")
    assert EMAIL not in out


def test_safe_id_alphabet_cannot_carry_contact_data() -> None:
    """A segment SAFE_ID accepts is hex + ``-`` / ``_`` only: no ``@``, no name, no space."""
    for bad in (EMAIL, "wf_" + EMAIL, "wf_nguyenvana", "run_0123456789ag", UUID[:-1] + "g",
                UUID + "0", "run_ab12", "x" + UUID, f"wf_{'a' * 65}", "workflow_0123456789ab"):
        assert SAFE_ID.fullmatch(bad) is None, bad
    accepted = [UUID, *(f"{p}_0123456789ab" for p in SAFE_ID_PREFIXES)]
    for good in accepted:
        assert SAFE_ID.fullmatch(good)
        assert re.fullmatch(r"[0-9a-z_-]+", good)


def test_forged_placeholder_disables_shielding() -> None:
    """A private-use char already in the input ⇒ no shielding (cannot forge a restore)."""
    value = f"/runs/{UUID}/\ue000"
    out = _route(value)
    assert "446655440000" not in out


def test_other_fields_unchanged_by_path_rule() -> None:
    ctx = {"user_agent": f"browser {UUID}", "url": f"/runs/{UUID}"}
    out = redact_context(ctx)
    assert out["url"] == f"/runs/{UUID}"
    assert "446655440000" not in out["user_agent"]
    assert ctx["url"] == f"/runs/{UUID}"  # caller's dict not mutated


# ── review 1b #4: Python ⇄ TS parity via ONE shared fixture (redact.test.ts reads it) ──

_FIXTURE = json.loads((Path(__file__).resolve().parents[1] / "ui-v2" / "src" / "components"
                       / "feedback" / "__fixtures__" / "safe-id-cases.json"
                       ).read_text("utf-8"))


def test_the_prefix_list_is_the_shared_one():
    assert list(SAFE_ID_PREFIXES) == _FIXTURE["prefixes"]


@pytest.mark.parametrize("segment", _FIXTURE["keep"])
def test_a_shared_safe_segment_is_kept(segment):
    assert SAFE_ID.fullmatch(segment)


@pytest.mark.parametrize("segment", _FIXTURE["mask"])
def test_a_shared_unsafe_segment_is_not_kept(segment):
    assert not SAFE_ID.fullmatch(segment)


def test_every_prefix_keeps_hex_with_a_letter_and_masks_all_digits():
    """Generated, not in the fixture: all-digit runs look like CCCD/MST (secret-scan)."""
    digits = "0" * 6
    for prefix in _FIXTURE["prefixes"]:
        assert SAFE_ID.fullmatch(f"{prefix}_{digits}a")
        assert not SAFE_ID.fullmatch(f"{prefix}_{digits}")
    assert not SAFE_ID.fullmatch("-".join("0" * n for n in (8, 4, 4, 4, 12)))
