"""#2462: cowork-publish.sh for the `windows` platform (job Windows-cowork-release-ci, spec cowork-app-builds §Design 7).

Same harness as test_cowork_publish.py (stub aws bucket, stub minisign); only the cowork-release.sh stub differs:
it stages the windows-x86_64 layout for --windows-release-artifact. Pins: the platform reaches every call
(--target for gate/smoke, --platform for feed-upload), the setup.exe in out/ is the one artifact, and the upload
order is installer -> releases/<v>.json -> latest.json under windows-x86_64/.
"""

from __future__ import annotations

from pathlib import Path

import sys
import pytest

# --import-mode=importlib (pyproject addopts) does not put this directory on sys.path; the shared
# harness lives in the sibling test module (same pattern as test_assurance_ci.py).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_cowork_publish import CANARY, NEW_PREFIX, STUB_RELEASE, Env, out  # noqa: E402

WIN = "windows-x86_64"

# The macOS stub, plus a staging branch for --windows-release-artifact (cowork-release.sh's documented layout).
STUB_RELEASE_WIN = STUB_RELEASE.replace(
    'elif "--macos-artifact" in a and "--verify-only" not in a:',
    """elif "--windows-release-artifact" in a and "--verify-only" not in a:
    if os.environ.get("STUB_WIN_RC"):
        sys.stderr.write(os.environ.get("STUB_WIN_MSG", "refused") + "\\n"); sys.exit(int(os.environ["STUB_WIN_RC"]))
    base = os.path.join(val("--out-dir"), "feeds/ci-v2/updates")
    os.makedirs(base + "/windows-x86_64/releases", exist_ok=True)
    name = "rai-cowork-%s-x64-setup.exe" % ver
    open(base + "/" + name, "wb").write(b"EXEBYTES")
    doc = {"version": ver, "commit": "c" * 40, "platforms": {"windows-x86_64": {
        "url": "https://feed.test/x/" + name, "signature": sig(os.environ.get("STUB_SIGN_KID", "AAAA111122223333")),
        "download_url": "https://feed.test/x/" + name, "sha256": "0" * 64}}}
    for p in (base + "/windows-x86_64/latest.json", base + "/windows-x86_64/releases/%s.json" % ver):
        json.dump(doc, open(p, "w"))
elif "--macos-artifact" in a and "--verify-only" not in a:""",
)


@pytest.fixture()
def env(tmp_path: Path) -> Env:
    assert STUB_RELEASE_WIN != STUB_RELEASE, "the stub anchor moved in test_cowork_publish.py"
    (tmp_path / "release_stub.py").write_text(STUB_RELEASE_WIN)
    return Env(tmp_path)


def build_out(e: Env, version: str = "0.2.0") -> Path:
    o = e.repo / "out"
    o.mkdir(exist_ok=True)
    exe = o / f"rai-cowork-{version}-x64-setup.exe"
    exe.write_bytes(b"EXEBYTES")
    Path(f"{exe}.manifest.json").write_text("{}")
    return exe


def test_gate_and_smoke_name_the_windows_feed(env: Env) -> None:
    assert env.run("scripts/ci/cowork-publish.sh", "--gate", "windows", "ci").returncode == 0
    assert env.run("scripts/ci/cowork-publish.sh", "--smoke", "windows", "ci").returncode == 0
    calls = env.log("release.log")
    assert calls[0].endswith("--version-gate --target windows-x86_64"), calls
    assert "--verify-feed 0.2.0 --target windows-x86_64" in calls[1], calls


def test_publish_uploads_installer_then_record_then_latest(env: Env) -> None:
    exe = build_out(env)
    r = env.run("scripts/ci/cowork-publish.sh", "windows", "ci", secrets=True)
    assert r.returncode == 0, out(r)
    assert env.puts() == [
        f"{NEW_PREFIX}/rai-cowork-0.2.0-x64-setup.exe",
        f"{NEW_PREFIX}/{WIN}/releases/0.2.0.json",
        f"{NEW_PREFIX}/{WIN}/latest.json",
    ]
    assert f"--windows-release-artifact {exe}" in env.log("release.log")[-1]
    assert CANARY not in out(r)
    ev = (env.repo / "out/release-evidence.json").read_text()
    assert f'"{WIN}"' in ev


def test_publish_needs_exactly_one_installer(env: Env) -> None:
    r = env.run("scripts/ci/cowork-publish.sh", "windows", "ci", secrets=True)
    assert r.returncode != 0 and "artifact_missing" in out(r) and "x64-setup.exe" in out(r)
    assert env.puts() == [] and env.log("release.log") == []


def test_release_script_refusal_stops_before_any_upload(env: Env) -> None:
    build_out(env)
    r = env.run(
        "scripts/ci/cowork-publish.sh",
        "windows",
        "ci",
        secrets=True,
        env={"STUB_WIN_RC": "1", "STUB_WIN_MSG": "authenticode_required: unsigned"},
    )
    assert r.returncode != 0 and "authenticode_required" in out(r)
    assert env.puts() == []


def test_dry_run_plans_the_windows_objects_and_uploads_nothing(env: Env) -> None:
    build_out(env)
    r = env.run("scripts/ci/cowork-publish.sh", "--dry-run", "windows", "ci")
    assert r.returncode == 0, out(r)
    assert (
        "--windows-release-artifact" in env.log("release.log")[-1]
        and "--verify-only" in env.log("release.log")[-1]
    )
    assert f"{WIN}/latest.json" in out(r) and "darwin-aarch64" not in out(r)
    assert env.puts() == []


def test_unknown_platform_is_refused(env: Env) -> None:
    r = env.run("scripts/ci/cowork-publish.sh", "--gate", "linux", "ci")
    assert r.returncode != 0 and "platform_unsupported" in out(r)
