"""Marketplace versioning tests — WS 4.2."""
import pytest
from services.runtime.marketplace.versioning import SemVer, is_auto_updatable, should_update, get_update_candidates


def test_parse():
    v = SemVer.parse("1.2.3")
    assert (v.major, v.minor, v.patch) == (1, 2, 3)


def test_parse_invalid():
    with pytest.raises(ValueError):
        SemVer.parse("bad")


def test_str():
    assert str(SemVer(1, 2, 3)) == "1.2.3"


def test_patch_ok():
    assert is_auto_updatable("1.0.0", "1.0.1") is True


def test_minor_ok():
    assert is_auto_updatable("1.0.0", "1.1.0") is True


def test_major_blocked():
    assert is_auto_updatable("1.0.0", "2.0.0") is False


def test_major_explicit():
    assert is_auto_updatable("1.0.0", "2.0.0", allow_major=True) is True


def test_downgrade():
    assert is_auto_updatable("2.0.0", "1.0.0") is False


def test_same():
    assert is_auto_updatable("1.0.0", "1.0.0") is True


def test_should_update_on():
    assert should_update({"version": "1.0.0", "auto_update": True}, "1.0.1") is True


def test_should_update_off():
    assert should_update({"version": "1.0.0", "auto_update": False}, "1.0.1") is False


def test_should_update_same():
    assert should_update({"version": "1.0.0", "auto_update": True}, "1.0.0") is False


def test_should_update_major():
    assert should_update({"version": "1.0.0", "auto_update": True}, "2.0.0") is False


def test_candidates():
    installs = [{"listing_id": "l1", "version": "1.0.0", "auto_update": True}, {"listing_id": "l2", "version": "2.0.0", "auto_update": True}]
    r = get_update_candidates(installs, {"l1": "1.1.0", "l2": "2.0.0"})
    assert len(r) == 1 and r[0]["target_version"] == "1.1.0"
