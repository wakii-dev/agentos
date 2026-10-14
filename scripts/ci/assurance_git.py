#!/usr/bin/env python3
"""Fail-closed local Git primitives for CI assurance bootstrap evidence."""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path
from typing import Sequence

from assurance_manifest import AssuranceError, normalize_repo_path

_SHA_RE = re.compile(r"^[0-9a-fA-F]+$")
_MANUAL_SOURCES = frozenset({"api", "pipeline", "schedule", "trigger", "web"})


class GitContractError(ValueError):
    """An immutable range, path, or Git object failed validation."""


def _git(
    repo: Path,
    args: Sequence[str],
    *,
    check: bool = True,
    input_data: bytes | None = None,
) -> subprocess.CompletedProcess[bytes]:
    process = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=False,
        input=input_data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if check and process.returncode != 0:
        command = "git " + " ".join(args)
        raise GitContractError(
            f"local Git command failed with exit {process.returncode}: {command}"
        )
    return process


def _ascii_stdout(process: subprocess.CompletedProcess[bytes], label: str) -> str:
    try:
        value = process.stdout.decode("ascii").strip()
    except UnicodeDecodeError as exc:
        raise GitContractError(f"{label} returned non-ASCII output") from exc
    if not value:
        raise GitContractError(f"{label} returned empty output")
    return value


def repository_head(repo: Path) -> str:
    return _ascii_stdout(_git(repo, ["rev-parse", "--verify", "HEAD"]), "Git HEAD")


def repository_object_format(repo: Path) -> str:
    value = _ascii_stdout(
        _git(repo, ["rev-parse", "--show-object-format"]), "Git object format"
    )
    if value not in {"sha1", "sha256"}:
        raise GitContractError(f"unsupported Git object format: {value}")
    return value


def git_version(repo: Path) -> str:
    value = _ascii_stdout(_git(repo, ["--version"]), "Git version")
    if not re.fullmatch(r"git version [0-9A-Za-z.+-]+(?: \([^\r\n]+\))?", value):
        raise GitContractError("Git version output has an unexpected shape")
    return value


def _validated_sha(value: str | None, label: str, object_format: str) -> str:
    if not isinstance(value, str) or not value:
        raise GitContractError(f"{label} is required")
    expected_length = 40 if object_format == "sha1" else 64
    if len(value) != expected_length or not _SHA_RE.fullmatch(value):
        raise GitContractError(
            f"{label} must be a full {expected_length}-character {object_format} object ID"
        )
    normalized = value.lower()
    if set(normalized) == {"0"}:
        raise GitContractError(f"{label} must not be the all-zero object ID")
    return normalized


def _is_all_zero(value: str | None) -> bool:
    return isinstance(value, str) and bool(value) and set(value.lower()) == {"0"}


def _expand_short_sha(repo: Path, value: str, label: str, object_format: str) -> str:
    """Expand an abbreviated object ID to its full form, or fail loud.

    An abbreviated ``ASSURANCE_BASE_SHA`` used to be rejected outright, which made the
    documented manual/``web`` pipeline path unusable in practice (2026-07-27 audit, TD-0123).
    Expanding it does NOT weaken the contract: the expansion is performed by Git against
    this checkout, the result is re-validated as a full object ID, and the caller still
    verifies that it resolves to a commit and is an ancestor of head.
    """
    probe = _git(repo, ["rev-parse", "--verify", f"{value}^{{commit}}"], check=False)
    if probe.returncode != 0:
        raise GitContractError(
            f"{label} is not a full object ID and does not resolve in this checkout"
        )
    expanded = _ascii_stdout(probe, f"expanded {label}")
    expected_length = 40 if object_format == "sha1" else 64
    if len(expanded) != expected_length or not _SHA_RE.fullmatch(expanded):
        raise GitContractError(f"{label} expanded to an unexpected object ID shape")
    return expanded.lower()


