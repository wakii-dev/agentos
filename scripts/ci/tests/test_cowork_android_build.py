"""#2748: scripts/ci/cowork-android-build.sh — the build stage of the Android Cowork jobs (App Center, signed release).

Runs the script inside a throw-away repo with stubs on PATH (npm, npx, node, cargo, rustup, java) and a fake Android SDK
(build-tools apksigner / zipalign / aapt2 stubs, an NDK dir). `npx tauri android build` writes the unsigned universal
.apk where tauri-cli 2.12.3 / cargo-mobile2 0.22.5 put it, its content a JSON of the package / versionName /
versionCode the overlay config asked for; `aapt2 dump badging` reads it back. Every stub logs its argv and which secret
it could see. Each gate has a case that goes red when it is removed.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = "scripts/ci/cowork-android-build.sh"
PACKAGES = {"ci": "vn.frt.raicowork.ci", "prod": "vn.frt.raicowork"}
CERT = "9a30d83556c28ddbaccc45020b5b054348f9701f0b7f2407fd9ee695068c41c9"
KS_PW = "keystore-pass-not-printed"
KS_BYTES = b"PKCS12-KEYSTORE-BYTES"
UNSIGNED = "app/build/outputs/apk/universal/release/app-universal-release-unsigned.apk"

# Shared by every stub: one JSON line per call with argv and the secrets it could see (by env value or argv).
LOGGER = r'''
import json, os, sys
def log(tool, extra=None):
    d = os.environ["STUB_DIR"]
    pw, ks = os.environ["STUB_KS_PW"], os.environ["STUB_KS_SRC"]
    rec = {"tool": tool, "argv": sys.argv[1:],
           "pw_env": sorted(k for k, v in os.environ.items() if pw in v and k != "STUB_KS_PW"),
           "ks_env": sorted(k for k, v in os.environ.items() if ks in v and k != "STUB_KS_SRC"),
           "pw_argv": any(pw in a for a in sys.argv), "ks_argv": any(ks in a for a in sys.argv)}
    rec.update(extra or {})
    open(d + "/calls.jsonl", "a").write(json.dumps(rec) + "\n")
'''


def _py(body: str) -> str:
    return "#!/usr/bin/env python3\n" + LOGGER + body


STUB_GENERIC = _py(r'''
import os
log(os.path.basename(sys.argv[0]))
if sys.argv[1:2] == ["--version"]:
    print(os.path.basename(sys.argv[0]) + " 1.0.0-stub")
''')

STUB_JAVA = _py(r'''
log("java")
sys.stderr.write('openjdk version "%s" 2026-01-01\n' % os.environ.get("STUB_JAVA_VERSION", "17.0.12"))
''')

STUB_RUSTUP = _py(r'''
log("rustup")
a = sys.argv[1:]
if a[:2] == ["target", "list"]:
    for t in ("aarch64-linux-android", "armv7-linux-androideabi", "aarch64-apple-ios"):
        if t != os.environ.get("STUB_NO_TARGET"):
            print(t)
    # #3156: a long installed list, so whatever reads it after a match has more left to write.
    for i in range(int(os.environ.get("STUB_EXTRA_TARGETS", "0"))):
        print("extra-target-%d" % i)
elif a[:2] == ["which", "cargo"]:
    print(os.environ["STUB_DIR"] + "/toolchain/bin/cargo")
elif a[:1] == ["--version"]:
    print("rustup 1.28.2-stub")
elif a[:2] == ["target", "add"]:
    sys.exit(1)
''')

STUB_NPX = _py(r'''
a = sys.argv[1:]
cfg = json.load(open(a[a.index("--config") + 1])) if "--config" in a else None
env = {k: os.environ.get(k) for k in ("COWORK_RELEASE_CHANNEL", "TAURI_COWORK_RELEASE_CHANNEL", "NDK_HOME",
                                      "ANDROID_HOME", "GRADLE_USER_HOME", "CI")}
env["PATH0"] = os.environ["PATH"].split(":")[0]
log("npx", {"config": cfg, "env": env})
android = os.path.join(os.environ["TAURI_DIR"], "gen", "android")
if a[:3] == ["tauri", "android", "init"]:
    os.makedirs(android + "/app", exist_ok=True)
    if not os.environ.get("STUB_NO_GRADLE_PROPERTIES"):
        open(android + "/gradle.properties", "w").write("org.gradle.jvmargs=-Xmx2048m")
elif a[:3] == ["tauri", "android", "build"]:
    if os.environ.get("STUB_BUILD_RC"):
        sys.exit(int(os.environ["STUB_BUILD_RC"]))
    if os.environ.get("STUB_NO_APK"):
        sys.exit(0)
    version = json.load(open(os.path.join(os.environ["TAURI_DIR"], "tauri.conf.json")))["version"]
    apk = os.path.join(android, "''' + UNSIGNED + r'''")
    os.makedirs(os.path.dirname(apk), exist_ok=True)
    json.dump({"name": cfg["identifier"], "versionName": version,
               "versionCode": str(cfg["bundle"]["android"]["versionCode"])}, open(apk, "w"))
''')

STUB_NPM = _py(r'''
log("npm")
if sys.argv[1:2] == ["--version"]:
    print("10.9.0")
''')

STUB_ZIPALIGN = _py(r'''
import shutil
log("zipalign")
a = sys.argv[1:]
shutil.copy(a[-2], a[-1])
''')

STUB_APKSIGNER = _py(r'''
import shutil
a = sys.argv[1:]
if a[0] == "sign":
    ks = a[a.index("--ks") + 1]
    extra = {"ks_mode": oct(os.stat(ks).st_mode & 0o777), "ks_dir_mode": oct(os.stat(os.path.dirname(ks)).st_mode & 0o777),
             "ks_same": open(ks, "rb").read() == open(os.environ["STUB_KS_SRC"], "rb").read(),
             "pass_ok": os.environ.get("COWORK_ANDROID_KS_PASS") == os.environ["STUB_KS_PW"], "ks_path": ks}
    log("apksigner", extra)
    if os.environ.get("STUB_SIGN_RC"):
        sys.exit(int(os.environ["STUB_SIGN_RC"]))
    shutil.copy(a[-1], a[a.index("--out") + 1])
elif a[0] == "verify":
    log("apksigner")
    if os.environ.get("STUB_VERIFY_RC"):
        print("DOES NOT VERIFY"); sys.exit(int(os.environ["STUB_VERIFY_RC"]))
    print("Signer #1 certificate DN: CN=RAI Cowork")
    print("Signer #1 certificate SHA-256 digest: " + os.environ.get("STUB_CERT", "''' + CERT + r'''"))
    print("Signer #1 certificate SHA-1 digest: 0000")
''')

STUB_AAPT2 = _py(r'''
log("aapt2")
b = json.load(open(sys.argv[-1]))
b.update(json.loads(os.environ.get("STUB_BADGING", "{}")))
print("package: name='%s' versionCode='%s' versionName='%s' platformBuildVersionName='16'" %
      (b["name"], b["versionCode"], b["versionName"]))
print("sdkVersion:'24'")
''')


# The app name per channel: ci carries a suffix (release-channels/ci.json product_name), prod none (#2748).
NAMES = {"ci": "RAI Cowork CI", "prod": "RAI Cowork"}

class Env:
    def __init__(self, tmp: Path):
        self.repo = tmp / "repo"
        self.stub = tmp / "stub"
        for d in ("scripts/ci", "apps/cowork/src-tauri", "apps/cowork-extension", "services/ui-v2"):
            (self.repo / d).mkdir(parents=True)
        shutil.copy2(ROOT / SCRIPT, self.repo / SCRIPT)
        shutil.copy2(ROOT / "scripts/ci/cowork-env.sh", self.repo / "scripts/ci/cowork-env.sh")
        shutil.copy2(ROOT / "scripts/cowork-product-name.sh", self.repo / "scripts/cowork-product-name.sh")
        (self.repo / "apps/cowork/release-channels").mkdir(parents=True, exist_ok=True)
        (self.repo / "apps/cowork/release-channels/ci.json").write_text(json.dumps({"product_name": "RAI Cowork CI"}))
        (self.repo / "apps/cowork/src-tauri/tauri.conf.json").write_text(
            json.dumps({"version": "1.0.2", "productName": "RAI Cowork"}))
        self.bin = self.stub / "bin"
        self.sdk = self.stub / "sdk"
        self.bt = self.sdk / "build-tools/35.0.0"
        for d in (self.bin, self.bt, self.sdk / "build-tools/34.0.0", self.sdk / "ndk/27.0.12077973"):
            d.mkdir(parents=True)
        (self.sdk / "ndk/27.0.12077973/source.properties").write_text("Pkg.Revision = 27.0.12077973\n")
        stubs = {self.bin / "java": STUB_JAVA, self.bin / "rustup": STUB_RUSTUP, self.bin / "npx": STUB_NPX,
                 self.bin / "npm": STUB_NPM, self.bin / "node": STUB_GENERIC, self.bin / "cargo": STUB_GENERIC,
                 self.bt / "zipalign": STUB_ZIPALIGN, self.bt / "apksigner": STUB_APKSIGNER,
                 self.bt / "aapt2": STUB_AAPT2}
        for p, body in stubs.items():
            p.write_text(body)
            p.chmod(0o755)
        self.ks = self.stub / "jenkins-secret-file.p12"
        self.ks.write_bytes(KS_BYTES)
        self.out = self.repo / "out"
        self.tmpdir = self.repo / ".cowork-android-tmp"

    def run(self, *args: str, env: dict | None = None, creds: bool = True) -> subprocess.CompletedProcess:
        path = f"{self.bin}:{Path(sys.executable).parent}:/usr/bin:/bin"
        e = {"PATH": path, "HOME": str(self.stub), "STUB_DIR": str(self.stub), "STUB_KS_PW": KS_PW,
             "STUB_KS_SRC": str(self.ks), "TAURI_DIR": str(self.repo / "apps/cowork/src-tauri"),
             "BUILD_NUMBER": "57", "ANDROID_HOME": str(self.sdk), "COWORK_ANDROID_CERT_SHA256": CERT,
             "COWORK_TOOLS_DIR": str(self.stub / "tools")}
        if creds:
            e["COWORK_ANDROID_KEYSTORE"] = str(self.ks)
            e["COWORK_ANDROID_KEYSTORE_PASSWORD"] = KS_PW
        e.update(env or {})
        e = {k: v for k, v in e.items() if v is not None}
        return subprocess.run(["bash", str(self.repo / SCRIPT), *args], cwd=self.repo, env=e,
                              capture_output=True, text=True)

    def calls(self, tool: str | None = None) -> list[dict]:
        p = self.stub / "calls.jsonl"
        rows = [json.loads(ln) for ln in p.read_text().splitlines()] if p.exists() else []
        return [r for r in rows if tool is None or r["tool"] == tool]


@pytest.fixture()
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


def out(r: subprocess.CompletedProcess) -> str:
    return r.stdout + r.stderr


@pytest.mark.parametrize("channel", ["ci", "prod"])
def test_build_signs_with_the_release_keystore_and_writes_the_apk(env: Env, channel: str) -> None:
    r = env.run("--channel", channel)
    assert r.returncode == 0, out(r)
    apk = env.out / "rai-cowork-1.0.2-android.apk"
    assert apk.is_file()
    ev = json.loads((env.out / "android-build-evidence.json").read_text())
    assert ev["channel"] == channel and ev["package"] == PACKAGES[channel] and ev["version"] == "1.0.2"
    assert ev["build_number"] == 57 and ev["apk"] == apk.name and ev["cert_sha256"] == CERT
    assert ev["cert_verified"] is True
    import hashlib
    assert ev["apk_sha256"] == hashlib.sha256(apk.read_bytes()).hexdigest()
    # Package per channel and versionCode = BUILD_NUMBER, in both tauri calls (overlay config).
    init, build = env.calls("npx")
    assert init["argv"][:3] == ["tauri", "android", "init"] and "--ci" in init["argv"]
    assert build["argv"][:3] == ["tauri", "android", "build"]
    for flag in ("--ci", "--apk"):
        assert flag in build["argv"]
    assert [build["argv"][i + 1] for i, x in enumerate(build["argv"]) if x == "--target"] == ["aarch64", "armv7"]
    for call in (init, build):
        assert call["config"] == {"productName": NAMES[channel], "identifier": PACKAGES[channel], "build": {"beforeBuildCommand": ""},
                                  "bundle": {"android": {"versionCode": 57}}}
    assert build["env"]["TAURI_COWORK_RELEASE_CHANNEL"] == channel == build["env"]["COWORK_RELEASE_CHANNEL"]
    assert build["env"]["NDK_HOME"] == str(env.sdk / "ndk/27.0.12077973")
    assert build["env"]["GRADLE_USER_HOME"] == str(env.stub / "tools/gradle")
    assert build["env"]["PATH0"] == str(env.stub / "toolchain/bin")
    # Signed with the latest build-tools, the keystore copy in a 0700 dir, the password by env only.
    sign = next(c for c in env.calls("apksigner") if c["argv"][0] == "sign")
    a = sign["argv"]
    assert a[a.index("--ks-type") + 1] == "PKCS12" and a[a.index("--ks-key-alias") + 1] == "raicowork"
    assert a[a.index("--ks-pass") + 1] == "env:COWORK_ANDROID_KS_PASS"
    assert sign["pass_ok"] and sign["ks_same"] and sign["ks_mode"] == "0o600" and sign["ks_dir_mode"] == "0o700"
    assert sign["pw_env"] == ["COWORK_ANDROID_KS_PASS"]
    assert not Path(sign["ks_path"]).exists(), "the keystore copy must be gone right after signing"
    (za,) = env.calls("zipalign")
    assert za["argv"][:3] == ["-f", "-P", "16"]
    # AGP must not download SDK packages into the agent's shared SDK (R-21g).
    props = (env.repo / "apps/cowork/src-tauri/gen/android/gradle.properties").read_text().splitlines()
    assert props[0] == "org.gradle.jvmargs=-Xmx2048m" and props[-1] == "android.builder.sdkDownload=false"
    assert KS_PW not in out(r)


def test_secrets_never_reach_argv_nor_npm_tauri_or_other_tools(env: Env) -> None:
    # Red if the password or the keystore path is passed in argv, or left in the environment of npm / tauri / Gradle.
    assert env.run("--channel", "ci").returncode == 0
    calls = env.calls()
    assert calls
    for c in calls:
        assert not c["pw_argv"] and not c["ks_argv"], c
        assert c["ks_env"] == [], c
        if not (c["tool"] == "apksigner" and c["argv"][0] == "sign"):
            assert c["pw_env"] == [], c


def test_missing_keystore_or_password_stops_before_anything(env: Env) -> None:
    r = env.run("--channel", "ci", creds=False)
    assert r.returncode != 0 and "keystore_missing" in out(r) and env.calls() == []
    r = env.run("--channel", "ci", env={"COWORK_ANDROID_KEYSTORE_PASSWORD": ""})
    assert r.returncode != 0 and "keystore_password_missing" in out(r) and env.calls() == []


@pytest.mark.parametrize("over,name", [
    ({"ANDROID_HOME": None}, "ANDROID_HOME"),
    ({"STUB_NO_TARGET": "armv7-linux-androideabi"}, "rust-target-armv7-linux-androideabi"),
    ({"STUB_JAVA_VERSION": "11.0.20"}, "java>=17"),
])
def test_missing_tool_stops_named_before_the_build(env: Env, over: dict, name: str) -> None:
    # Red if a tool is not checked up front: tauri would try `rustup target add` or Gradle would fail late.
    r = env.run("--channel", "ci", env=over)
    assert r.returncode != 0 and f"tool_missing:{name}" in out(r), out(r)
    assert env.calls("npx") == [] and [c for c in env.calls("npm") if c["argv"] != ["--version"]] == []
    assert not any(c["argv"][:2] == ["target", "add"] for c in env.calls("rustup"))


def test_an_installed_target_is_found_however_long_the_list_is(env: Env) -> None:
    # #3156: red while the check is `printf | grep -q` under pipefail — grep stops at the match, printf
    # gets SIGPIPE writing the rest, the pipeline fails and an installed target reads as tool_missing.
    r = env.run("--channel", "ci", env={"STUB_EXTRA_TARGETS": "20000"})
    assert r.returncode == 0 and "tool_missing" not in out(r), out(r)


def test_unset_android_home_falls_back_to_the_macos_default_sdk(env: Env) -> None:
    # Red if the script only reads ANDROID_HOME: the Jenkins agent exports no SDK path (#2748 build #2).
    default = env.stub / "Library/Android/sdk"
    default.parent.mkdir(parents=True)
    env.sdk.rename(default)
    r = env.run("--channel", "ci", env={"ANDROID_HOME": None})
    assert r.returncode == 0, out(r)
    build = [c for c in env.calls("npx") if c["argv"][:3] == ["tauri", "android", "build"]][0]
    assert build["env"]["ANDROID_HOME"] == str(default)


@pytest.mark.parametrize("tool", ["aapt2", "apksigner", "zipalign"])
def test_missing_build_tool_is_named(env: Env, tool: str) -> None:
    (env.bt / tool).unlink()
    r = env.run("--channel", "ci")
    assert r.returncode != 0 and f"tool_missing:{tool}" in out(r) and env.calls("npx") == []


def test_missing_ndk_is_named_and_every_version_is_printed(env: Env) -> None:
    shutil.rmtree(env.sdk / "ndk")
    r = env.run("--channel", "ci")
    assert r.returncode != 0 and "tool_missing:ndk" in out(r) and env.calls("npx") == []
    for tool in ("ANDROID_HOME", "apksigner", "java", "node", "npm", "cargo", "rustup"):
        assert f"tool {tool}" in r.stdout, tool


def test_a_release_build_tools_beats_a_newer_preview_dir(env: Env) -> None:
    # Red if a preview (36.0.0-rc1) sorts above the release of the same version.
    rc, rel = env.sdk / "build-tools/36.0.0-rc1", env.sdk / "build-tools/36.0.0"
    for d in (rc, rel):
        d.mkdir()
        for t in ("zipalign", "apksigner", "aapt2"):
            shutil.copy2(env.bt / t, d / t)
    r = env.run("--channel", "ci")
    assert r.returncode == 0, out(r)
    assert f"tool apksigner    {rel}/apksigner" in r.stdout, r.stdout


def test_init_without_gradle_properties_is_named(env: Env) -> None:
    r = env.run("--channel", "ci", env={"STUB_NO_GRADLE_PROPERTIES": "1"})
    assert r.returncode != 0 and "android_init_failed" in out(r) and "gradle.properties" in out(r)
    assert [c for c in env.calls("npx") if c["argv"][:3] == ["tauri", "android", "build"]] == []


def test_cert_digest_mismatch_stops_and_writes_nothing(env: Env) -> None:
    # Red if the signing certificate is not compared: an .apk signed by another key would reach App Center.
    r = env.run("--channel", "ci", env={"STUB_CERT": "AB" * 32})
    assert r.returncode != 0 and "android_cert_mismatch" in out(r)
    assert not (env.out / "rai-cowork-1.0.2-android.apk").exists()
    assert not (env.out / "android-build-evidence.json").exists()


@pytest.mark.parametrize("value", [None, "REPLACE-ME"])
def test_unset_cert_refuses_a_real_build(env: Env, value: str | None) -> None:
    r = env.run("--channel", "ci", env={"COWORK_ANDROID_CERT_SHA256": value})
    assert r.returncode != 0 and "android_cert_sha256_unset" in out(r) and env.calls("npx") == []


def test_unset_cert_dry_run_builds_prints_the_digest_and_marks_it_unverified(env: Env) -> None:
    r = env.run("--channel", "ci", env={"COWORK_ANDROID_CERT_SHA256": "REPLACE-ME", "COWORK_RELEASE_DRY_RUN": "1"})
    assert r.returncode == 0, out(r)
    assert CERT in r.stdout
    ev = json.loads((env.out / "android-build-evidence.json").read_text())
    assert ev["cert_verified"] is False and ev["cert_sha256"] == CERT


@pytest.mark.parametrize("badging,field", [({"versionCode": "56"}, "versionCode"),
                                           ({"name": "vn.frt.raicowork"}, "name"),
                                           ({"versionName": "1.0.1"}, "versionName")])
def test_apk_is_checked_after_signing(env: Env, badging: dict, field: str) -> None:
    r = env.run("--channel", "ci", env={"STUB_BADGING": json.dumps(badging)})
    assert r.returncode != 0 and "apk_mismatch" in out(r) and field in out(r)
    assert not (env.out / "rai-cowork-1.0.2-android.apk").exists()


def test_failed_signature_verification_is_named(env: Env) -> None:
    r = env.run("--channel", "ci", env={"STUB_VERIFY_RC": "1"})
    assert r.returncode != 0 and "apk_signature_invalid" in out(r)


def test_sign_failure_is_named_and_removes_the_keystore_copy(env: Env) -> None:
    r = env.run("--channel", "ci", env={"STUB_SIGN_RC": "1"})
    assert r.returncode != 0 and "apk_sign_failed" in out(r)
    assert not list(env.tmpdir.glob("*.p12"))


def test_tauri_build_failure_and_missing_apk_are_named(env: Env) -> None:
    r = env.run("--channel", "ci", env={"STUB_BUILD_RC": "3"})
    assert r.returncode != 0 and "android_build_failed: tauri android build exited 3" in out(r)
    r = env.run("--channel", "ci", env={"STUB_NO_APK": "1"})
    assert r.returncode != 0 and "apk_missing" in out(r)


@pytest.mark.parametrize("args", [(), ("--channel", "uat"), ("--channel",)])
def test_channel_must_be_ci_or_prod(env: Env, args: tuple) -> None:
    r = env.run(*args)
    assert r.returncode != 0 and "build_channel_invalid" in out(r)


@pytest.mark.parametrize("value", ["57a", "", "0"])
def test_build_number_must_be_a_positive_integer(env: Env, value: str) -> None:
    r = env.run("--channel", "ci", env={"BUILD_NUMBER": value})
    assert r.returncode != 0 and "build_number_invalid" in out(r) and env.calls() == []


def test_desktop_release_secret_in_env_is_refused(env: Env) -> None:
    r = env.run("--channel", "ci", env={"AWS_SECRET_ACCESS_KEY": "x"})
    assert r.returncode != 0 and "channel_key_in_build_job" in out(r) and env.calls() == []


def test_cleanup_after_a_build_leaves_no_temp_dir(env: Env) -> None:
    assert env.run("--channel", "ci").returncode == 0
    c = env.run("--cleanup", creds=False)
    assert c.returncode == 0, out(c)
    assert not env.tmpdir.exists()


def test_cleanup_fails_loud_when_the_temp_dir_cannot_be_removed(env: Env) -> None:
    # Red if cleanup swallows a failed rm: the keystore copy would stay on the shared agent unnoticed.
    if os.geteuid() == 0:
        pytest.skip("root ignores directory permissions")
    env.tmpdir.mkdir()
    (env.tmpdir / "release.p12").write_bytes(KS_BYTES)
    env.tmpdir.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        r = env.run("--cleanup", creds=False)
        assert r.returncode != 0 and "keystore_not_cleaned" in out(r)
    finally:
        env.tmpdir.chmod(0o700)


def test_cleanup_fails_when_a_keystore_is_left_in_out(env: Env) -> None:
    env.out.mkdir()
    (env.out / "release.jks").write_bytes(b"x")
    r = env.run("--cleanup", creds=False)
    assert r.returncode != 0 and "keystore_not_cleaned" in out(r)


def test_cleanup_passes_on_a_clean_workspace(env: Env) -> None:
    r = env.run("--cleanup", creds=False)
    assert r.returncode == 0 and "no keystore left" in out(r), out(r)
