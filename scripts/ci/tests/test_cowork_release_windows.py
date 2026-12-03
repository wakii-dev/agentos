"""#2462: cowork-release.sh, Windows side of the release pipeline (spec cowork-app-builds R-6, T-5, §Design 7).

Same harness as test_cowork_release.py (throw-away repo, stubs for npx/minisign/curl). Pins:
* --windows-release-artifact: gate -> manifest vs bytes -> commit = HEAD -> Authenticode Valid on EVERY channel
  -> sign with the channel key -> stage the installer at the feed root + windows-x86_64/{latest,releases/<v>}.json;
* every refusal happens before a key is read (no "sign key" in the stub log, nothing staged);
* --target picks the platform for --version-gate / --verify-feed and belongs to those two modes only.
"""

from __future__ import annotations

import hashlib
import json
import sys
import struct
from pathlib import Path

import pytest

# --import-mode=importlib (pyproject addopts) does not put this directory on sys.path; the shared
# harness lives in the sibling test module (same pattern as test_assurance_ci.py).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_cowork_release import HOST, OLD_BASE, OLD_ID, WRONG_ID, Ctx, fails, sig_content  # noqa: E402

WIN = "windows-x86_64"


@pytest.fixture
def ctx(tmp_path: Path) -> Ctx:
    return Ctx(tmp_path)


