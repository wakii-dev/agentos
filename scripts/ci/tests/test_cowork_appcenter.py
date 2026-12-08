"""#1960: scripts/ci/cowork-appcenter.sh uploads a signed Cowork build to the company App Center.

Two flows (#2748): iOS / Android go through a pre-signed link (four calls: GET link, PUT file, POST api/v2/version,
PUT status); macOS (.dmg) and Windows (.exe) send the file itself (two calls: POST api/v1/version with multipart
`File`, PUT status), so the App Center stores it under the extension users download. The link-flow cases below use
the iOS artifact as their vehicle.

A stub `curl` on PATH answers the calls of the contract from canned JSON, understands `-K <config>` (where
the script puts every URL) and logs argv, URL, headers and body of each call. Nothing real is touched. Each gate
has a case that goes red when the gate is removed (comment on each test).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = "scripts/ci/cowork-appcenter.sh"
LINK = "https://presigned.test/bucket/key.zip?X-Amz-Signature=SECRETSIG9f3a"
BASE = "http://appcenter.test"
DMG = b"DMGBYTES"
IPA = b"IPABYTES"

STUB_CURL = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
cfg_url = None
if "-K" in a:
    for ln in open(a[a.index("-K") + 1]).read().splitlines():
        if ln.startswith("url ="):
            cfg_url = ln.split('"')[1]
def opt(name):
    return a[a.index(name) + 1] if name in a else None
headers = [a[i + 1] for i in range(len(a) - 1) if a[i] == "-H"]
forms = [a[i + 1] for i in range(len(a) - 1) if a[i] == "--form-string"]
files = [a[i + 1] for i in range(len(a) - 1) if a[i] == "--form"]
call = {"argv": a, "url": cfg_url, "method": opt("--request") or "GET", "headers": headers, "forms": forms,
        "files": files, "data": opt("--data"), "data_binary": opt("--data-binary")}
d = os.environ["STUB_DIR"]
open(d + "/curl.log", "a").write(json.dumps(call) + "\n")
env = os.environ.get
# Like the real curl without -f: an HTTP error is an answer (code + body), only a network failure exits non-zero.
if cfg_url.startswith("https://presigned.test"):
    if env("STUB_UPLOAD_NETFAIL"):
        sys.stderr.write("curl: (7) Failed to connect to presigned.test port 443\n"); sys.exit(7)
    code, body = env("STUB_UPLOAD_CODE", "200"), ""
elif "/api/v1/distribute/link" in cfg_url:
    code, body = ("500", '{"error": "boom"}') if env("STUB_LINK_FAIL") else (
        "200", env("STUB_LINK_BODY") or json.dumps({"link": env("STUB_LINK", ""), "path": "apps/cowork/0.2.0.zip"}))
elif "/api/v1/link/dowload/" in cfg_url:
    code, body = ("500", '{"error": "boom"}') if env("STUB_DOWNLOAD_FAIL") else ("200", env("STUB_DOWNLOAD_BODY", "{}"))
elif (cfg_url.endswith("/api/v2/version") or cfg_url.endswith("/api/v1/version")) and "AppId=app-1" not in forms:
    # #2828: the extra AppIds' registration answers its own id; STUB_EXTRA_FAIL fails it.
    code, body = ("500", '{"error": "boom"}') if env("STUB_EXTRA_FAIL") else ("200", '{"id": 88}')
elif cfg_url.endswith("/api/v2/version") or cfg_url.endswith("/api/v1/version"):
    code, body = ("500", '{"error": "boom"}') if env("STUB_VERSION_FAIL") else ("200", env("STUB_VERSION_BODY", '{"id": 77}'))
elif "/api/v1/version/status/" in cfg_url:
    fail = env("STUB_STATUS_FAIL") or (env("STUB_EXTRA_STATUS_FAIL") and cfg_url.endswith("/88"))
    code, body = ("500", '{"error": "boom"}') if fail else ("200", "{}")
else:
    sys.exit(99)
if code == "000":
    sys.exit(28)
if opt("-D"):
    open(opt("-D"), "w").write("HTTP/1.1 %s X\r\nContent-Type: application/json\r\nSet-Cookie: s=COOKIEVAL\r\n\r\n" % code)
target = opt("-o")
if target and target != "/dev/null":
    open(target, "w").write(body)
elif not target:
    sys.stdout.write(body)
if opt("-w"):
    sys.stdout.write(code)
'''


class Env:
    def __init__(self, tmp: Path):
        self.repo = tmp / "repo"
        self.stub = tmp / "stub"
        (self.repo / "scripts/ci").mkdir(parents=True)
        (self.stub / "bin").mkdir(parents=True)
        shutil.copy2(ROOT / SCRIPT, self.repo / SCRIPT)
        subprocess.run(["git", "-C", str(self.repo), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.email=t@example.test", "-c", "user.name=T",
                        "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        p = self.stub / "bin" / "curl"
        p.write_text(STUB_CURL)
        p.chmod(0o755)
        self.out = self.repo / "out"
        self.out.mkdir()
        (self.out / "rai-cowork-0.2.0-aarch64.dmg").write_bytes(DMG)

    def run(self, *args: str, env: dict | None = None, base_env: bool = True) -> subprocess.CompletedProcess:
        e = {"PATH": f"{self.stub / 'bin'}:{os.environ['PATH']}", "HOME": str(self.stub), "STUB_DIR": str(self.stub),
             "STUB_LINK": LINK}
        if base_env:
            e.update({"COWORK_APPCENTER_URL": BASE, "COWORK_APPCENTER_APP_ID": "app-1", "COWORK_APPCENTER_OS_ID": "3",
                      "BUILD_NUMBER": "42"})
        e.update(env or {})
        return subprocess.run(["bash", str(self.repo / SCRIPT), *args], cwd=self.repo, env=e,
                              capture_output=True, text=True)

    def calls(self) -> list[dict]:
        p = self.stub / "curl.log"
        return [json.loads(ln) for ln in p.read_text().splitlines()] if p.exists() else []


@pytest.fixture()
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


def out(r: subprocess.CompletedProcess) -> str:
    return r.stdout + r.stderr


def ios(env: Env) -> dict:
    """The link-flow vehicle: an iOS .ipa built as BUILD_NUMBER 42."""
    (env.out / "rai-cowork-0.2.0-ios.ipa").write_bytes(IPA)
    (env.out / "ios-build-evidence.json").write_text(json.dumps({"build_number": 42}))
    return {"COWORK_APPCENTER_ARTIFACT": "ios"}


def route(calls: list[dict]) -> list[tuple[str, str]]:
    return [(x["method"], x["url"].split("?")[0]) for x in calls]


def test_plan_makes_no_network_call_and_prints_the_link_calls(env: Env) -> None:
    # Red if --plan reaches curl.
    r = env.run("--plan", env=ios(env))
    assert r.returncode == 0, out(r)
    assert env.calls() == []
    text = out(r)
    for needle in ("rai-cowork-0.2.0-ios.ipa", "app-1", "version code 42", "0.2.0",
                   "1 GET  <COWORK_APPCENTER_URL>/api/v1/distribute/link", "2 PUT  <pre-signed link>",
                   "3 POST <COWORK_APPCENTER_URL>/api/v2/version (PathFileS3", "/api/v1/version/status/"):
        assert needle in text
    import hashlib
    assert hashlib.sha256(IPA).hexdigest() in text
    assert BASE not in text and not (env.out / "appcenter-evidence.json").exists()


def test_plan_in_file_mode_prints_only_the_file_post_and_the_status(env: Env) -> None:
    # Red if the macOS plan still describes the link flow (steps 1/2, api/v2/version).
    r = env.run("--plan")
    assert r.returncode == 0, out(r)
    assert env.calls() == []
    text = out(r)
    assert ("3 POST <COWORK_APPCENTER_URL>/api/v1/version (File=rai-cowork-0.2.0-aarch64.dmg as "
            "application/x-apple-diskimage,") in text
    assert "4 PUT  <COWORK_APPCENTER_URL>/api/v1/version/status/<id>" in text
    for absent in ("distribute/link", "pre-signed", "api/v2/version", " 1 GET", " 2 PUT"):
        assert absent not in text, absent


def test_real_upload_follows_the_contract_in_order(env: Env) -> None:
    r = env.run(env=ios(env))
    assert r.returncode == 0, out(r)
    c = env.calls()
    assert route(c) == [
        ("GET", BASE + "/api/v1/distribute/link"),
        ("PUT", LINK.split("?")[0]),
        ("POST", BASE + "/api/v2/version"),
        ("PUT", BASE + "/api/v1/version/status/77"),
    ]
    q = c[0]["url"].split("?")[1]
    assert q == "AppId=app-1&OsId=3&VersionName=0.2.0&VersionCode=42"
    for x in (c[0], c[2], c[3]):
        assert "accept: application/json" in x["headers"] and "X-Requested-With: XMLHttpRequest" in x["headers"]
    assert "Content-Type: application/octet-stream" in c[1]["headers"]
    assert c[1]["data_binary"].startswith("@") and c[1]["data_binary"].endswith("rai-cowork-0.2.0-ios.ipa")
    assert c[2]["files"] == [], "the link flow sends no file part"
    forms = dict(f.split("=", 1) for f in c[2]["forms"])
    assert forms["PathFileS3"] == "apps/cowork/0.2.0.zip" and forms["VersionName"] == "0.2.0"
    assert forms["VersionCode"] == "42" and forms["OsId"] == "3" and forms["AppId"] == "app-1"
    assert forms["IsForce"] == "false" and forms["ReleaseNotes"].startswith("RAI Cowork 0.2.0 (")
    assert "Content-Type: application/json" in c[3]["headers"]
    assert json.loads(c[3]["data"]) == {"isForce": False, "isShowPopup": False, "isShowHeader": False}


def test_presigned_link_never_in_argv_output_or_evidence(env: Env) -> None:
    # Red when the link is passed as a curl argument or printed.
    r = env.run(env=ios(env))
    assert r.returncode == 0, out(r)
    for x in env.calls():
        assert not any("presigned.test" in arg or "SECRETSIG" in arg for arg in x["argv"]), x["argv"]
    assert "SECRETSIG" not in out(r) and "presigned.test" not in out(r)
    ev = (env.out / "appcenter-evidence.json").read_text()
    assert "SECRETSIG" not in ev and "presigned.test" not in ev and "appcenter.test" not in ev
    data = json.loads(ev)
    assert data["version"] == "0.2.0" and data["version_code"] == 42 and data["app_id"] == "app-1"
    assert data["os_id"] == "3" and data["s3_path"] == "apps/cowork/0.2.0.zip" and data["version_id"] == "77"
    assert len(data["zip_sha256"]) == 64 and data["status_set"] is True and data["at"]


def test_non_200_upload_fails_and_registers_nothing(env: Env) -> None:
    # Red when the status != 200 check is removed: a failed upload would still register a version.
    e = ios(env)
    for code in ("403", "204", "000"):
        (env.stub / "curl.log").unlink(missing_ok=True)
        r = env.run(env={**e, "STUB_UPLOAD_CODE": code})
        assert r.returncode == 1 and "appcenter_upload_failed" in out(r), code
        assert [x["method"] for x in env.calls()] == ["GET", "PUT"], "no version POST after a failed upload"
        assert "SECRETSIG" not in out(r)
    r = env.run(env={**e, "STUB_UPLOAD_NETFAIL": "1"})
    assert r.returncode == 1 and "appcenter_upload_failed" in out(r) and "SECRETSIG" not in out(r)


def test_retries_only_on_the_two_idempotent_calls(env: Env) -> None:
    # Red if the version POST or the status PUT gets --retry (a duplicate version).
    assert env.run(env=ios(env)).returncode == 0
    get, put, post, status = env.calls()
    assert "--retry" in get["argv"] and "--retry" in put["argv"]
    assert "--retry" not in post["argv"] and "--retry" not in status["argv"]
    for x in (get, put, post, status):
        assert "--max-time" in x["argv"], "every call has a timeout"


@pytest.mark.parametrize("artifact", ["ios", "macos"])
def test_version_post_is_not_repeated_when_it_fails(env: Env, artifact: str) -> None:
    e = ios(env) if artifact == "ios" else {}
    r = env.run(env={**e, "STUB_VERSION_FAIL": "1"})
    assert r.returncode == 1 and "appcenter_version_failed" in out(r)
    assert [x["method"] for x in env.calls()].count("POST") == 1
    assert not (env.out / "appcenter-evidence.json").exists()


@pytest.mark.parametrize("flag,expect", [("0", False), ("1", True)])
def test_status_booleans_follow_the_force_flag(env: Env, flag: str, expect: bool) -> None:
    assert env.run(env={"COWORK_APPCENTER_FORCE": flag}).returncode == 0
    c = env.calls()
    assert json.loads(c[-1]["data"]) == {"isForce": expect, "isShowPopup": expect, "isShowHeader": expect}
    assert "IsForce=%s" % str(expect).lower() in c[-2]["forms"]


def test_custom_release_notes_are_sent_verbatim(env: Env) -> None:
    assert env.run(env={"COWORK_RELEASE_NOTES": "@fix <b>1</b>"}).returncode == 0
    assert "ReleaseNotes=@fix <b>1</b>" in env.calls()[-2]["forms"]


@pytest.mark.parametrize("var,code", [
    ("COWORK_APPCENTER_URL", "appcenter_url_unset"),
    ("COWORK_APPCENTER_APP_ID", "appcenter_app_id_unset"),
    ("COWORK_APPCENTER_OS_ID", "appcenter_os_id_unset"),
])
def test_each_missing_input_has_its_named_error_and_no_call(env: Env, var: str, code: str) -> None:
    for mode in ([], ["--plan"]):
        r = env.run(*mode, env={var: ""})
        assert r.returncode == 1 and code in out(r)
    assert env.calls() == []


@pytest.mark.parametrize("url", ["ftp://x.test", "appcenter.test", "http://a b"])
def test_invalid_url(env: Env, url: str) -> None:
    r = env.run(env={"COWORK_APPCENTER_URL": url})
    assert r.returncode == 1 and "appcenter_url_invalid" in out(r) and env.calls() == []


@pytest.mark.parametrize("extra", [{"BUILD_NUMBER": ""}, {"BUILD_NUMBER": "4x"}, {"COWORK_APPCENTER_FORCE": "2"}])
def test_invalid_version_code_or_force(env: Env, extra: dict) -> None:
    r = env.run(env=extra)
    assert r.returncode == 1 and "appcenter_version_invalid" in out(r) and env.calls() == []


def test_version_comes_from_the_file_name_and_must_be_x_y_z(env: Env) -> None:
    (env.out / "rai-cowork-0.2.0-aarch64.dmg").rename(env.out / "rai-cowork-latest-aarch64.dmg")
    r = env.run()
    assert r.returncode == 1 and "appcenter_version_invalid" in out(r) and env.calls() == []


def test_missing_dmg(env: Env) -> None:
    # Red if macOS falls back to another file (the old .zip of the .app) when the build made no .dmg.
    (env.out / "rai-cowork-0.2.0-aarch64.dmg").unlink()
    (env.out / "rai-cowork-0.2.0-aarch64.zip").write_bytes(b"ZIP")
    r = env.run()
    assert r.returncode == 1 and "appcenter_zip_missing" in out(r) and "-aarch64.dmg" in out(r)
    assert env.calls() == []


def test_two_dmgs_are_refused(env: Env) -> None:
    (env.out / "rai-cowork-0.1.9-aarch64.dmg").write_bytes(DMG)
    r = env.run("--plan")
    assert r.returncode == 1 and "more than one" in out(r) and env.calls() == []


@pytest.mark.parametrize("flag,body,code", [
    ("STUB_LINK_FAIL", "1", "appcenter_link_failed"),
    ("STUB_LINK_BODY", "{}", "appcenter_link_bad_response"),
    ("STUB_LINK_BODY", '{"link": "https://presigned.test/x"}', "appcenter_link_bad_response"),
    ("STUB_LINK_BODY", "not json", "appcenter_link_bad_response"),
    ("STUB_VERSION_BODY", '{"ok": true}', "appcenter_version_bad_response"),
    ("STUB_STATUS_FAIL", "1", "appcenter_status_failed"),
])
def test_named_errors_for_bad_answers(env: Env, flag: str, body: str, code: str) -> None:
    r = env.run(env={**ios(env), flag: body})
    assert r.returncode == 1 and code in out(r), out(r)
    assert "SECRETSIG" not in out(r)


def test_no_shell_tracing_in_the_script() -> None:
    import re
    text = "\n".join(ln for ln in (ROOT / SCRIPT).read_text().splitlines() if not ln.lstrip().startswith("#"))
    assert not re.search(r"set\s+-[a-wyz]*x", text)


# ── #2710: the iOS job uploads the .ipa through the same four calls ─────────────────────────────────


def test_ios_artifact_uploads_the_ipa_not_the_zip(env: Env) -> None:
    # Red if COWORK_APPCENTER_ARTIFACT=ios still picks the macOS zip (or ignores the .ipa).
    (env.out / "rai-cowork-0.2.1-ios.ipa").write_bytes(b"IPABYTES")
    (env.out / "ios-build-evidence.json").write_text(json.dumps({"build_number": 42}))
    r = env.run(env={"COWORK_APPCENTER_ARTIFACT": "ios"})
    assert r.returncode == 0, out(r)
    c = env.calls()
    assert c[0]["url"].split("?")[1] == "AppId=app-1&OsId=3&VersionName=0.2.1&VersionCode=42"
    assert c[1]["data_binary"].endswith("rai-cowork-0.2.1-ios.ipa")
    ev = json.loads((env.out / "appcenter-evidence.json").read_text())
    assert ev["zip"] == "rai-cowork-0.2.1-ios.ipa" and ev["version"] == "0.2.1"


def test_default_artifact_is_still_the_macos_dmg(env: Env) -> None:
    # Red if the default changed: the macOS job sets no COWORK_APPCENTER_ARTIFACT.
    (env.out / "rai-cowork-0.2.1-ios.ipa").write_bytes(b"IPABYTES")
    r = env.run("--plan")
    assert r.returncode == 0, out(r)
    assert "rai-cowork-0.2.0-aarch64.dmg" in out(r) and "ios.ipa" not in out(r)


def test_ios_artifact_missing_fails_named(env: Env) -> None:
    # Red if an iOS run without an .ipa falls back to the macOS zip.
    r = env.run("--plan", env={"COWORK_APPCENTER_ARTIFACT": "ios"})
    assert r.returncode != 0 and "appcenter_zip_missing" in out(r) and "-ios.ipa" in out(r)
    assert env.calls() == []


def test_unknown_artifact_kind_is_refused(env: Env) -> None:
    r = env.run("--plan", env={"COWORK_APPCENTER_ARTIFACT": "linux"})
    assert r.returncode != 0 and "appcenter_artifact_invalid" in out(r) and "macos, ios, android or windows" in out(r)
    assert env.calls() == []


@pytest.mark.parametrize("evidence", [{"build_number": 41}, None])
def test_ios_version_code_must_be_the_build_number_inside_the_ipa(env: Env, evidence: dict | None) -> None:
    # Red if stage 3 trusts BUILD_NUMBER alone: a stage restart would register the old .ipa under a new VersionCode.
    (env.out / "rai-cowork-0.2.1-ios.ipa").write_bytes(b"IPABYTES")
    if evidence is not None:
        (env.out / "ios-build-evidence.json").write_text(json.dumps(evidence))
    r = env.run(env={"COWORK_APPCENTER_ARTIFACT": "ios"})
    assert r.returncode != 0 and "appcenter_build_mismatch" in out(r)
    assert env.calls() == []


# ── #2748: the Android jobs upload the signed .apk through the same four calls ─────────────────────


def test_an_apk_path_for_a_non_android_file_is_uploaded_as_an_android_package(env: Env) -> None:
    # Red if a non-Android file goes up as octet-stream when the App Center names its file `.apk`: the link is signed
    # for an Android package and S3 answers 403 AccessDenied (macOS #25, #2748).
    r = env.run(env={**ios(env), "STUB_LINK_BODY": json.dumps({"link": LINK, "path": "lc/ci/raicowork/102/25.apk"})})
    assert r.returncode == 0, out(r)
    put = env.calls()[1]
    assert "Content-Type: application/vnd.android.package-archive" in put["headers"]
    assert put["data_binary"].endswith("rai-cowork-0.2.0-ios.ipa")
    assert "WARNING" in out(r) and "25.apk" in out(r)


def _android(env: Env, evidence: dict | None) -> None:
    (env.out / "rai-cowork-1.0.2-android.apk").write_bytes(b"APKBYTES")
    if evidence is not None:
        (env.out / "android-build-evidence.json").write_text(json.dumps(evidence))


def test_android_artifact_uploads_the_apk(env: Env) -> None:
    # Red if COWORK_APPCENTER_ARTIFACT=android is refused or picks another file.
    _android(env, {"build_number": 42, "cert_verified": True})
    r = env.run(env={"COWORK_APPCENTER_ARTIFACT": "android"})
    assert r.returncode == 0, out(r)
    c = env.calls()
    assert c[0]["url"].split("?")[1] == "AppId=app-1&OsId=3&VersionName=1.0.2&VersionCode=42"
    assert c[1]["data_binary"].endswith("rai-cowork-1.0.2-android.apk")
    # Red if the .apk goes up as octet-stream: the link is signed for an Android package (403 AccessDenied, #2748).
    assert "Content-Type: application/vnd.android.package-archive" in c[1]["headers"]
    assert "Content-Type: application/octet-stream" not in c[1]["headers"]
    ev = json.loads((env.out / "appcenter-evidence.json").read_text())
    assert ev["zip"] == "rai-cowork-1.0.2-android.apk" and ev["version"] == "1.0.2"


@pytest.mark.parametrize("evidence", [{"build_number": 41, "cert_verified": True}, None])
def test_android_version_code_must_be_the_build_number_inside_the_apk(env: Env, evidence: dict | None) -> None:
    # Red if stage 3 trusts BUILD_NUMBER alone for Android (a stage restart over an old .apk).
    _android(env, evidence)
    for args in ((), ("--plan",)):
        r = env.run(*args, env={"COWORK_APPCENTER_ARTIFACT": "android"})
        assert r.returncode != 0 and "appcenter_build_mismatch" in out(r)
    assert env.calls() == []


@pytest.mark.parametrize("evidence", [{"build_number": 42, "cert_verified": False}, {"build_number": 42}])
def test_android_apk_with_an_unchecked_certificate_is_never_published(env: Env, evidence: dict) -> None:
    # Red if an .apk built while COWORK_ANDROID_CERT_SHA256 was REPLACE-ME (dry run) can be uploaded.
    _android(env, evidence)
    r = env.run(env={"COWORK_APPCENTER_ARTIFACT": "android"})
    assert r.returncode != 0 and "android_cert_sha256_unset" in out(r)
    assert env.calls() == []
    p = env.run("--plan", env={"COWORK_APPCENTER_ARTIFACT": "android"})
    assert p.returncode == 0 and "android_cert_sha256_unset" in out(p), out(p)


def test_android_artifact_missing_fails_named(env: Env) -> None:
    r = env.run("--plan", env={"COWORK_APPCENTER_ARTIFACT": "android"})
    assert r.returncode != 0 and "appcenter_zip_missing" in out(r) and "-android.apk" in out(r)


# ── #2742: every call prints its request and its response ──────────────────────────────────────────


@pytest.mark.parametrize("force", ["0", "1"])
def test_each_step_prints_request_and_response(env: Env, force: str) -> None:
    # Red when a step stops printing its request (method, URL, headers, body) or its response (status, body).
    fj = "true" if force == "1" else "false"
    r = env.run(env={**ios(env), "COWORK_APPCENTER_FORCE": force})
    assert r.returncode == 0, out(r)
    t = r.stdout
    for needle in (
        "→ GET " + BASE + "/api/v1/distribute/link?AppId=app-1&OsId=3&VersionName=0.2.0&VersionCode=42",
        "accept: application/json", "X-Requested-With: XMLHttpRequest",
        '"path": "apps/cowork/0.2.0.zip"', '"link": "<pre-signed link, not printed>"',
        "→ PUT <pre-signed link, not printed>", "Content-Type: application/octet-stream",
        "rai-cowork-0.2.0-ios.ipa, %d bytes" % len(IPA),
        "→ POST " + BASE + "/api/v2/version", "PathFileS3=apps/cowork/0.2.0.zip", "AppId=app-1", "OsId=3",
        "VersionName=0.2.0", "VersionCode=42", "IsForce=" + fj, '{"id": 77}',
        "→ PUT " + BASE + "/api/v1/version/status/77",
        '{"isForce":%s,"isShowPopup":%s,"isShowHeader":%s}' % (fj, fj, fj),
        "version id 77 (app id app-1, os id 3)",
    ):
        assert needle in t, needle
    assert t.count("← HTTP 200") == 4 and t.count("Content-Type: application/json") >= 4
    assert "COOKIEVAL" not in t and "Set-Cookie: <masked>" in t
    assert "SECRETSIG" not in out(r) and "presigned.test" not in out(r)


def test_an_error_answer_is_printed_before_the_named_error(env: Env) -> None:
    # Red when a failed call hides the App Center's answer (the reason a person needs to see).
    r = env.run(env={"STUB_VERSION_FAIL": "1"})
    assert r.returncode == 1 and "← HTTP 500" in r.stdout and '{"error": "boom"}' in r.stdout
    assert "appcenter_version_failed: POST api/v1/version answered HTTP 500" in r.stderr


def test_upload_network_error_text_is_not_printed(env: Env) -> None:
    # Red when curl's error for call 2 is printed: it names the pre-signed host.
    r = env.run(env={**ios(env), "STUB_UPLOAD_NETFAIL": "1"})
    assert r.returncode == 1 and "curl exit 7" in r.stdout and "presigned.test" not in out(r)


# ── Windows (#2462 T-9): the NSIS installer of cowork-windows-build.sh, gated by its manifest ────────────────
WIN = b"MZ-SIGNED-INSTALLER"


def _windows(env: Env, **over) -> dict:
    import hashlib
    head = subprocess.run(["git", "-C", str(env.repo), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    exe = env.out / "rai-cowork-0.2.0-x64-setup.exe"
    exe.write_bytes(WIN)
    m = {"artifact": exe.name, "version": "0.2.0", "channel": "ci", "target": "windows-x86_64",
         "sha256": hashlib.sha256(WIN).hexdigest(), "commit": head,
         "authenticode": {"status": "Valid", "signer": "CN=FPT"}, "build_number": 42}
    m.update(over)
    (env.out / (exe.name + ".manifest.json")).write_text(json.dumps(m))
    return {"COWORK_APPCENTER_ARTIFACT": "windows", "COWORK_RELEASE_CHANNEL": "ci"}


def test_windows_plan_names_the_signed_exe(env: Env) -> None:
    e = _windows(env)
    plan = env.run("--plan", env=e)
    assert plan.returncode == 0, out(plan)
    assert ("File=rai-cowork-0.2.0-x64-setup.exe as application/vnd.microsoft.portable-executable" in out(plan))
    assert "appcenter_windows_unverified" not in out(plan) and env.calls() == []
    assert not list(env.out.glob("*.zip")), "no zip is made any more"


@pytest.mark.parametrize("over, why", [
    ({"authenticode": {"status": "NotSigned", "signer": ""}}, "not Authenticode-signed"),
    ({"sha256": "0" * 64}, "sha256 differs"),
    ({"channel": "prod"}, "channel prod is not the job channel ci"),
    ({"commit": "f" * 40}, "built from another commit"),
])
def test_windows_unverified_installer_is_never_uploaded(env: Env, over: dict, why: str) -> None:
    # Red if the manifest gate is removed: an unsigned build check, other bytes, the other channel's build or an
    # old commit would reach the App Center app.
    e = _windows(env, **over)
    plan = env.run("--plan", env=e)
    assert plan.returncode == 0 and "appcenter_windows_unverified" in out(plan) and why in out(plan), out(plan)
    r = env.run(env=e)
    assert r.returncode != 0 and "appcenter_windows_unverified" in out(r) and why in out(r), out(r)
    assert env.calls() == [] and not (env.out / "appcenter-evidence.json").exists()


@pytest.mark.parametrize("over", [{"build_number": 41}, {"build_number": None}])
def test_windows_version_code_must_be_the_build_that_made_the_installer(env: Env, over: dict) -> None:
    # Red if a restarted App Center stage could register an old installer under a new VersionCode.
    r = env.run("--plan", env=_windows(env, **over))
    assert r.returncode != 0 and "appcenter_build_mismatch" in out(r)
    assert env.calls() == []


def test_windows_installer_without_manifest_is_refused(env: Env) -> None:
    e = _windows(env)
    (env.out / "rai-cowork-0.2.0-x64-setup.exe.manifest.json").unlink()
    r = env.run("--plan", env=e)
    assert r.returncode != 0 and "appcenter_build_mismatch" in out(r) and env.calls() == []


# ── #2748: macOS and Windows send the file itself (POST api/v1/version, multipart File) ───────────────
FILE_MODE = {
    "macos": ("rai-cowork-0.2.0-aarch64.dmg", "application/x-apple-diskimage", DMG),
    "windows": ("rai-cowork-0.2.0-x64-setup.exe", "application/vnd.microsoft.portable-executable", WIN),
}


def _file_mode(env: Env, platform: str) -> dict:
    return _windows(env) if platform == "windows" else {}


@pytest.mark.parametrize("platform", ["macos", "windows"])
def test_file_mode_sends_the_file_itself_not_the_link_flow(env: Env, platform: str) -> None:
    # Red if macOS or Windows goes back to distribute/link (+ PUT + api/v2/version): the App Center would store the
    # file as `.apk` again, and users would download an .apk for a Mac or a PC (#2748).
    name, ftype, data = FILE_MODE[platform]
    r = env.run(env=_file_mode(env, platform))
    assert r.returncode == 0, out(r)
    c = env.calls()
    assert route(c) == [("POST", BASE + "/api/v1/version"), ("PUT", BASE + "/api/v1/version/status/77")]
    post = c[0]
    assert len(post["files"]) == 1
    path, fname, ptype = post["files"][0].split(";")
    assert path.startswith("File=@") and Path(path[len("File=@"):]).read_bytes() == data
    assert fname == "filename=" + name and ptype == "type=" + ftype
    forms = dict(f.split("=", 1) for f in post["forms"])
    assert "PathFileS3" not in forms
    assert forms["VersionName"] == "0.2.0" and forms["VersionCode"] == "42" and forms["OsId"] == "3"
    assert forms["AppId"] == "app-1" and forms["IsForce"] == "false"
    assert "accept: application/json" in post["headers"] and "X-Requested-With: XMLHttpRequest" in post["headers"]
    # The upload rides on the POST: never retried (a duplicate version), long timeout for the bytes.
    assert "--retry" not in post["argv"] and post["argv"][post["argv"].index("--max-time") + 1] == "1800"
    assert "--retry" not in c[1]["argv"]
    import hashlib
    assert "File=<binary> %s, %d bytes, sha256 %s" % (name, len(data), hashlib.sha256(data).hexdigest()) in r.stdout
    ev = json.loads((env.out / "appcenter-evidence.json").read_text())
    assert ev["zip"] == name and ev["version_id"] == "77" and ev["status_set"] is True
    assert ev["zip_sha256"] == hashlib.sha256(data).hexdigest()
    assert ev["s3_path"] == "(stored by the App Center: %s)" % name
    assert not list(env.out.glob("*.zip"))


def test_file_mode_evidence_takes_the_stored_path_when_the_app_center_names_it(env: Env) -> None:
    body = json.dumps({"id": "3a25-77", "pathFileS3": "apps/raicowork/0.2.0/42.dmg"})
    r = env.run(env={"STUB_VERSION_BODY": body})
    assert r.returncode == 0, out(r)
    ev = json.loads((env.out / "appcenter-evidence.json").read_text())
    assert ev["s3_path"] == "apps/raicowork/0.2.0/42.dmg" and ev["version_id"] == "3a25-77"


def test_file_mode_refuses_a_path_curl_form_would_split(tmp_path: Path) -> None:
    # Red if a `;` in the path reaches curl --form (it would send another file, or none).
    e = Env(tmp_path)
    odd = tmp_path / "out;x"
    odd.mkdir()
    (odd / "rai-cowork-0.2.0-aarch64.dmg").write_bytes(DMG)
    r = e.run(env={"COWORK_OUT_DIR": str(odd)})
    assert r.returncode == 1 and "curl --form cannot send" in out(r) and e.calls() == []


# ── #2828: the same stored file is registered for the extra AppIds (ICT) after the main one ────────────────
ICT = "ict-1"
DL_SECRET = "DLSIG7c1e"


def _dl(url: str) -> dict:
    return {"STUB_DOWNLOAD_BODY": json.dumps({"url": url, "fileName": "x"})}


def test_link_mode_registers_the_same_path_for_the_extra_app_id_after_the_main_one(env: Env) -> None:
    # Red if the extra AppId gets no registration, another path, or comes before the main status.
    r = env.run(env={**ios(env), "COWORK_APPCENTER_EXTRA_APP_IDS": ICT})
    assert r.returncode == 0, out(r)
    c = env.calls()
    assert route(c) == [
        ("GET", BASE + "/api/v1/distribute/link"), ("PUT", LINK.split("?")[0]),
        ("POST", BASE + "/api/v2/version"), ("PUT", BASE + "/api/v1/version/status/77"),
        ("POST", BASE + "/api/v2/version"), ("PUT", BASE + "/api/v1/version/status/88"),
    ]
    main, extra = (dict(f.split("=", 1) for f in x["forms"]) for x in (c[2], c[4]))
    assert extra["AppId"] == ICT and extra["PathFileS3"] == main["PathFileS3"] == "apps/cowork/0.2.0.zip"
    assert {k: v for k, v in extra.items() if k != "AppId"} == {k: v for k, v in main.items() if k != "AppId"}
    assert c[5]["data"] == c[3]["data"] and "--retry" not in c[4]["argv"] and "--retry" not in c[5]["argv"]
    assert "→ POST " + BASE + "/api/v2/version" in r.stdout and "AppId=" + ICT in r.stdout
    ev = json.loads((env.out / "appcenter-evidence.json").read_text())
    assert ev["version_id"] == "77" and ev["app_id"] == "app-1" and ev["status_set"] is True
    assert ev["extra_registrations"] == [{"app_id": ICT, "version_id": "88", "status_set": True}]


@pytest.mark.parametrize("platform,url,key", [
    ("macos", "https://s3-hn.test/download.frt.vn/lc/ci/raicowork/0.2.0/42.dmg?X-Amz-Signature=" + DL_SECRET,
     "lc/ci/raicowork/0.2.0/42.dmg"),
    ("macos", "https://download.frt.vn/apps/raicowork/0.2.0/42.dmg?X-Amz-Signature=" + DL_SECRET,
     "apps/raicowork/0.2.0/42.dmg"),
    ("windows", "https://dl.test/dl.test/apps/raicowork/0.2.0/42.exe?sig=" + DL_SECRET,
     "apps/raicowork/0.2.0/42.exe"),
])
def test_file_mode_derives_the_path_from_the_download_link(env: Env, platform: str, url: str, key: str) -> None:
    # Red if file mode registers the extra AppId without a path, or prints/sends the pre-signed download URL.
    r = env.run(env={**_file_mode(env, platform), **_dl(url), "COWORK_APPCENTER_EXTRA_APP_IDS": ICT})
    assert r.returncode == 0, out(r)
    c = env.calls()
    assert route(c) == [
        ("POST", BASE + "/api/v1/version"), ("PUT", BASE + "/api/v1/version/status/77"),
        ("GET", BASE + "/api/v1/link/dowload/77"),
        ("POST", BASE + "/api/v2/version"), ("PUT", BASE + "/api/v1/version/status/88"),
    ]
    forms = dict(f.split("=", 1) for f in c[3]["forms"])
    assert forms["PathFileS3"] == key and forms["AppId"] == ICT and c[3]["files"] == []
    assert "stored path for the extra app ids: " + key in r.stdout
    ev = (env.out / "appcenter-evidence.json").read_text()
    for text in (out(r), ev, json.dumps([x["argv"] for x in env.calls()])):
        assert DL_SECRET not in text
    assert json.loads(ev)["extra_registrations"][0]["version_id"] == "88"


def test_file_mode_uses_the_stored_path_the_version_answer_names(env: Env) -> None:
    body = json.dumps({"id": 77, "pathFileS3": "apps/raicowork/0.2.0/42.dmg"})
    r = env.run(env={"STUB_VERSION_BODY": body, "COWORK_APPCENTER_EXTRA_APP_IDS": ICT})
    assert r.returncode == 0, out(r)
    assert "/api/v1/link/dowload/" not in json.dumps(route(env.calls()))
    assert "PathFileS3=apps/raicowork/0.2.0/42.dmg" in env.calls()[2]["forms"]


@pytest.mark.parametrize("extra", [
    _dl("https://download.frt.vn/apps/raicowork/0.2.0/42.apk?sig=" + DL_SECRET),  # not the .dmg sent
    _dl("not a url"), {"STUB_DOWNLOAD_BODY": "{}"}, {"STUB_DOWNLOAD_FAIL": "1"},
])
def test_underivable_path_fails_named_after_the_main_registration(env: Env, extra: dict) -> None:
    # Red if an unknown path is guessed (or the extra POST sent) instead of stopping with a named error.
    r = env.run(env={**extra, "COWORK_APPCENTER_EXTRA_APP_IDS": ICT})
    assert r.returncode == 1 and "appcenter_extra_path_unknown" in out(r) and "is registered" in out(r)
    assert [x["method"] for x in env.calls()].count("POST") == 1 and DL_SECRET not in out(r)
    ev = json.loads((env.out / "appcenter-evidence.json").read_text())
    assert ev["status_set"] is True and ev["extra_registrations"] == []


@pytest.mark.parametrize("flag,code,status", [
    ("STUB_EXTRA_FAIL", "appcenter_extra_version_failed", None),
    ("STUB_EXTRA_STATUS_FAIL", "appcenter_extra_status_failed", False),
])
def test_extra_failures_are_named_and_never_retried(env: Env, flag: str, code: str, status) -> None:
    r = env.run(env={**ios(env), flag: "1", "COWORK_APPCENTER_EXTRA_APP_IDS": ICT})
    assert r.returncode == 1 and code in out(r) and ICT in r.stderr, out(r)
    assert [x["method"] for x in env.calls()].count("POST") == 2
    ev = json.loads((env.out / "appcenter-evidence.json").read_text())
    assert ev["status_set"] is True
    assert ev["extra_registrations"] == ([] if status is None else [{"app_id": ICT, "version_id": "88",
                                                                      "status_set": status}])


@pytest.mark.parametrize("platform", ["ios", "macos"])
def test_empty_extra_app_ids_change_nothing(env: Env, platform: str) -> None:
    e = ios(env) if platform == "ios" else {}
    assert env.run(env=e).returncode == 0
    before = [(x["method"], x["url"], x["forms"]) for x in env.calls()]
    (env.stub / "curl.log").unlink()
    assert env.run(env={**e, "COWORK_APPCENTER_EXTRA_APP_IDS": " , "}).returncode == 0
    assert [(x["method"], x["url"], x["forms"]) for x in env.calls()] == before


@pytest.mark.parametrize("ids", ["ict 1x;", "a/b", "app-1", "x,x"])
def test_invalid_extra_app_ids_are_refused_before_any_call(env: Env, ids: str) -> None:
    for mode in ([], ["--plan"]):
        r = env.run(*mode, env={"COWORK_APPCENTER_EXTRA_APP_IDS": ids})
        assert r.returncode == 1 and "appcenter_extra_app_id_invalid" in out(r), (ids, out(r))
    assert env.calls() == []


def test_plan_prints_the_extra_steps(env: Env) -> None:
    r = env.run("--plan", env={"COWORK_APPCENTER_EXTRA_APP_IDS": f"{ICT}, ict-2"})
    assert r.returncode == 0 and env.calls() == []
    t = out(r)
    for x in (ICT, "ict-2"):
        assert f"extra app id {x}" in t and f"AppId={x}," in t
    assert t.count("/api/v1/link/dowload/<id>") == 2
    p = env.run("--plan", env={**ios(env), "COWORK_APPCENTER_EXTRA_APP_IDS": ICT})
    assert "link/dowload" not in out(p) and f"AppId={ICT}," in out(p)
