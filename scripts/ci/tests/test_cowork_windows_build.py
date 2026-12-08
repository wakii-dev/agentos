"""#2462: scripts/ci/cowork-windows-build.sh (spec cowork-app-builds R-6, T-5, §Design 7).

Runs the script in a throw-away repo (the test_cowork_release.py fixture) with stubs for the cross toolchain,
jsign and the Tauri CLI; no token, no real build. Pins:
* stage separation: an updater/S3 secret in the environment stops the build before anything runs;
* a missing tool is named with the install command;
* --sign-file hands the PIN to jsign as `env:COWORK_WINDOWS_TOKEN_PIN` (never argv) and tries it at most ONCE
  per run: after a failure every later call stops before touching the token (a wrong PIN locks it);
* boundary: the manifest it writes is accepted by cowork-release.sh --windows-release-artifact up to the
  Authenticode rule (an unsigned build is refused there with authenticode_required, nothing else).
"""

from __future__ import annotations

import json
import sys
import re
import shutil
import subprocess
from pathlib import Path

import pytest

# --import-mode=importlib (pyproject addopts) does not put this directory on sys.path; the shared
# harness lives in the sibling test module (same pattern as test_assurance_ci.py).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_cowork_release import OLD_ID, Ctx, fails  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
PIN = "CANARY-PIN-4711"
TOOLS = (
    "cargo",
    "node",
    "npm",
    "makensis",
    "cargo-xwin",
    "clang-cl",
    "lld-link",
    "llvm-lib",
    "osslsigncode",
    "7zz",
    "java",
    "pkcs11-tool",
)

NPX_BUILD = """#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
open(os.environ["STUB_LOG"], "a").write("npx " + " ".join(a) + " channel=" + os.environ.get("COWORK_RELEASE_CHANNEL", "") + "\\n")
if a[:2] == ["tauri", "build"]:
    conf = json.load(open("src-tauri/tauri.conf.json"))
    rel = os.path.join(os.environ["CARGO_TARGET_DIR"], "x86_64-pc-windows-msvc", "release")
    os.makedirs(rel + "/bundle/nsis", exist_ok=True)
    open(rel + "/cowork.exe", "wb").write(b"MZexe")
    b = bytearray(0x400); b[0:2] = b"MZ"; b[0x3C] = 0x80; b[0x80:0x84] = b"PE\\0\\0"; b[0x98:0x9A] = b"\\x0b\\x02"
    open(rel + "/bundle/nsis/%s_%s_x64-setup.exe" % (conf["productName"], conf["version"]), "wb").write(bytes(b))
"""
JSIGN = """#!/usr/bin/env bash
{ printf 'jsign'; printf ' %s' "$@"; printf ' PIN_IN_ENV=%s\\n' "${COWORK_WINDOWS_TOKEN_PIN:+yes}"; } >> "$STUB_LOG"
exit "${STUB_JSIGN_RC:-0}"
"""


