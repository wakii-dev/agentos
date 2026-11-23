#!/usr/bin/env python3
"""Select, realize, and attest manifest-driven assurance for an immutable Git range."""

from __future__ import annotations

import argparse
import json
import platform
import re
import sys
from pathlib import Path
from typing import Any, Sequence

from assurance_ci import CiRealizationError, validate_ci_realization
# Contract constants + shape validation come from their DEFINING module
# (assurance_evidence_contract), not through the assurance_evidence I/O facade.
# assurance_evidence only imports the names IT uses; re-exporting for a consumer
# is invisible to ruff F401 and gets auto-removed (regression: TD-0115 cleanup).
from assurance_evidence_contract import (
    CONTRACT_ID,
    IMMUTABLE_INPUTS,
    SUPPORTED_SOURCES,
    TOOL_VERSION,
    EvidenceError,
    validate_evidence_shape,
)
from assurance_evidence import load_evidence, write_evidence
from assurance_git import (
    GitContractError,
    changed_paths,
    collect_input_identities,
    git_version,
    repository_head,
    resolve_range,
)
from assurance_manifest import AssuranceError, load_manifest, select_requirements

MANIFEST_PATH = "scripts/ci/assurance-manifest.json"
CI_PATH = ".gitlab-ci.yml"
_SHA_RE = re.compile(r"^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})$")


def _safe_sha(value: str | None) -> str | None:
    if isinstance(value, str) and _SHA_RE.fullmatch(value) and set(value) != {"0"}:
        return value.lower()
    return None


def _safe_source(value: str) -> str | None:
    return value if value in SUPPORTED_SOURCES else None


def _initial_range_request(
    pipeline_source: str,
    mr_base: str | None,
    push_base: str | None,
    manual_base: str | None,
    head: str | None,
) -> dict[str, Any]:
    return {
        "pipeline_source": _safe_source(pipeline_source),
        "mr_base_sha": _safe_sha(mr_base),
        "push_base_sha": _safe_sha(push_base),
        "manual_base_sha": _safe_sha(manual_base),
        "head_sha": _safe_sha(head),
    }


def _canonical_command(range_info: dict[str, str] | None) -> list[str]:
    command = ["python3", "-S", "scripts/ci/assurance_bootstrap.py", "run"]
    if range_info is None:
        return [*command, "<validated range unavailable>"]
    source = range_info["pipeline_source"]
    # A DERIVED base (``merge-base(<ref>)``) or an EXPANDED one (``…(expanded)``) is replayed
    # as an explicit base flag pinning the RESOLVED SHA, not re-derived, because the default
    # branch moves. Introduced 2026-07-27 (TD-0123).
    #
    # The flag must match the PIPELINE SOURCE, not default to ``--manual-base``: reviewed
    # 2026-07-27, a derived base on a ``push`` pipeline was replayed as ``--pipeline-source
    # push --manual-base <sha>``, and ``_base_candidate`` reads only ``--push-base`` for that
    # source — so the recorded command aborted with "no base was supplied" instead of
    # reproducing the range (proven by replaying the emitted argv).
    raw_source = range_info["base_source"]
    fallback_flag = {
        "merge_request_event": "--mr-base",
        "push": "--push-base",
    }.get(source, "--manual-base")
    base_flag = {
        "CI_MERGE_REQUEST_DIFF_BASE_SHA": "--mr-base",
        "CI_COMMIT_BEFORE_SHA": "--push-base",
        "ASSURANCE_BASE_SHA": "--manual-base",
    }.get(raw_source.split("(", 1)[0], fallback_flag)
    return [
        *command,
        "--pipeline-source",
        source,
        base_flag,
        range_info["base_sha"],
        "--head",
        range_info["head_sha"],
        "--output",
        "ci-bootstrap-evidence.json",
    ]


def _error_projection(exc: BaseException) -> dict[str, str]:
    if isinstance(exc, GitContractError):
        code = "git_range_contract"
    elif isinstance(exc, CiRealizationError):
        code = "ci_realization_contract"
    elif isinstance(exc, AssuranceError):
        code = "assurance_manifest_contract"
    elif isinstance(exc, (OSError, UnicodeError)):
        code = "local_io_contract"
    else:
        raise TypeError("unsupported projected exception type")
    return {"code": code, "message": str(exc)}


