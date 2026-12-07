"""scripts/cowork-release.sh pipeline modes (spec cowork-release-pipeline T-2, R-3/R-4/R-6/R-10/R-14).

The script is copied into a throwaway git repo with a minimal apps/cowork tree; `npx`, `curl`,
`minisign`, `uname`, ... are stubs on PATH, so no Mac, key, network or Vault is touched. Fake
minisign data keeps the REAL layout (base64 of a minisign file whose line 2 is base64 of
"Ed" + key id + payload) so the script's key-id parsing is exercised for real; the fake
signature payload is sha256(file), which is what the minisign stub checks.

Every gate has a case that is red when the gate is removed: the named error code is asserted
AND the side effect the gate protects (nothing signed, nothing staged) is asserted.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import struct
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/cowork-release.sh"
OLD_ID, NEW_ID, WRONG_ID = "BBB484C143DB1610", "1122334455667788", "DEADBEEFDEADBEEF"
HOST = "https://feed.stub.test"
OLD_BASE, NEW_BASE = "cowork/updates", "feeds/ci-v2/cowork/updates"
PLAT = "darwin-aarch64"

FAKE_MS = """
import base64, hashlib
b64 = lambda b: base64.b64encode(b).decode()
def pub_b64(kid):
    raw = b"Ed" + bytes.fromhex(kid)[::-1] + b"p" * 32
    return b64(f"untrusted comment: minisign public key: {kid}\\n{b64(raw)}\\n".encode())
def sig_content(kid, data, version, corrupt=False):
    pay = bytearray(hashlib.sha256(data).digest() + b"\\0" * 32)
    if corrupt:
        pay[0] ^= 1
    raw = b"ED" + bytes.fromhex(kid)[::-1] + bytes(pay)
    text = (f"untrusted comment: signature from tauri secret key\\n{b64(raw)}\\n"
            f"trusted comment: timestamp:1\\tfile:x\\tversion:{version}\\n{b64(b's' * 64)}\\n")
    return b64(text.encode())
"""
_ns: dict = {}
exec(FAKE_MS, _ns)  # the stubs import the same text (msfake.py)
pub_b64, sig_content = _ns["pub_b64"], _ns["sig_content"]

PY = "#!/usr/bin/env python3\nimport os, sys\nsys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\nimport msfake\n"
NPX = (
    PY
    + """
import json
a = sys.argv[1:]
log = open(os.environ["STUB_LOG"], "a")
if a[:3] == ["tauri", "signer", "sign"]:
    ver, f = a[a.index("--app-version") + 1], a[-1]
    kid = os.environ["TAURI_SIGNING_PRIVATE_KEY"].split(":", 1)[1]
    log.write(f"sign key={kid} version={ver}\\n")
    open(f + ".sig", "w").write(msfake.sig_content(kid, open(f, "rb").read(), ver, os.environ.get("STUB_CORRUPT_SIG") == "1"))
elif a[:3] == ["tauri", "signer", "generate"]:
    w = a[a.index("-w") + 1]
    open(w, "w").write("KEY:AAAAAAAAAAAAAAAA"); open(w + ".pub", "w").write(msfake.pub_b64("AAAAAAAAAAAAAAAA"))
    log.write("generate\\n")
elif a[:2] == ["tauri", "build"]:
    if os.environ.get("STUB_BUILD_FAIL"):
        sys.exit(3)
    ver = json.load(open("src-tauri/tauri.conf.json"))["version"]
    cfg = json.load(open(a[a.index("--config") + 1]))
    ov = cfg["plugins"]["updater"]["pubkey"]
    name = cfg.get("productName") or json.load(open("src-tauri/tauri.conf.json"))["productName"]  # what tauri bundles under
    log.write("build key_is_throwaway=%s pubkey_is_throwaway=%s channel=%s\\n" % (
        os.environ.get("TAURI_SIGNING_PRIVATE_KEY", "").endswith("build.key"), ov == msfake.pub_b64("AAAAAAAAAAAAAAAA"),
        os.environ.get("COWORK_RELEASE_CHANNEL")))
    log.write("build product_name=%s\\n" % name)
    mac = "src-tauri/target/release/bundle/macos"; os.makedirs(f"{mac}/{name}.app", exist_ok=True)
    open(f"{mac}/{name}.app.tar.gz", "wb").write(b"bundle-" + ver.encode()); open(f"{mac}/{name}.app.tar.gz.sig", "w").write("tmp")
    os.makedirs("src-tauri/target/release/bundle/dmg", exist_ok=True)
    open(f"src-tauri/target/release/bundle/dmg/{name}_{ver}_aarch64.dmg", "wb").write(b"dmg-" + ver.encode())
"""
)
MINISIGN = (
    PY
    + """
