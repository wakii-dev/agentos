#!/usr/bin/env python3
"""Helpers for the Cowork release pipeline (spec cowork-release-pipeline T-3, R-13, Design 5/7/18).

Used by scripts/ci/cowork-publish.sh and scripts/cowork/feed-upload.sh; standard library only.
Nothing here reads, prints or writes a private key or a credential.

  key-id      key id (16 hex) of a minisign public key or signature, from the bytes not the comment
  verify      independent minisign -V of <file> against a channel pubkey + the Tauri .sig content
  cmp-version compare two MAJOR.MINOR.PATCH versions: prints -1 / 0 / 1
  feed-prefix bucket prefix of a feed from its updater_endpoint (Design 7)
  write       release-evidence.json (R-13)
  smoke       record the smoke result into an existing release-evidence.json
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

FEED_SUFFIX = "/cowork/updates/{{target}}-{{arch}}/latest.json"   # build.rs FEED_SUFFIX
SEMVER = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
EVIDENCE_SCHEMA = 1


def fail(code: str, detail: str = "") -> "None":
    print(f" ✗ {code}" + (f": {detail}" if detail else ""), file=sys.stderr)
    sys.exit(1)


def _decode_tauri_blob(b64: str) -> str:
    """Tauri stores a minisign pubkey / signature file base64-encoded as one string."""
    try:
        return base64.b64decode(b64.strip(), validate=False).decode("utf-8")
    except Exception:  # noqa: BLE001 - any decode problem is the same named error
        fail("signature_malformed", "not base64 text")
        raise


def key_id_of(b64: str) -> str:
    """Key id = bytes 2..10 of the key/signature line, shown reversed (minisign convention)."""
    lines = [ln for ln in _decode_tauri_blob(b64).splitlines() if ln.strip()]
    if len(lines) < 2:
        fail("signature_malformed", "expected a comment line and a key/signature line")
    try:
        raw = base64.b64decode(lines[1].strip())
    except Exception:  # noqa: BLE001
        fail("signature_malformed", "key line is not base64")
        raise
    if len(raw) < 10 or raw[:2] not in (b"Ed", b"ED"):
        fail("signature_malformed", "unknown minisign algorithm tag")
    return raw[2:10][::-1].hex().upper()


def trusted_comment(sig_b64: str) -> str:
    for ln in _decode_tauri_blob(sig_b64).splitlines():
        if ln.lower().startswith("trusted comment:"):
            return ln.split(":", 1)[1].strip()
    return ""


def cmp_version(a: str, b: str) -> int:
    for v in (a, b):
        if not SEMVER.match(v):
            fail("version_invalid", v)
    ta, tb = (tuple(int(x) for x in v.split(".")) for v in (a, b))
    return (ta > tb) - (ta < tb)


def feed_prefix(endpoint: str) -> str:
    """Design 7: path of updater_endpoint minus FEED_SUFFIX, plus `updates` (never empty)."""
    path = urlparse(endpoint).path
    if not path.endswith(FEED_SUFFIX):
        fail("release_channel_invalid", f"updater_endpoint must end with {FEED_SUFFIX}")
    base = path[: -len(FEED_SUFFIX)].strip("/")
    return f"{base}/updates" if base else "updates"


def feed_base_url(endpoint: str) -> str:
    if not endpoint.endswith(FEED_SUFFIX):
        fail("release_channel_invalid", f"updater_endpoint must end with {FEED_SUFFIX}")
    return endpoint[: -len(FEED_SUFFIX)] + "/cowork/updates"


def verify_signature(pubkey_b64: str, sig_b64: str, file: Path, version: str) -> None:
    """minisign -V by a second implementation (the client's check), plus the version in the
    trusted comment (plugin 2.14.0 verify_signed_version)."""
    with tempfile.TemporaryDirectory(prefix="cowork-verify-") as d:
        pub, sig = Path(d, "pub"), Path(d, "sig")
        pub.write_text(_decode_tauri_blob(pubkey_b64), encoding="utf-8")
        sig.write_text(_decode_tauri_blob(sig_b64), encoding="utf-8")
        try:
            r = subprocess.run(["minisign", "-V", "-p", str(pub), "-x", str(sig), "-m", str(file)],
                               capture_output=True, text=True, timeout=300, check=False)
        except FileNotFoundError:
            fail("minisign_missing", "minisign is not on PATH (scripts/ci/cowork-tools.sh)")
            raise
        if r.returncode != 0:
            fail("signature_verify_failed", f"minisign -V exit {r.returncode}")
    tc = trusted_comment(sig_b64)
    if not re.search(r"(?<![0-9.])" + re.escape(version) + r"(?![0-9.])", tc):
        fail("signature_verify_failed", f"version {version} not in the signed trusted comment")


def cmd_write(a: argparse.Namespace) -> None:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    feeds = [json.loads(x) for x in (a.feed or [])]
    doc = {
        "schema": EVIDENCE_SCHEMA,
        "mode": a.mode,
        "channel": a.channel,
        "platform": a.platform,
        "version": a.version,
        "commit": a.commit,
        "jenkins": {"build_number": a.build_number, "build_url": a.build_url},
        "triggered_by": a.triggered_by,
        "artifact_sha256": a.artifact_sha256,
        "installer_sha256": a.installer_sha256 or None,
        "signed_key_id": a.key_id,
        "previous_key_id": a.previous_key_id or None,
        "feeds_written": feeds,
        "published_at": now,
        "smoke": {"status": "pending", "checks": []},
    }
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def cmd_smoke(a: argparse.Namespace) -> None:
    p = Path(a.evidence)
    if not p.is_file():
        print(f" ! no {p}: smoke result not recorded (stage 4 workspace is not this one)")
        return
    doc = json.loads(p.read_text(encoding="utf-8"))
    doc["smoke"] = {"status": a.status, "checks": a.check or [],
                    "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("key-id")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--pubkey-b64")
    g.add_argument("--sig-b64")
    g.add_argument("--latest", help="latest.json / releases/<v>.json; reads platforms.<platform>.signature")
    p.add_argument("--platform", default="darwin-aarch64")

    p = sub.add_parser("verify")
    p.add_argument("--pubkey-b64", required=True)
    p.add_argument("--sig-b64", required=True)
    p.add_argument("--file", required=True)
    p.add_argument("--version", required=True)

    p = sub.add_parser("cmp-version")
    p.add_argument("a")
    p.add_argument("b")

    p = sub.add_parser("feed-prefix")
    p.add_argument("--endpoint", required=True)
    p.add_argument("--base-url", action="store_true", help="print the public base URL instead")

    p = sub.add_parser("write")
    p.add_argument("--out", required=True)
    p.add_argument("--mode", required=True, choices=["publish", "bridge", "rollback"])
    p.add_argument("--channel", required=True)
    p.add_argument("--platform", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--build-number", default="")
    p.add_argument("--build-url", default="")
    p.add_argument("--triggered-by", default="")
    p.add_argument("--artifact-sha256", default="")
    p.add_argument("--installer-sha256", default="")
    p.add_argument("--key-id", required=True)
    p.add_argument("--previous-key-id", default="")
    p.add_argument("--feed", action="append", help='JSON {"endpoint":…,"prefix":…,"objects":[…]}')

    p = sub.add_parser("smoke")
    p.add_argument("--evidence", required=True)
    p.add_argument("--status", required=True, choices=["ok", "failed"])
    p.add_argument("--check", action="append")

    a = ap.parse_args(argv)
    if a.cmd == "key-id":
        if a.pubkey_b64:
            print(key_id_of(a.pubkey_b64))
        elif a.sig_b64:
            print(key_id_of(a.sig_b64))
        else:
            doc = json.loads(Path(a.latest).read_text(encoding="utf-8"))
            sig = (doc.get("platforms", {}).get(a.platform, {}) or {}).get("signature")
            if not sig:
                fail("signature_malformed", f"no platforms.{a.platform}.signature in {a.latest}")
            print(key_id_of(sig))
    elif a.cmd == "verify":
        verify_signature(a.pubkey_b64, a.sig_b64, Path(a.file), a.version)
    elif a.cmd == "cmp-version":
        print(cmp_version(a.a, a.b))
    elif a.cmd == "feed-prefix":
        print(feed_base_url(a.endpoint) if a.base_url else feed_prefix(a.endpoint))
    elif a.cmd == "write":
        cmd_write(a)
    elif a.cmd == "smoke":
        cmd_smoke(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
