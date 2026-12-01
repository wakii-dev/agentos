"""Cowork release pipeline, publish side (spec cowork-release-pipeline T-3).

Runs scripts/ci/cowork-publish.sh, cowork-macos-build.sh, scripts/cowork/feed-upload.sh and
cowork-release-evidence.py inside a throw-away git repo, with stubs on PATH for aws, vault, security,
minisign and for scripts/cowork-release.sh (that script is T-2, tested in test_cowork_release.py; the
stub follows its documented CLI and staging layout). Nothing real is touched: the "bucket" is a
directory the aws stub writes. Each gate has a case that goes red when the gate is removed (see the comment on each test).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
COPY = [
    "scripts/ci/cowork-publish.sh",
    "scripts/ci/cowork-macos-build.sh",
    "scripts/ci/cowork-env.sh",
    "scripts/ci/cowork-tools.sh",
    "scripts/ci/cowork-release-evidence.py",
    "scripts/cowork/feed-upload.sh",
]
NEW_KID, OLD_KID, OTHER_KID = "AAAA111122223333", "BBB484C143DB1610", "CCCC444455556666"
OLD_ENDPOINT = "https://feed.test/cowork/updates/{{target}}-{{arch}}/latest.json"
NEW_ENDPOINT = "https://feed.test/feeds/ci-v2/cowork/updates/{{target}}-{{arch}}/latest.json"
NEW_PREFIX = "feeds/ci-v2/updates"   # in the stub bucket (old feed: updates/)
IDENTITY = "Developer ID Application: FPT DIGITAL RETAIL JOINT STOCK COMPANY (44KB27KZ38)"
CANARY = "CANARY-SECRET-VALUE-9f3a"


def b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def pubkey(kid: str) -> str:
    raw = b"Ed" + bytes.fromhex(kid)[::-1] + b"\x01" * 32
    return b64(f"untrusted comment: minisign public key: {kid}\n{b64(raw)}\n".encode())


def signature(kid: str, version: str) -> str:
    raw = b"ED" + bytes.fromhex(kid)[::-1] + b"\x02" * 64
    text = (f"untrusted comment: signature from tauri secret key\n{b64(raw)}\n"
            f"trusted comment: timestamp:1\tfile:x\tapp_version:{version}\n{b64(b'g' * 64)}\n")
    return b64(text.encode())


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


STUB_AWS = '''#!/usr/bin/env python3
import json, os, shutil, sys
a = sys.argv[1:]
log = os.environ["STUB_DIR"] + "/aws.log"
if "s3api" not in a:
    open(log, "a").write("OTHER " + " ".join(a) + "\\n"); sys.exit(0)
op = a[a.index("s3api") + 1]
opt = {a[i]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("--")}
key = opt.get("--key", "")
root = os.environ["STUB_S3"]
obj = os.path.join(root, key)
if op == "head-object":
    if not os.path.isfile(obj):
        sys.stderr.write("An error occurred (404) when calling the HeadObject operation: Not Found\\n"); sys.exit(254)
    meta = {}
    if os.path.isfile(obj + ".__meta"): meta = json.load(open(obj + ".__meta"))
    print(json.dumps({"Metadata": meta})); sys.exit(0)
if op == "get-object":
    if not os.path.isfile(obj):
        sys.stderr.write("NoSuchKey\\n"); sys.exit(254)
    shutil.copy(obj, a[-1]); print("{}"); sys.exit(0)
if op == "put-object":
    if os.environ.get("STUB_PUT_ERR"):
        sys.stderr.write("\\n" + os.environ["STUB_PUT_ERR"] + "\\n"); sys.exit(254)
    os.makedirs(os.path.dirname(obj), exist_ok=True)
    shutil.copy(opt["--body"], obj)
    meta = {}
    if "--metadata" in opt:
        k, v = opt["--metadata"].split("=", 1); meta[k] = v
    json.dump(meta, open(obj + ".__meta", "w"))
    open(log, "a").write("PUT " + key + "\\n"); print("{}"); sys.exit(0)
sys.exit(0)
'''

STUB_RELEASE = '''#!/usr/bin/env python3
import base64, json, os, sys
a = sys.argv[1:]
d = os.environ["STUB_DIR"]
open(d + "/release.log", "a").write(" ".join(a) + "\\n")
def val(flag):
    return a[a.index(flag) + 1] if flag in a else None
repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ver = json.load(open(repo + "/apps/cowork/src-tauri/tauri.conf.json"))["version"]
def sig(kid):
    raw = b"ED" + bytes.fromhex(kid)[::-1] + b"\\x02" * 64
    t = ("untrusted comment: s\\n" + base64.b64encode(raw).decode() + "\\ntrusted comment: timestamp:1\\tapp_version:" + ver + "\\n"
         + base64.b64encode(b"g" * 64).decode() + "\\n")
    return base64.b64encode(t.encode()).decode()
def feed(root, kid, prefix):
    name = "rai-cowork-%s-aarch64" % ver
    base = os.path.join(root, prefix)
    os.makedirs(base + "/darwin-aarch64/releases", exist_ok=True)
    open(base + "/" + name + ".app.tar.gz", "wb").write(b"TARBYTES")
    doc = {"version": ver, "commit": "c" * 40, "platforms": {"darwin-aarch64": {
        "url": "https://feed.test/x/" + name + ".app.tar.gz", "signature": sig(kid),
        "download_url": "https://feed.test/x/" + name + ".dmg", "sha256": os.environ.get("STUB_DMG_SHA", "")}}}
    for p in (base + "/darwin-aarch64/latest.json", base + "/darwin-aarch64/releases/%s.json" % ver):
        json.dump(doc, open(p, "w"))
if "--version-gate" in a:
    open(d + "/gate.env", "w").write("\\n".join(k + "=" + v for k, v in os.environ.items()))
    msg = os.environ.get("STUB_GATE_MSG")
    if msg: sys.stderr.write(msg + "\\n")
    sys.exit(int(os.environ.get("STUB_GATE_RC", "0")))
if "--build-only" in a:
    open(d + "/build.env", "w").write("\\n".join(k for k in os.environ if k.startswith("APPLE_")))
    open(d + "/build.path", "w").write(os.environ.get("PATH", "") + "\\n" + os.environ.get("CARGO_HOME", "") + "\\n" + ("LEAK" if "COWORK_BUILD_KEYCHAIN_PASSWORD" in os.environ else "clean") + "\\n" + os.environ.get("CI", "unset"))
    out = val("--out-dir"); os.makedirs(out, exist_ok=True)
    n = out + "/rai-cowork-%s-aarch64" % ver
    open(n + ".app.tar.gz", "wb").write(b"TARBYTES"); open(n + ".dmg", "wb").write(b"DMGBYTES")
    json.dump({"apple_signature": {"status": os.environ.get("STUB_APPLE_STATUS", "notarized")}}, open(n + ".app.tar.gz.manifest.json", "w"))
    if not os.environ.get("STUB_NO_APP"): os.makedirs(repo + "/apps/cowork/src-tauri/target/release/bundle/macos/RAI Cowork.app/Contents", exist_ok=True)
elif "--macos-artifact" in a and "--verify-only" not in a:
    if os.environ.get("STUB_MACOS_RC"):
        sys.stderr.write(os.environ.get("STUB_MACOS_MSG", "refused") + "\\n"); sys.exit(int(os.environ["STUB_MACOS_RC"]))
    out = val("--out-dir")
    feed(out, os.environ.get("STUB_SIGN_KID", "AAAA111122223333"), "feeds/ci-v2/updates")
    if "--bridge-from" in a:
        feed(out, os.environ.get("STUB_OLD_SIGN_KID", "BBB484C143DB1610"), "updates")
else:
    sys.exit(int(os.environ.get("STUB_VERIFY_RC", "0")))
'''

STUB_SECURITY = '''#!/usr/bin/env bash
echo "security $*" >> "$STUB_DIR/security.log"
case "$1" in
  find-identity) cat "$STUB_DIR/identities" 2>/dev/null || true ;;
  list-keychains) cat "$STUB_DIR/keychains" 2>/dev/null || true ;;
  unlock-keychain) exit "${STUB_UNLOCK_RC:-0}" ;;
esac
'''
STUB_CODESIGN = ('#!/usr/bin/env bash\necho "codesign $*" >> "$STUB_DIR/codesign.log"\n'
                 '[ "$1" != "--verify" ] || exit "${STUB_CODESIGN_VERIFY_RC:-0}"\n'
                 '[ "${STUB_CODESIGN_RC:-0}" = 0 ] || echo "stub: errSecInternalComponent" >&2\nexit "${STUB_CODESIGN_RC:-0}"\n')
# ditto -c -k [opts] <src> <zip> / ditto -x -k <zip> <dir>, as a real zip (stdlib) so the extract + verify path runs.
STUB_DITTO = '''#!/usr/bin/env python3
import os, sys, zipfile
a = [x for x in sys.argv[1:] if not x.startswith("--")]
open(os.environ["STUB_DIR"] + "/ditto.log", "a").write(" ".join(sys.argv[1:]) + "\\n")
if a[0] == "-x":
    zipfile.ZipFile(a[2]).extractall(a[3]); sys.exit(0)
with zipfile.ZipFile(a[3], "w") as z:
    for root, _, files in os.walk(a[2]):
        rel = os.path.join(os.path.basename(a[2]), os.path.relpath(root, a[2])).rstrip("/.")
        z.writestr(rel + "/", "")
        for f in files: z.write(os.path.join(root, f), os.path.join(rel, f))
'''

STUB_LOGGER = '#!/usr/bin/env bash\necho "$(basename "$0") $*" >> "$STUB_DIR/$(basename "$0").log"\nexit "${STUB_EXIT:-0}"\n'
STUB_MINISIGN = ('#!/usr/bin/env bash\necho "minisign $*" >> "$STUB_DIR/minisign.log"\n'
                 '[ -z "${STUB_MINISIGN_FAIL:-}" ] || { echo "Signature verification failed" >&2; exit 1; }\n')


class Env:
    def __init__(self, tmp: Path):
        self.repo = tmp / "repo"
        self.stub = tmp / "stub"
        self.s3 = tmp / "s3"
        for d in (self.repo, self.stub / "bin", self.s3):
            d.mkdir(parents=True)
        self.old_commit = ""
        self._repo()
        self._stubs()

    def git(self, *a: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *a], check=True, capture_output=True, text=True).stdout.strip()

    def _repo(self) -> None:
        for rel in COPY:
            dst = self.repo / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, dst)
        (self.repo / "scripts/cowork-release.sh").write_text(
            '#!/usr/bin/env bash\nexec python3 "$(dirname "${BASH_SOURCE[0]}")/_release_stub.py" "$@"\n')
        shutil.copy2(self.stub.parent / "release_stub.py", self.repo / "scripts/_release_stub.py") \
            if (self.stub.parent / "release_stub.py").exists() else (self.repo / "scripts/_release_stub.py").write_text(STUB_RELEASE)
        self.git("init", "-q")
        self.git("config", "user.email", "t@example.test")
        self.git("config", "user.name", "T")
        self.write_channel(OLD_ENDPOINT, OLD_KID, "0.1.21")
        self.git("add", "-A")
        self.git("commit", "-qm", "old release")
        self.old_commit = self.git("rev-parse", "HEAD")
        self.write_channel(NEW_ENDPOINT, NEW_KID, "0.2.0")
        self.git("add", "-A")
        self.git("commit", "-qm", "bump 0.2.0")

    def write_channel(self, endpoint: str, kid: str, version: str) -> None:
        ch = self.repo / "apps/cowork/release-channels"
        ch.mkdir(parents=True, exist_ok=True)
        (ch / "ci.json").write_text(json.dumps({"name": "ci", "updater_endpoint": endpoint, "updater_pubkey": pubkey(kid)}))
        conf = self.repo / "apps/cowork/src-tauri/tauri.conf.json"
        conf.parent.mkdir(parents=True, exist_ok=True)
        conf.write_text(json.dumps({"version": version}))

    def _stubs(self) -> None:
        for name, body in {"aws": STUB_AWS, "security": STUB_SECURITY,
                           "vault": STUB_LOGGER, "minisign": STUB_MINISIGN,
                           "cargo": "#!/usr/bin/env bash\nexit 0\n", "node": "#!/usr/bin/env bash\nexit 0\n",
                           "npm": "#!/usr/bin/env bash\nexit 0\n", "codesign": STUB_CODESIGN, "ditto": STUB_DITTO}.items():
            p = self.stub / "bin" / name
            p.write_text(body)
            p.chmod(0o755)
        (self.stub / "identities").write_text(f'  1) ABCDEF "{IDENTITY}"\n     1 valid identities found\n')

    def build_out(self, version: str = "0.2.0") -> Path:
        out = self.repo / "out"
        out.mkdir(exist_ok=True)
        n = out / f"rai-cowork-{version}-aarch64"
        Path(f"{n}.app.tar.gz").write_bytes(b"TARBYTES")
        Path(f"{n}.dmg").write_bytes(b"DMGBYTES")
        Path(f"{n}.app.tar.gz.manifest.json").write_text("{}")
        return out

    def run(self, script: str, *args: str, env: dict | None = None, secrets: bool = False) -> subprocess.CompletedProcess:
        e = {"PATH": f"{self.stub / 'bin'}:{os.environ['PATH']}", "HOME": str(self.stub), "STUB_DIR": str(self.stub),
             "STUB_S3": str(self.s3), "STUB_DMG_SHA": sha(b"DMGBYTES"),
             "BUILD_NUMBER": "42", "BUILD_URL": "https://jenkins.test/job/x/42/"}
        if secrets:
            e.update({"TAURI_SIGNING_PRIVATE_KEY": CANARY + "-key", "TAURI_SIGNING_PRIVATE_KEY_PASSWORD": CANARY + "-pw",
                      "AWS_ACCESS_KEY_ID": CANARY + "-id", "AWS_SECRET_ACCESS_KEY": CANARY + "-secret",
                      "COWORK_FEED_S3_ENDPOINT": "https://s3.test", "COWORK_RELEASE_BUCKET": "test-bucket"})
        e.update(env or {})
        return subprocess.run(["bash", str(self.repo / script), *args], cwd=self.repo, env=e, capture_output=True, text=True)

    def log(self, name: str) -> list[str]:
        p = self.stub / name
        return p.read_text().splitlines() if p.exists() else []

    def puts(self) -> list[str]:
        return [ln[4:] for ln in self.log("aws.log") if ln.startswith("PUT ")]

    def seed_s3(self, key: str, data: bytes, meta_sha: str | None = None) -> None:
        p = self.s3 / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        (self.s3 / (key + ".__meta")).write_text(json.dumps({"sha256": meta_sha or sha(data)}))


@pytest.fixture()
def env(tmp_path: Path) -> Env:
    (tmp_path / "release_stub.py").write_text(STUB_RELEASE)
    return Env(tmp_path)


def publish(e: Env, **kw) -> subprocess.CompletedProcess:
    return e.run("scripts/ci/cowork-publish.sh", "macos", "ci", secrets=True, **kw)


def gate(e: Env, **kw) -> subprocess.CompletedProcess:
    return e.run("scripts/ci/cowork-publish.sh", "--gate", "macos", "ci", **kw)


def out(r: subprocess.CompletedProcess) -> str:
    return r.stdout + r.stderr


# ── stage 2: version gate (delegates to cowork-release.sh --version-gate, T-2) ─────────────────
def test_gate_passes_the_release_script_verdict_through(env: Env) -> None:
    r = gate(env)
    assert r.returncode == 0, out(r)
    r = gate(env, env={"STUB_GATE_RC": "3", "STUB_GATE_MSG": "version_already_published: the feed already serves 0.2.0"})
    assert r.returncode == 3 and "version_already_published" in out(r), "no version bump = exit 3, not a failure"
    r = gate(env, env={"STUB_GATE_RC": "1", "STUB_GATE_MSG": "version_regression: older"})
    assert r.returncode == 1 and "version_regression" in out(r)
    assert all("--channel ci --version-gate" in ln for ln in env.log("release.log"))


def test_gate_bridge_mode_hands_over_the_commit(env: Env) -> None:
    r = gate(env, env={"COWORK_RELEASE_MODE": "bridge", "COWORK_BRIDGE_FROM": env.old_commit})
    assert r.returncode == 0, out(r)
    assert f"--version-gate --bridge-from {env.old_commit}" in env.log("release.log")[-1]


def test_gate_in_rollback_mode_calls_nothing(env: Env) -> None:
    assert gate(env, env={"COWORK_RELEASE_MODE": "rollback"}).returncode == 0
    assert env.log("release.log") == []


def test_gate_rejects_an_unknown_mode(env: Env) -> None:
    r = gate(env, env={"COWORK_RELEASE_MODE": "yolo"})
    assert r.returncode != 0 and env.log("release.log") == []


def test_gate_reads_no_secret_and_never_calls_vault(env: Env) -> None:
    # RED when the gate stops dropping secrets: the release-script stub records its own environment.
    r = env.run("scripts/ci/cowork-publish.sh", "--gate", "macos", "ci", secrets=True)
    assert r.returncode == 0, out(r)
    seen = (env.stub / "gate.env").read_text()
    assert "STUB_DIR=" in seen, "the gate must have run the release script"
    for var in ("TAURI_SIGNING_PRIVATE_KEY", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "COWORK_PREV_TAURI"):
        assert var not in seen
    assert CANARY not in seen and CANARY not in out(r)
    assert env.log("vault.log") == [] and env.log("aws.log") == []


def test_gate_code_path_has_no_vault_or_key_reference() -> None:
    text = (ROOT / "scripts/ci/cowork-publish.sh").read_text()
    body = text.split("# ── stage 2: version gate")[1].split("# ── stage 4 helpers")[0]
    code = "\n".join(ln for ln in body.splitlines() if not ln.lstrip().startswith("#"))
    assert "vault" not in code and "TAURI_SIGNING" not in code and "AWS_" not in code


# ── stage 4: publish order, immutability, key checks ─────────────────────────
def test_publish_uploads_artifact_then_record_then_latest(env: Env) -> None:
    env.build_out()
    r = publish(env)
    assert r.returncode == 0, out(r)
    assert env.puts() == [
        f"{NEW_PREFIX}/rai-cowork-0.2.0-aarch64.app.tar.gz",
        f"{NEW_PREFIX}/rai-cowork-0.2.0-aarch64.dmg",
        f"{NEW_PREFIX}/darwin-aarch64/releases/0.2.0.json",
        f"{NEW_PREFIX}/darwin-aarch64/latest.json",
    ]
    assert CANARY not in out(r)
    assert all(CANARY not in ln for ln in env.log("aws.log") + env.log("release.log") + env.log("minisign.log"))


def test_refused_upload_reports_the_aws_error_after_its_blank_first_line(env: Env) -> None:
    env.build_out()
    msg = "aws: [ERROR]: An error occurred (AccessDenied) when calling the PutObject operation: Access Denied"
    r = publish(env, env={"STUB_PUT_ERR": msg})
    assert r.returncode != 0 and "s3_put_failed" in out(r) and msg in out(r)
    assert env.puts() == [] and CANARY not in out(r)


def test_publish_without_updater_key_stops_before_anything(env: Env) -> None:
    env.build_out()
    r = env.run("scripts/ci/cowork-publish.sh", "macos", "ci", secrets=True, env={"TAURI_SIGNING_PRIVATE_KEY": ""})
    assert r.returncode != 0 and "updater_key_missing" in out(r)
    assert env.puts() == [] and env.log("release.log") == []


def test_release_script_refusal_stops_the_publish_before_any_upload(env: Env) -> None:
    # --macos-artifact runs the version gate again (the feed may have moved since stage 2).
    env.build_out()
    r = publish(env, env={"STUB_MACOS_RC": "3", "STUB_MACOS_MSG": "version_already_published: raced"})
    assert r.returncode != 0 and "version_already_published" in out(r)
    assert env.puts() == [] and not (env.repo / "out/release-evidence.json").exists()


def test_signed_with_wrong_key_is_updater_key_mismatch_and_writes_nothing(env: Env) -> None:
    env.build_out()
    r = publish(env, env={"STUB_SIGN_KID": OTHER_KID})
    assert r.returncode != 0 and "updater_key_mismatch" in out(r)
    assert env.puts() == []


def test_minisign_failure_is_signature_verify_failed_and_writes_nothing(env: Env) -> None:
    env.build_out()
    r = publish(env, env={"STUB_MINISIGN_FAIL": "1"})
    assert r.returncode != 0 and "signature_verify_failed" in out(r)
    assert env.puts() == []
    assert any(ln.startswith("minisign -V") for ln in env.log("minisign.log"))


def test_existing_artifact_with_other_bytes_is_artifact_exists_different(env: Env) -> None:
    env.build_out()
    env.seed_s3(f"{NEW_PREFIX}/rai-cowork-0.2.0-aarch64.dmg", b"OTHER BYTES")
    r = publish(env)
    assert r.returncode != 0 and "artifact_exists_different" in out(r)
    assert env.puts() == [], "a conflict must stop the run before the first write"
    assert (env.s3 / NEW_PREFIX / "rai-cowork-0.2.0-aarch64.dmg").read_bytes() == b"OTHER BYTES"


def test_identical_artifact_is_kept_and_the_rest_written(env: Env) -> None:
    env.build_out()
    env.seed_s3(f"{NEW_PREFIX}/rai-cowork-0.2.0-aarch64.dmg", b"DMGBYTES")
    r = publish(env)
    assert r.returncode == 0, out(r)
    assert f"{NEW_PREFIX}/rai-cowork-0.2.0-aarch64.dmg" not in env.puts()
    assert env.puts()[-1] == f"{NEW_PREFIX}/darwin-aarch64/latest.json"


def test_existing_release_record_is_release_record_exists(env: Env) -> None:
    env.build_out()
    env.seed_s3(f"{NEW_PREFIX}/darwin-aarch64/releases/0.2.0.json", b"{}")
    r = publish(env)
    assert r.returncode != 0 and "release_record_exists" in out(r)
    assert env.puts() == []


def test_feed_prefix_follows_the_feed_base(env: Env) -> None:
    for endpoint, want in ((OLD_ENDPOINT, "updates"), (NEW_ENDPOINT, "feeds/ci-v2/updates")):
        r = env.run("scripts/cowork/feed-upload.sh", "--plan", "--channel", "ci", "--version", "0.2.0",
                    "--endpoint", endpoint, "--artifact", "a.app.tar.gz")
        assert r.returncode == 0, out(r)
        plan = [ln for ln in r.stdout.splitlines() if ln.startswith("PLAN")]
        assert [p.split()[1] for p in plan] == ["1", "2", "3"]
        assert plan[0].split()[2] == f"{want}/a.app.tar.gz"
        assert plan[1].split()[2] == f"{want}/darwin-aarch64/releases/0.2.0.json"
        assert plan[2].split()[2] == f"{want}/darwin-aarch64/latest.json"
    r = env.run("scripts/cowork/feed-upload.sh", "--plan", "--channel", "ci", "--version", "0.2.0",
                "--endpoint", "https://feed.test/elsewhere/latest.json", "--artifact", "a")
    assert r.returncode != 0 and "release_channel_invalid" in out(r)
    assert env.log("aws.log") == []


# ── bridge (Design 18) ───────────────────────────────────────────────────────
def bridge(e: Env, **kw) -> subprocess.CompletedProcess:
    env = {"COWORK_RELEASE_MODE": "bridge", "COWORK_BRIDGE_FROM": e.old_commit,
           "COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY": CANARY + "-old", **kw.pop("env", {})}
    return publish(e, env=env, **kw)


def test_bridge_uploads_new_feed_first_then_old_with_both_key_ids(env: Env) -> None:
    env.build_out()
    r = bridge(env)
    assert r.returncode == 0, out(r)
    puts = env.puts()
    new = [p for p in puts if p.startswith(NEW_PREFIX)]
    old = [p for p in puts if p.startswith("updates/")]
    assert len(new) == 4 and len(old) == 4
    assert puts[:4] == new and puts[4:] == old, "new feed first, then the old feed"
    assert new[-1].endswith("latest.json") and old[-1].endswith("latest.json")
    ev = json.loads((env.repo / "out/release-evidence.json").read_text())
    assert ev["mode"] == "bridge" and ev["signed_key_id"] == NEW_KID and ev["previous_key_id"] == OLD_KID
    assert len(ev["feeds_written"]) == 2


def test_bridge_signed_with_new_key_is_bridge_previous_key_mismatch_and_writes_nothing(env: Env) -> None:
    # RED when the old-key check is removed: the stub signs the old feed with the NEW key.
    env.build_out()
    r = bridge(env, env={"STUB_OLD_SIGN_KID": NEW_KID})
    assert r.returncode != 0 and "bridge_previous_key_mismatch" in out(r)
    assert env.puts() == []


# ── rollback (Design 12) ─────────────────────────────────────────────────────
def seed_release_in_s3(e: Env, version: str, kid: str, dmg: bytes = b"DMGBYTES") -> None:
    name = f"rai-cowork-{version}-aarch64"
    e.seed_s3(f"{NEW_PREFIX}/{name}.app.tar.gz", b"TARBYTES")
    e.seed_s3(f"{NEW_PREFIX}/{name}.dmg", dmg)
    doc = {"version": version, "platforms": {"darwin-aarch64": {
        "url": f"https://feed.test/{name}.app.tar.gz", "signature": signature(kid, version),
        "download_url": f"https://feed.test/{name}.dmg", "sha256": sha(b"DMGBYTES")}}}
    e.seed_s3(f"{NEW_PREFIX}/darwin-aarch64/releases/{version}.json", json.dumps(doc).encode())


def rollback(e: Env, version: str) -> subprocess.CompletedProcess:
    return e.run("scripts/ci/cowork-publish.sh", "macos", "ci", secrets=True,
                 env={"COWORK_RELEASE_MODE": "rollback", "COWORK_ROLLBACK_TO": version})


def test_rollback_points_latest_at_the_old_record(env: Env) -> None:
    seed_release_in_s3(env, "0.2.1", NEW_KID)
    r = rollback(env, "0.2.1")
    assert r.returncode == 0, out(r)
    assert env.puts() == [f"{NEW_PREFIX}/darwin-aarch64/latest.json"]
    assert json.loads((env.s3 / NEW_PREFIX / "darwin-aarch64/latest.json").read_text())["version"] == "0.2.1"
    assert json.loads((env.repo / "out/release-evidence.json").read_text())["mode"] == "rollback"
    assert env.log("release.log") == [], "rollback signs nothing and builds nothing"


def test_rollback_without_a_record_is_release_record_missing(env: Env) -> None:
    r = rollback(env, "0.2.1")
    assert r.returncode != 0 and "release_record_missing" in out(r)
    assert env.puts() == []


def test_rollback_with_changed_installer_is_artifact_sha256_mismatch(env: Env) -> None:
    seed_release_in_s3(env, "0.2.1", NEW_KID, dmg=b"TAMPERED")
    r = rollback(env, "0.2.1")
    assert r.returncode != 0 and "artifact_sha256_mismatch" in out(r)
    assert env.puts() == []


def test_rollback_with_bad_signature_is_signature_verify_failed(env: Env) -> None:
    seed_release_in_s3(env, "0.2.1", NEW_KID)
    r = env.run("scripts/ci/cowork-publish.sh", "macos", "ci", secrets=True,
                env={"COWORK_RELEASE_MODE": "rollback", "COWORK_ROLLBACK_TO": "0.2.1", "STUB_MINISIGN_FAIL": "1"})
    assert r.returncode != 0 and "signature_verify_failed" in out(r)
    assert env.puts() == []


# ── dry-run, smoke ───────────────────────────────────────────────────────────
def test_dry_run_verifies_and_plans_without_secret_or_upload(env: Env) -> None:
    env.build_out()
    r = env.run("scripts/ci/cowork-publish.sh", "--dry-run", "macos", "ci", secrets=True)
    assert r.returncode == 0, out(r)
    rel = env.log("release.log")
    assert len(rel) == 1 and "--verify-only" in rel[0] and "--macos-artifact" in rel[0]
    assert sum(1 for ln in r.stdout.splitlines() if ln.startswith("PLAN ")) == 4
    assert env.log("aws.log") == [] and env.log("vault.log") == [] and not (env.repo / "out/release-evidence.json").exists()
    assert CANARY not in (env.stub / "release.log").read_text()


def test_dry_run_on_an_unbumped_tree_is_green_not_red(env: Env) -> None:
    # Red without the exit-3 handling: a rehearsal before the bump MR would turn the build red.
    env.build_out()
    r = env.run("scripts/ci/cowork-publish.sh", "--dry-run", "macos", "ci", env={"STUB_VERIFY_RC": "3"})
    assert r.returncode == 0 and "version_already_published" in out(r), out(r)
    assert env.log("aws.log") == []
    r = env.run("scripts/ci/cowork-publish.sh", "--dry-run", "macos", "ci", env={"STUB_VERIFY_RC": "1"})
    assert r.returncode == 1, "any other failure of the checks stays red"


def test_smoke_records_the_result_in_the_evidence(env: Env) -> None:
    env.build_out()
    assert publish(env).returncode == 0
    r = env.run("scripts/ci/cowork-publish.sh", "--smoke", "macos", "ci")
    assert r.returncode == 0, out(r)
    assert "--verify-feed 0.2.0" in env.log("release.log")[-1]
    assert json.loads((env.repo / "out/release-evidence.json").read_text())["smoke"]["status"] == "ok"


def test_failed_smoke_is_red_and_recorded(env: Env) -> None:
    env.build_out()
    assert publish(env).returncode == 0
    r = env.run("scripts/ci/cowork-publish.sh", "--smoke", "macos", "ci", env={"STUB_VERIFY_RC": "1"})
    assert r.returncode != 0 and "feed_smoke_failed" in out(r)
    assert json.loads((env.repo / "out/release-evidence.json").read_text())["smoke"]["status"] == "failed"


# ── evidence (R-13) ──────────────────────────────────────────────────────────
def test_evidence_schema(env: Env) -> None:
    env.build_out()
    assert publish(env, env={"BUILD_USER_ID": "someone"}).returncode == 0
    ev = json.loads((env.repo / "out/release-evidence.json").read_text())
    assert set(ev) == {"schema", "mode", "channel", "platform", "version", "commit", "jenkins", "triggered_by",
                       "artifact_sha256", "installer_sha256", "signed_key_id", "previous_key_id",
                       "feeds_written", "published_at", "smoke"}
    assert (ev["channel"], ev["platform"], ev["version"], ev["mode"]) == ("ci", "darwin-aarch64", "0.2.0", "publish")
    assert ev["commit"] == env.git("rev-parse", "HEAD")
    assert ev["jenkins"] == {"build_number": "42", "build_url": "https://jenkins.test/job/x/42/"}
    assert ev["triggered_by"] == "someone"
    assert ev["artifact_sha256"] == sha(b"TARBYTES") and ev["installer_sha256"] == sha(b"DMGBYTES")
    assert ev["signed_key_id"] == NEW_KID and ev["previous_key_id"] is None
    assert ev["feeds_written"][0]["prefix"] == NEW_PREFIX and ev["smoke"]["status"] == "pending"
    assert CANARY not in json.dumps(ev)


def test_key_id_reads_bytes_not_the_comment(env: Env) -> None:
    lying = b64(f"untrusted comment: minisign public key: {OTHER_KID}\n{b64(b'Ed' + bytes.fromhex(NEW_KID)[::-1] + b'0' * 32)}\n".encode())
    r = subprocess.run(["python3", "-I", str(env.repo / "scripts/ci/cowork-release-evidence.py"), "key-id",
                        "--pubkey-b64", lying], capture_output=True, text=True)
    assert r.stdout.strip() == NEW_KID


# ── stage 3: macOS build script ──────────────────────────────────────────────
MAC_ENV = {"APPLE_SIGNING_IDENTITY": IDENTITY, "APPLE_TEAM_ID": "44KB27KZ38"}


def mac(e: Env, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return e.run("scripts/ci/cowork-macos-build.sh", *args, env={**MAC_ENV, **(env or {})})


def test_missing_developer_id_identity_stops_before_the_build(env: Env) -> None:
    (env.stub / "identities").write_text("     0 valid identities found\n")
    r = mac(env, "--unnotarized")
    assert r.returncode != 0 and "developer_id_identity_missing" in out(r)
    assert env.log("release.log") == []


def test_adhoc_or_unset_identity_is_refused(env: Env) -> None:
    for ident in ("-", ""):
        r = mac(env, "--unnotarized", env={"APPLE_SIGNING_IDENTITY": ident})
        assert r.returncode != 0 and "developer_id_identity_missing" in out(r)
    assert env.log("release.log") == []


def test_unnotarized_build_calls_build_only_without_apple_api_variables(env: Env) -> None:
    r = mac(env, "--unnotarized", env={"APPLE_API_KEY": "KEYID", "APPLE_API_ISSUER": "ISS", "APPLE_API_KEY_PATH": "/x"})
    assert r.returncode == 0, out(r)
    (call,) = env.log("release.log")
    assert call.startswith("--channel ci --build-only") and "--unnotarized" not in call
    assert not any(v.startswith("APPLE_API") for v in (env.stub / "build.env").read_text().split())
    assert "APPLE_SIGNING_IDENTITY" in (env.stub / "build.env").read_text()
    assert (env.repo / "out/rai-cowork-0.2.0-aarch64.app.tar.gz").exists()


def test_job_toolchain_dir_is_put_on_path_for_the_build(env: Env, tmp_path: Path) -> None:
    tools = tmp_path / "cowork-tools"
    (tools / "cargo" / "bin").mkdir(parents=True)
    (tools / "node" / "bin").mkdir(parents=True)
    (tools / "rustup").mkdir()
    r = mac(env, "--unnotarized", env={"COWORK_TOOLS_DIR": str(tools)})
    assert r.returncode == 0, out(r)
    path, cargo_home, _, _ = (env.stub / "build.path").read_text().split("\n")
    assert path.startswith(f"{tools}/node/bin:{tools}/cargo/bin:") and cargo_home == f"{tools}/cargo"


def test_build_drops_the_previous_builds_outputs(env: Env) -> None:
    # One workspace, no stash: a stale artifact would be published by the next run. Red without the rm.
    stale = env.build_out()
    (stale / "rai-cowork-0.1.0-aarch64.dmg").write_text("old")
    (stale / "release-evidence.json").write_text("{}")
    r = mac(env, "--unnotarized")
    assert r.returncode == 0, out(r)
    assert not (env.repo / "out/rai-cowork-0.1.0-aarch64.dmg").exists() and not (env.repo / "out/release-evidence.json").exists()


def test_missing_rust_or_node_stops_before_the_build(env: Env) -> None:
    (env.stub / "bin" / "cargo").unlink()
    r = mac(env, "--unnotarized", env={"PATH": f"{env.stub / 'bin'}:/usr/bin:/bin", "COWORK_TOOLS_DIR": str(env.stub / "none")})
    assert r.returncode != 0 and "toolchain_missing" in out(r)
    assert env.log("release.log") == []


KC_PW = "kc-pw-canary-93f1"


def test_build_runs_with_ci_set_so_the_dmg_step_skips_finder(env: Env) -> None:
    r = mac(env, "--unnotarized", env={"CI": ""})
    assert r.returncode == 0, out(r)
    assert (env.stub / "build.path").read_text().split("\n")[3] == "true"


def test_keychain_is_unlocked_then_password_is_dropped_before_the_build(env: Env, tmp_path: Path) -> None:
    kc = tmp_path / "build.keychain-db"
    kc.write_text("")
    r = mac(env, "--unnotarized", env={"COWORK_BUILD_KEYCHAIN": str(kc), "COWORK_BUILD_KEYCHAIN_PASSWORD": KC_PW})
    assert r.returncode == 0, out(r)
    assert KC_PW not in out(r)
    assert f"unlock-keychain -p {KC_PW} {kc}" in (env.stub / "security.log").read_text()
    assert (env.stub / "build.path").read_text().split("\n")[2] == "clean"
    assert f"--keychain {kc}" in (env.stub / "codesign.log").read_text()


def test_keychain_unlock_failure_stops_before_the_build_and_never_prints_the_password(env: Env, tmp_path: Path) -> None:
    kc = tmp_path / "build.keychain-db"
    kc.write_text("")
    r = mac(env, "--unnotarized", env={"COWORK_BUILD_KEYCHAIN": str(kc), "COWORK_BUILD_KEYCHAIN_PASSWORD": KC_PW,
                                       "STUB_UNLOCK_RC": "51"})
    assert r.returncode != 0 and "keychain_unlock_failed" in out(r) and KC_PW not in out(r)
    assert env.log("release.log") == []


def test_password_without_a_keychain_file_is_refused(env: Env) -> None:
    r = mac(env, "--unnotarized", env={"COWORK_BUILD_KEYCHAIN_PASSWORD": KC_PW})
    assert r.returncode != 0 and "keychain_unlock_failed" in out(r) and KC_PW not in out(r)
    assert env.log("release.log") == []


def test_codesign_probe_failure_stops_before_the_build(env: Env) -> None:
    r = mac(env, "--unnotarized", env={"STUB_CODESIGN_RC": "1"})
    assert r.returncode != 0 and "keychain_sign_probe_failed" in out(r)
    assert "stub: errSecInternalComponent" in out(r), "the message must carry codesign's own reason"
    assert env.log("release.log") == []


def test_notarized_build_needs_the_three_credential_parts(env: Env) -> None:
    key = env.repo / "AuthKey.p8"
    key.write_text("x")
    r = mac(env)
    assert r.returncode != 0 and "notary_credential_missing" in out(r)
    r = mac(env, env={"APPLE_API_KEY_PATH": str(key), "APPLE_API_KEY": "KEYID"})
    assert r.returncode != 0 and "notary_credential_missing" in out(r) and "APPLE_API_ISSUER" in out(r)
    assert env.log("release.log") == []
    r = mac(env, env={"APPLE_API_KEY_PATH": str(key), "APPLE_API_KEY": "KEYID", "APPLE_API_ISSUER": "ISS"})
    assert r.returncode == 0, out(r)
    assert {"APPLE_API_KEY", "APPLE_API_ISSUER", "APPLE_API_KEY_PATH"} <= set((env.stub / "build.env").read_text().split())


def test_notarizing_build_that_did_not_end_notarized_is_red(env: Env) -> None:
    # Red without the post-build status check: the downgrade to plain Developer ID would ship silently.
    key = env.repo / "AuthKey.p8"
    key.write_text("x")
    r = mac(env, env={"APPLE_API_KEY_PATH": str(key), "APPLE_API_KEY": "KEYID", "APPLE_API_ISSUER": "ISS",
                      "STUB_APPLE_STATUS": "developer-id"})
    assert r.returncode != 0 and "notarize_not_confirmed" in out(r)
    r = mac(env, "--unnotarized", env={"STUB_APPLE_STATUS": "developer-id"})
    assert r.returncode == 0, out(r)


def test_build_drops_a_stale_zip_and_appcenter_evidence(env: Env) -> None:
    d = env.build_out()
    (d / "rai-cowork-0.1.0-aarch64.zip").write_text("old")
    (d / "appcenter-evidence.json").write_text("{}")
    assert mac(env, "--unnotarized").returncode == 0
    assert not (d / "rai-cowork-0.1.0-aarch64.zip").exists() and not (d / "appcenter-evidence.json").exists()


def test_updater_key_or_s3_credential_in_the_mac_job_is_refused(env: Env) -> None:
    for var in ("TAURI_SIGNING_PRIVATE_KEY", "AWS_SECRET_ACCESS_KEY"):
        r = mac(env, "--unnotarized", env={var: CANARY})
        assert r.returncode != 0 and "channel_key_in_build_job" in out(r)
        assert CANARY not in out(r)
    assert env.log("release.log") == []


# ── --cleanup ────────────────────────────────────────────────────────────────
def test_publish_cleanup_removes_secret_files(env: Env) -> None:
    work = env.repo / ".cowork-publish-tmp"
    work.mkdir()
    (work / "build.key").write_text("secret")
    out_dir = env.build_out()
    (out_dir / "stray.p12").write_text("secret")
    r = env.run("scripts/ci/cowork-publish.sh", "--cleanup")
    assert r.returncode == 0, out(r)
    assert not work.exists() and not (out_dir / "stray.p12").exists()
    assert (out_dir / "rai-cowork-0.2.0-aarch64.dmg").exists(), "build outputs are not secrets"


@pytest.mark.skipif(os.geteuid() == 0, reason="root can delete a read-only directory")
def test_publish_cleanup_is_red_when_a_secret_file_survives(env: Env) -> None:
    work = env.repo / ".cowork-publish-tmp"
    work.mkdir()
    (work / "build.key").write_text("secret")
    work.chmod(0o500)
    try:
        r = env.run("scripts/ci/cowork-publish.sh", "--cleanup")
        assert r.returncode != 0 and "secret_file_left" in out(r)
    finally:
        work.chmod(0o700)


def test_mac_cleanup_removes_temp_and_checks_the_keychain_list(env: Env) -> None:
    tmp = env.repo / ".cowork-build-tmp"
    tmp.mkdir()
    (tmp / "build.key").write_text("secret")
    out_dir = env.build_out()
    (out_dir / "x.app.tar.gz.sig").write_text("temp signature")
    r = mac(env, "--cleanup")
    assert r.returncode == 0, out(r)
    assert not tmp.exists() and not (out_dir / "x.app.tar.gz.sig").exists()
    (env.stub / "keychains").write_text('    "/Users/x/Library/Keychains/tauri-temp.keychain-db"\n')
    r = mac(env, "--cleanup")
    assert r.returncode != 0 and "keychain_not_cleaned" in out(r)


# ── files the Jenkinsfile calls must exist and parse ─────────────────────────
@pytest.mark.parametrize("rel", ["scripts/ci/cowork-publish.sh", "scripts/ci/cowork-macos-build.sh",
                                 "scripts/ci/cowork-tools.sh", "scripts/ci/cowork-env.sh",
                                 "scripts/cowork/feed-upload.sh"])
def test_scripts_parse(rel: str) -> None:
    assert subprocess.run(["bash", "-n", str(ROOT / rel)], capture_output=True).returncode == 0


def test_tools_script_pins_aws_and_minisign_with_a_sha256() -> None:
    text = (ROOT / "scripts/ci/cowork-tools.sh").read_text()
    for name in ("AWSCLI", "MINISIGN"):
        assert re.search(rf"^{name}_SHA256=[0-9a-f]{{64}}$", text, re.M), name
        assert re.search(rf"^{name}_VERSION=\d+\.\d+(\.\d+)?$", text, re.M), name
    assert text.count("verify_sha ") >= 3 and "sha256 mismatch" in text
    code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    assert not re.search(r"\b(sudo|brew|apt-get)\b", code), "no sudo / Homebrew / apt on the Mac"


def _tools(tmp_path: Path, present: list[str]) -> subprocess.CompletedProcess:
    """cowork-tools.sh with a PATH that holds only stubs for `present` tools and an empty tools dir."""
    bin_dir = tmp_path / "stubbin"
    bin_dir.mkdir()
    for t in ("bash", "dirname", "uname", "cat", "mktemp", "rm"):
        (bin_dir / t).symlink_to(shutil.which(t))
    for t in present:
        (bin_dir / t).write_text("#!/bin/sh\nexit 0\n")
        (bin_dir / t).chmod(0o755)
    return subprocess.run(
        [str(bin_dir / "bash"), str(ROOT / "scripts/ci/cowork-tools.sh")], capture_output=True, text=True,
        env={"PATH": str(bin_dir), "HOME": str(tmp_path), "COWORK_TOOLS_DIR": str(tmp_path / "tools")})


def test_tools_check_names_every_missing_tool_with_its_install_command(tmp_path: Path) -> None:
    r = _tools(tmp_path, ["node", "npm"])
    assert r.returncode != 0
    for t in ("aws", "minisign", "cargo"):
        assert re.search(rf"tool_missing: {t} — install: \S", r.stderr), r.stderr
    assert "tool_missing: node" not in r.stderr and "cowork-tools.sh --install" in r.stderr


def test_tools_check_is_green_when_all_five_are_present(tmp_path: Path) -> None:
    r = _tools(tmp_path, ["aws", "minisign", "node", "npm", "cargo"])
    assert r.returncode == 0, r.stderr


def test_tools_install_refuses_off_the_mac_before_downloading(tmp_path: Path) -> None:
    if platform.system() == "Darwin":
        pytest.skip("this check is for non-macOS hosts")
    r = subprocess.run(["bash", str(ROOT / "scripts/ci/cowork-tools.sh"), "--install"], capture_output=True, text=True,
                       env={**os.environ, "COWORK_TOOLS_DIR": str(tmp_path / "t")})
    assert r.returncode != 0 and "macOS arm64" in r.stderr and not (tmp_path / "t").exists()
