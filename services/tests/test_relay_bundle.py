"""prod-data-relay R-5 — the relay bundle: checksums, layout, importer self-containment,
passphrase handling of gpg. Pure: gpg / pip / crane are fakes, nothing leaves the machine.
"""
from __future__ import annotations

import ast
import importlib
import json
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "scripts" / "data"
sys.path.insert(0, str(DATA))

rb = importlib.import_module("_relay_bundle")
rr = importlib.import_module("_relay_refs")

COPY_BYTES = b"PGCOPY\n\xff\r\n\x00fake-binary-copy-stream"


def make_bundle(tmp_path: Path, *, tables=None, ledger="dev-abc123", only=None,
                refs=None) -> Path:
    """An extracted bundle as relay_export writes it (db part only, no wheels); ``refs``
    = the ``db.refs`` block of an export run with ``--source-bucket-env``."""
    root = rb.private_dir(tmp_path / "agentos-relay-20261118T100000")
    tables = tables or [("public.parent", [["id", "bigint"], ["name", "text"]], 3),
                        ("public.child", [["id", "integer"], ["parent_id", "bigint"]], 2)]
    entries = []
    for i, (name, cols, rows) in enumerate(tables, 1):
        rel = f"db/{i:04d}.copy"
        with rb.open_private(root / rel) as fh:
            fh.write(COPY_BYTES + name.encode())
        entries.append({"table": name, "file": rel, "columns": cols, "rows": rows,
                        "bytes": len(COPY_BYTES), "sha256": rb.sha256_file(root / rel),
                        "format": "binary"})
    manifest = {"format": rb.FORMAT, "created_at": "2026-11-18T10:00:00+0700", "parts": ["db"],
                "source": {"context": "eks-agentos-dev", "cluster": "han1a-nonprod-agentos-eks",
                           "git_sha": "0" * 40},
                "db": {"tables": entries, "only": only, "excluded": {},
                       "sequences": [{"sequence": "public.parent_id_seq", "next": 500}],
                       "pg_major": 17, "ledger_version": ledger}}
    if refs is not None:
        manifest["db"]["refs"] = refs
    rb.copy_importer(root, DATA)
    rb.write_manifest(root, manifest)
    rb.write_sums(root)
    return root


# ── checksums ────────────────────────────────────────────────────────────────

def test_intact_bundle_verifies_and_files_are_private(tmp_path):
    root = make_bundle(tmp_path)
    assert rb.verify(root)["db"]["ledger_version"] == "dev-abc123"
    rb.secure_tree(root)
    for path in [root, *root.rglob("*")]:
        mode = stat.S_IMODE(path.stat().st_mode)
        assert mode == (0o700 if path.is_dir() else 0o600), path
    listed = (root / rb.SUMS).read_text().splitlines()
    assert any(line.endswith("  manifest.json") for line in listed)
    assert any(line.endswith("  importer/relay_import.py") for line in listed)


@pytest.mark.parametrize("tamper", ["flip", "truncate", "delete", "extra", "manifest",
                                    "sums-line"])
def test_tampered_bundle_is_refused(tmp_path, tamper):
    root = make_bundle(tmp_path)
    data = root / "db" / "0001.copy"
    if tamper == "flip":
        data.write_bytes(data.read_bytes()[:-1] + b"X")
    elif tamper == "truncate":
        data.write_bytes(b"")
    elif tamper == "delete":
        data.unlink()
    elif tamper == "extra":
        (root / "db" / "9999.copy").write_bytes(b"smuggled")
    elif tamper == "manifest":
        m = json.loads((root / rb.MANIFEST).read_text())
        m["db"]["tables"][0]["rows"] = 999
        (root / rb.MANIFEST).write_text(json.dumps(m))
    else:
        sums = root / rb.SUMS
        sums.write_text(sums.read_text() + f"{'0' * 64}  ../etc/passwd\n")
    with pytest.raises(rb.BundleError, match="integrity check failed — nothing written"):
        rb.verify(root)


def test_pycache_written_while_the_importer_runs_is_ignored(tmp_path):
    root = make_bundle(tmp_path)
    (root / "importer" / "__pycache__").mkdir()
    (root / "importer" / "__pycache__" / "x.pyc").write_bytes(b"\0")
    assert rb.sum_problems(root) == []


def test_symlink_in_bundle_is_refused(tmp_path):
    root = make_bundle(tmp_path)
    (root / "db" / "link").symlink_to("/etc/hosts")
    with pytest.raises(rb.BundleError, match="symlink"):
        rb.verify(root)


def test_not_a_bundle(tmp_path):
    with pytest.raises(rb.BundleError, match="SHA256SUMS missing"):
        rb.verify(tmp_path)


# ── importer self-containment ────────────────────────────────────────────────

ALLOWED_THIRD_PARTY = {"psycopg", "boto3", "botocore"}


def _top_imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_importer_imports_only_stdlib_wheels_and_bundled_modules():
    bundled = {Path(f).stem for f in rb.IMPORTER_FILES}
    for name in rb.IMPORTER_FILES:
        extra = _top_imports(DATA / name) - set(sys.stdlib_module_names) - bundled \
            - ALLOWED_THIRD_PARTY - {"__future__"}
        assert extra == set(), f"{name} imports {extra} — not in the bundle"
        assert "services" not in _top_imports(DATA / name)


