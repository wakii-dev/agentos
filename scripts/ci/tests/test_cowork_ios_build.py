"""#2710: scripts/ci/cowork-ios-build.sh — the build stage of the iOS Cowork jobs (App Center, In-House, fastlane match).

Runs the script inside a throw-away repo with stubs on PATH for the macOS-only tools (fastlane, security, plutil,
codesign, xcodebuild, xcodegen, pod, idevicesyslog, rustup, cargo, node, npm, npx). `fastlane match` installs the
profile the test gives; `npx tauri ios init` writes gen/apple/{project.yml,ExportOptions.plist} like tauri-cli 2.12.3's
template; `xcodegen` turns the app's base settings into a project.pbxproj; `npx tauri ios build` writes an .ipa whose
Info.plist and embedded.mobileprovision come from the test. Each gate has a case that goes red when it is removed.
"""
from __future__ import annotations

import datetime
import json
import os
import plistlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = "scripts/ci/cowork-ios-build.sh"
TEAM = "44KB27KZ38"
BUNDLES = {"ci": "vn.frt.raicowork.ci", "prod": "vn.frt.raicowork"}
UUID = "11111111-2222-3333-4444-555555555555"
MATCH_PW = "match-pass-not-printed"
KC_PW = "keychain-pass-not-printed"

# `security cms -D -i <file>` prints the file (profiles are written as plain plists).
STUB_SECURITY = r'''#!/usr/bin/env bash
echo "security $*" >> "$STUB_DIR/security.log"
case "$1" in
  cms) shift; while [ $# -gt 0 ]; do [ "$1" = -i ] && { cat "$2"; exit $?; }; shift; done; exit 1 ;;
  unlock-keychain) exit "${STUB_UNLOCK_RC:-0}" ;;
esac
'''

STUB_PLUTIL = r'''#!/usr/bin/env python3
import json, plistlib, sys
a = sys.argv[1:]
assert a[0] == "-replace" and a[2] in ("-string", "-json"), a
p = plistlib.load(open(a[4], "rb"))
p[a[1]] = a[3] if a[2] == "-string" else json.loads(a[3])
plistlib.dump(p, open(a[4], "wb"))
'''

STUB_RUSTUP = r'''#!/usr/bin/env bash
echo "rustup $*" >> "$STUB_DIR/calls.log"
case "$1 $2" in
  "target list") [ -n "${STUB_NO_IOS_TARGET:-}" ] || echo aarch64-apple-ios ;;
  "which cargo") echo "$STUB_DIR/toolchain/bin/cargo" ;;
  "target add") exit 1 ;;
esac
'''
# npm: records whether the match password was in its environment (install scripts and the front-end build run here).
STUB_NPM = r'''#!/usr/bin/env bash
echo "npm $* secrets=${MATCH_PASSWORD:+match}${COWORK_BUILD_KEYCHAIN_PASSWORD:+keychain}${MATCH_KEYCHAIN_PASSWORD:+keychain}" >> "$STUB_DIR/npm.log"
'''
# unzip -q <zip> -d <dir> (the CI image has no unzip; macOS has /usr/bin/unzip).
STUB_UNZIP = r'''#!/usr/bin/env python3
import sys, zipfile
a = sys.argv[1:]
zipfile.ZipFile(next(x for x in a if not x.startswith("-") and x != a[a.index("-d") + 1])).extractall(a[a.index("-d") + 1])
'''
STUB_OK = '#!/usr/bin/env bash\necho "$(basename "$0") $*" >> "$STUB_DIR/calls.log"\nexit 0\n'
# codesign: the pre-build probe (--keychain) fails with STUB_PROBE_RC, the .ipa check (--verify) with STUB_CODESIGN_RC.
STUB_CODESIGN = r'''#!/usr/bin/env bash
echo "codesign $*" >> "$STUB_DIR/calls.log"
case " $* " in
  *" --keychain "*) exit "${STUB_PROBE_RC:-0}" ;;
  *" --verify "*) exit "${STUB_CODESIGN_RC:-0}" ;;
esac
'''