class Win:
    def __init__(self, ctx: Ctx) -> None:
        self.ctx, self.repo = ctx, ctx.repo
        for rel in ("scripts/ci/cowork-windows-build.sh", "scripts/ci/cowork-env.sh"):
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, self.repo / rel)
        self.bin = ctx.tmp / "winbin"
        self.bin.mkdir()
        for t in TOOLS:
            self.exe(t, "#!/bin/sh\nexit 0\n")
        self.exe("rustup", "#!/bin/sh\necho x86_64-pc-windows-msvc\n")
        # PATH below is stubs + /usr/bin:/bin; python3 lives elsewhere on some images (CI: /usr/local/bin),
        # so the name points at the interpreter running this test.
        self.exe("python3", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        self.exe("npx", NPX_BUILD)
        self.exe("jsign", JSIGN)
        self.secret = self.repo / ".cowork-build-tmp"

    def exe(self, name: str, body: str) -> None:
        p = self.bin / name
        p.write_text(body)
        p.chmod(0o755)

    def run(self, *args: str, tools: bool = True, **env: str) -> subprocess.CompletedProcess:
        path = (f"{self.bin}:" if tools else "") + "/usr/bin:/bin"
        e = {
            "PATH": path,
            "HOME": str(self.ctx.tmp),
            "HOMEBREW_PREFIX": str(self.ctx.tmp / "no-brew"),
            "STUB_LOG": str(self.ctx.log_path),
            "CARGO_TARGET_DIR": str(self.ctx.tmp / "target"),
            "COWORK_OUT_DIR": str(self.ctx.tmp / "out-win"),
            "COWORK_TOOLS_DIR": str(self.ctx.tmp / "no-tools"),
            **env,
        }
        return subprocess.run(
            ["bash", str(self.repo / "scripts/ci/cowork-windows-build.sh"), *args],
            cwd=self.repo,
            env=e,
            capture_output=True,
            text=True,
        )

    def sign_ready(self) -> Path:
        self.secret.mkdir(exist_ok=True)
        (self.secret / "chain.pem").write_text("chain")
        (self.secret / "pkcs11.cfg").write_text("cfg")
        f = self.ctx.tmp / "cowork.exe"
        f.write_bytes(b"MZ")
        return f


@pytest.fixture
def win(tmp_path: Path) -> Win:
    return Win(Ctx(tmp_path))


@pytest.mark.parametrize("var", ["TAURI_SIGNING_PRIVATE_KEY", "AWS_SECRET_ACCESS_KEY"])
def test_a_publish_secret_stops_the_build_first(win: Win, var: str) -> None:
    fails(win.run("--unsigned", **{var: "x"}), "channel_key_in_build_job")
    assert "npx" not in win.ctx.log()


def test_unsigned_and_a_bound_pin_is_ambiguous(win: Win) -> None:
    fails(win.run("--unsigned", COWORK_WINDOWS_TOKEN_PIN=PIN), "signing_mode_ambiguous")


def test_missing_tools_are_named_with_the_install_command(win: Win) -> None:
    r = win.run("--unsigned", tools=False)
    fails(r, "windows_toolchain_missing")
    assert "cargo-xwin" in r.stderr and "brew install" in r.stderr


def test_signed_build_needs_the_pin_and_the_cert_label(win: Win) -> None:
    fails(win.run(), "windows_token_pin_missing")
    fails(win.run(COWORK_WINDOWS_TOKEN_PIN=PIN), "windows_cert_label_missing")


def test_sign_file_passes_the_pin_by_environment_only(win: Win) -> None:
    f = win.sign_ready()
    r = win.run(
        "--sign-file", str(f), COWORK_WINDOWS_TOKEN_PIN=PIN, COWORK_WINDOWS_CERT_LABEL="te-label"
    )
    assert r.returncode == 0, r.stderr
    call = [ln for ln in win.ctx.log().splitlines() if ln.startswith("jsign")][0]
    assert "--storepass env:COWORK_WINDOWS_TOKEN_PIN" in call and "PIN_IN_ENV=yes" in call
    assert PIN not in win.ctx.log() and PIN not in r.stdout + r.stderr
    assert "--tsmode RFC3161" in call and "--alg SHA-256" in call and "--alias te-label" in call


def test_a_failed_signature_is_never_retried_in_the_same_run(win: Win) -> None:
    # RED when the marker is removed: the second call would reach jsign (= a second PIN attempt).
    f = win.sign_ready()
    env = {"COWORK_WINDOWS_TOKEN_PIN": PIN, "COWORK_WINDOWS_CERT_LABEL": "te-label"}
    fails(win.run("--sign-file", str(f), STUB_JSIGN_RC="1", **env), "authenticode_sign_failed")
    fails(win.run("--sign-file", str(f), **env), "not trying the token PIN again")
    assert sum(ln.startswith("jsign") for ln in win.ctx.log().splitlines()) == 1


def test_cleanup_leaves_no_temp_dir(win: Win) -> None:
    win.sign_ready()
    assert win.run("--cleanup").returncode == 0
    assert not win.secret.exists()


def test_unsigned_build_manifest_meets_the_release_script_boundary(win: Win) -> None:
    ctx = win.ctx
    r = win.run("--unsigned")
    assert r.returncode == 0, r.stderr + r.stdout
    exe = ctx.tmp / "out-win/rai-cowork-0.1.22-x64-setup.exe"
    m = json.loads(Path(f"{exe}.manifest.json").read_text())
    assert m["artifact"] == exe.name and m["target"] == "windows-x86_64" and m["channel"] == "ci"
    assert (
        m["commit"] == ctx.git("rev-parse", "HEAD") and m["authenticode"]["status"] == "NotSigned"
    )
    assert (
        "tauri build --runner cargo-xwin --target x86_64-pc-windows-msvc --bundles nsis channel=ci"
        in ctx.log()
    )
    # Every field the release side checks passes; only the Authenticode rule refuses an unsigned installer.
    ctx.put_feed("cowork/updates", "0.1.21", OLD_ID)
    (ctx.feed / "cowork/updates/windows-x86_64").mkdir(parents=True)
    rel = ctx.run(
        "--channel",
        "ci",
        "--windows-release-artifact",
        str(exe),
        "--out-dir",
        str(ctx.out),
        COWORK_FIRST_RELEASE="1",
        TAURI_SIGNING_PRIVATE_KEY=f"KEY:{OLD_ID}",
    )
    fails(rel, "authenticode_required")
    assert "sign key" not in ctx.log()


# Signed path with stubs for the token tools: Tauri (stub) runs the signCommand overlay for cowork.exe and the
# installer, as tauri-bundler does. openssl/pkcs11-tool/osslsigncode are stubs (no token, no real certificate).
SIGNING_NPX = (
    NPX_BUILD
    + """    cfg = a[a.index("--config") + 1] if "--config" in a else None
    if cfg:
        import subprocess
        sc = json.load(open(cfg))["bundle"]["windows"]["signCommand"]
        for f in (rel + "/cowork.exe", rel + "/bundle/nsis/%s_%s_x64-setup.exe" % (conf["productName"], conf["version"])):
            subprocess.run([sc["cmd"]] + [f if x == "%1" else x for x in sc["args"]], check=True)
"""
)
# The two CA pins, read from the script itself (one source).
_SCRIPT = (ROOT / "scripts/ci/cowork-windows-build.sh").read_text()
PINS = dict(re.findall(r"^CA_(INTER|ROOT)_SHA256=(\S+)", _SCRIPT, re.M))
# curl stub: the fetched "certificate" is the name of the CA it stands for (STUB_CA_FORGE=1 serves a wrong file).
CURL_CA = """#!/usr/bin/env bash
out=""; prev=""; url=""
for x in "$@"; do [ "$prev" = "-o" ] && out="$x"; case "$x" in http*) url="$x" ;; esac; prev="$x"; done
case "$url" in *rootr45*) echo ROOT > "$out" ;; *) echo INTER > "$out" ;; esac
[ -z "${STUB_CA_FORGE:-}" ] || echo FORGED > "$out"
"""
OPENSSL = (
    """#!/usr/bin/env bash
out=""; in=""; prev=""
for x in "$@"; do [ "$prev" = "-out" ] && out="$x"; [ "$prev" = "-in" ] && in="$x"; prev="$x"; done
case " $* " in *" -fingerprint "*)
  case "$(cat "$in")" in ROOT) echo "sha256 Fingerprint=%(ROOT)s" ;; INTER) echo "sha256 Fingerprint=%(INTER)s" ;; *) echo "sha256 Fingerprint=00" ;; esac
  exit 0 ;;
esac
[ -z "$out" ] || echo PEM > "$out"
case " $* " in
  *" -serial "*) echo "serial=0A1B" ;;
  *" -subject "*) echo "subject=CN=Stub Signer" ;;
esac
exit 0
"""
    % PINS
)
PKCS11 = """#!/usr/bin/env bash
case " $* " in *" -L "*) printf 'Slot 0 (0x0): SafeNet\\n  token label        : FPT\\n'; exit 0 ;; esac
out=""; prev=""
for x in "$@"; do [ "$prev" = "-o" ] && out="$x"; prev="$x"; done
[ -z "$out" ] || echo DER > "$out"
"""
OSSL = """#!/bin/sh
printf 'Serial : 0A1B\\nSignature verification: ok\\n'
"""
SEVENZIP = """#!/usr/bin/env bash
# 7zz x -y -o<dir> <installer> cowork.exe uninstall.exe → the payload files
out=""; for x in "$@"; do case "$x" in -o*) out="${x#-o}" ;; esac; done
printf 'MZ' > "$out/cowork.exe"; printf 'MZ' > "$out/uninstall.exe"
"""
NPM_LOG = """#!/usr/bin/env bash
printf 'npm %s PIN_IN_ENV=%s\\n' "$1" "${COWORK_WINDOWS_TOKEN_PIN:+yes}" >> "$STUB_LOG"
"""


def signing_stubs(win: Win) -> dict[str, str]:
    for name, body in (
        ("npx", SIGNING_NPX),
        ("openssl", OPENSSL),
        ("pkcs11-tool", PKCS11),
        ("osslsigncode", OSSL),
        ("7zz", SEVENZIP),
        ("curl", CURL_CA),
    ):
        win.exe(name, body)
    lib = win.ctx.tmp / "libeTPkcs11.dylib"
    lib.write_text("")
    return {
        "COWORK_WINDOWS_TOKEN_PIN": PIN,
        "COWORK_WINDOWS_CERT_LABEL": "te-label",
        "COWORK_PKCS11_LIB": str(lib),
    }


def test_signed_build_pin_reaches_only_the_signer(win: Win) -> None:
    # RED when the PIN stays exported for the whole script: npm ci (third-party install scripts) would see it.
    env = signing_stubs(win)
    win.exe("npm", NPM_LOG)
    r = win.run(**env)
    assert r.returncode == 0, r.stderr + r.stdout
    log = win.ctx.log().splitlines()
    signs = [ln for ln in log if ln.startswith("jsign")]
    assert len(signs) == 2 and all("PIN_IN_ENV=yes" in ln for ln in signs), log
    npm = [ln for ln in log if ln.startswith("npm ")]
    assert len(npm) == 3 and all(ln.endswith("PIN_IN_ENV=") for ln in npm), npm
    assert PIN not in win.ctx.log() and PIN not in r.stdout + r.stderr
    m = json.loads(
        (win.ctx.tmp / "out-win/rai-cowork-0.1.22-x64-setup.exe.manifest.json").read_text()
    )
    assert m["authenticode"] == {"status": "Valid", "signer": "CN=Stub Signer"}


def test_the_payload_inside_the_installer_is_verified(win: Win) -> None:
    # RED when only the installer is checked: Tauri packs a signed COPY of cowork.exe (measured 2026-12-03),
    # so an unsigned file inside the installer must stop the build.
    env = signing_stubs(win)
    win.exe(
        "osslsigncode",
        '#!/bin/sh\ncase "$*" in *uninstall.exe*) echo "No signature found"; exit 1 ;; esac\n'
        "printf 'Serial : 0A1B\\nSignature verification: ok\\n'\n",
    )
    r = win.run(**env)
    fails(r, "authenticode_verify_failed: uninstall.exe inside the installer")
    assert not (win.ctx.tmp / "out-win/rai-cowork-0.1.22-x64-setup.exe.manifest.json").exists()


def test_a_ca_file_that_is_not_the_pinned_one_stops_before_signing(win: Win) -> None:
    # RED when the pin check is removed: the build would sign with a chain nobody checked.
    assert set(PINS) == {"INTER", "ROOT"}
    env = signing_stubs(win)
    fails(win.run(STUB_CA_FORGE="1", **env), "authenticode_chain_pin_mismatch")
    assert "jsign" not in win.ctx.log() and "npx" not in win.ctx.log()


def test_the_script_never_traces() -> None:
    code = [
        ln
        for ln in (ROOT / "scripts/ci/cowork-windows-build.sh").read_text().splitlines()
        if not ln.lstrip().startswith("#")
    ]
    assert not any("set -x" in ln for ln in code)
    assert not any("--storepass" in ln and "env:" not in ln for ln in code), (
        "the PIN must never reach argv"
    )


# ── #2462 T-9: one script for the ci and prod jobs ──────────────────────────────────────────────────────────
def test_prod_channel_is_baked_in_and_recorded_with_the_build_number(win: Win) -> None:
    # Red if --channel is ignored: the prod job would ship an installer wired to the ci backend.
    r = win.run("--channel", "prod", "--unsigned", BUILD_NUMBER="57", COWORK_RELEASE_CHANNEL="prod")
    assert r.returncode == 0, r.stderr + r.stdout
    m = json.loads(Path(win.ctx.tmp / "out-win/rai-cowork-0.1.22-x64-setup.exe.manifest.json").read_text())
    assert m["channel"] == "prod" and m["build_number"] == 57
    assert "--bundles nsis channel=prod" in win.ctx.log()


def test_no_build_number_outside_jenkins_is_null(win: Win) -> None:
    r = win.run("--unsigned")
    assert r.returncode == 0, r.stderr
    m = json.loads(Path(win.ctx.tmp / "out-win/rai-cowork-0.1.22-x64-setup.exe.manifest.json").read_text())
    assert m["build_number"] is None


@pytest.mark.parametrize("args, env, code", [
    (("--channel", "uat"), {}, "build_channel_invalid"),
    (("--channel",), {}, "build_channel_invalid"),
    (("--channel", "ci"), {"COWORK_RELEASE_CHANNEL": "prod"}, "build_channel_mismatch"),
])
def test_channel_must_be_ci_or_prod_and_match_the_job(win: Win, args: tuple, env: dict, code: str) -> None:
    fails(win.run(*args, "--unsigned", **env), code)
    assert "npx" not in win.ctx.log()


@pytest.mark.parametrize("channel", ["ci", "prod"])
def test_the_pin_error_names_the_channel_credential(win: Win, channel: str) -> None:
    # B 2026-12-08 (ITBU-13214): one credential per channel, like macOS.
    r = win.run("--channel", channel)
    fails(r, "windows_token_pin_missing")
    assert f"cowork-windows-token-pin-{channel}" in r.stderr