import base64
a = sys.argv[1:]
open(os.environ["STUB_LOG"], "a").write("minisign\\n")
raw = lambda p: base64.b64decode(open(p).read().splitlines()[1])
pub, sig, f = raw(a[a.index("-p") + 1]), raw(a[a.index("-x") + 1]), a[a.index("-m") + 1]
ok = pub[2:10] == sig[2:10] and sig[10:42] == __import__("hashlib").sha256(open(f, "rb").read()).digest()
sys.exit(0 if ok else 1)
"""
)
CURL = (
    PY
    + """
import shutil
from urllib.parse import urlparse
a, out, fmt, method = sys.argv[1:], None, "", "GET"
url = [x for x in a if x.startswith("http")][-1]
if "-o" in a: out = a[a.index("-o") + 1]
if "-w" in a: fmt = a[a.index("-w") + 1]
if "-I" in a: method = "HEAD"
if "-X" in a: method = a[a.index("-X") + 1]
src = os.path.join(os.environ["STUB_FEED"], urlparse(url).path.lstrip("/"))
open(os.environ["STUB_LOG"], "a").write(f"curl {method} {url}\\n")
code = "200" if os.path.isfile(src) else "404"
if method == "PUT":
    code = os.environ.get("STUB_PUT", "403")
ctype = os.environ.get("STUB_CTYPE") or ("application/json" if src.endswith(".json") else "application/octet-stream")
if method == "GET" and code == "200" and out and out != "/dev/null":
    shutil.copy(src, out)