# fastlane match (read only): installs $STUB_DIR/match-profile.plist (if any) under a random name, like match.
STUB_FASTLANE = r'''#!/usr/bin/env python3
import json, os, shutil, sys
d = os.environ["STUB_DIR"]
open(d + "/fastlane.log", "a").write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(),
     "match_password": os.environ.get("MATCH_PASSWORD"),
     "keychain_password": os.environ.get("MATCH_KEYCHAIN_PASSWORD")}) + "\n")
if os.environ.get("STUB_MATCH_RC"):
    sys.exit(int(os.environ["STUB_MATCH_RC"]))
src = d + "/match-profile.plist"
if os.path.exists(src):
    sub = os.environ.get("STUB_PROFILES_SUBDIR") or "Library/MobileDevice/Provisioning Profiles"
    pp = os.path.join(os.environ["HOME"], sub)
    os.makedirs(pp, exist_ok=True)
    shutil.copy(src, pp + "/f0e1d2c3-match.mobileprovision")
'''

# xcodegen generate --spec project.yml: the app target's base settings become `KEY = VALUE;` lines.
STUB_XCODEGEN = r'''#!/usr/bin/env python3
import os, sys
d = os.environ["STUB_DIR"]
open(d + "/calls.log", "a").write("xcodegen " + " ".join(sys.argv[1:]) + "\n")
if "generate" not in sys.argv:
    sys.exit(0)
lines = open("project.yml").read().split("\n")
k = lines.index("    base:")
out = []
for ln in lines[k + 1:]:
    if not ln.startswith("      "):
        break
    key, _, val = ln.strip().partition(": ")
    if os.environ.get("STUB_XCODEGEN_DROP") == key:
        continue
    out.append(f"\t\t\t\t{key} = {val};")
os.makedirs("cowork.xcodeproj", exist_ok=True)
open("cowork.xcodeproj/project.pbxproj", "w").write("\n".join(out) + "\n")
'''

STUB_NPX = r'''#!/usr/bin/env python3
import json, os, plistlib, sys, zipfile
a = sys.argv[1:]
d = os.environ["STUB_DIR"]
apple = os.path.join(os.environ["TAURI_DIR"], "gen", "apple")
env = {k: os.environ.get(k) for k in ("IOS_CERTIFICATE", "IOS_CERTIFICATE_PASSWORD", "IOS_MOBILE_PROVISION",
       "COWORK_RELEASE_CHANNEL", "TAURI_COWORK_RELEASE_CHANNEL", "APPLE_DEVELOPMENT_TEAM", "MATCH_PASSWORD",
       "COWORK_BUILD_KEYCHAIN_PASSWORD", "MATCH_KEYCHAIN_PASSWORD")}
env["PATH0"] = os.environ["PATH"].split(":")[0]
cfg = json.load(open(a[a.index("--config") + 1])) if "--config" in a else None
rec = {"argv": a, "env": env, "config": cfg}
if a[:3] == ["tauri", "ios", "init"]:
    os.makedirs(apple, exist_ok=True)
    plistlib.dump({"method": "debugging"}, open(apple + "/ExportOptions.plist", "wb"))
    yml = os.environ.get("STUB_PROJECT_YML") or (
        "name: cowork\noptions:\n  bundleIdPrefix: vn.frt\nsettingGroups:\n  app:\n    base:\n"
        "      PRODUCT_NAME: RAI Cowork\n      PRODUCT_BUNDLE_IDENTIFIER: %s\n      DEVELOPMENT_TEAM: 44KB27KZ38\n"
        "targetTemplates:\n  app:\n    type: application\n" % cfg["identifier"])
    open(apple + "/project.yml", "w").write(yml)
elif a[:3] == ["tauri", "ios", "build"]:
    rec["export_options"] = plistlib.load(open(apple + "/ExportOptions.plist", "rb"))
    rec["pbxproj"] = open(apple + "/cowork.xcodeproj/project.pbxproj").read()
    if os.environ.get("STUB_BUILD_RC"):
        open(d + "/npx.log", "a").write(json.dumps(rec, default=str) + "\n")
        sys.exit(int(os.environ["STUB_BUILD_RC"]))
    out = os.path.join(apple, "build", "arm64"); os.makedirs(out, exist_ok=True)
    info = json.load(open(d + "/info.json"))
    with zipfile.ZipFile(out + "/RAI Cowork.ipa", "w") as z:
        z.writestr("Payload/RAI Cowork.app/Info.plist", plistlib.dumps(info))
        z.writestr("Payload/RAI Cowork.app/embedded.mobileprovision", open(d + "/embedded.plist", "rb").read())
open(d + "/npx.log", "a").write(json.dumps(rec, default=str) + "\n")
'''