def _derive_base_from_default_branch(repo: Path, default_branch: str | None) -> tuple[str, str]:
    """Derive the merge base against the default branch, RECORDING that it was derived.

    Two pipeline shapes cannot supply a base at all (2026-07-27 audit, TD-0123): a manual /
    ``web`` run has no ``CI_COMMIT_BEFORE_SHA``, and the FIRST push of a branch reports the
    all-zero object ID. Both used to abort stage 1 — which, being fail-closed, meant no job
    was created and the branch could not be assured at all.

    Deriving is safe here because the derived value goes through exactly the same validation
    as a supplied one (full object ID, resolves to a commit, ancestor of head) and because
    ``base_source`` carries the derivation, so the evidence never claims the base was given
    explicitly when it was not.
    """
    if not default_branch:
        raise GitContractError(
            "no base was supplied and CI_DEFAULT_BRANCH is unset, so the range cannot be "
            "derived — set ASSURANCE_BASE_SHA to a commit on the default branch"
        )
    if not re.fullmatch(r"[A-Za-z0-9._/-]{1,255}", default_branch):
        raise GitContractError("CI_DEFAULT_BRANCH has an unexpected shape")
    for ref in (f"refs/remotes/origin/{default_branch}", f"origin/{default_branch}", default_branch):
        if _git(repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"], check=False).returncode != 0:
            continue
        merge_base = _git(repo, ["merge-base", ref, "HEAD"], check=False)
        if merge_base.returncode != 0:
            continue
        value = _ascii_stdout(merge_base, "derived merge base")
        return value.lower(), f"merge-base({ref})"
    raise GitContractError(
        f"default branch {default_branch!r} is not present in this checkout, so no merge "
        "base can be derived — fetch it, or set ASSURANCE_BASE_SHA explicitly"
    )


def _base_candidate(
    pipeline_source: str,
    mr_base: str | None,
    push_base: str | None,
    manual_base: str | None,
) -> tuple[str | None, str]:
    if pipeline_source == "merge_request_event":
        return mr_base, "CI_MERGE_REQUEST_DIFF_BASE_SHA"
    if pipeline_source == "push":
        return push_base, "CI_COMMIT_BEFORE_SHA"
    if pipeline_source in _MANUAL_SOURCES:
        return manual_base, "ASSURANCE_BASE_SHA"
    raise GitContractError(
        "pipeline source must be merge_request_event, push, or an explicit manual source"
    )


def resolve_range(
    repo: Path,
    *,
    pipeline_source: str,
    mr_base: str | None,
    push_base: str | None,
    manual_base: str | None,
    head: str | None,
    default_branch: str | None = None,
) -> dict[str, str]:
    """Resolve and validate an explicit immutable ancestor range at current HEAD."""
    object_format = repository_object_format(repo)
    base_value, base_source = _base_candidate(
        pipeline_source, mr_base, push_base, manual_base
    )
    expected_length = 40 if object_format == "sha1" else 64
    if pipeline_source == "merge_request_event":
        # GitLab always supplies the MR diff base. Deriving one here would silently compare
        # against a different range than the MR shows, so this stays strict.
        base_sha = _validated_sha(base_value, base_source, object_format)
    elif not base_value or _is_all_zero(base_value):
        # First push of a branch (all-zero) or a manual/web run with nothing set.
        base_value, base_source = _derive_base_from_default_branch(repo, default_branch)
        base_sha = _validated_sha(base_value, base_source, object_format)
    else:
        if len(base_value) != expected_length and _SHA_RE.fullmatch(base_value or ""):
            base_value = _expand_short_sha(repo, base_value, base_source, object_format)
            base_source = f"{base_source}(expanded)"
        base_sha = _validated_sha(base_value, base_source, object_format)
    head_sha = _validated_sha(head, "CI_COMMIT_SHA", object_format)
    if base_sha == head_sha:
        raise GitContractError("base and head must identify a non-empty commit range")

    current_head = repository_head(repo)
    if head_sha != current_head:
        raise GitContractError("CI_COMMIT_SHA must equal the checked-out immutable HEAD")
    for label, sha in (("base", base_sha), ("head", head_sha)):
        _git(repo, ["cat-file", "-e", f"{sha}^{{commit}}"])
        resolved = _ascii_stdout(
            _git(repo, ["rev-parse", "--verify", f"{sha}^{{commit}}"]),
            f"resolved {label}",
        )
        if resolved != sha:
            raise GitContractError(f"{label} does not resolve to its supplied full object ID")

    ancestor = _git(repo, ["merge-base", "--is-ancestor", base_sha, head_sha], check=False)
    if ancestor.returncode == 1:
        raise GitContractError("base must be an ancestor of head")
    if ancestor.returncode != 0:
        raise GitContractError(
            f"local Git ancestry check failed with exit {ancestor.returncode}"
        )
    return {
        "pipeline_source": pipeline_source,
        "base_source": base_source,
        "base_sha": base_sha,
        "head_sha": head_sha,
        "object_format": object_format,
    }


def changed_paths(repo: Path, base_sha: str, head_sha: str) -> tuple[list[str], list[str]]:
    """Return sorted paths using NUL framing and rename-as-delete/add semantics."""
    command = [
        "git",
        "diff",
        "--name-only",
        "--no-renames",
        "--no-ext-diff",
        "--no-textconv",
        "-z",
        base_sha,
        head_sha,
        "--",
    ]
    raw = _git(repo, command[1:]).stdout
    if not raw:
        raise GitContractError("immutable range contains no changed paths")
    if not raw.endswith(b"\0"):
        raise GitContractError("Git changed-path output is not NUL terminated")

    paths: list[str] = []
    for item in raw[:-1].split(b"\0"):
        if not item:
            raise GitContractError("Git changed-path output contains an empty entry")
        try:
            decoded = item.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise GitContractError("changed path is not valid UTF-8") from exc
        if "\\" in decoded:
            raise GitContractError("changed Git path containing backslash is unsupported")
        try:
            normalized = normalize_repo_path(decoded)
        except AssuranceError as exc:
            raise GitContractError(str(exc)) from exc
        if normalized != decoded:
            raise GitContractError("Git returned a non-canonical repository path")
        paths.append(normalized)
    unique = sorted(set(paths))
    if not unique:
        raise GitContractError("immutable range contains no changed paths")
    return unique, command


def _safe_file(repo: Path, raw_path: str) -> tuple[Path, str]:
    path = normalize_repo_path(raw_path)
    root = repo.resolve(strict=True)
    parent = repo
    for part in Path(path).parts[:-1]:
        parent = parent / part
        if parent.is_symlink():
            raise GitContractError(f"immutable input traverses a symlink: {path}")
        if not parent.is_dir():
            raise GitContractError(f"immutable input parent is not a directory: {path}")
    candidate = repo / path
    if candidate.is_symlink() or not candidate.is_file():
        raise GitContractError(f"immutable input must be a regular file: {path}")
    resolved = candidate.resolve(strict=True)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise GitContractError(f"immutable input escapes repository root: {path}") from exc
    return candidate, path


def input_identity(repo: Path, raw_path: str, head_sha: str) -> dict[str, object]:
    """Bind a regular worktree file to SHA-256 and its exact HEAD Git blob."""
    candidate, path = _safe_file(repo, raw_path)
    content = candidate.read_bytes()
    worktree_blob = _ascii_stdout(
        _git(repo, ["hash-object", "--stdin"], input_data=content),
        f"Git blob for {path}",
    )
    tree_raw = _git(repo, ["ls-tree", "-z", head_sha, "--", path]).stdout
    if not tree_raw.endswith(b"\0") or tree_raw.count(b"\0") != 1:
        raise GitContractError(f"immutable input is not uniquely tracked at head: {path}")
    entry = tree_raw[:-1]
    if b"\t" not in entry:
        raise GitContractError(f"malformed Git tree entry for immutable input: {path}")
    metadata, tree_path = entry.split(b"\t", 1)
    try:
        mode, object_type, tree_blob = metadata.decode("ascii").split(" ")
        decoded_tree_path = tree_path.decode("utf-8", errors="strict")
    except (UnicodeDecodeError, ValueError) as exc:
        raise GitContractError(f"malformed Git tree entry for immutable input: {path}") from exc
    if object_type != "blob" or decoded_tree_path != path:
        raise GitContractError(f"unexpected Git tree identity for immutable input: {path}")
    if mode not in {"100644", "100755"}:
        raise GitContractError(f"immutable input has a non-regular Git mode: {path}")
    if tree_blob != worktree_blob:
        raise GitContractError(f"immutable input differs from checked-out head: {path}")
    return {
        "path": path,
        "size_bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "git_blob_oid": tree_blob,
        "git_mode": mode,
    }


def collect_input_identities(
    repo: Path, paths: Sequence[str], head_sha: str
) -> list[dict[str, object]]:
    if not paths or len(paths) != len(set(paths)):
        raise GitContractError("immutable input paths must be unique and non-empty")
    return [input_identity(repo, path, head_sha) for path in paths]