def execute_bootstrap(
    *,
    pipeline_source: str,
    mr_base: str | None,
    push_base: str | None,
    manual_base: str | None,
    head: str | None,
    default_branch: str | None = None,
) -> tuple[dict[str, Any], int]:
    """Execute the local contract and always return a sanitized evidence payload."""
    repo = Path(".")
    request = _initial_range_request(
        pipeline_source, mr_base, push_base, manual_base, head
    )
    range_info: dict[str, str] | None = None
    diff_info: dict[str, Any] | None = None
    identities: list[dict[str, object]] = []
    selection: dict[str, Any] | None = None
    realization: dict[str, Any] | None = None
    error: dict[str, str] | None = None
    exit_code = 0
    try:
        checked_out_head = repository_head(repo)
        identities = collect_input_identities(repo, IMMUTABLE_INPUTS, checked_out_head)
        range_info = resolve_range(
            repo,
            pipeline_source=pipeline_source,
            mr_base=mr_base,
            push_base=push_base,
            manual_base=manual_base,
            head=head,
            default_branch=default_branch,
        )
        request = {
            "pipeline_source": range_info["pipeline_source"],
            "base_source": range_info["base_source"],
            "base_sha": range_info["base_sha"],
            "head_sha": range_info["head_sha"],
        }
        paths, diff_command = changed_paths(
            repo, range_info["base_sha"], range_info["head_sha"]
        )
        diff_info = {
            "command": diff_command,
            "path_transport": "NUL-terminated UTF-8; --no-renames",
            "changed_paths": paths,
        }
        manifest = load_manifest(repo / MANIFEST_PATH)
        selection = select_requirements(paths, manifest)
        ci_text = (repo / CI_PATH).read_text(encoding="utf-8")
        realization = validate_ci_realization(
            manifest, ci_text, selection["required_jobs"], include_root=repo
        )
    except (
        AssuranceError,
        CiRealizationError,
        GitContractError,
        OSError,
        UnicodeError,
    ) as exc:
        error = _error_projection(exc)
        exit_code = 2

    payload = {
        "schema_version": 1,
        "contract_id": CONTRACT_ID,
        "status": "passed" if exit_code == 0 else "failed",
        "tool": {
            "name": "assurance-bootstrap",
            "version": TOOL_VERSION,
            "python_version": platform.python_version(),
            "git_version": git_version(repo),
        },
        "execution": {
            "command": _canonical_command(range_info),
            "exit_code": exit_code,
        },
        "range": {
            "request": request,
            "resolved": range_info,
            "diff": diff_info,
        },
        "immutable_inputs": identities,
        "selection": selection,
        "ci_realization": realization,
        "error": error,
    }
    validate_evidence_shape(payload)
    return payload, exit_code


def _verification_arguments(payload: dict[str, Any]) -> dict[str, str | None]:
    resolved = payload["range"].get("resolved")
    if not isinstance(resolved, dict):
        raise EvidenceError("evidence has no resolved range to recompute")
    source = resolved["pipeline_source"]
    base_source = resolved["base_source"]
    base = resolved["base_sha"]
    return {
        "pipeline_source": source,
        "mr_base": base if base_source == "CI_MERGE_REQUEST_DIFF_BASE_SHA" else None,
        "push_base": base if base_source == "CI_COMMIT_BEFORE_SHA" else None,
        "manual_base": base if base_source == "ASSURANCE_BASE_SHA" else None,
        "head": resolved["head_sha"],
    }


def verify_evidence(raw_path: str) -> dict[str, Any]:
    payload, display_path, evidence_sha256 = load_evidence(raw_path)
    arguments = _verification_arguments(payload)
    recomputed, _ = execute_bootstrap(**arguments)
    # Producer versions are evidence metadata, not an equality precondition for a
    # later verifier host. Tool version and every immutable input remain strict.
    recomputed["tool"]["python_version"] = payload["tool"]["python_version"]
    recomputed["tool"]["git_version"] = payload["tool"]["git_version"]
    if payload != recomputed:
        raise EvidenceError(
            "evidence does not match recomputed range, hashes, blobs, or CI contract"
        )
    return {
        "ok": True,
        "verification": "recomputed-v1",
        "evidence_path": display_path,
        "evidence_sha256": evidence_sha256,
        "status": payload["status"],
        "exit_code": payload["execution"]["exit_code"],
        "immutable_input_count": len(payload["immutable_inputs"]),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--pipeline-source", required=True)
    run.add_argument("--mr-base")
    run.add_argument("--push-base")
    run.add_argument("--manual-base")
    run.add_argument("--head", required=True)
    # Used ONLY to derive a base when the pipeline cannot supply one (manual/web run, or
    # the first push of a branch). CI passes $CI_DEFAULT_BRANCH. TD-0123.
    run.add_argument("--default-branch")
    run.add_argument("--output", default="ci-bootstrap-evidence.json")
    verify = commands.add_parser("verify")
    verify.add_argument("--evidence", default="ci-bootstrap-evidence.json")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "run":
        payload, exit_code = execute_bootstrap(
            pipeline_source=args.pipeline_source,
            mr_base=args.mr_base,
            push_base=args.push_base,
            manual_base=args.manual_base,
            head=args.head,
            default_branch=args.default_branch,
        )
        try:
            summary = write_evidence(payload, args.output)
        except EvidenceError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True), file=sys.stderr)
            return 2
        stream = sys.stdout if exit_code == 0 else sys.stderr
        print(json.dumps(summary, sort_keys=True), file=stream)
        return exit_code
    try:
        result = verify_evidence(args.evidence)
    except EvidenceError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