def profile(channel: str = "ci", **over) -> dict:
    b = BUNDLES[channel]
    p = {"UUID": UUID, "Name": f"match InHouse {b}", "TeamIdentifier": [TEAM], "ProvisionsAllDevices": True,
         "Entitlements": {"application-identifier": f"{TEAM}.{b}"},
         "CreationDate": datetime.datetime(2026, 5, 17), "ExpirationDate": datetime.datetime(2027, 5, 17)}
    p.update(over)
    return p


# The app name per channel: ci carries a suffix (release-channels/ci.json product_name), prod none (#2748).
NAMES = {"ci": "RAI Cowork CI", "prod": "RAI Cowork"}

class Env:
    def __init__(self, tmp: Path):
        self.repo = tmp / "repo"
        self.stub = tmp / "stub"
        for d in ("scripts/ci", "apps/cowork/src-tauri", "apps/cowork-extension", "services/ui-v2"):
            (self.repo / d).mkdir(parents=True)
        (self.stub / "bin").mkdir(parents=True)
        shutil.copy2(ROOT / SCRIPT, self.repo / SCRIPT)
        shutil.copy2(ROOT / "scripts/ci/cowork-env.sh", self.repo / "scripts/ci/cowork-env.sh")
        shutil.copy2(ROOT / "scripts/cowork-product-name.sh", self.repo / "scripts/cowork-product-name.sh")
        (self.repo / "apps/cowork/release-channels").mkdir(parents=True, exist_ok=True)
        (self.repo / "apps/cowork/release-channels/ci.json").write_text(json.dumps({"product_name": "RAI Cowork CI"}))
        (self.repo / "apps/cowork/src-tauri/tauri.conf.json").write_text(
            json.dumps({"version": "0.1.23", "productName": "RAI Cowork"}))
        stubs = {"security": STUB_SECURITY, "plutil": STUB_PLUTIL, "rustup": STUB_RUSTUP, "npx": STUB_NPX,
                 "codesign": STUB_CODESIGN, "npm": STUB_NPM, "fastlane": STUB_FASTLANE, "xcodegen": STUB_XCODEGEN,
                 "unzip": STUB_UNZIP}
        for t in ("cargo", "node", "xcodebuild", "pod", "idevicesyslog"):
            stubs[t] = STUB_OK
        for name, body in stubs.items():
            p = self.stub / "bin" / name
            p.write_text(body)
            p.chmod(0o755)
        self.out = self.repo / "out"
        self.keychain = self.stub / "Library/Keychains/build.keychain-db"
        self.keychain.parent.mkdir(parents=True)
        self.keychain.write_bytes(b"kc")
        self.use_channel("ci")

    @property
    def profiles(self) -> Path:
        return self.stub / "Library/MobileDevice/Provisioning Profiles"

    def use_channel(self, channel: str) -> None:
        self.set_match_profile(profile(channel))
        self.set_embedded(profile(channel))
        self.set_info({"CFBundleIdentifier": BUNDLES[channel], "CFBundleShortVersionString": "0.1.23",
                       "CFBundleVersion": "57"})

    def set_match_profile(self, p: dict | None) -> None:
        f = self.stub / "match-profile.plist"
        if p is None:
            f.unlink(missing_ok=True)
        else:
            f.write_bytes(plistlib.dumps(p))

    def set_embedded(self, p: dict) -> None:
        (self.stub / "embedded.plist").write_bytes(plistlib.dumps(p))

    def set_info(self, info: dict) -> None:
        (self.stub / "info.json").write_text(json.dumps(info))

    def run(self, *args: str, env: dict | None = None, creds: bool = True) -> subprocess.CompletedProcess:
        # The interpreter's own dir (python3 is /usr/local/bin on the CI image), not the whole PATH: a real
        # fastlane/xcodegen on a dev Mac must not hide the tool_missing cases.
        path = f"{self.stub / 'bin'}:{Path(sys.executable).parent}:/usr/bin:/bin"
        e = {"PATH": path, "HOME": str(self.stub), "STUB_DIR": str(self.stub),
             "TAURI_DIR": str(self.repo / "apps/cowork/src-tauri"), "BUILD_NUMBER": "57",
             "COWORK_TOOLS_DIR": str(self.stub / "no-tools")}
        if creds:
            e["MATCH_PASSWORD"] = MATCH_PW
            e["COWORK_BUILD_KEYCHAIN_PASSWORD"] = KC_PW
            e["COWORK_BUILD_KEYCHAIN"] = str(self.keychain)
        e.update(env or {})
        return subprocess.run(["bash", str(self.repo / SCRIPT), *args], cwd=self.repo, env=e,
                              capture_output=True, text=True)

    def log(self, name: str) -> list[dict]:
        p = self.stub / name
        return [json.loads(ln) for ln in p.read_text().splitlines()] if p.exists() else []