def test_wheels_are_pinned_linux_cp312_binaries(tmp_path):
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw))
        dest = Path(cmd[cmd.index("--dest") + 1])
        (dest / "psycopg_binary-3.3.6-cp312-cp312-manylinux_2_17_x86_64.whl").write_bytes(b"w")
        return SimpleNamespace(returncode=0, stderr="")
    assert rb.download_wheels(tmp_path, run=run) == 1
    cmd = calls[0][0]
    assert cmd[1:4] == ["-m", "pip", "download"] and "--only-binary=:all:" in cmd
    assert cmd[cmd.index("--python-version") + 1] == "3.12"
    assert "manylinux2014_x86_64" in cmd
    reqs = [c for c in cmd if "==" in c]
    assert {r.split("==")[0] for r in reqs} == {"psycopg[binary]", "boto3"}
    assert (tmp_path / "wheels" / "requirements.txt").read_text().splitlines() == reqs


def test_wheel_download_failure_is_loud(tmp_path):
    def run(cmd, **kw):
        return SimpleNamespace(returncode=1, stderr="ERROR: No matching distribution\n")
    with pytest.raises(rb.BundleError, match="No matching distribution"):
        rb.download_wheels(tmp_path, run=run)


# ── passphrase + gpg ─────────────────────────────────────────────────────────

PASS = "correct horse battery staple 42"


class FakeGpg:
    """Records argv/env, reads the passphrase fd at spawn time, collects the tar."""

    last = None

    def __init__(self, cmd, stdin=None, pass_fds=(), env=None, umask=None):
        FakeGpg.last = self
        self.cmd, self.env, self.umask, self.returncode = cmd, env or {}, umask, None
        fd = int(cmd[cmd.index("--passphrase-fd") + 1])
        assert fd in pass_fds
        self.fd_data = os.read(fd, 4096)
        self.out = Path(cmd[cmd.index("--output") + 1])
        self.stdin = open(self.out.with_suffix(".tar"), "wb")  # noqa: SIM115

    def wait(self):
        self.stdin.close()
        self.out.write_bytes(b"encrypted:" + self.out.with_suffix(".tar").read_bytes()[:16])
        self.returncode = 0
        return 0

    def kill(self):
        pass


def test_passphrase_reaches_gpg_only_through_the_pipe(tmp_path, monkeypatch):
    monkeypatch.setenv("SOME_VAR", "kept")
    root = make_bundle(tmp_path)
    out = tmp_path / "b.tar.gpg"
    digest = rb.encrypt(root, out, PASS, popen=FakeGpg)
    gpg = FakeGpg.last
    assert gpg.fd_data == PASS.encode() + b"\n"
    assert all(PASS not in arg for arg in gpg.cmd)
    assert all(PASS not in str(v) for v in gpg.env.values())
    assert gpg.env.get("SOME_VAR") == "kept"
    for flag in ("--batch", "--symmetric", "--no-symkey-cache"):
        assert flag in gpg.cmd
    assert gpg.cmd[gpg.cmd.index("--pinentry-mode") + 1] == "loopback"
    assert gpg.cmd[gpg.cmd.index("--cipher-algo") + 1] == "AES256"
    assert gpg.umask == 0o077
    assert stat.S_IMODE(out.stat().st_mode) == 0o600 and digest == rb.sha256_file(out)


def test_gpg_failure_leaves_no_claimed_bundle(tmp_path):
    class Failing(FakeGpg):
        def wait(self):
            self.stdin.close()
            self.returncode = 2
            return 2
    with pytest.raises(rb.BundleError, match="gpg exited 2"):
        rb.encrypt(make_bundle(tmp_path), tmp_path / "b.tar.gpg", PASS, popen=Failing)


def test_passphrase_rules():
    answers = iter([PASS, PASS])
    assert rb.read_passphrase(confirm=True, ask=lambda _: next(answers)) == PASS
    with pytest.raises(rb.BundleError, match="shorter"):
        rb.read_passphrase(confirm=False, ask=lambda _: "short")
    answers = iter([PASS, PASS + "x"])
    with pytest.raises(rb.BundleError, match="differ"):
        rb.read_passphrase(confirm=True, ask=lambda _: next(answers))


# ── object-store refs (prod-devops-alignment R-4) ────────────────────────────

def test_bucket_names_and_ref_prefixes():
    assert rr.check_bucket("agentos-prod", "x") == "agentos-prod"
    for bad in ("", "ab", "Prod-b", "a_b", "-ab", "ab-", "a/b", "a'b", None):
        with pytest.raises(rb.BundleError, match="not a valid bucket name"):
            rr.check_bucket(bad, "--target-bucket")
    assert rr.ref_prefixes("agentos-ci") == ("minio://agentos-ci/", "s3://agentos-ci/")


def test_bundle_bucket_comes_from_objects_or_ref_counts_and_must_agree():
    assert rr.bundle_bucket({}) is None
    assert rr.bundle_bucket({"objects": {"bucket": "agentos-ci"}}) == "agentos-ci"
    assert rr.bundle_bucket({"db": {"refs": {"bucket": "agentos-ci"}}}) == "agentos-ci"
    assert rr.bundle_bucket({"objects": {"bucket": "agentos-ci"},
                             "db": {"refs": {"bucket": "agentos-ci"}}}) == "agentos-ci"
    with pytest.raises(rb.BundleError, match="two source buckets: agentos-ci, other-b"):
        rr.bundle_bucket({"objects": {"bucket": "agentos-ci"},
                          "db": {"refs": {"bucket": "other-b"}}})
