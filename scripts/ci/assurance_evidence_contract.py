#!/usr/bin/env python3
"""Strict, sanitized CI bootstrap evidence shape and local artifact helpers."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from assurance_manifest import AssuranceError, normalize_repo_path

TOOL_VERSION = "1.0.0"
CONTRACT_ID = "ci-bootstrap-evidence-v1"
SCHEMA_PATH = "docs/evidence/ci-bootstrap/2026-07-25/evidence-schema.json"
TEMPLATE_PATH = "docs/evidence/ci-bootstrap/2026-07-25/evidence-template.json"
IMMUTABLE_INPUTS = (
    ".gitlab-ci.yml",
    "scripts/ci/assurance-manifest.json",
    "scripts/ci/assurance_manifest.py",
    "scripts/ci/assurance_ci.py",
    "scripts/ci/assurance_git.py",
    "scripts/ci/assurance_evidence.py",
    "scripts/ci/assurance_evidence_contract.py",
    "scripts/ci/assurance_bootstrap.py",
    SCHEMA_PATH,
    TEMPLATE_PATH,
)
SUPPORTED_SOURCES = frozenset(
    {"api", "merge_request_event", "pipeline", "push", "schedule", "trigger", "web"}
)
ERROR_CODES = frozenset(
    {
        "assurance_manifest_contract",
        "ci_realization_contract",
        "git_range_contract",
        "local_io_contract",
    }
)
REGULAR_GIT_MODES = frozenset({"100644", "100755"})


class EvidenceError(ValueError):
    """Evidence output, template, or verification is invalid."""


def _validate_tool_and_execution(payload: dict[str, Any]) -> None:
    tool = payload["tool"]
    if not isinstance(tool, dict) or set(tool) != {
        "name",
        "version",
        "python_version",
        "git_version",
    }:
        raise EvidenceError("tool metadata is invalid")
    if tool["name"] != "assurance-bootstrap" or tool["version"] != TOOL_VERSION:
        raise EvidenceError("tool identity or version is invalid")
    if not isinstance(tool["python_version"], str) or not re.fullmatch(
        r"[0-9]+\.[0-9]+\.[0-9]+", tool["python_version"]
    ):
        raise EvidenceError("producer Python version is invalid")
    if not isinstance(tool["git_version"], str) or not re.fullmatch(
        r"git version [0-9A-Za-z.+-]+(?: \([^\r\n]+\))?", tool["git_version"]
    ):
        raise EvidenceError("producer Git version is invalid")

    execution = payload["execution"]
    if not isinstance(execution, dict) or set(execution) != {"command", "exit_code"}:
        raise EvidenceError("execution metadata is invalid")
    expected_exit = 0 if payload["status"] == "passed" else 2
    if execution["exit_code"] != expected_exit:
        raise EvidenceError("status and exit metadata disagree")
    command = execution["command"]
    if (
        not isinstance(command, list)
        or not command
        or any(
            not isinstance(item, str)
            or not item
            or any(
                unicodedata.category(character) in {"Cc", "Cf"}
                for character in item
            )
            for item in command
        )
    ):
        raise EvidenceError("execution command must be a sanitized non-empty argument list")


def _optional_sanitized_oid(value: Any, field: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", value):
        raise EvidenceError(f"sanitized {field} is invalid")
    if set(value) == {"0"}:
        raise EvidenceError(f"sanitized {field} must not be all zero")


def _validate_resolved_range(range_payload: dict[str, Any]) -> dict[str, str] | None:
    request = range_payload["request"]
    resolved = range_payload["resolved"]
    if resolved is None:
        expected_fields = {
            "pipeline_source",
            "mr_base_sha",
            "push_base_sha",
            "manual_base_sha",
            "head_sha",
        }
        if not isinstance(request, dict) or set(request) != expected_fields:
            raise EvidenceError("unresolved range request fields are invalid")
        if request["pipeline_source"] is not None and request["pipeline_source"] not in SUPPORTED_SOURCES:
            raise EvidenceError("sanitized pipeline source is invalid")
        for field in expected_fields - {"pipeline_source"}:
            _optional_sanitized_oid(request[field], field)
        return None
    if not isinstance(resolved, dict) or set(resolved) != {
        "pipeline_source",
        "base_source",
        "base_sha",
        "head_sha",
        "object_format",
    }:
        raise EvidenceError("resolved range metadata is invalid")
    source = resolved["pipeline_source"]
    if source not in SUPPORTED_SOURCES:
        raise EvidenceError("resolved pipeline source is invalid")
    expected_base_source = {
        "merge_request_event": "CI_MERGE_REQUEST_DIFF_BASE_SHA",
        "push": "CI_COMMIT_BEFORE_SHA",
    }.get(source, "ASSURANCE_BASE_SHA")
    if resolved["base_source"] != expected_base_source:
        if expected_base_source == "ASSURANCE_BASE_SHA":
            # Same fail-closed outcome; only the message names the fix for a manual run.
            raise EvidenceError(
                "resolved source and base source disagree: a "
                f"{source} pipeline needs ASSURANCE_BASE_SHA set to the full 40/64-hex "
                f"commit of the base (got base_source {resolved['base_source']!r})"
            )
        raise EvidenceError("resolved source and base source disagree")
    if resolved["object_format"] not in {"sha1", "sha256"}:
        raise EvidenceError("resolved Git object format is invalid")
    expected_length = 40 if resolved["object_format"] == "sha1" else 64
    for field in ("base_sha", "head_sha"):
        if not isinstance(resolved[field], str) or not re.fullmatch(
            rf"[0-9a-f]{{{expected_length}}}", resolved[field]
        ):
            raise EvidenceError(f"resolved {field} is invalid")
        if set(resolved[field]) == {"0"}:
            raise EvidenceError(f"resolved {field} must not be all zero")
    expected_request = {
        "pipeline_source": source,
        "base_source": expected_base_source,
        "base_sha": resolved["base_sha"],
        "head_sha": resolved["head_sha"],
    }
    if request != expected_request:
        raise EvidenceError("resolved range and sanitized request disagree")
    return resolved


def _validate_diff(range_payload: dict[str, Any], resolved: dict[str, str] | None) -> None:
    diff = range_payload["diff"]
    if diff is None:
        return
    if resolved is None or not isinstance(diff, dict) or set(diff) != {
        "command",
        "path_transport",
        "changed_paths",
    }:
        raise EvidenceError("diff metadata is invalid")
    expected_command = [
        "git",
        "diff",
        "--name-only",
        "--no-renames",
        "--no-ext-diff",
        "--no-textconv",
        "-z",
        resolved["base_sha"],
        resolved["head_sha"],
        "--",
    ]
    if diff["command"] != expected_command:
        raise EvidenceError("diff command is not the canonical recomputation command")
    if diff["path_transport"] != "NUL-terminated UTF-8; --no-renames":
        raise EvidenceError("diff path transport is invalid")
    paths = diff["changed_paths"]
    if not isinstance(paths, list) or not paths or paths != sorted(set(paths)):
        raise EvidenceError("changed paths must be a sorted unique non-empty list")
    try:
        if any(normalize_repo_path(item) != item for item in paths):
            raise EvidenceError("changed paths must already be canonical")
    except (AssuranceError, TypeError) as exc:
        raise EvidenceError("changed path evidence is invalid") from exc


def _validate_identities(
    identities: Any, resolved: dict[str, str] | None
) -> list[str]:
    if not isinstance(identities, list):
        raise EvidenceError("immutable_inputs must be a list")
    expected_oid_length = None
    if resolved is not None:
        expected_oid_length = 40 if resolved["object_format"] == "sha1" else 64
    seen: set[str] = set()
    for identity in identities:
        if not isinstance(identity, dict) or set(identity) != {
            "path",
            "size_bytes",
            "sha256",
            "git_blob_oid",
            "git_mode",
        }:
            raise EvidenceError("immutable input identity has invalid fields")
        path = identity["path"]
        if not isinstance(path, str) or path in seen:
            raise EvidenceError("immutable input paths must be unique strings")
        try:
            if normalize_repo_path(path) != path:
                raise EvidenceError("immutable input path is not canonical")
        except AssuranceError as exc:
            raise EvidenceError("immutable input path is invalid") from exc
        seen.add(path)
        if (
            isinstance(identity["size_bytes"], bool)
            or not isinstance(identity["size_bytes"], int)
            or identity["size_bytes"] < 0
        ):
            raise EvidenceError("immutable input size is invalid")
        if not isinstance(identity["sha256"], str) or not re.fullmatch(
            r"[0-9a-f]{64}", identity["sha256"]
        ):
            raise EvidenceError("immutable input SHA-256 is invalid")
        oid = identity["git_blob_oid"]
        if not isinstance(oid, str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", oid):
            raise EvidenceError("immutable input Git blob identity is invalid")
        if expected_oid_length is not None and len(oid) != expected_oid_length:
            raise EvidenceError("immutable input Git blob format disagrees with repository")
        if identity["git_mode"] not in REGULAR_GIT_MODES:
            raise EvidenceError("immutable input must have a regular Git file mode")
    paths = [item["path"] for item in identities]
    if paths not in ([], list(IMMUTABLE_INPUTS)):
        raise EvidenceError("immutable input identities are incomplete or out of order")
    return paths


def _unique_strings(value: Any, field: str, *, allow_empty: bool = False) -> list[str]:
    if not isinstance(value, list) or (not allow_empty and not value):
        raise EvidenceError(f"{field} must be a {'possibly empty' if allow_empty else 'non-empty'} list")
    if any(not isinstance(item, str) or not item for item in value):
        raise EvidenceError(f"{field} contains an invalid value")
    if len(value) != len(set(value)):
        raise EvidenceError(f"{field} contains duplicates")
    return value


def _validate_selection(selection: Any, diff: dict[str, Any] | None) -> None:
    if selection is None:
        return
    expected_fields = {
        "ok",
        "schema_version",
        "manifest_id",
        "changed_paths",
        "path_evaluations",
        "selected_path_classes",
        "docs_fallback_applied",
        "required_jobs",
        "required_evidence",
    }
    if not isinstance(selection, dict) or set(selection) != expected_fields:
        raise EvidenceError("selection evidence fields are invalid")
    if selection["ok"] is not True or selection["schema_version"] != 1:
        raise EvidenceError("selection status or schema version is invalid")
    if selection["manifest_id"] != "repository-assurance-v1":
        raise EvidenceError("selection manifest identity is invalid")
    paths = _unique_strings(selection["changed_paths"], "selection changed_paths")
    if paths != sorted(paths) or diff is None or paths != diff["changed_paths"]:
        raise EvidenceError("selection paths disagree with canonical diff")
    evaluations = selection["path_evaluations"]
    if not isinstance(evaluations, list) or len(evaluations) != len(paths):
        raise EvidenceError("selection path evaluations are incomplete")
    for path, evaluation in zip(paths, evaluations):
        if not isinstance(evaluation, dict) or set(evaluation) != {
            "path",
            "primary_classes",
            "docs_candidate",
            "contributes_requirements",
        }:
            raise EvidenceError("selection path evaluation fields are invalid")
        if evaluation["path"] != path:
            raise EvidenceError("selection path evaluation order is invalid")
        _unique_strings(
            evaluation["primary_classes"],
            "selection primary_classes",
            allow_empty=True,
        )
        if not isinstance(evaluation["docs_candidate"], bool) or not isinstance(
            evaluation["contributes_requirements"], bool
        ):
            raise EvidenceError("selection path evaluation flags are invalid")
    _unique_strings(selection["selected_path_classes"], "selected path classes")
    if not isinstance(selection["docs_fallback_applied"], bool):
        raise EvidenceError("docs fallback flag is invalid")
    jobs = _unique_strings(selection["required_jobs"], "required jobs", allow_empty=True)
    evidence = selection["required_evidence"]
    if not isinstance(evidence, list):
        raise EvidenceError("required evidence must be a list")
    evidence_ids: list[str] = []
    for item in evidence:
        if not isinstance(item, dict) or set(item) != {"id", "type", "description"}:
            raise EvidenceError("required evidence item fields are invalid")
        if item["type"] != "non_job" or not isinstance(item["description"], str) or not item["description"]:
            raise EvidenceError("required evidence item is invalid")
        evidence_ids.append(item["id"])
    _unique_strings(evidence_ids, "required evidence ids", allow_empty=True)
    if not jobs and not evidence:
        raise EvidenceError("selection cannot be an empty success")


def _validate_ci_realization(realization: Any, selection: Any) -> None:
    if realization is None:
        return
    expected_fields = {
        "ok",
        "validation",
        "execution_policy",
        "bootstrap_job",
        "bootstrap_stage",
        "shared_rule_template",
        "required_job_count",
        "required_jobs_validated",
        "all_manifest_jobs_validated",
    }
    if not isinstance(realization, dict) or set(realization) != expected_fields:
        raise EvidenceError("CI realization evidence fields are invalid")
    expected_constants = {
        "ok": True,
        "validation": "manifest-driven-unconditional-opt-in-v1",
        "execution_policy": "all_manifest_jobs_run_when_RUN_CI_true",
        "bootstrap_job": "assurance-bootstrap",
        "bootstrap_stage": "assurance-bootstrap",
        "shared_rule_template": ".assurance-required",
    }
    if any(realization[field] != value for field, value in expected_constants.items()):
        raise EvidenceError("CI realization identity is invalid")
    selected_jobs = _unique_strings(
        realization["required_jobs_validated"], "validated required jobs"
    )
    all_jobs = _unique_strings(
        realization["all_manifest_jobs_validated"], "validated manifest jobs"
    )
    count = realization["required_job_count"]
    if isinstance(count, bool) or not isinstance(count, int) or count != len(selected_jobs):
        raise EvidenceError("CI realization required job count is invalid")
    if selection is None or selected_jobs != selection["required_jobs"]:
        raise EvidenceError("CI realization and selector required jobs disagree")
    if any(job not in all_jobs for job in selected_jobs):
        raise EvidenceError("CI realization omits a selected manifest job")


def validate_evidence_shape(payload: Any) -> None:
    """Validate fields needed for safe recomputation without third-party code."""
    if not isinstance(payload, dict) or set(payload) != {
        "schema_version",
        "contract_id",
        "status",
        "tool",
        "execution",
        "range",
        "immutable_inputs",
        "selection",
        "ci_realization",
        "error",
    }:
        raise EvidenceError("evidence root fields do not match the v1 contract")
    if payload["schema_version"] != 1 or payload["contract_id"] != CONTRACT_ID:
        raise EvidenceError("evidence contract identity is invalid")
    if payload["status"] not in {"passed", "failed"}:
        raise EvidenceError("evidence status is invalid")
    _validate_tool_and_execution(payload)

    range_payload = payload["range"]
    if not isinstance(range_payload, dict) or set(range_payload) != {
        "request",
        "resolved",
        "diff",
    }:
        raise EvidenceError("range metadata is invalid")
    resolved = _validate_resolved_range(range_payload)
    _validate_diff(range_payload, resolved)
    identity_paths = _validate_identities(payload["immutable_inputs"], resolved)
    _validate_selection(payload["selection"], range_payload["diff"])
    _validate_ci_realization(payload["ci_realization"], payload["selection"])

    error = payload["error"]
    if error is not None:
        if (
            not isinstance(error, dict)
            or set(error) != {"code", "message"}
            or error.get("code") not in ERROR_CODES
            or not isinstance(error.get("message"), str)
            or not error["message"]
            or any(
                unicodedata.category(character) in {"Cc", "Cf"}
                for character in error["message"]
            )
        ):
            raise EvidenceError("error evidence is invalid")

    if payload["status"] == "passed":
        if resolved is None or range_payload["diff"] is None:
            raise EvidenceError("passed evidence must include a resolved non-empty range")
        if identity_paths != list(IMMUTABLE_INPUTS):
            raise EvidenceError("passed evidence must bind every immutable input in order")
        if payload["selection"] is None or payload["ci_realization"] is None:
            raise EvidenceError("passed evidence must include selection and CI realization")
        if error is not None:
            raise EvidenceError("passed evidence must not include an error")
        return

    if error is None:
        raise EvidenceError("failed evidence must include a sanitized error")
    if payload["ci_realization"] is not None:
        raise EvidenceError("failed evidence cannot contain a successful CI realization")
    if resolved is None and any(
        value is not None
        for value in (
            range_payload["diff"],
            payload["selection"],
            payload["ci_realization"],
        )
    ):
        raise EvidenceError("unresolved failed evidence contains impossible later state")
    if range_payload["diff"] is None and payload["selection"] is not None:
        raise EvidenceError("failed evidence selected jobs without a canonical diff")