@pytest.fixture()
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


def out(r: subprocess.CompletedProcess) -> str:
    return r.stdout + r.stderr


@pytest.mark.parametrize("channel", ["ci", "prod"])
def test_build_signs_with_match_and_writes_the_ipa(env: Env, channel: str) -> None:
    bundle, name = BUNDLES[channel], f"match InHouse {BUNDLES[channel]}"
    env.use_channel(channel)
    r = env.run("--channel", channel)
    assert r.returncode == 0, out(r)
    ipa = env.out / "rai-cowork-0.1.23-ios.ipa"
    assert ipa.is_file() and zipfile.is_zipfile(ipa)
    ev = json.loads((env.out / "ios-build-evidence.json").read_text())
    assert ev["channel"] == channel and ev["bundle_id"] == bundle and ev["build_number"] == 57
    assert ev["profile_uuid"] == UUID and ev["profile_name"] == name and ev["signing"] == "fastlane-match-readonly"
    # match: enterprise, read only, the mobile team's repo and branch, exactly this channel's bundle.
    (m,) = env.log("fastlane.log")
    a = m["argv"]
    assert a[:3] == ["match", "enterprise", "--readonly"]
    for flag, val in (("--git_branch", "enterprise"), ("--storage_mode", "git"), ("--team_id", TEAM),
                      ("--app_identifier", bundle)):
        assert a[a.index(flag) + 1] == val, flag
    assert a[a.index("--git_url") + 1].endswith("/mobile-team/devops/fastlane/certificates.git")
    assert m["match_password"] == MATCH_PW and not m["cwd"].startswith(str(env.repo / "apps"))
    # #2745: match imports into the build keychain, its password by environment only.
    assert a[a.index("--keychain_name") + 1] == str(env.keychain) and m["keychain_password"] == KC_PW
    assert not any(KC_PW in x or MATCH_PW in x for x in a)
    init, build = env.log("npx.log")
    assert init["argv"][:3] == ["tauri", "ios", "init"] and "--skip-targets-install" in init["argv"]
    assert build["argv"][:3] == ["tauri", "ios", "build"] and "--build-number" not in build["argv"]
    for call in (init, build):
        assert call["config"] == {"productName": NAMES[channel], "identifier": bundle, "build": {"beforeBuildCommand": ""},
                                  "bundle": {"iOS": {"developmentTeam": TEAM, "bundleVersion": "57"}}}
    # Manual signing in the regenerated project and the export options tauri does not write without env signing.
    pbx = build["pbxproj"]
    assert "CODE_SIGN_STYLE = Manual;" in pbx and 'CODE_SIGN_IDENTITY = "iPhone Distribution";' in pbx
    assert f'PROVISIONING_PROFILE_SPECIFIER = "{name}";' in pbx
    assert '"CODE_SIGN_IDENTITY[sdk=iphoneos*]" = "iPhone Distribution";' in pbx
    assert f'OTHER_CODE_SIGN_FLAGS = "--keychain {env.keychain}";' in pbx
    assert build["export_options"] == {"method": "enterprise", "signingStyle": "manual",
                                       "signingCertificate": "iPhone Distribution", "teamID": TEAM,
                                       "provisioningProfiles": {bundle: name}}
    # No tauri env signing (no temporary keychain), no match password past match.
    for call in (init, build):
        assert all(call["env"][k] is None for k in ("IOS_CERTIFICATE", "IOS_CERTIFICATE_PASSWORD",
                                                    "IOS_MOBILE_PROVISION", "MATCH_PASSWORD",
                                                    "COWORK_BUILD_KEYCHAIN_PASSWORD", "MATCH_KEYCHAIN_PASSWORD")), call["env"]
    assert build["env"]["PATH0"] == str(env.stub / "toolchain/bin")
    assert build["env"]["TAURI_COWORK_RELEASE_CHANNEL"] == channel == build["env"]["COWORK_RELEASE_CHANNEL"]
    assert MATCH_PW not in out(r) and KC_PW not in out(r)
    # Unlocked before match, then a codesign probe from that keychain alone, all before the long build.
    sec = (env.stub / "security.log").read_text().splitlines()
    assert any(ln.startswith("security unlock-keychain -p ") and ln.endswith(str(env.keychain)) for ln in sec)
    calls = (env.stub / "calls.log").read_text().splitlines()
    assert any(ln.startswith("codesign --force --sign iPhone Distribution --keychain " + str(env.keychain))
               for ln in calls)
    npm = (env.stub / "npm.log").read_text().splitlines()
    assert npm and all(ln.endswith("secrets=") for ln in npm), npm
    assert any(ln.startswith("npm run build") for ln in npm)


