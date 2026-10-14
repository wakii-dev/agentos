"""Tests for ``agentops-pack submit-for-review`` CLI (honest-gaps closeout R-D2).

Asserts the validate-then-POST flow with the correct payload, that the server's
review id is printed on success, and that the CLI exits non-zero on a validation
error AND on a network / HTTP error (never printing a fake success). All network
is monkeypatched — ``scaffold`` / ``validate`` stay fully offline.
"""
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from services.sdk.domain_pack import cli


_VALID_MANIFEST = {
    "name": "tax_recon",
    "version": "0.1.0",
    "vertical": "finance",
    "redactor": {"entity_types": ["PII"]},
    "templates": [],
    "rbac_roles": ["a", "b"],
}
_INVALID_MANIFEST = {"name": "", "version": "", "vertical": ""}


def _write_pack(tmp_path, manifest):
    pack_dir = tmp_path / "pack"
    pack_dir.mkdir()
    (pack_dir / "pack.json").write_text(json.dumps(manifest))
    return pack_dir


class _FakeResp:
    def __init__(self, body: dict):
        self._body = json.dumps(body).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_validate_then_post_with_correct_payload(tmp_path, monkeypatch, capsys):
    pack_dir = _write_pack(tmp_path, _VALID_MANIFEST)
    captured = {}

    def _fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        captured["auth"] = req.get_header("Authorization")
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return _FakeResp({"id": "dpr_server123", "status": "pending"})

    monkeypatch.setattr(cli.urllib.request, "urlopen", _fake_urlopen)
    monkeypatch.setattr(
        "sys.argv",
        ["agentops-pack", "submit-for-review", str(pack_dir),
         "--api-url", "http://api.test", "--token", "tok-abc"],
    )

    cli.main()

    # validate-then-POST: hit the right endpoint with the manifest + name.
    assert captured["url"] == "http://api.test/domain-packs/review"
    assert captured["method"] == "POST"
    assert captured["auth"] == "Bearer tok-abc"
    assert captured["payload"]["pack_name"] == "tax_recon"
    assert captured["payload"]["pack_manifest"]["vertical"] == "finance"
    # success prints the SERVER-returned review id.
    out = capsys.readouterr().out
    assert "dpr_server123" in out


def test_validation_error_exits_nonzero_offline(tmp_path, monkeypatch, capsys):
    pack_dir = _write_pack(tmp_path, _INVALID_MANIFEST)

    def _must_not_call(*a, **k):  # pragma: no cover - asserts no network on invalid
        raise AssertionError("network must not be touched on a validation error")

    monkeypatch.setattr(cli.urllib.request, "urlopen", _must_not_call)
    monkeypatch.setattr("sys.argv", ["agentops-pack", "submit-for-review", str(pack_dir)])

    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code != 0
    assert "fix validation errors" in capsys.readouterr().out


def test_network_error_exits_nonzero(tmp_path, monkeypatch, capsys):
    pack_dir = _write_pack(tmp_path, _VALID_MANIFEST)

    def _fake_urlopen(req, timeout=None):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(cli.urllib.request, "urlopen", _fake_urlopen)
    monkeypatch.setattr("sys.argv", ["agentops-pack", "submit-for-review", str(pack_dir)])

    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code != 0
    out = capsys.readouterr().out
    assert "Submit failed" in out
    # Must NOT print a fake success.
    assert "submitted for review" not in out.lower()


def test_http_4xx_exits_nonzero(tmp_path, monkeypatch, capsys):
    pack_dir = _write_pack(tmp_path, _VALID_MANIFEST)

    def _fake_urlopen(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 403, "Forbidden", hdrs=None,
            fp=io.BytesIO(b'{"detail":"requires reviewer role"}'),
        )

    monkeypatch.setattr(cli.urllib.request, "urlopen", _fake_urlopen)
    monkeypatch.setattr("sys.argv", ["agentops-pack", "submit-for-review", str(pack_dir)])

    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code != 0
    out = capsys.readouterr().out
    assert "Submit failed" in out
    assert "403" in out
    assert "submitted for review" not in out.lower()


def test_env_api_url_and_token_used(tmp_path, monkeypatch):
    pack_dir = _write_pack(tmp_path, _VALID_MANIFEST)
    captured = {}

    def _fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        return _FakeResp({"id": "dpr_env"})

    monkeypatch.setattr(cli.urllib.request, "urlopen", _fake_urlopen)
    monkeypatch.setenv("AGENTOPS_API_URL", "http://env.test")
    monkeypatch.setenv("AGENTOPS_TOKEN", "env-tok")
    monkeypatch.setattr("sys.argv", ["agentops-pack", "submit-for-review", str(pack_dir)])

    cli.main()
    assert captured["url"] == "http://env.test/domain-packs/review"
    assert captured["auth"] == "Bearer env-tok"