print(fmt.replace("%{http_code}", code).replace("%{content_type}", ctype), end="")
"""
)
SH = {
    "uname": '#!/bin/sh\ncase "$1" in -m) echo arm64;; *) echo Darwin;; esac\n',
    "node": '#!/bin/sh\necho "${STUB_NODE:-v24.1.0}"\n',
    "rustc": '#!/bin/sh\necho "rustc ${STUB_RUSTC:-1.95.0} (stub)"\n',
    "xcode-select": '#!/bin/sh\n[ -z "$STUB_NO_XCODE" ]\n',
    "npm": '#!/bin/sh\necho "npm $* @ $(basename "$PWD")" >> "$STUB_LOG"\n',
    "ditto": "#!/bin/sh\nexit 0\n",
    "codesign": '#!/bin/sh\nif [ "${STUB_CODESIGN:-devid}" = devid ]; then echo "Authority=Developer ID Application: Stub" >&2; else echo "Signature=adhoc" >&2; fi\n',
    "xcrun": '#!/bin/sh\n[ "$STUB_NOTARIZED" = 1 ]\n',
    "vault": '#!/bin/sh\necho "vault $*" >> "$STUB_LOG"\n',
    "aws": '#!/bin/sh\necho "aws $*" >> "$STUB_LOG"\n',
}


def _exe(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


class Ctx:
    def __init__(self, tmp: Path) -> None:
        self.tmp, self.repo, self.feed, self.out = tmp, tmp / "repo", tmp / "feed", tmp / "out"
        self.stubs, self.log_path = tmp / "stubs", tmp / "stub.log"
        self.stubs.mkdir()
        self.feed.mkdir()
        (tmp / "tmp").mkdir()
        self.log_path.write_text("")
        (self.stubs / "msfake.py").write_text(FAKE_MS)
        for name, body in {"npx": NPX, "minisign": MINISIGN, "curl": CURL, **SH}.items():
            _exe(self.stubs / name, body)
        self.env = {
            "PATH": f"{self.stubs}:{os.environ['PATH']}",
            "HOME": str(tmp),
            "TMPDIR": str(tmp / "tmp"),
            "STUB_LOG": str(self.log_path),
            "STUB_FEED": str(self.feed),
            "APPLE_SIGNING_IDENTITY": "Developer ID Application: Stub (TEAM000000)",
        }
        self.make_repo("0.1.22")

    # ── repo ──
    def make_repo(self, v: str) -> None:
        app = self.repo / "apps/cowork"
        tauri = app / "src-tauri"
        (app / "release-channels").mkdir(parents=True)
        (app / "node_modules/.bin").mkdir(parents=True)
        tauri.mkdir()
        _exe(app / "node_modules/.bin/tauri", "#!/bin/sh\n")
        (self.repo / "scripts").mkdir()
        for d in ("services/ui-v2", "apps/cowork-extension"):  # the three trees `npm ci` runs in
            (self.repo / d).mkdir(parents=True)
            (self.repo / d / ".keep").write_text("")
        shutil.copy2(SCRIPT, self.repo / "scripts/cowork-release.sh")
        shutil.copy2(SCRIPT.parent / "cowork-product-name.sh", self.repo / "scripts/cowork-product-name.sh")
        (app / "package.json").write_text(json.dumps({"name": "cowork-webview", "version": v}, indent=2) + "\n")
        lock = {"name": "cowork-webview", "version": v, "lockfileVersion": 3, "packages": {"": {"name": "cowork-webview", "version": v}}}
        conf = {"productName": "RAI Cowork", "version": v, "bundle": {"active": True, "createUpdaterArtifacts": True}, "plugins": {"updater": {}}}
        (app / "package-lock.json").write_text(json.dumps(lock, indent=2) + "\n")
        (tauri / "tauri.conf.json").write_text(json.dumps(conf, indent=2) + "\n")
        (tauri / "Cargo.toml").write_text(
            f'[package]\nname = "cowork"\nversion = "{v}"\nrust-version = "1.90"\n\n[dependencies]\ntauri-plugin-updater = "2"\n'
        )
        (tauri / "Cargo.lock").write_text(f'[[package]]\nname = "cowork"\nversion = "{v}"\ndependencies = []\n')
        self.channel(OLD_ID, OLD_BASE)
        uat = {"name": "uat", "core_base_url": "https://<uat-host>/api", "oidc_issuer": "https://<kc>/r", "updater_pubkey": None,
               "updater_endpoint": "https://<uat-host>/cowork/updates/{{target}}-{{arch}}/latest.json"}
        (app / "release-channels/uat.json").write_text(json.dumps(uat))
        self.git("init", "-q")
        self.git("remote", "add", "origin", "https://git.stub.test/g/aix-bo/agentos.git")
        self.commit("fixture")

    def set_version(self, v: str) -> None:  # fixture only: the script's --bump-only cannot lower a version
        for rel in ("package.json", "package-lock.json", "src-tauri/tauri.conf.json", "src-tauri/Cargo.toml", "src-tauri/Cargo.lock"):
            f = self.repo / "apps/cowork" / rel
            f.write_text(f.read_text().replace(self.version(), v) if rel.endswith("conf.json") else f.read_text().replace("0.1.22", v))

    def channel(self, kid: str, base: str) -> None:
        ch = {"name": "ci", "product_name": "RAI Cowork CI", "core_base_url": f"{HOST}/api", "oidc_issuer": f"{HOST}/realms/r", "updater_pubkey": pub_b64(kid),
              "updater_endpoint": f"{HOST}/{base}/{{{{target}}}}-{{{{arch}}}}/latest.json"}
        (self.repo / "apps/cowork/release-channels/ci.json").write_text(json.dumps(ch))

    def git(self, *a: str) -> str:
        cmd = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@stub.test", *a]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, msg: str) -> str:  # plumbing: a throwaway fixture, no hooks
        self.git("add", "-A")
        tree = self.git("write-tree")
        parent = subprocess.run(
            ["git", "-C", str(self.repo), "rev-parse", "-q", "--verify", "HEAD"],
            capture_output=True,
            text=True,
        )
        args = ["commit-tree", tree, "-m", msg] + (["-p", parent.stdout.strip()] if parent.returncode == 0 else [])
        self.git("update-ref", "HEAD", self.git(*args))
        return self.git("rev-parse", "HEAD")

    # ── feed fixtures ──
    def put_feed(self, base: str, v: str, kid: str, *, record: bool = False, dmg: bool = False) -> bytes:
        d = self.feed / base
        (d / PLAT).mkdir(parents=True, exist_ok=True)
        data = b"bundle-" + v.encode()
        (d / f"rai-cowork-{v}-aarch64.app.tar.gz").write_bytes(data)
        entry = {
            "signature": sig_content(kid, data, v),
            "url": f"{HOST}/{base}/rai-cowork-{v}-aarch64.app.tar.gz",
        }
        if dmg:
            (d / f"rai-cowork-{v}-aarch64.dmg").write_bytes(b"dmg-" + v.encode())
            entry |= {
                "download_url": f"{HOST}/{base}/rai-cowork-{v}-aarch64.dmg",
                "sha256": hashlib.sha256(b"dmg-" + v.encode()).hexdigest(),
            }
        (d / PLAT / "latest.json").write_text(json.dumps({"version": v, "platforms": {PLAT: entry}}))
        if record:
            (d / PLAT / "releases").mkdir(exist_ok=True)
            (d / PLAT / "releases" / f"{v}.json").write_text("{}")
        return data

    # ── running ──
    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        cmd = ["bash", str(self.repo / "scripts/cowork-release.sh"), *args]
        return subprocess.run(cmd, env={**self.env, **env}, capture_output=True, text=True, cwd=self.repo)

    def build(self, out: Path | None = None, **env: str) -> Path:
        out = out or self.tmp / "built"
        r = self.run("--channel", "ci", "--build-only", "--out-dir", str(out), **env)
        assert r.returncode == 0, r.stderr + r.stdout
        return out / f"rai-cowork-{self.version()}-aarch64.app.tar.gz"

    def publish(self, art: Path, *extra: str, key: str = OLD_ID, **env: str) -> subprocess.CompletedProcess:
        args = ["--channel", "ci", "--macos-artifact", str(art), "--out-dir", str(self.out), *extra]
        return self.run(*args, TAURI_SIGNING_PRIVATE_KEY=f"KEY:{key}", **env)

    def version(self) -> str:
        return json.loads((self.repo / "apps/cowork/src-tauri/tauri.conf.json").read_text())["version"]

    def log(self) -> str:
        return self.log_path.read_text()

    def staged(self) -> list[str]:
        return sorted(str(p.relative_to(self.out)) for p in self.out.rglob("*") if p.is_file()) if self.out.exists() else []


@pytest.fixture
def ctx(tmp_path: Path) -> Ctx:
    return Ctx(tmp_path)


def fails(r: subprocess.CompletedProcess, code: str, rc: int = 1) -> None:
    assert r.returncode == rc, (r.returncode, r.stderr, r.stdout)
    assert code in r.stderr, r.stderr


# ── R-6: one version in five files ────────────────────────────────────────────


def test_check_version_green(ctx: Ctx) -> None:
    r = ctx.run("--check-version")
    assert r.returncode == 0 and "0.1.22" in r.stdout


@pytest.mark.parametrize(
    "rel,old,new",
    [
        ("apps/cowork/package.json", '"version": "0.1.22"', '"version": "0.1.21"'),
        ("apps/cowork/src-tauri/Cargo.toml", 'version = "0.1.22"', 'version = "0.1.21"'),
        ("apps/cowork/src-tauri/Cargo.lock", 'version = "0.1.22"', 'version = "0.1.21"'),
        (
            "apps/cowork/package-lock.json",
            '"version": "0.1.22",\n  "lockfileVersion"',
            '"version": "0.1.4",\n  "lockfileVersion"',
        ),
        (
            "apps/cowork/package-lock.json",
            '"version": "0.1.22"\n    }',
            '"version": "0.1.4"\n    }',
        ),
    ],
)
def test_check_version_red_per_file(ctx: Ctx, rel: str, old: str, new: str) -> None:
    f = ctx.repo / rel
    assert old in f.read_text()
    f.write_text(f.read_text().replace(old, new))
    r = ctx.run("--check-version")
    fails(r, f"version_mismatch:{rel}")
    assert r.stderr.count("version_mismatch:") == 1  # only the file that drifted


def test_bump_only_writes_five_files_and_builds_nothing(ctx: Ctx) -> None:
    r = ctx.run("--bump-only", "minor")
    assert r.returncode == 0, r.stderr
    assert ctx.version() == "0.2.0"
    assert ctx.run("--check-version").returncode == 0
    for rel in (
        "package.json",
        "package-lock.json",
        "src-tauri/Cargo.toml",
        "src-tauri/Cargo.lock",
    ):
        assert "0.2.0" in (ctx.repo / "apps/cowork" / rel).read_text()
    assert ctx.log() == ""  # no npm, no npx, no key, no network


@pytest.mark.parametrize("arg", ["0.1.22", "0.1.3", "banana"])
def test_bump_only_refuses_non_increase(ctx: Ctx, arg: str) -> None:
    r = ctx.run("--bump-only", arg)
    assert r.returncode != 0 and ctx.version() == "0.1.22"


# ── R-4: --build-only (stage 3) ──────────────────────────────────────────────


def test_build_only_refuses_a_channel_key_before_doing_anything(ctx: Ctx) -> None:
    fails(
        ctx.run(
            "--channel",
            "ci",
            "--build-only",
            "--out-dir",
            str(ctx.out),
            TAURI_SIGNING_PRIVATE_KEY="KEY:X",
        ),
        "channel_key_in_build_job",
    )
    assert ctx.log() == "" and not ctx.out.exists()


def test_the_ci_build_carries_the_channel_app_name(ctx: Ctx) -> None:
    # Red if the ci .app is not built + found as "RAI Cowork CI" (release-channels/ci.json product_name, #2748).
    assert ctx.build().name == "rai-cowork-0.1.22-aarch64.app.tar.gz"
    assert "build product_name=RAI Cowork CI" in ctx.log_path.read_text()


def test_build_only_output_and_manifest(ctx: Ctx) -> None:
    art = ctx.build()
    out = art.parent
    assert sorted(p.name for p in out.iterdir()) == [
        "rai-cowork-0.1.22-aarch64.app.tar.gz",
        "rai-cowork-0.1.22-aarch64.app.tar.gz.manifest.json",
        "rai-cowork-0.1.22-aarch64.dmg",
    ]  # the throwaway .sig is NOT shipped
    m = json.loads((out / (art.name + ".manifest.json")).read_text())
    assert m == {
        "artifact": art.name,
        "version": "0.1.22",
        "channel": "ci",
        "target": PLAT,
        "sha256": hashlib.sha256(art.read_bytes()).hexdigest(),
        "commit": ctx.git("rev-parse", "HEAD"),
        "apple_signature": {"status": "developer-id"},
        "installer": {
            "name": "rai-cowork-0.1.22-aarch64.dmg",
            "sha256": hashlib.sha256(b"dmg-0.1.22").hexdigest(),
        },
    }
    log = ctx.log()
    assert log.count("npm ci") == 3 and "@ ui-v2" in log and "@ cowork-extension" in log
    assert "key_is_throwaway=True pubkey_is_throwaway=True channel=ci" in log and "sign key" not in log
    assert not list((ctx.tmp / "tmp").glob("cowork-release.*"))  # the throwaway key dir is gone


@pytest.mark.parametrize(
    "env,code",
    [
        ({"STUB_NODE": "v22.1.0"}, "toolchain_node"),
        ({"STUB_RUSTC": "1.80.0"}, "toolchain_rust"),
        ({"STUB_NO_XCODE": "1"}, "toolchain_xcode"),
        ({"STUB_BUILD_FAIL": "1"}, "tauri_build_failed"),
    ],
)
def test_build_only_named_failures(ctx: Ctx, env: dict, code: str) -> None:
    r = ctx.run("--channel", "ci", "--build-only", "--out-dir", str(ctx.out), **env)
    fails(r, code)
    assert not ctx.out.exists() or not list(ctx.out.iterdir())


def test_build_only_refuses_an_inconsistent_tree_before_building(ctx: Ctx) -> None:
    f = ctx.repo / "apps/cowork/src-tauri/Cargo.lock"
    f.write_text(f.read_text().replace("0.1.22", "0.1.4"))
    fails(
        ctx.run("--channel", "ci", "--build-only", "--out-dir", str(ctx.out)),
        "version_mismatch:apps/cowork/src-tauri/Cargo.lock",
    )
    assert "build" not in ctx.log()


@pytest.mark.parametrize("env,status", [({"STUB_CODESIGN": "adhoc"}, "adhoc"), ({"STUB_NOTARIZED": "1"}, "notarized")])
def test_build_only_reports_what_codesign_says(ctx: Ctx, env: dict, status: str) -> None:
    art = ctx.build(**env)
    assert json.loads((art.parent / (art.name + ".manifest.json")).read_text())["apple_signature"]["status"] == status


# ── R-3/R-4/R-6: --macos-artifact (stage 4) ──────────────────────────────────


def test_publish_happy_path_stages_everything_and_verifies_independently(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
    art = ctx.build()
    r = ctx.publish(art)
    assert r.returncode == 0, r.stderr
    d = f"updates/{PLAT}"
    assert ctx.staged() == [
        f"{d}/latest.json",
        f"{d}/releases/0.1.22.json",
        "updates/rai-cowork-0.1.22-aarch64.app.tar.gz",
        "updates/rai-cowork-0.1.22-aarch64.dmg",
    ]
    latest = json.loads((ctx.out / d / "latest.json").read_text())
    assert latest["commit"] == ctx.git("rev-parse", "HEAD") and latest["version"] == "0.1.22"
    e = latest["platforms"][PLAT]
    assert e["url"] == f"{HOST}/{OLD_BASE}/rai-cowork-0.1.22-aarch64.app.tar.gz"
    assert e["download_url"].endswith(".dmg") and e["sha256"] == hashlib.sha256(b"dmg-0.1.22").hexdigest()
    assert (ctx.out / d / "releases/0.1.22.json").read_bytes() == (ctx.out / d / "latest.json").read_bytes()
    assert "sign key=BBB484C143DB1610 version=0.1.22" in ctx.log() and "minisign" in ctx.log()
    assert not list((ctx.tmp / "tmp").glob("cowork-release.*"))


def test_gate_runs_before_any_key_is_used(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
    art = ctx.build()
    shutil.rmtree(ctx.feed / OLD_BASE / PLAT)  # feed_latest_missing
    fails(ctx.publish(art), "feed_latest_missing")
    ctx.put_feed(OLD_BASE, "0.1.22", OLD_ID)  # same version
    fails(ctx.publish(art), "version_already_published", rc=3)
    ctx.put_feed(OLD_BASE, "0.2.0", OLD_ID)  # tree is older
    fails(ctx.publish(art), "version_regression")
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID, record=False)
    (ctx.feed / OLD_BASE / PLAT / "releases").mkdir()
    (ctx.feed / OLD_BASE / PLAT / "releases/0.1.22.json").write_text("{}")
    fails(ctx.publish(art), "version_already_published", rc=3)
    shutil.rmtree(ctx.feed / OLD_BASE / PLAT / "releases")
    ctx.put_feed(OLD_BASE, "0.1.21", WRONG_ID)  # machines on this feed trust another key
    fails(ctx.publish(art), "bridge_required")
    assert "sign key" not in ctx.log() and "minisign" not in ctx.log() and ctx.staged() == []


@pytest.mark.parametrize(
    "name,code",
    [
        ("sha", "artifact_sha256_mismatch"),
        ("nomanifest", "artifact_manifest_missing"),
        ("badjson", "artifact_manifest_invalid"),
        ("channel", "artifact_channel_mismatch"),
        ("version", "artifact_version_mismatch"),
        ("commit", "artifact_commit_mismatch"),
        ("adhoc", "apple_signature_required"),
        ("development", "apple_signature_required"),
        ("installer", "artifact_sha256_mismatch"),
    ],
)
def test_manifest_gates(ctx: Ctx, name: str, code: str) -> None:
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
    art = ctx.build()
    mf = art.parent / (art.name + ".manifest.json")
    m = json.loads(mf.read_text())
    if name == "sha":
        art.write_bytes(art.read_bytes() + b"x")
    elif name == "nomanifest":
        mf.unlink()
    elif name == "badjson":
        mf.write_text("{not json")
    elif name == "installer":
        (art.parent / m["installer"]["name"]).write_bytes(b"other")
    else:
        m_key = {
            "channel": ("channel", "uat"),
            "version": ("version", "0.1.99"),
            "commit": ("commit", "0" * 40),
        }
        if name in m_key:
            m[m_key[name][0]] = m_key[name][1]
        else:
            m["apple_signature"]["status"] = name
        mf.write_text(json.dumps(m))
    fails(ctx.publish(art), code)
    assert "sign key" not in ctx.log() and ctx.staged() == []


def test_key_of_another_channel_is_refused_before_staging(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
    fails(ctx.publish(ctx.build(), key=WRONG_ID), "updater_key_mismatch")
    assert ctx.staged() == []


def test_tampered_signature_fails_the_independent_check(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
    fails(ctx.publish(ctx.build(), STUB_CORRUPT_SIG="1"), "signature_verify_failed")
    assert "minisign" in ctx.log() and ctx.staged() == []


def test_missing_key_is_named(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
    r = ctx.run("--channel", "ci", "--macos-artifact", str(ctx.build()), "--out-dir", str(ctx.out))
    fails(r, "TAURI_SIGNING_PRIVATE_KEY must be provided")


def test_verify_only_reads_no_key_and_signs_nothing(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
    r = ctx.run(
        "--channel",
        "ci",
        "--macos-artifact",
        str(ctx.build()),
        "--verify-only",
        "--out-dir",
        str(ctx.out),
    )
    assert r.returncode == 0, r.stderr
    assert ctx.staged() == [
        "updates/rai-cowork-0.1.22-aarch64.app.tar.gz",
        "updates/rai-cowork-0.1.22-aarch64.dmg",
    ]
    assert "sign key" not in ctx.log() and "minisign" not in ctx.log()


def test_verify_only_still_runs_the_gate_and_manifest_checks(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.22", OLD_ID)
    r = ctx.run(
        "--channel",
        "ci",
        "--macos-artifact",
        str(ctx.build()),
        "--verify-only",
        "--out-dir",
        str(ctx.out),
    )
    fails(r, "version_already_published", rc=3)


def test_placeholder_channel_and_local_stop_with_a_name(ctx: Ctx) -> None:
    art = ctx.build()
    fails(
        ctx.run("--channel", "uat", "--macos-artifact", str(art), "--out-dir", str(ctx.out)),
        "release_channel_placeholder",
    )
    fails(
        ctx.run("--channel", "local", "--macos-artifact", str(art), "--out-dir", str(ctx.out)),
        "release_channel_invalid",
    )


def test_version_gate_mode_reads_no_secret(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
    assert ctx.run("--channel", "ci", "--version-gate").returncode == 0
    ctx.put_feed(OLD_BASE, "0.1.22", OLD_ID)
    fails(ctx.run("--channel", "ci", "--version-gate"), "version_already_published", rc=3)
    assert "npx" not in ctx.log() and "vault" not in ctx.log() and "aws" not in ctx.log()


# ── spec §7: prefix follows the feed base ────────────────────────────────────


def test_prefix_is_derived_from_the_feed_base(ctx: Ctx) -> None:
    assert ctx.run("--channel", "ci", "--print-feed-prefix").stdout.strip() == "updates"
    ctx.channel(OLD_ID, "feeds/ci-v2/cowork/updates".removesuffix("/cowork/updates") + "/cowork/updates")
    ctx.commit("new feed")
    assert ctx.run("--channel", "ci", "--print-feed-prefix").stdout.strip() == "feeds/ci-v2/updates"
    ctx.put_feed(NEW_BASE, "0.1.21", OLD_ID)
    r = ctx.publish(ctx.build())
    assert r.returncode == 0, r.stderr
    assert f"feeds/ci-v2/updates/{PLAT}/latest.json" in ctx.staged()
    assert json.loads((ctx.out / f"feeds/ci-v2/updates/{PLAT}/latest.json").read_text())["platforms"][PLAT]["url"].startswith(
        f"{HOST}/{NEW_BASE}/"
    )


def test_endpoint_without_the_fixed_suffix_is_invalid(ctx: Ctx) -> None:
    p = ctx.repo / "apps/cowork/release-channels/ci.json"
    p.write_text(p.read_text().replace("/cowork/updates/", "/other/"))
    fails(ctx.run("--channel", "ci", "--print-feed-prefix"), "release_channel_invalid")


# ── R-14: bridge ─────────────────────────────────────────────────────────────


class Bridge:
    """0.1.21 on the old feed (key OLD); HEAD = 0.2.0 with key NEW and a new feed base."""

    def __init__(self, ctx: Ctx) -> None:
        self.ctx = ctx
        ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
        ctx.set_version("0.1.21")
        self.old = ctx.commit("release 0.1.21")
        ctx.channel(NEW_ID, NEW_BASE)
        assert ctx.run("--bump-only", "0.2.0").returncode == 0
        ctx.commit("rotate the ci key")
        self.art = ctx.build()

    def go(self, *extra: str, frm: str | None = None, prev: str | None = OLD_ID, **env: str) -> subprocess.CompletedProcess:
        e = {"COWORK_PREV_TAURI_SIGNING_PRIVATE_KEY": f"KEY:{prev}"} if prev else {}
        return self.ctx.publish(
            self.art,
            "--bridge-from",
            self.old if frm is None else frm,
            *extra,
            key=NEW_ID,
            **e,
            **env,
        )


def test_bridge_signs_the_same_bytes_twice_and_stages_both_feeds(ctx: Ctx) -> None:
    b = Bridge(ctx)
    r = b.go()
    assert r.returncode == 0, r.stderr
    old_l = json.loads((ctx.out / f"updates/{PLAT}/latest.json").read_text())["platforms"][PLAT]
    new_l = json.loads((ctx.out / f"feeds/ci-v2/updates/{PLAT}/latest.json").read_text())["platforms"][PLAT]
    assert base64_line2(old_l["signature"]) == OLD_ID and base64_line2(new_l["signature"]) == NEW_ID
    assert old_l["url"].startswith(f"{HOST}/{OLD_BASE}/") and new_l["url"].startswith(f"{HOST}/{NEW_BASE}/")
    assert (ctx.out / f"feeds/ci-v2/updates/{PLAT}/releases/0.2.0.json").is_file() and (
        ctx.out / f"updates/{PLAT}/releases/0.2.0.json"
    ).is_file()
    assert ctx.log().index("sign key=BBB484C143DB1610") < ctx.log().index("sign key=1122334455667788")


def base64_line2(sig: str) -> str:
    import base64

    return base64.b64decode(base64.b64decode(sig).decode().splitlines()[1])[2:10][::-1].hex().upper()


def test_bridge_signed_with_the_new_key_is_a_forgery(ctx: Ctx) -> None:
    b = Bridge(ctx)
    fails(b.go(prev=NEW_ID), "bridge_previous_key_mismatch")
    assert ctx.staged() == []  # nothing reached the (old) feed


def test_bridge_previous_key_must_be_provided(ctx: Ctx) -> None:
    fails(Bridge(ctx).go(prev=None), "bridge_previous_key_missing")


def test_bridge_gates(ctx: Ctx) -> None:
    b = Bridge(ctx)
    fails(b.go(frm=""), "bridge_from_missing")
    fails(b.go(frm="not-a-commit"), "bridge_from_invalid")
    fails(b.go(frm=ctx.git("rev-parse", "HEAD")), "bridge_key_unchanged")
    ctx.put_feed(OLD_BASE, "0.1.20", OLD_ID)  # the old feed is not at the commit's release
    fails(b.go(), "bridge_target_not_old_feed")
    shutil.rmtree(ctx.feed / OLD_BASE / PLAT)
    fails(b.go(), "bridge_target_not_old_feed")
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
    ctx.put_feed(NEW_BASE, "0.2.0", NEW_ID)  # the new feed is already seeded
    fails(b.go(), "bridge_already_done")
    shutil.rmtree(ctx.feed / NEW_BASE)
    ctx.put_feed(OLD_BASE, "0.2.0", OLD_ID)  # run twice: the old feed has the bridge
    fails(b.go(), "bridge_already_done")
    assert "sign key" not in ctx.log() and ctx.staged() == []


def test_bridge_refuses_one_feed_for_two_keys(ctx: Ctx) -> None:
    b = Bridge(ctx)
    ctx.channel(NEW_ID, OLD_BASE)  # same endpoint => same prefix
    ctx.commit("same feed")
    fails(
        ctx.run("--channel", "ci", "--version-gate", "--bridge-from", b.old),
        "bridge_target_not_old_feed",
    )


def test_first_release_of_an_empty_feed_needs_the_explicit_switch(ctx: Ctx) -> None:
    ctx.channel(NEW_ID, OLD_BASE)
    ctx.commit("empty feed")
    fails(ctx.run("--channel", "ci", "--version-gate"), "feed_latest_missing")
    r = ctx.run("--channel", "ci", "--version-gate", COWORK_FIRST_RELEASE="1")
    assert r.returncode == 0, r.stderr + r.stdout
    assert "first release of this feed" in r.stdout and "first_release" in r.stderr


def test_the_switch_does_not_hide_a_feed_that_exists(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.22", OLD_ID)  # same version as the tree
    fails(ctx.run("--channel", "ci", "--version-gate", COWORK_FIRST_RELEASE="1"), "version_already_published", rc=3)


def test_after_the_bridge_an_unseeded_feed_is_not_publishable(ctx: Ctx) -> None:
    Bridge(ctx)
    r = ctx.run("--channel", "ci", "--version-gate")
    fails(r, "feed_latest_missing")  # the first release of a feed is the bridge


# ── --verify-feed (smoke) ────────────────────────────────────────────────────


def smoke(ctx: Ctx, *a: str, **env: str) -> subprocess.CompletedProcess:
    return ctx.run("--channel", "ci", "--verify-feed", "0.1.22", *a, **env)


def test_smoke_green_and_red_per_check(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.22", OLD_ID, dmg=True)
    assert smoke(ctx).returncode == 0
    fails(ctx.run("--channel", "ci", "--verify-feed", "0.1.23"), "feed_smoke_failed:latest")
    fails(smoke(ctx, STUB_CTYPE="text/html"), "feed_smoke_failed:latest")
    fails(smoke(ctx, STUB_PUT="200"), "feed_smoke_failed:readonly")
    (ctx.feed / OLD_BASE / "rai-cowork-0.1.22-aarch64.app.tar.gz").unlink()
    fails(smoke(ctx), "feed_smoke_failed:artifact")
    ctx.put_feed(OLD_BASE, "0.1.22", OLD_ID, dmg=True)
    (ctx.feed / OLD_BASE / "rai-cowork-0.1.22-aarch64.dmg").write_bytes(b"other")
    fails(smoke(ctx), "feed_smoke_failed:installer")
    ctx.put_feed(OLD_BASE, "0.1.22", WRONG_ID)  # served bytes carry a key this feed's machines do not trust
    fails(smoke(ctx), "feed_smoke_failed:signature")


def test_smoke_compares_with_what_was_staged(ctx: Ctx) -> None:
    ctx.put_feed(OLD_BASE, "0.1.21", OLD_ID)
    assert ctx.publish(ctx.build()).returncode == 0
    ctx.put_feed(OLD_BASE, "0.1.22", OLD_ID)  # a different latest.json than the staged one
    fails(smoke(ctx, "--out-dir", str(ctx.out)), "feed_smoke_failed:latest")


def test_smoke_of_a_bridge_checks_both_feeds_with_their_own_key(ctx: Ctx) -> None:
    b = Bridge(ctx)
    ctx.put_feed(NEW_BASE, "0.2.0", NEW_ID)
    ctx.put_feed(OLD_BASE, "0.2.0", OLD_ID)
    r = ctx.run("--channel", "ci", "--verify-feed", "0.2.0", "--bridge-from", b.old)
    assert r.returncode == 0, r.stderr
    ctx.put_feed(OLD_BASE, "0.2.0", NEW_ID)  # old feed signed with the new key: the forgery, caught at smoke
    fails(
        ctx.run("--channel", "ci", "--verify-feed", "0.2.0", "--bridge-from", b.old),
        "feed_smoke_failed:signature",
    )


# ── Windows: behaviour unchanged by the shared key-id function ───────────────


def _windows(ctx: Ctx) -> Path:
    exe = ctx.tmp / "RAI Cowork_0.1.22_x64-setup.exe"
    b = bytearray(0x400)
    b[0:2] = b"MZ"
    struct.pack_into("<I", b, 0x3C, 0x80)
    b[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", b, 0x80 + 24, 0x20B)
    exe.write_bytes(bytes(b))
    Path(str(exe) + ".manifest.json").write_text(
        json.dumps(
            {
                "artifact": exe.name,
                "target": "windows-x86_64",
                "channel": "ci",
                "version": "0.1.22",
                "sha256": hashlib.sha256(bytes(b)).hexdigest(),
                "authenticode": {"status": "NotSigned"},
            }
        )
    )
    return exe


def test_windows_path_unchanged(ctx: Ctx) -> None:
    exe = _windows(ctx)
    args = [
        "--channel",
        "ci",
        "--windows-artifact",
        str(exe),
        "--dry-run",
        "--out-dir",
        str(ctx.out),
    ]
    r = ctx.run(*args, TAURI_SIGNING_PRIVATE_KEY=f"KEY:{WRONG_ID}")
    fails(r, f"updater_key_mismatch: {exe}.sig was not made with the ci channel key")
    assert ctx.staged() == []
    r = ctx.run(*args, TAURI_SIGNING_PRIVATE_KEY=f"KEY:{OLD_ID}")
    assert r.returncode == 0, r.stderr
    assert ctx.staged() == [
        "updates/windows-x86_64/latest.json",
        "updates/windows-x86_64/rai-cowork-0.1.22-x64-setup.exe",
    ]
    latest = json.loads((ctx.out / "updates/windows-x86_64/latest.json").read_text())
    assert "commit" not in latest and set(latest) == {"version", "notes", "pub_date", "platforms"}


def test_local_publish_still_refused_and_modes_do_not_combine(ctx: Ctx) -> None:
    fails(ctx.run(), "channel local publishes to the removed kind cluster")
    fails(ctx.run("--check-version", "--build-only"), "use one mode at a time")
    fails(ctx.run("--verify-only"), "--verify-only belongs to --macos-artifact")
    fails(ctx.run("--bridge-from", "x"), "--bridge-from belongs to")


def test_no_wrong_comments_left() -> None:
    assert not re.search(r"refuses a .* key that does not match", SCRIPT.read_text())