def test_match_password_missing_stops_before_anything(env: Env) -> None:
    r = env.run("--channel", "ci", creds=False)
    assert r.returncode != 0 and "match_password_missing" in out(r)
    assert env.log("fastlane.log") == [] and env.log("npx.log") == []


@pytest.mark.parametrize("var", ["IOS_CERTIFICATE", "IOS_MOBILE_PROVISION", "IOS_CERTIFICATE_PASSWORD"])
def test_tauri_env_signing_is_refused(env: Env, var: str) -> None:
    # Red if tauri's own signing path could replace the match profile with a temporary keychain.
    r = env.run("--channel", "ci", env={var: "x"})
    assert r.returncode != 0 and "tauri_signing_env_set" in out(r)
    assert env.log("npx.log") == []


def test_match_failure_is_named(env: Env) -> None:
    r = env.run("--channel", "ci", env={"STUB_MATCH_RC": "1"})
    assert r.returncode != 0 and "match_failed" in out(r) and "OQ-36" in out(r)
    assert env.log("npx.log") == []


@pytest.mark.parametrize("over,reason", [
    (None, "no valid"),
    ({"Name": "match InHouse vn.frt.app.rsa.ci"}, "no valid"),
    ({"TeamIdentifier": ["OTHERTEAM1"]}, "wrong team"),
    ({"Entitlements": {"application-identifier": f"{TEAM}.vn.frt.raicowork"}}, "wrong bundle"),
    ({"ProvisionsAllDevices": False}, "not In-House"),
    ({"ExpirationDate": datetime.datetime(2020, 1, 1)}, "expired"),
])
def test_match_profile_must_be_valid_for_the_bundle(env: Env, over: dict | None, reason: str) -> None:
    # Red when the check after match is removed: a missing / foreign / expired profile would only fail in Xcode.
    env.set_match_profile(None if over is None else profile("ci", **over))
    r = env.run("--channel", "ci")
    assert r.returncode != 0 and "match_profile_missing" in out(r) and reason in out(r), out(r)
    assert env.log("npx.log") == []


