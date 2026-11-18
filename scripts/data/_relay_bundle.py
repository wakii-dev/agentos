"""The relay bundle (spec prod-data-relay R-5): layout, manifest, checksums, encryption.

A bundle is a directory, then ONE file ``agentos-relay-<ts>.tar.gpg``::

    agentos-relay-<ts>/
      manifest.json       what is inside: tables (columns+types, rows, bytes, sha256,
                          format), sequences, PG major, migration ledger version,
                          objects (key, size, sha256), images (name, tag, digest), …
      SHA256SUMS          sha256 of every other file (``sha256sum -c`` format)
      db/NNNN.copy        one COPY stream per table
      objects/<sha256>    one file per distinct object body
      images/<name>/      one OCI image layout per image (index kept)
      importer/           relay_import.py + the modules it imports (no ``services.*``)
      wheels/             psycopg[binary] + boto3 for linux x86_64 / CPython 3.12

Files are written 0600, directories 0700. The tar is streamed into
``gpg --symmetric --cipher-algo AES256``; the passphrase is typed by the operator
(``getpass``) and reaches gpg through an anonymous pipe (``--passphrase-fd``) — never
argv, never the environment, never a log. ``--no-symkey-cache`` keeps it out of the
gpg-agent cache.

Images (R-4/R-8), crane by digest, never rebuilt: export resolves each image to its
digest (an upstream pin must match) and ``crane pull --format oci <repo>@<digest>`` WITHOUT
``--platform`` — crane keeps the whole index in the layout (Context7
/google/go-containerregistry, pull.go: ``format == "oci" && IsIndex() && Platform == nil``).
Import: target tag at the manifest digest ⇒ skip; at another digest ⇒ FAIL (IMMUTABLE);
absent ⇒ ``crane push images/<name>/ <prefix>/<name>:<tag>`` and the digest read back must
equal the manifest digest. ECR login: ``aws ecr get-login-password | crane auth login
--password-stdin`` into a throwaway 0700 ``DOCKER_CONFIG`` (the approach of the removed
promote-images.sh); the token only flows through a pipe between the two tools.

Stdlib only: this module runs inside the extracted bundle on the prod jump too.
"""
from __future__ import annotations

import getpass as _getpass
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path, PurePosixPath

import mirror_config as mcfg

FORMAT = 1
MANIFEST, SUMS = "manifest.json", "SHA256SUMS"
DB_DIR, OBJECTS_DIR, IMAGES_DIR = "db", "objects", "images"
IMPORTER_DIR, WHEELS_DIR = "importer", "wheels"
#: The importer and every module it imports (all stdlib + psycopg + boto3 + these).
IMPORTER_FILES = ("relay_import.py", "_relay_bundle.py", "_relay_refs.py",
                  "_relay_transform.py", "_relay_phase.py", "_relay_objects.py",
                  "_mirror_copy.py", "_mirror_catalog.py",
                  "_mirror_guard.py", "mirror_config.py")
#: Runtime deps of the importer, pinned to the versions of THIS interpreter (the ones
#: the export just ran with) — ``services/requirements.txt`` pins the floor.
WHEEL_PACKAGES = (("psycopg[binary]", "psycopg"), ("boto3", "boto3"))
WHEEL_PLATFORMS = ("manylinux2014_x86_64", "manylinux_2_17_x86_64", "manylinux_2_28_x86_64")
WHEEL_PYTHON = "3.12"
MIN_PASSPHRASE = 16
CHUNK = 1024 * 1024
#: Files Python itself may add while the importer runs from the bundle.
_IGNORED_PARTS = frozenset({"__pycache__"})


class BundleError(RuntimeError):
    """The bundle is incomplete, tampered with or could not be built (fail loud)."""


# ── private files ────────────────────────────────────────────────────────────

