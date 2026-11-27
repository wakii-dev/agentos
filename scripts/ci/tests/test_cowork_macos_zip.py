"""Tests for signed .app zip packaging in the macOS build stage."""
# ruff: noqa: F811 — the imported `env` pytest fixture is named again by each test that uses it
from __future__ import annotations

import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_cowork_publish import Env, env, mac, out  # noqa: E402, F401


def test_build_zips_the_signed_app_with_ditto_and_verifies_the_extracted_copy(env: Env) -> None:
    r = mac(env, "--unnotarized")
    assert r.returncode == 0, out(r)
    z = env.repo / "out/rai-cowork-0.2.0-aarch64.zip"
    assert any(n.startswith("RAI Cowork.app/") for n in zipfile.ZipFile(z).namelist())
    assert any(ln.startswith("-c -k --sequesterRsrc --keepParent ") for ln in env.log("ditto.log"))
    verify = [ln for ln in env.log("codesign.log") if ln.startswith("codesign --verify")]
    assert len(verify) == 1 and "--deep --strict" in verify[0] and "zipcheck." in verify[0]
    assert not list((env.repo / ".cowork-build-tmp").glob("zipcheck.*"))


def test_zip_step_failures_are_named(env: Env) -> None:
    r = mac(env, "--unnotarized", env={"STUB_CODESIGN_VERIFY_RC": "1"})
    assert r.returncode != 0 and "zip_signature_invalid" in out(r)
    shutil.rmtree(env.repo / "apps/cowork/src-tauri/target/release/bundle/macos", ignore_errors=True)
    r = mac(env, "--unnotarized", env={"STUB_NO_APP": "1"})
    assert r.returncode != 0 and "zip_source_missing" in out(r)
    assert not (env.repo / "out/rai-cowork-0.2.0-aarch64.zip").exists()