def test_match_profile_in_xcode16_location_is_found(env: Env) -> None:
    # fastlane installs into Xcode's UserData dir when the agent has Xcode 16+; red if only the legacy dir is read.
    r = env.run("--channel", "ci",
                env={"STUB_PROFILES_SUBDIR": "Library/Developer/Xcode/UserData/Provisioning Profiles"})
    assert r.returncode == 0, out(r)
    assert f"uuid {UUID}" in out(r)


def test_newest_valid_match_profile_wins(env: Env) -> None:
    env.profiles.mkdir(parents=True)
    old = profile("ci", UUID="00000000-0000-0000-0000-000000000000", CreationDate=datetime.datetime(2025, 1, 1))
    (env.profiles / "old.mobileprovision").write_bytes(plistlib.dumps(old))
    r = env.run("--channel", "ci")
    assert r.returncode == 0, out(r)
    assert f"uuid {UUID}" in out(r)


@pytest.mark.parametrize("drop", ["CODE_SIGN_STYLE", "PROVISIONING_PROFILE_SPECIFIER", "CODE_SIGN_IDENTITY",
                                  '"CODE_SIGN_IDENTITY[sdk=iphoneos*]"'])
def test_generated_project_must_sign_manually(env: Env, drop: str) -> None:
    # Red if the pbxproj is not checked after xcodegen: Xcode would fall back to automatic signing.
    r = env.run("--channel", "ci", env={"STUB_XCODEGEN_DROP": drop})
    assert r.returncode != 0 and "signing_config_missing" in out(r)


def test_unknown_project_yml_shape_is_named(env: Env) -> None:
    r = env.run("--channel", "ci", env={"STUB_PROJECT_YML": "name: cowork\ntargets: {}\n"})
    assert r.returncode != 0 and "signing_config_missing: settingGroups.app.base not found" in out(r)


def test_desktop_release_secret_in_env_is_refused(env: Env) -> None:
    r = env.run("--channel", "ci", env={"TAURI_SIGNING_PRIVATE_KEY": "x"})
    assert r.returncode != 0 and "channel_key_in_build_job" in out(r)
    assert env.log("fastlane.log") == []


@pytest.mark.parametrize("tool", ["xcodegen", "fastlane"])
def test_missing_tool_stops_before_anything_is_installed(env: Env, tool: str) -> None:
    # Red if a tool is not checked: `tauri ios init` would brew-install xcodegen on the shared Mac.
    (env.stub / "bin" / tool).unlink()
    r = env.run("--channel", "ci")
    assert r.returncode != 0 and f"tool_missing: '{tool}'" in out(r)
    assert env.log("npx.log") == []


@pytest.mark.parametrize("args", [(), ("--channel", "uat"), ("--channel",)])
def test_channel_must_be_ci_or_prod(env: Env, args: tuple) -> None:
    r = env.run(*args)
    assert r.returncode != 0 and "build_channel_invalid" in out(r)


def test_build_number_must_be_an_integer(env: Env) -> None:
    r = env.run("--channel", "ci", env={"BUILD_NUMBER": "57a"})
    assert r.returncode != 0 and "build_number_invalid" in out(r)


@pytest.mark.parametrize("info,embedded,code", [
    ({"CFBundleVersion": "56"}, None, "CFBundleVersion"),
    ({"CFBundleIdentifier": "vn.frt.raicowork"}, None, "CFBundleIdentifier"),
    (None, profile("ci", Name="iOS Team Provisioning Profile"), "embedded profile"),
    (None, profile("ci", ProvisionsAllDevices=False), "not In-House"),
])
def test_ipa_is_checked_after_unzip(env: Env, info: dict | None, embedded: dict | None, code: str) -> None:
    base = {"CFBundleIdentifier": BUNDLES["ci"], "CFBundleShortVersionString": "0.1.23", "CFBundleVersion": "57"}
    env.set_info({**base, **(info or {})})
    if embedded:
        env.set_embedded(embedded)
    r = env.run("--channel", "ci")
    assert r.returncode != 0 and "ipa_mismatch" in out(r) and code in out(r)
    assert not (env.out / "rai-cowork-0.1.23-ios.ipa").exists()