def private_dir(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def open_private(path: Path):
    """A new/truncated binary file only the owner can read (0600 from creation)."""
    private_dir(path.parent)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    return os.fdopen(fd, "wb")


class HashingWriter:
    """``write`` sink: sha256 + byte count, forwarded to ``inner`` when given."""

    def __init__(self, inner=None) -> None:
        self.sha, self.size, self._inner = hashlib.sha256(), 0, inner

    def write(self, data) -> int:
        self.sha.update(data)
        self.size += len(data)
        return self._inner.write(data) if self._inner is not None else len(data)

    @property
    def hexdigest(self) -> str:
        return self.sha.hexdigest()


def sha256_file(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            sha.update(chunk)
    return sha.hexdigest()


def read_chunks(path: Path):
    with path.open("rb") as fh:
        yield from iter(lambda: fh.read(CHUNK), b"")


def secure_tree(root: Path) -> None:
    """Every directory 0700, every file 0600 (crane / pip create with the umask)."""
    root.chmod(0o700)
    for path in root.rglob("*"):
        if not path.is_symlink():
            path.chmod(0o700 if path.is_dir() else 0o600)


# ── manifest + checksums ─────────────────────────────────────────────────────

def write_manifest(root: Path, manifest: dict) -> None:
    with open_private(root / MANIFEST) as fh:
        fh.write(json.dumps(manifest, indent=1, sort_keys=True).encode("utf-8"))


def load_manifest(root: Path) -> dict:
    try:
        manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BundleError(f"{MANIFEST} unreadable ({type(exc).__name__})") from None
    if manifest.get("format") != FORMAT:
        raise BundleError(f"bundle format {manifest.get('format')!r}, this importer reads "
                          f"{FORMAT}")
    return manifest


def _files(root: Path) -> list[str]:
    out = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if path.is_symlink():
            raise BundleError(f"symlink in bundle: {rel.as_posix()}")
        if path.is_file() and rel.as_posix() != SUMS and not (_IGNORED_PARTS & set(rel.parts)):
            out.append(rel.as_posix())
    return out


def write_sums(root: Path) -> int:
    lines = [f"{sha256_file(root / rel)}  {rel}\n" for rel in _files(root)]
    with open_private(root / SUMS) as fh:
        fh.write("".join(lines).encode("utf-8"))
    return len(lines)


def _safe_rel(rel: str) -> bool:
    parts = PurePosixPath(rel).parts
    return bool(parts) and not rel.startswith("/") and ".." not in parts and "\\" not in rel


def bundle_path(root: Path, rel: str) -> Path:
    """``root / rel`` for a path the MANIFEST names — refused unless relative and inside
    the bundle (no absolute path, no ``..``, no backslash)."""
    if not isinstance(rel, str) or not _safe_rel(rel):
        raise BundleError(f"manifest path {rel!r} is not inside the bundle — refusing")
    return root / rel


def manifest_paths(manifest: dict) -> list[str]:
    """Every file/layout path the manifest names (tables, objects, images)."""
    return ([t["file"] for t in (manifest.get("db") or {}).get("tables", [])]
            + [it["file"] for it in (manifest.get("objects") or {}).get("items", [])]
            + [im["layout"] for im in manifest.get("images") or []])


def check_manifest_paths(root: Path, manifest: dict) -> None:
    """Raise on the first unsafe manifest path — before anything is written."""
    for rel in manifest_paths(manifest):
        bundle_path(root, rel)


def sum_problems(root: Path) -> list[str]:
    """Every checksum problem of the extracted bundle (empty list = intact)."""
    try:
        text = (root / SUMS).read_text(encoding="utf-8")
    except OSError:
        return [f"{SUMS} missing — not a relay bundle (or not extracted)"]
    listed: dict[str, str] = {}
    problems = []
    for n, line in enumerate(text.splitlines(), 1):
        digest, sep, rel = line.partition("  ")
        if not sep or len(digest) != 64 or not _safe_rel(rel):
            problems.append(f"{SUMS} line {n} malformed")
            continue
        listed[rel] = digest
    if MANIFEST not in listed:
        problems.append(f"{MANIFEST} is not covered by {SUMS}")
    for rel, digest in sorted(listed.items()):
        path = root / rel
        if not path.is_file() or path.is_symlink():
            problems.append(f"{rel}: missing")
        elif sha256_file(path) != digest:
            problems.append(f"{rel}: checksum mismatch")
    try:
        present = _files(root)
    except BundleError as exc:
        return problems + [str(exc)]
    problems += [f"{rel}: not listed in {SUMS}" for rel in present if rel not in listed]
    return problems


def verify(root: Path) -> dict:
    """Checksums first, then the manifest — raise BEFORE anything is written."""
    problems = sum_problems(root)
    if problems:
        shown = "; ".join(problems[:10]) + (f" (+{len(problems) - 10} more)"
                                             if len(problems) > 10 else "")
        raise BundleError(f"bundle integrity check failed — nothing written: {shown}")
    return load_manifest(root)


# ── importer + wheels ────────────────────────────────────────────────────────

def copy_importer(root: Path, src_dir: Path) -> None:
    dest = private_dir(root / IMPORTER_DIR)
    for name in IMPORTER_FILES:
        shutil.copyfile(src_dir / name, dest / name)


def pinned_requirements() -> list[str]:
    return [f"{req}=={metadata.version(dist)}" for req, dist in WHEEL_PACKAGES]


def wheels_command(dest: Path) -> list[str]:
    cmd = [sys.executable, "-m", "pip", "download", "--only-binary=:all:",
           "--python-version", WHEEL_PYTHON, "--implementation", "cp", "--dest", str(dest)]
    for platform in WHEEL_PLATFORMS:
        cmd += ["--platform", platform]
    return cmd + pinned_requirements()


def download_wheels(root: Path, *, run=subprocess.run) -> int:
    dest = private_dir(root / WHEELS_DIR)
    proc = run(wheels_command(dest), capture_output=True, text=True, timeout=900,
               check=False, env=mcfg.tool_env(PIP_DISABLE_PIP_VERSION_CHECK="1"))
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()[-1:] or ["?"]
        raise BundleError(f"pip download of the importer wheels failed: {tail[0]}")
    wheels = sorted(dest.glob("*.whl"))
    if not wheels:
        raise BundleError("pip download produced no wheel")
    with open_private(dest / "requirements.txt") as fh:  # pip install -r on the jump
        fh.write("".join(f"{r}\n" for r in pinned_requirements()).encode("utf-8"))
    return len(wheels)


# ── passphrase + gpg ─────────────────────────────────────────────────────────

def read_passphrase(*, confirm: bool, ask=_getpass.getpass) -> str:
    first = ask("Bundle passphrase: ")
    if len(first) < MIN_PASSPHRASE:
        raise BundleError(f"passphrase shorter than {MIN_PASSPHRASE} characters — refusing")
    if "\n" in first or "\r" in first:
        raise BundleError("passphrase contains a newline — refusing")
    if confirm and ask("Repeat the passphrase: ") != first:
        raise BundleError("the two passphrases differ — nothing was encrypted")
    return first


def passphrase_pipe(passphrase: str) -> int:
    """Read end of a pipe that holds ``passphrase`` + newline (closed write end)."""
    data = passphrase.encode("utf-8") + b"\n"
    if len(data) > 4096:
        raise BundleError("passphrase too long")
    read_fd, write_fd = os.pipe()
    try:
        os.write(write_fd, data)
    finally:
        os.close(write_fd)
    return read_fd


def gpg_encrypt_command(fd: int, out: Path) -> list[str]:
    return ["gpg", "--batch", "--yes", "--no-symkey-cache", "--pinentry-mode", "loopback",
            "--passphrase-fd", str(fd), "--symmetric", "--cipher-algo", "AES256",
            "--output", str(out)]


def encrypt(root: Path, out: Path, passphrase: str, *, popen=subprocess.Popen) -> str:
    """tar ``root`` (top dir = its name) | gpg → ``out`` (0600). Returns sha256 of ``out``."""
    secure_tree(root)
    read_fd = passphrase_pipe(passphrase)
    try:
        proc = popen(gpg_encrypt_command(read_fd, out), stdin=subprocess.PIPE,
                     pass_fds=(read_fd,), env=mcfg.tool_env(), umask=0o077)
    finally:
        os.close(read_fd)
    try:
        with tarfile.open(fileobj=proc.stdin, mode="w|") as tar:
            tar.add(root, arcname=root.name)
    except (OSError, tarfile.TarError) as exc:
        proc.kill()
        proc.wait()
        raise BundleError(f"writing the bundle into gpg failed ({type(exc).__name__})") from None
    finally:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
    if proc.wait() != 0:
        raise BundleError(f"gpg exited {proc.returncode} — no bundle written")
    out.chmod(0o600)
    return sha256_file(out)


def is_bundle_dir(path: Path) -> bool:
    return (path / MANIFEST).is_file() and (path / SUMS).is_file()


# ── images (R-4 / R-8) ───────────────────────────────────────────────────────

NAME_RE = re.compile(r"^[a-z0-9]+([._-][a-z0-9]+)*(/[a-z0-9]+([._-][a-z0-9]+)*)*$")
TAG_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")
ECR_RE = re.compile(r"^[0-9]{12}\.dkr\.ecr\.([a-z0-9-]+)\.amazonaws\.com$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
#: crane digest stderr when the tag/repo simply does not exist (anything else raises).
_ABSENT = ("MANIFEST_UNKNOWN", "NAME_UNKNOWN", "NOT_FOUND", "404")


class ImageError(RuntimeError):
    """An image cannot be resolved / pulled / pushed / verified (fail loud)."""


@dataclass(frozen=True)
class Image:
    kind: str        # "dev" (dev ECR) | "upstream"
    name: str        # repository name under the target prefix (no slash for upstream)
    tag: str
    source: str      # <repo> to read (no tag)
    pin: str = ""    # sha256:… an upstream entry must resolve to

    @property
    def source_ref(self) -> str:
        return f"{self.source}:{self.tag}"


def parse_entry(entry: str, image_tag: str, source_repo_prefix: str) -> Image:
    """One list entry (forms in ``mirror_config.DEFAULT_IMAGES``) → :class:`Image`."""
    if any(seg in ("", ".", "..") for seg in entry.split("@", 1)[0].split("/")):
        raise ImageError(f"image {entry!r}: path segments . / .. / empty are refused")
    first, pin, ref = entry.split("/", 1)[0], "", entry
    upstream = "/" in entry and ("." in first or ":" in first or first == "localhost")
    if upstream:
        if "@" in ref:
            ref, pin = ref.split("@", 1)
            if not DIGEST_RE.match(pin):
                raise ImageError(f"image {entry!r}: malformed sha256 pin")
        last = ref.rsplit("/", 1)[1]
        if ":" not in last:
            raise ImageError(f"image {entry!r}: an upstream image needs an explicit tag")
        name, tag = last.split(":", 1)
        source = ref.rsplit(":", 1)[0]
    else:
        name, tag = (ref.rsplit(":", 1) if ":" in ref.rsplit("/", 1)[-1]
                     else (ref, image_tag))
        source = f"{source_repo_prefix}/{name}"
    if not NAME_RE.match(name):
        raise ImageError(f"image {entry!r}: {name!r} is not a valid repository name")
    if not TAG_RE.match(tag or ""):
        raise ImageError(f"image {entry!r}: {tag!r} is not a valid tag")
    return Image("upstream" if upstream else "dev", name, tag, source, pin)


def ecr_region(host: str) -> str:
    m = ECR_RE.match(host)
    if not m:
        raise ImageError(f"{host!r} is not an ECR registry host")
    return m.group(1)


@contextmanager
def auth_dir():
    """A throwaway ``DOCKER_CONFIG`` (0700), removed on exit."""
    path = tempfile.mkdtemp(prefix="agentos-relay-auth.")
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def ecr_login(host: str, profile: str, docker_config: str, *, popen=subprocess.Popen) -> None:
    """``aws ecr get-login-password | crane auth login -u AWS --password-stdin <host>``."""
    env = mcfg.tool_env(DOCKER_CONFIG=docker_config)
    aws = popen(["aws", "ecr", "get-login-password", "--profile", profile,
                 "--region", ecr_region(host)], stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, env=env)
    crane = popen(["crane", "auth", "login", "-u", "AWS", "--password-stdin", host],
                  stdin=aws.stdout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                  env=env)
    aws.stdout.close()
    rc_crane, rc_aws = crane.wait(timeout=120), aws.wait(timeout=120)
    if rc_aws != 0 or rc_crane != 0:
        raise ImageError(f"ECR login failed for {host} (profile {profile}) — needs "
                         "ecr:GetAuthorizationToken")


class Crane:
    """crane calls under one ``DOCKER_CONFIG`` (``run`` injectable for the tests)."""

    def __init__(self, docker_config: str | None = None, *, run=subprocess.run) -> None:
        forced = {"DOCKER_CONFIG": docker_config} if docker_config else {}
        self._env, self._run = mcfg.tool_env(**forced), run

    def _call(self, *args: str, timeout: int = 120):
        try:
            return self._run(["crane", *args], capture_output=True, text=True,
                             timeout=timeout, check=False, env=self._env)
        except FileNotFoundError:
            raise ImageError("crane not found on PATH — install go-containerregistry crane "
                             "(v0.22.1 verified 2026-11-17)") from None

    def version(self) -> str:
        proc = self._call("version")
        return (proc.stdout or "").strip() or "?"

    def digest(self, ref: str) -> str | None:
        """Index/manifest digest of ``ref``; ``None`` when it does not exist."""
        proc = self._call("digest", ref)
        out = (proc.stdout or "").strip()
        if proc.returncode == 0 and DIGEST_RE.match(out):
            return out
        if any(code in (proc.stderr or "") for code in _ABSENT):
            return None
        raise ImageError(f"crane digest {ref} failed: "
                         f"{(proc.stderr or '').strip().splitlines()[-1:] or ['?']}")

    def pull(self, ref: str, layout_dir: str) -> None:
        proc = self._call("pull", "--format", "oci", ref, layout_dir, timeout=3600)
        if proc.returncode != 0:
            raise ImageError(f"crane pull {ref} failed")

    def push(self, layout_dir: str, ref: str) -> None:
        proc = self._call("push", layout_dir, ref, timeout=3600)
        if proc.returncode != 0:
            raise ImageError(f"crane push {ref} failed")


def resolve(image: Image, crane: Crane) -> str:
    """Source digest (upstream pin enforced)."""
    digest = crane.digest(image.source_ref)
    if digest is None:
        raise ImageError(f"source {image.source_ref} not found")
    if image.pin and digest != image.pin:
        raise ImageError(f"source {image.source_ref} is {digest}, pinned {image.pin}")
    return digest


def push_verified(layout_dir: str, target_ref: str, digest: str, crane: Crane,
                  *, apply: bool) -> str:
    """Import one image; returns ``SKIP`` / ``WOULD PUSH`` / ``PUSHED``; raises on FAIL."""
    current = crane.digest(target_ref)
    if current == digest:
        return "SKIP"
    if current is not None:
        raise ImageError(f"{target_ref} already at {current}, bundle has {digest} "
                         "(IMMUTABLE tag — use a new tag)")
    if not apply:
        return "WOULD PUSH"
    crane.push(layout_dir, target_ref)
    after = crane.digest(target_ref)
    if after != digest:
        raise ImageError(f"{target_ref} digest after push {after or 'unreadable'} != "
                         f"bundle {digest}")
    return "PUSHED"


def verify_image(target_ref: str, digest: str, crane: Crane) -> str:
    """``--verify``: ``OK`` only when the tag is at the manifest digest; anything else —
    tag absent or at another digest — is a ``FAIL …`` line (never a pass)."""
    current = crane.digest(target_ref)
    if current == digest:
        return "OK"
    return (f"FAIL {target_ref} absent" if current is None else
            f"FAIL {target_ref} at {current}, bundle has {digest}")
