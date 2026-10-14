#!/usr/bin/env python3
"""Symlink-safe local artifact I/O for strict CI bootstrap evidence."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unicodedata
from pathlib import Path, PureWindowsPath
from typing import Any

from assurance_evidence_contract import (
    IMMUTABLE_INPUTS,
    SCHEMA_PATH,
    EvidenceError,
    validate_evidence_shape,
)

def _safe_artifact_path(
    raw_path: str, *, create_parent: bool = False
) -> tuple[Path, str]:
    if not isinstance(raw_path, str) or not raw_path or raw_path.startswith(("/", "\\")):
        raise EvidenceError("artifact path must be repository-relative")
    windows_path = PureWindowsPath(raw_path)
    if windows_path.drive or windows_path.is_absolute():
        raise EvidenceError("artifact path must be repository-relative")
    if any(
        unicodedata.category(character) in {"Cc", "Cf"} for character in raw_path
    ):
        raise EvidenceError("artifact path contains a control or format character")
    parts = raw_path.replace("\\", "/").split("/")
    if any(part in {"", ".", ".."} or part.startswith(".") for part in parts):
        raise EvidenceError("artifact path contains an unsafe component")
    display_path = "/".join(parts)
    contract_directory = str(Path(SCHEMA_PATH).parent.as_posix()) + "/"
    if display_path in IMMUTABLE_INPUTS or display_path.startswith(contract_directory):
        raise EvidenceError("artifact path must not overwrite the immutable contract")

    cwd = Path.cwd()
    try:
        root = cwd.resolve(strict=True)
    except OSError as exc:
        raise EvidenceError("cannot resolve repository root") from exc
    parent = cwd
    for part in parts[:-1]:
        parent = parent / part
        if parent.is_symlink():
            raise EvidenceError("artifact path traverses a symlink")
        if parent.exists() and not parent.is_dir():
            raise EvidenceError("artifact parent is not a directory")
    candidate = cwd.joinpath(*parts)
    if candidate.is_symlink():
        raise EvidenceError("artifact path must not be a symlink")
    if candidate.exists() and not candidate.is_file():
        raise EvidenceError("artifact path must be a regular file")
    if create_parent:
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise EvidenceError("cannot create evidence artifact directory") from exc
    try:
        candidate.resolve(strict=False).relative_to(root)
    except (OSError, ValueError) as exc:
        raise EvidenceError("artifact path escapes repository root") from exc
    return candidate, display_path


def _canonical_bytes(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )


def write_evidence(payload: dict[str, Any], raw_path: str) -> dict[str, Any]:
    validate_evidence_shape(payload)
    candidate, display_path = _safe_artifact_path(raw_path, create_parent=True)
    content = _canonical_bytes(payload)
    temporary_path: str | None = None
    try:
        descriptor, temporary_path = tempfile.mkstemp(
            prefix=f".{candidate.name}.", suffix=".tmp", dir=candidate.parent
        )
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, candidate)
        temporary_path = None
    except OSError as exc:
        raise EvidenceError("cannot write evidence artifact") from exc
    finally:
        if temporary_path is not None:
            try:
                Path(temporary_path).unlink(missing_ok=True)
            except OSError:
                pass
    return {
        "ok": payload["status"] == "passed",
        "evidence_path": display_path,
        "evidence_sha256": hashlib.sha256(content).hexdigest(),
        "exit_code": payload["execution"]["exit_code"],
    }


def load_evidence(raw_path: str) -> tuple[dict[str, Any], str, str]:
    candidate, display_path = _safe_artifact_path(raw_path)
    try:
        content = candidate.read_bytes()
        payload = json.loads(content.decode("utf-8", errors="strict"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvidenceError("cannot load evidence artifact") from exc
    validate_evidence_shape(payload)
    return payload, display_path, hashlib.sha256(content).hexdigest()