def test_unsigned_ipa_fails_codesign_check(env: Env) -> None:
    r = env.run("--channel", "ci", env={"STUB_CODESIGN_RC": "1"})
    assert r.returncode != 0 and "ipa_signature_invalid" in out(r)


def test_tauri_build_failure_is_named(env: Env) -> None:
    r = env.run("--channel", "ci", env={"STUB_BUILD_RC": "65"})
    assert r.returncode != 0 and "ios_build_failed: tauri ios build exited 65" in out(r)


def test_missing_ios_rust_target_stops_without_downloading(env: Env) -> None:
    r = env.run("--channel", "ci", env={"STUB_NO_IOS_TARGET": "1"})
    assert r.returncode != 0 and "tool_missing: rust target aarch64-apple-ios" in out(r)
    assert "rustup target add" not in (env.stub / "calls.log").read_text()


def test_cleanup_after_a_build_leaves_no_temp_dir(env: Env) -> None:
    assert env.run("--channel", "ci").returncode == 0
    c = env.run("--cleanup", creds=False)
    assert c.returncode == 0, out(c)
    assert not (env.repo / ".cowork-ios-tmp").exists()


def test_cleanup_fails_when_a_secret_file_is_left_in_out(env: Env) -> None:
    env.out.mkdir()
    (env.out / "dist.p12").write_bytes(b"x")
    r = env.run("--cleanup", creds=False)
    assert r.returncode != 0 and "secret_file_left" in out(r)


def test_cleanup_passes_on_a_clean_workspace(env: Env) -> None:
    r = env.run("--cleanup", creds=False)
    assert r.returncode == 0 and "no secret file left" in out(r), out(r)
    assert os.path.exists(env.repo / SCRIPT)


# ── #2745: sign from the build keychain, never the login keychain ──────────────────────────────────


def test_keychain_password_missing_stops_before_anything(env: Env) -> None:
    # Red if the build runs without the keychain password (it would fall back to the login keychain).
    r = env.run("--channel", "ci", env={"COWORK_BUILD_KEYCHAIN_PASSWORD": ""})
    assert r.returncode != 0 and "keychain_password_missing" in out(r)
    assert env.log("fastlane.log") == [] and env.log("npx.log") == []


def test_login_keychain_is_refused(env: Env) -> None:
    # Red if the login keychain (locked with the session: errSecInternalComponent) can be chosen.
    login = env.stub / "Library/Keychains/login.keychain-db"
    login.write_bytes(b"kc")
    r = env.run("--channel", "ci", env={"COWORK_BUILD_KEYCHAIN": str(login)})
    assert r.returncode != 0 and "keychain_login_refused" in out(r) and env.log("fastlane.log") == []


def test_missing_build_keychain_is_named(env: Env) -> None:
    env.keychain.unlink()
    r = env.run("--channel", "ci")
    assert r.returncode != 0 and "keychain_missing" in out(r) and env.log("fastlane.log") == []


def test_unlock_failure_is_named_and_stops_before_match(env: Env) -> None:
    r = env.run("--channel", "ci", env={"STUB_UNLOCK_RC": "51"})
    assert r.returncode != 0 and "keychain_unlock_failed" in out(r)
    assert env.log("fastlane.log") == [] and KC_PW not in out(r)


def test_sign_probe_failure_stops_before_the_build(env: Env) -> None:
    # Red if a keychain that cannot sign is found only by xcodebuild, after the long build.
    r = env.run("--channel", "ci", env={"STUB_PROBE_RC": "1"})
    assert r.returncode != 0 and "keychain_sign_probe_failed" in out(r)
    assert env.log("npx.log") == []