def pe_bytes(cert_table: int) -> bytes:
    b = bytearray(0x400)
    b[0:2] = b"MZ"
    struct.pack_into("<I", b, 0x3C, 0x80)
    b[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", b, 0x80 + 24, 0x20B)
    struct.pack_into(
        "<II", b, 0x80 + 24 + 112 + 4 * 8, 0x300, cert_table
    )  # data directory 4 = certificates
    return bytes(b)


def built(
    ctx: Ctx, *, status: str = "Valid", cert_table: int = 0x100, name: str = "", **over: str
) -> Path:
    """What cowork-windows-build.sh leaves in out/: the installer + its manifest."""
    exe = ctx.tmp / "built" / (name or f"rai-cowork-{ctx.version()}-x64-setup.exe")
    exe.parent.mkdir(exist_ok=True)
    data = pe_bytes(cert_table)
    exe.write_bytes(data)
    m = {
        "artifact": exe.name,
        "version": ctx.version(),
        "channel": "ci",
        "target": WIN,
        "sha256": hashlib.sha256(data).hexdigest(),
        "commit": ctx.git("rev-parse", "HEAD"),
        "authenticode": {"status": status, "signer": "CN=Stub" if status == "Valid" else ""},
    }
    m.update(over)
    Path(str(exe) + ".manifest.json").write_text(json.dumps(m))
    return exe


def put_win_feed(ctx: Ctx, v: str, kid: str = OLD_ID) -> None:
    d = ctx.feed / OLD_BASE
    (d / WIN).mkdir(parents=True, exist_ok=True)
    data = pe_bytes(0x100) + v.encode()
    name = f"rai-cowork-{v}-x64-setup.exe"
    (d / name).write_bytes(data)
    url = f"{HOST}/{OLD_BASE}/{name}"
    entry = {
        "signature": sig_content(kid, data, v),
        "url": url,
        "download_url": url,
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    (d / WIN / "latest.json").write_text(json.dumps({"version": v, "platforms": {WIN: entry}}))


def publish(ctx: Ctx, exe: Path, *extra: str, key: str = OLD_ID) -> object:
    return ctx.run(
        "--channel",
        "ci",
        "--windows-release-artifact",
        str(exe),
        "--out-dir",
        str(ctx.out),
        *extra,
        TAURI_SIGNING_PRIVATE_KEY=f"KEY:{key}",
    )


def test_happy_path_stages_the_signed_installer_like_the_macos_bundle(ctx: Ctx) -> None:
    put_win_feed(ctx, "0.1.21")
    exe = built(ctx)
    r = publish(ctx, exe)
    assert r.returncode == 0, r.stderr
    assert ctx.staged() == [
        "updates/rai-cowork-0.1.22-x64-setup.exe",
        f"updates/{WIN}/latest.json",
        f"updates/{WIN}/releases/0.1.22.json",
    ]
    latest = json.loads((ctx.out / f"updates/{WIN}/latest.json").read_text())
    e = latest["platforms"][WIN]
    assert set(latest["platforms"]) == {WIN} and latest["commit"] == ctx.git("rev-parse", "HEAD")
    assert e["url"] == e["download_url"] == f"{HOST}/{OLD_BASE}/rai-cowork-0.1.22-x64-setup.exe"
    assert e["sha256"] == hashlib.sha256(exe.read_bytes()).hexdigest()
    assert "sign key=BBB484C143DB1610 version=0.1.22" in ctx.log() and "minisign" in ctx.log()


@pytest.mark.parametrize(
    "case,code",
    [
        ("unsigned", "authenticode_required"),  # red if the Valid-on-every-channel rule is removed
        ("commit", "artifact_commit_mismatch"),
        ("name", "windows_artifact_invalid"),
        ("channel", "windows_channel_mismatch"),
        ("sha", "windows_sha256_mismatch"),
        (
            "notable",
            "authenticode_manifest_mismatch",
        ),  # manifest says Valid, PE has no certificate table
        ("wrongkey", "updater_key_mismatch"),
    ],
)
def test_refusals_happen_before_anything_is_staged(ctx: Ctx, case: str, code: str) -> None:
    put_win_feed(ctx, "0.1.21")
    key = OLD_ID
    if case == "unsigned":
        exe = built(ctx, status="NotSigned", cert_table=0)
    elif case == "commit":
        exe = built(ctx, commit="f" * 40)
    elif case == "name":
        exe = built(ctx, name="RAI Cowork_0.1.22_x64-setup.exe")
    elif case == "channel":
        exe = built(ctx, channel="uat")
    elif case == "sha":
        exe = built(ctx)
        exe.write_bytes(exe.read_bytes() + b"x")
    elif case == "notable":
        exe = built(ctx, cert_table=0)
    else:
        exe, key = built(ctx), WRONG_ID
    fails(publish(ctx, exe, key=key), code)
    assert (
        not any(p.name.endswith("latest.json") for p in ctx.out.rglob("*"))
        if ctx.out.exists()
        else True
    )
    if case != "wrongkey":
        assert "sign key" not in ctx.log()


def test_gate_reads_the_windows_feed_before_any_key(ctx: Ctx) -> None:
    put_win_feed(ctx, "0.1.22")  # this version is already on the windows feed
    fails(publish(ctx, built(ctx)), "version_already_published", rc=3)
    assert "sign key" not in ctx.log() and ctx.staged() == []


def test_verify_only_reads_no_key(ctx: Ctx) -> None:
    put_win_feed(ctx, "0.1.21")
    r = ctx.run(
        "--channel",
        "ci",
        "--windows-release-artifact",
        str(built(ctx)),
        "--out-dir",
        str(ctx.out),
        "--verify-only",
    )
    assert r.returncode == 0, r.stderr
    assert ctx.staged() == ["updates/rai-cowork-0.1.22-x64-setup.exe"]
    assert "sign key" not in ctx.log()


def test_target_selects_the_platform_feed_for_gate_and_smoke(ctx: Ctx) -> None:
    put_win_feed(ctx, "0.1.21")
    ctx.put_feed(OLD_BASE, "0.1.22", OLD_ID)  # macOS feed already at the tree version
    assert ctx.run("--channel", "ci", "--version-gate", "--target", WIN).returncode == 0
    fails(ctx.run("--channel", "ci", "--version-gate"), "version_already_published", rc=3)
    put_win_feed(ctx, "0.1.22")
    r = ctx.run("--channel", "ci", "--verify-feed", "0.1.22", "--target", WIN)
    assert r.returncode == 0, r.stderr
    put_win_feed(ctx, "0.1.22", kid=WRONG_ID)
    fails(
        ctx.run("--channel", "ci", "--verify-feed", "0.1.22", "--target", WIN),
        "feed_smoke_failed:signature",
    )


def test_target_belongs_to_gate_and_smoke_only(ctx: Ctx) -> None:
    fails(ctx.run("--channel", "ci", "--check-version", "--target", WIN), "--target belongs to")
    fails(ctx.run("--channel", "ci", "--target", "linux-x86_64"), "--target must be")
