#!/usr/bin/env python3
"""Validate manifest jobs against one fail-closed GitLab CI realization policy."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Sequence

from assurance_manifest import (
    DEFAULT_CI_CONFIG,
    DEFAULT_MANIFEST,
    AssuranceError,
    _field_block,
    _top_level_sections,
    load_manifest,
    validate_manifest,
    validate_required_jobs,
)

ASSURANCE_TEMPLATE = ".assurance-required"
BOOTSTRAP_JOB = "assurance-bootstrap"
BOOTSTRAP_STAGE = "assurance-bootstrap"
RUN_CONDITION = '$RUN_CI == "true"'
# Workflow widenings: owner-approved, exact, tested (shape index = position in _WORKFLOW_GATES). 1 push to `ci` (a merged
# MR) = post-merge pipeline (P8, #1570/#1572); 2 prod CD (D3): one local include + push to protected `main` = RUN_CI=true
# while PROD_CD_ENABLED; 3 (#2671 R-3) merge request events TARGETING `ci` only (an MR into `main` creates no pipeline) +
# GitLab's duplicate-pipeline rule, AFTER push-to-ci (`ci` is the source of the open release MR ci -> main).
POST_MERGE_CONDITION = '$CI_PIPELINE_SOURCE == "push" && $CI_COMMIT_BRANCH == "ci"'
PROD_CD_INCLUDE = ".gitlab/ci/prod-cd.yml"
PROD_CD_CONDITIONS = (
    '$PROD_CD_ENABLED == "true"',
    '$CI_PIPELINE_SOURCE == "push"',
    '$CI_COMMIT_BRANCH == "main"',
    '$CI_COMMIT_REF_PROTECTED == "true"',
)
PROD_CD_CONDITION = " && ".join(PROD_CD_CONDITIONS)
DUPLICATE_CONDITION = '$CI_COMMIT_BRANCH && $CI_OPEN_MERGE_REQUESTS && $CI_PIPELINE_SOURCE == "push"'
MR_CONDITION = '$CI_PIPELINE_SOURCE == "merge_request_event" && $CI_MERGE_REQUEST_TARGET_BRANCH_NAME == "ci"'
_WORKFLOW_GATES = (
    ["rules:", f"- if: '{RUN_CONDITION}'", "- when: never"],
    ["rules:", f"- if: '{RUN_CONDITION}'", f"- if: '{POST_MERGE_CONDITION}'", "- when: never"],
    ["rules:", f"- if: '{PROD_CD_CONDITION}'", "variables:", 'RUN_CI: "true"',
     f"- if: '{RUN_CONDITION}'", f"- if: '{POST_MERGE_CONDITION}'", "- when: never"],
    ["rules:", f"- if: '{PROD_CD_CONDITION}'", "variables:", 'RUN_CI: "true"', f"- if: '{POST_MERGE_CONDITION}'",
     f"- if: '{DUPLICATE_CONDITION}'", "when: never", f"- if: '{RUN_CONDITION}'",
     f"- if: '{MR_CONDITION}'", "- when: never"],
)
AUTO_DEPLOY_RULE = "- if: '$CI_PIPELINE_SOURCE == \"schedule\" && $AUTO_DEPLOY_EKS == \"true\" && $CI_COMMIT_BRANCH == \"ci\"'"  # noqa: E501
_PM = f"- if: '{POST_MERGE_CONDITION}'"  # #2679: shapes 1-3 + the auto-deploy schedule rule directly after post-merge
_WORKFLOW_GATES += tuple(g[: g.index(_PM) + 1] + [AUTO_DEPLOY_RULE] + g[g.index(_PM) + 1:] for g in _WORKFLOW_GATES[1:])
_SHAPE_OF_GATE = (0, 1, 2, 3, 1, 2, 3)  # gates 4-6 = shapes 1-3 with the auto-deploy rule
_PROD_RULE_ITEM = re.compile(r"- if: '([^']+)'")
# Top-level keys that are pipeline configuration, not jobs.
_RESERVED_SECTIONS = frozenset(
    {"workflow", "stages", "variables", "default", "include", "image", "services",
     "before_script", "after_script", "cache"}
)
ARTIFACT_PATH = "ci-bootstrap-evidence.json"


class CiRealizationError(ValueError):
    """The local CI structure cannot realize the canonical manifest contract."""


def manifest_jobs(manifest: dict[str, Any]) -> list[str]:
    validate_manifest(manifest)
    referenced = {
        job
        for path_class in [*manifest["path_classes"], manifest["docs_fallback"]]
        for job in path_class["required_jobs"]
    }
    return [job for job in manifest["job_order"] if job in referenced]


def _top_level_list(lines: list[str], field: str) -> list[str]:
    values: list[str] = []
    for line in lines:
        match = re.fullmatch(r"\s{2}-\s+([^#]+?)(?:\s+#.*)?", line)
        if match:
            values.append(match.group(1).strip(" '\""))
        elif line.strip() and not line.lstrip().startswith("#"):
            raise CiRealizationError(f"{field} must be a simple block list")
    if not values:
        raise CiRealizationError(f"{field} must be a non-empty block list")
    return values


def _extends(lines: list[str], job: str) -> list[str]:
    block = _field_block(lines, "extends")
    if block is None:
        return []
    inline, body = block
    if inline:
        scalar = inline.split("#", 1)[0].strip(" '\"")
        if scalar.startswith("["):
            raise CiRealizationError(f"{job}: inline extends lists are not supported")
        return [scalar]
    values: list[str] = []
    for line in body:
        match = re.fullmatch(r"\s{4}-\s+([^#]+?)(?:\s+#.*)?", line)
        if match:
            values.append(match.group(1).strip(" '\""))
        elif line.strip() and not line.lstrip().startswith("#"):
            raise CiRealizationError(f"{job}: extends must be a simple block list")
    return values


def _scalar(lines: list[str], field: str) -> str | None:
    block = _field_block(lines, field)
    if block is None:
        return None
    inline, body = block
    if body and any(line.strip() and not line.lstrip().startswith("#") for line in body):
        raise CiRealizationError(f"{field} must be a scalar")
    return inline.split("#", 1)[0].strip(" '\"")


def _assert_unique_direct_fields(lines: list[str], owner: str) -> None:
    fields: list[str] = []
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent != 2:
            continue
        match = re.match(r"^  ([A-Za-z0-9_.-]+):", line)
        if not match:
            raise CiRealizationError(
                f"{owner}: unsupported direct field syntax: {line.strip()!r}"
            )
        fields.append(match.group(1))
    duplicates = sorted({field for field in fields if fields.count(field) > 1})
    if duplicates:
        raise CiRealizationError(
            f"{owner}: duplicate direct field(s) are forbidden: {duplicates}"
        )


def _needs_jobs(lines: list[str], job: str) -> list[str] | None:
    block = _field_block(lines, "needs")
    if block is None:
        return None
    inline, body = block
    if inline:
        value = inline.split("#", 1)[0].strip()
        if value in {"[]", "null", "~"}:
            return []
        if not (value.startswith("[") and value.endswith("]")):
            raise CiRealizationError(f"{job}: inline needs must be a simple job list")
        content = value[1:-1].strip()
        if not content:
            return []
        jobs = [item.strip(" '\"") for item in content.split(",")]
    else:
        jobs = []
        for line in body:
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            match = re.fullmatch(
                r"\s{4}-\s+([A-Za-z0-9_.-]+)(?:\s+#.*)?", line
            )
            if not match:
                raise CiRealizationError(
                    f"{job}: needs must be a simple block list of job names"
                )
            jobs.append(match.group(1))
    if any(not re.fullmatch(r"[A-Za-z0-9_.-]+", item) for item in jobs):
        raise CiRealizationError(f"{job}: needs contains an invalid job name")
    if len(jobs) != len(set(jobs)):
        raise CiRealizationError(f"{job}: needs contains duplicate jobs")
    return jobs


def _validate_global_variables(sections: dict[str, list[str]]) -> None:
    body = sections.get("variables")
    if body is None:
        return
    _assert_unique_direct_fields(body, "variables")
    if _field_block(body, "RUN_CI") is not None:
        raise CiRealizationError("RUN_CI must be supplied explicitly and may not have a YAML default")


def _validate_workflow(sections: dict[str, list[str]]) -> int:
    """Return the index of the exact workflow shape (0 opt-in only … 3 merge request events, see _WORKFLOW_GATES)."""
    body = sections.get("workflow")
    if body is None:
        raise CiRealizationError("workflow gate is missing")
    _assert_unique_direct_fields(body, "workflow")
    meaningful = [line.strip() for line in body if line.strip() and not line.strip().startswith("#")]
    if meaningful not in _WORKFLOW_GATES:
        raise CiRealizationError(
            "workflow must remain an exact RUN_CI=true opt-in gate (plus at most the post-merge "
            "push-to-ci exception, the prod CD rule, merge request events and the auto-deploy schedule)")
    return _SHAPE_OF_GATE[_WORKFLOW_GATES.index(meaningful)]


def _validate_include(sections: dict[str, list[str]]) -> bool:
    """True when the ONE allowed include is declared; any other include fails closed."""
    body = sections.get("include")
    if body is None:
        return False
    meaningful = [line.strip() for line in body if line.strip() and not line.strip().startswith("#")]
    if meaningful != [f"- local: {PROD_CD_INCLUDE}"]:
        raise CiRealizationError(
            f"CI includes are unsupported by the local assurance contract (only - local: {PROD_CD_INCLUDE})"
        )
    return True


def _check_prod_rules(owner: str, block: tuple[str, list[str]]) -> None:
    """Every rule item is `- if:` holding ALL prod CD conditions joined by && only."""
    inline, body = block
    items = [line.strip() for line in body if re.match(r"^ {4}-", line)]
    if inline.split("#", 1)[0].strip() or not items:
        raise CiRealizationError(f"{owner}: rules must be a non-empty block list")
    for item in items:
        match = _PROD_RULE_ITEM.fullmatch(item)
        clauses = [c.strip() for c in match.group(1).split("&&")] if match else []
        if not match or "||" in match.group(1) or any(c not in clauses for c in PROD_CD_CONDITIONS):
            raise CiRealizationError(
                f"{owner}: every rule must require push to protected main + PROD_CD_ENABLED: {item!r}"
            )


def _validate_prod_include(sections: dict[str, list[str]], text: str) -> None:
    """The include may only ADD jobs gated on the prod CD rule: no global keys, no override of
    a job/template of .gitlab-ci.yml, no extends outside itself, no !reference."""
    try:
        included = _top_level_sections(text)
    except AssuranceError as exc:
        raise CiRealizationError(f"{PROD_CD_INCLUDE}: {exc}") from exc
    if "!reference" in text:
        raise CiRealizationError(f"{PROD_CD_INCLUDE}: !reference is forbidden")
    for name, body in included.items():
        owner = f"{PROD_CD_INCLUDE}: {name}"
        if name in _RESERVED_SECTIONS:
            raise CiRealizationError(f"{PROD_CD_INCLUDE}: global {name} is forbidden")
        if name in sections:
            raise CiRealizationError(f"{owner}: may not define or override a .gitlab-ci.yml key")
        _assert_unique_direct_fields(body, owner)
        for parent in _extends(body, owner):
            if parent not in included:
                raise CiRealizationError(f"{owner}: extends {parent} outside {PROD_CD_INCLUDE}")
        block = _field_block(body, "rules")
        if block is not None:
            _check_prod_rules(owner, block)
        elif not name.startswith(".") and not _has_rules(included, name, frozenset()):
            raise CiRealizationError(f"{owner}: job without rules (prod CD rule required)")


def _load_prod_include(include_root: Path | None) -> str:
    path = (include_root or DEFAULT_CI_CONFIG.parent) / PROD_CD_INCLUDE
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CiRealizationError(f"cannot read CI include {PROD_CD_INCLUDE}: {exc}") from exc


def _has_rules(sections: dict[str, list[str]], name: str, seen: frozenset[str]) -> bool:
    body = sections.get(name)
    if body is None or name in seen:
        return False
    if _field_block(body, "rules") is not None:
        return True
    return any(_has_rules(sections, parent, seen | {name}) for parent in _extends(body, name))


def _validate_post_merge_scoping(sections: dict[str, list[str]]) -> None:
    """With the push-to-ci exception the workflow no longer gates by RUN_CI alone, so a job
    with no rules (own or inherited) would silently run on every merge. Fail closed."""
    unscoped = sorted(
        name
        for name in sections
        if not name.startswith(".")
        and name not in _RESERVED_SECTIONS
        and not _has_rules(sections, name, frozenset())
    )
    if unscoped:
        raise CiRealizationError(
            f"post-merge workflow exception admits jobs without rules: {unscoped}"
        )


def _validate_template(sections: dict[str, list[str]]) -> None:
    body = sections.get(ASSURANCE_TEMPLATE)
    if body is None:
        raise CiRealizationError(f"missing shared rule template {ASSURANCE_TEMPLATE}")
    _assert_unique_direct_fields(body, ASSURANCE_TEMPLATE)
    meaningful = [line.strip() for line in body if line.strip() and not line.strip().startswith("#")]
    if meaningful != ["rules:", f"- if: '{RUN_CONDITION}'"]:
        raise CiRealizationError(
            f"{ASSURANCE_TEMPLATE} must contain only the exact RUN_CI=true rule"
        )


def _validate_inherited_policy(
    sections: dict[str, list[str]], parent: str, job: str, ancestors: set[str]
) -> None:
    if parent == ASSURANCE_TEMPLATE:
        return
    if parent in ancestors:
        raise CiRealizationError(f"{job}: cyclic inherited template: {parent}")
    body = sections.get(parent)
    if body is None:
        raise CiRealizationError(f"{job}: inherited template is missing: {parent}")
    _assert_unique_direct_fields(body, parent)
    if _field_block(body, "rules") is not None:
        raise CiRealizationError(f"{job}: inherited template may not define rules: {parent}")
    if _scalar(body, "allow_failure") not in {None, "false"}:
        raise CiRealizationError(f"{job}: inherited allow_failure is forbidden: {parent}")
    if _scalar(body, "when") not in {None, "on_success"}:
        raise CiRealizationError(f"{job}: inherited when is forbidden: {parent}")
    if _field_block(body, "needs") is not None:
        raise CiRealizationError(f"{job}: inherited needs is forbidden: {parent}")
    if _field_block(body, "stage") is not None:
        raise CiRealizationError(f"{job}: inherited stage is forbidden: {parent}")
    next_ancestors = {*ancestors, parent}
    for ancestor in _extends(body, parent):
        _validate_inherited_policy(sections, ancestor, job, next_ancestors)


def _validate_job_policy(
    sections: dict[str, list[str]], job: str, stages: list[str]
) -> None:
    body = sections[job]
    _assert_unique_direct_fields(body, job)
    parents = _extends(body, job)
    if len(parents) != len(set(parents)):
        raise CiRealizationError(f"{job}: extends contains duplicate templates")
    if ASSURANCE_TEMPLATE not in parents:
        raise CiRealizationError(f"{job}: must extend {ASSURANCE_TEMPLATE}")
    for parent in parents:
        _validate_inherited_policy(sections, parent, job, set())
    if _field_block(body, "rules") is not None:
        raise CiRealizationError(f"{job}: local rules would override the shared rule template")
    if _scalar(body, "allow_failure") not in {None, "false"}:
        raise CiRealizationError(f"{job}: allow_failure must be absent or false")
    if _scalar(body, "when") not in {None, "on_success"}:
        raise CiRealizationError(f"{job}: when must be absent or on_success")
    needs = _needs_jobs(body, job)
    if needs is not None and BOOTSTRAP_JOB not in needs:
        raise CiRealizationError(f"{job}: needs must include {BOOTSTRAP_JOB}")
    stage = _scalar(body, "stage") or "test"
    if stage not in stages or stages.index(stage) <= stages.index(BOOTSTRAP_STAGE):
        raise CiRealizationError(f"{job}: must run after {BOOTSTRAP_STAGE}")


def _exact_nested_block(
    body: list[str], field: str, expected: list[str], owner: str
) -> None:
    block = _field_block(body, field)
    if block is None:
        raise CiRealizationError(f"{owner}: missing {field} contract")
    inline, lines = block
    meaningful = [
        line.strip()
        for line in lines
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if inline or meaningful != expected:
        raise CiRealizationError(f"{owner}: {field} must match the exact bootstrap contract")


def _validate_bootstrap(sections: dict[str, list[str]], stages: list[str]) -> None:
    body = sections.get(BOOTSTRAP_JOB)
    if body is None:
        raise CiRealizationError(f"missing bootstrap job {BOOTSTRAP_JOB}")
    _assert_unique_direct_fields(body, BOOTSTRAP_JOB)
    validate_required_jobs([BOOTSTRAP_JOB], f"{BOOTSTRAP_JOB}:\n" + "\n".join(body))
    if _scalar(body, "stage") != BOOTSTRAP_STAGE:
        raise CiRealizationError(f"{BOOTSTRAP_JOB}: must use the first stage")
    if _extends(body, BOOTSTRAP_JOB) != [ASSURANCE_TEMPLATE]:
        raise CiRealizationError(f"{BOOTSTRAP_JOB}: must extend only {ASSURANCE_TEMPLATE}")
    if _field_block(body, "rules") is not None:
        raise CiRealizationError(f"{BOOTSTRAP_JOB}: must inherit shared rules")
    if _scalar(body, "allow_failure") not in {None, "false"}:
        raise CiRealizationError(f"{BOOTSTRAP_JOB}: allow_failure must be absent or false")
    if _scalar(body, "when") not in {None, "on_success"}:
        raise CiRealizationError(f"{BOOTSTRAP_JOB}: when must be absent or on_success")
    if _field_block(body, "needs") is not None:
        raise CiRealizationError(f"{BOOTSTRAP_JOB}: needs is forbidden")
    _exact_nested_block(body, "variables", ['GIT_DEPTH: "0"'], BOOTSTRAP_JOB)
    _exact_nested_block(
        body,
        "script",
        [
            "- >-",
            "python3 -S scripts/ci/assurance_bootstrap.py run",
            '--pipeline-source "${CI_PIPELINE_SOURCE:-}"',
            '--mr-base "${CI_MERGE_REQUEST_DIFF_BASE_SHA:-}"',
            '--push-base "${CI_COMMIT_BEFORE_SHA:-}"',
            '--manual-base "${ASSURANCE_BASE_SHA:-}"',
            # Only used when the pipeline cannot supply a base (manual/web run, or the
            # first push of a branch); the derivation is recorded in base_source. TD-0123.
            '--default-branch "${CI_DEFAULT_BRANCH:-}"',
            '--head "${CI_COMMIT_SHA:-}"',
            f"--output {ARTIFACT_PATH}",
        ],
        BOOTSTRAP_JOB,
    )
    _exact_nested_block(
        body,
        "artifacts",
        ["when: always", "paths:", f"- {ARTIFACT_PATH}", "expire_in: 30 days"],
        BOOTSTRAP_JOB,
    )
    if stages[0] != BOOTSTRAP_STAGE:
        raise CiRealizationError(f"{BOOTSTRAP_STAGE} must be the first pipeline stage")


def validate_ci_realization(
    manifest: dict[str, Any],
    ci_text: str,
    required_jobs: Sequence[str] | None = None,
    *,
    include_root: Path | None = None,
    include_text: str | None = None,
) -> dict[str, Any]:
    """Prove manifest jobs are non-empty and cannot be path-rule skipped. The prod CD include
    is read from include_root (default: this repository) unless include_text is given."""
    all_jobs = manifest_jobs(manifest)
    selected = list(dict.fromkeys(required_jobs or all_jobs))
    unknown = sorted(set(selected) - set(all_jobs))
    if not selected or unknown:
        raise CiRealizationError(f"selected jobs must be non-empty manifest jobs: {unknown}")
    try:
        sections = _top_level_sections(ci_text)
    except AssuranceError as exc:
        raise CiRealizationError(str(exc)) from exc
    has_include = _validate_include(sections)
    _validate_global_variables(sections)
    shape = _validate_workflow(sections)
    post_merge = shape >= 1
    if has_include != (shape >= 2):
        raise CiRealizationError(f"the prod CD include ({PROD_CD_INCLUDE}) and the prod CD workflow rule come together")
    if has_include:
        _validate_prod_include(
            sections, include_text if include_text is not None else _load_prod_include(include_root)
        )
    _validate_template(sections)
    stage_lines = sections.get("stages")
    if stage_lines is None:
        raise CiRealizationError("stages definition is missing")
    stages = _top_level_list(stage_lines, "stages")
    _validate_bootstrap(sections, stages)
    for job in all_jobs:
        if job not in sections:
            raise CiRealizationError(f"{job}: missing")
        _validate_job_policy(sections, job, stages)
    if post_merge:
        _validate_post_merge_scoping(sections)
    try:
        validate_required_jobs(all_jobs, ci_text)
    except AssuranceError as exc:
        raise CiRealizationError(str(exc)) from exc
    return {
        "ok": True,
        "validation": "manifest-driven-unconditional-opt-in-v1",
        "execution_policy": "all_manifest_jobs_run_when_RUN_CI_true",
        "bootstrap_job": BOOTSTRAP_JOB,
        "bootstrap_stage": BOOTSTRAP_STAGE,
        "shared_rule_template": ASSURANCE_TEMPLATE,
        "required_job_count": len(selected),
        "required_jobs_validated": selected,
        "all_manifest_jobs_validated": all_jobs,
    }


def validate_ci_file(
    manifest_path: Path = DEFAULT_MANIFEST, ci_path: Path = DEFAULT_CI_CONFIG
) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    try:
        text = ci_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CiRealizationError(f"cannot read CI config {ci_path.name}: {exc}") from exc
    return validate_ci_realization(manifest, text, include_root=ci_path.parent)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--ci-config", type=Path, default=DEFAULT_CI_CONFIG)
    args = parser.parse_args(argv)
    try:
        payload = validate_ci_file(args.manifest, args.ci_config)
    except (AssuranceError, CiRealizationError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
