#!/usr/bin/env python3
"""Runtime images take the base's security fixes at build time (spec prod-devops-alignment R-7).

The ECR scan of tag dev-49cdfd23ccb3 (#2267) found CRITICAL CVEs that all had a fix: stale
Alpine packages in the nginx / node / alpine base tags, the OpenSSL 3.0.x bundled in the
end-of-life Node 20, npm's own dependency tree shipped in a runtime image that never runs
npm, and the Rust crate `zip` pinned by the temporalio 1.34.0 bridge. These tests keep the
Dockerfiles and the pin from sliding back; the scan itself stays the acceptance gate.

Run: python3 -m pytest scripts/ci/tests/test_runtime_image_patch_level.py -o addopts='' -q
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
DOCKER = REPO / "infra" / "docker"

ALPINE_RUNTIME_IMAGES = ("ui-v2", "edge-gateway")


def final_stage(name: str) -> str:
    text = (DOCKER / f"{name}.Dockerfile").read_text(encoding="utf-8")
    return text[text.rindex("\nFROM ") :]


@pytest.mark.parametrize("name", ALPINE_RUNTIME_IMAGES)
def test_alpine_runtime_stage_upgrades_os_packages(name: str) -> None:
    assert re.search(r"^RUN apk upgrade --no-cache\b", final_stage(name), re.M), (
        f"{name}: the runtime stage must run `apk upgrade --no-cache`"
    )


def test_bff_runtime_stage_upgrades_os_packages() -> None:
    assert re.search(r"^RUN apt-get update\b", final_stage("bff"), re.M), (
        "bff: the runtime stage must run `apt-get update` + `apt-get upgrade`"
    )
    assert "apt-get upgrade -y" in final_stage("bff"), "bff: the runtime stage must apt-get upgrade"


def test_bff_runs_on_a_supported_node_line() -> None:
    text = (DOCKER / "bff.Dockerfile").read_text(encoding="utf-8")
    majors = {int(m) for m in re.findall(r"^FROM \S+/node:(\d+)-slim\b", text, re.M)}
    assert majors and min(majors) >= 24, f"bff builds/runs on Node {sorted(majors)}; need >= 24"


def test_bff_base_is_one_ecr_can_scan() -> None:
    # #2844: ECR enhanced scanning returned UNSUPPORTED_IMAGE for node:24-alpine (Alpine 3.25),
    # so prod-images-ready never got a result. Every stage stays on the Debian slim base.
    text = (DOCKER / "bff.Dockerfile").read_text(encoding="utf-8")
    bases = re.findall(r"^FROM (\S+)", text, re.M)
    assert bases and all(b.endswith("-slim") for b in bases), f"bff stages: {bases}"


def test_bff_runtime_ships_no_package_manager() -> None:
    commands = re.sub(r"^\s*#.*\n", "", final_stage("bff"), flags=re.M).replace("\\\n", " ")
    removal = re.search(r"^RUN .*\brm -rf ([^\n]*)", commands, re.M)
    assert removal, "bff runtime stage must remove the package managers in a RUN"
    for path in ("/usr/local/lib/node_modules/npm", "/usr/local/lib/node_modules/corepack"):
        assert path in removal.group(1).split(), f"bff runtime stage must remove {path}"


def test_temporalio_pin_has_the_patched_bridge() -> None:
    reqs = (REPO / "services" / "requirements.txt").read_text(encoding="utf-8")
    found = re.search(r"^temporalio==(\d+)\.(\d+)\.(\d+)$", reqs, re.M)
    assert found, "temporalio must be pinned exactly"
    assert tuple(map(int, found.groups())) >= (1, 35, 0), "temporalio < 1.35.0 pins crate zip 8.6.0"


@pytest.mark.parametrize("name", ("api", "worker"))
def test_python_runtime_drops_the_build_toolchain_after_pip(name: str) -> None:
    # #2853: build-essential kept linux-libc-dev (source package `linux`) in the runtime image; a
    # cached 6.12.118 carried CRITICAL kernel CVEs into the prod ECR scan gate.
    text = (DOCKER / f"{name}.Dockerfile").read_text(encoding="utf-8")
    commands = re.sub(r"^\s*#.*\n", "", text, flags=re.M).replace("\\\n", " ")
    purge = re.search(r"^RUN .*apt-get purge -y --auto-remove ([^&\n]*)", commands, re.M)
    assert purge, f"{name}: the toolchain must be purged in a RUN"
    for pkg in ("build-essential", "gcc", "libc6-dev", "linux-libc-dev", "libpq-dev"):
        assert pkg in purge.group(1).split(), f"{name}: purge must remove {pkg}"
    assert "apt-mark manual libpq5" in commands, f"{name}: libpq5 must survive the purge"
    last_pip = max(m.start() for m in re.finditer(r"^RUN pip install", commands, re.M))
    assert purge.start() > last_pip, f"{name}: purge must come after the last pip install"


@pytest.mark.parametrize("name", ("api", "worker"))
def test_python_runtime_drops_perl_after_the_last_apt_step(name: str) -> None:
    # #3407: Debian had no fix for two CRITICAL CVEs of source package `perl`.
    text = (DOCKER / f"{name}.Dockerfile").read_text(encoding="utf-8")
    commands = re.sub(r"^\s*#.*\n", "", text, flags=re.M).replace("\\\n", " ")
    purge = re.search(r"^RUN dpkg --purge [^\n]*\bperl-base\b", commands, re.M)
    assert purge, f"{name}: perl-base must be purged"
    last_apt = max(m.start() for m in re.finditer(r"apt-get |--with-deps", commands))
    assert purge.start() > last_apt, f"{name}: the purge must come after the last apt step"


def test_requirements_do_not_pin_the_vulnerable_orjson() -> None:
    reqs = (REPO / "services" / "requirements.txt").read_text(encoding="utf-8")
    assert not re.search(r"^orjson\b", reqs, re.M), "orjson: CVE-2026-120506 has no fix (#3407)"
