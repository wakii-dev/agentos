"""T-10 of spec ``kb-chat-mobile-embed`` (#2849): the embed page's CSP ``frame-ancestors``.

``infra/docker/embed-csp.sh`` is sourced by ``ui-entrypoint.sh`` in the ui-v2 image. These tests
source the same file in POSIX ``sh`` (no nginx, no cluster) and check that only ``'none'``,
``https:`` or a list of ``https://host[:port]`` reaches the header; anything else fails CLOSED to
``'none'`` with one log line, and never widens the policy.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCKER = ROOT / "infra" / "docker"
LIB = DOCKER / "embed-csp.sh"

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="no POSIX sh")

#: The image runs busybox ash (nginx alpine); also run it under busybox when the host has one.
SHELLS = [["sh"]] + ([["busybox", "sh"]] if shutil.which("busybox") else [])


def _sh(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    # `set -eu` like the entrypoint; the library is sourced, then the snippet runs with "$@".
    # Every shell must give the same answer; the first one's result is returned.
    results = [
        subprocess.run(
            [*shell, "-c", f'set -eu; . "{LIB}"; {script}', "sh", *args],
            capture_output=True, text=True, check=True,
        )
        for shell in SHELLS
    ]
    for r in results[1:]:
        assert (r.stdout, r.stderr) == (results[0].stdout, results[0].stderr)
    return results[0]


def _fa(raw: str) -> tuple[str, str]:
    res = _sh('embed_frame_ancestors "$1"', raw)
    return res.stdout, res.stderr


def _conf(api_base: str, fa: str) -> str:
    return _sh('embed_csp_conf "$1" "$2"', api_base, fa).stdout


@pytest.mark.parametrize(
    "raw",
    [
        "'none'",
        "https:",
        "https://portal.example.com",
        "https://portal.example.com:8443",
        "https://*.example.com",
        "https://a.example.com https://*.b.example.com:443",
    ],
)
def test_valid_values_pass_through_unchanged_and_silently(raw: str) -> None:
    out, err = _fa(raw)
    assert out == raw
    assert err == ""


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "*",
        "'self'",
        "http://portal.example.com",
        "https://portal.example.com/path",
        "'unsafe-inline'",
        "https: ; script-src *",
        "https://a.example.com; script-src *",
        'https://a.example.com" always; add_header X 1',
        "https://a.example.com\nhttps://b.example.com",
        "https://a.example.com\r",
        "https://*",
        "https://*.*.example.com",
        "https://a.*.example.com",
        "https://-bad.example.com",
        "https://a.example.com:99999x",
        "'none' https:",
        "https: https://a.example.com",
        "data:",
        "  https:  ",
        "https://a.example.com  https://b.example.com",
    ],
)
def test_anything_else_fails_closed_to_none_with_one_log_line(raw: str) -> None:
    out, err = _fa(raw)
    assert out == "'none'"
    lines = err.strip().splitlines()
    assert len(lines) == 1 and "AGENTOS_EMBED_FRAME_ANCESTORS" in lines[0]
    assert "'none'" in lines[0]


def _directives(conf: str) -> dict[str, str]:
    m = re.fullmatch(r'add_header Content-Security-Policy "([^"]*)" always;\n', conf)
    assert m, conf
    return {d.split(" ", 1)[0]: d.split(" ", 1)[1] for d in m.group(1).split("; ")}


@pytest.mark.parametrize(
    ("fa", "expected"),
    [
        ("'none'", "'none'"),
        ("https:", "https:"),
        ("https://*.example.com https://x.example.com:8443",
         "https://*.example.com https://x.example.com:8443"),
        ("", "'none'"),
        ("https: ; script-src *", "'none'"),
        ("'unsafe-inline'", "'none'"),
        ("http://x.example.com", "'none'"),
        ("*", "'none'"),
    ],
)
def test_conf_header_carries_the_validated_frame_ancestors(fa: str, expected: str) -> None:
    d = _directives(_conf("", fa))
    assert d["frame-ancestors"] == expected
    # The rest of the policy never moves with this env.
    assert d["script-src"] == "'self'" and d["default-src"] == "'self'"
    assert d["connect-src"] == "'self'"
    assert list(d) == ["default-src", "script-src", "style-src", "img-src", "font-src",
                       "connect-src", "object-src", "base-uri", "form-action", "frame-ancestors"]


@pytest.mark.parametrize(
    ("api_base", "connect"),
    [
        ("", "'self'"),
        ("/api", "'self'"),
        ("https://relay.example.com/kb-chat-api", "'self' https://relay.example.com"),
        ("https://relay.example.com:8443", "'self' https://relay.example.com:8443"),
        ("http://relay.example.com/x", "'self'"),
        ("https://relay.example.com; script-src *", "'self'"),
    ],
)
def test_connect_src_unchanged_behaviour(api_base: str, connect: str) -> None:
    assert _directives(_conf(api_base, "'none'"))["connect-src"] == connect


def test_image_wiring_entrypoint_sources_the_copied_library() -> None:
    entry = (DOCKER / "ui-entrypoint.sh").read_text()
    dockerfile = (DOCKER / "ui-v2.Dockerfile").read_text()
    nginx = (DOCKER / "ui-v2-nginx.conf").read_text()
    assert "COPY infra/docker/embed-csp.sh /docker-embed-csp.sh" in dockerfile
    assert re.search(r"^\. /docker-embed-csp\.sh$", entry, re.M)
    assert 'embed_csp_conf "$EMBED_API_BASE" "${AGENTOS_EMBED_FRAME_ANCESTORS:-}"' in entry
    assert '> "$CONFIG_DIR/embed-csp.conf"' in entry
    assert "frame-ancestors 'none'\" always" not in entry, "no hardcoded CSP left in the entrypoint"
    assert "include /tmp/ui-runtime/embed-csp.conf;" in nginx
