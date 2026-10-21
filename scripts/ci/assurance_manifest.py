#!/usr/bin/env python3
"""Select deterministic assurance requirements from explicit changed paths.

This module is intentionally standard-library only and performs no remote calls.
It also provides a conservative local validator for required GitLab CI jobs.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
import unicodedata
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Iterable, Sequence

DEFAULT_MANIFEST = Path(__file__).with_name("assurance-manifest.json")
DEFAULT_CI_CONFIG = Path(__file__).resolve().parents[2] / ".gitlab-ci.yml"
# TD-0415(b): ratchet baseline of git-tracked paths that no class claims yet. Hold-or-shrink:
# a NEW unclassified tracked path fails, and so does a STALE entry (untracked or now classified).
DEFAULT_UNCLASSIFIED_BASELINE = Path(__file__).with_name("assurance-unclassified-baseline.txt")
_TOP_LEVEL_KEY = re.compile(r"^([A-Za-z0-9_.-]+):(?:\s*(?:#.*)?)?$")


class AssuranceError(ValueError):
    """A fail-closed manifest, path, or CI validation error."""


def normalize_repo_path(raw_path: str) -> str:
    """Return a safe normalized repository-relative path or raise."""
    if not isinstance(raw_path, str):
        raise AssuranceError("changed path must be a string")
    value = raw_path
    if not value or not value.strip():
        raise AssuranceError("changed path must not be empty")
    if value != value.strip():
        raise AssuranceError("changed path must not have leading or trailing whitespace")
    if "\x00" in value:
        raise AssuranceError("changed path must not contain NUL")
    if any(unicodedata.category(character) in {"Cc", "Cf"} for character in value):
        raise AssuranceError("changed path must not contain a control or format character")
    if PurePosixPath(value).is_absolute():
        raise AssuranceError(f"absolute changed path is not allowed: {raw_path!r}")
    windows_path = PureWindowsPath(value)
    if windows_path.drive or windows_path.is_absolute() or value.startswith(("//", "\\\\")):
        raise AssuranceError(f"absolute changed path is not allowed: {raw_path!r}")

    parts: list[str] = []
    for part in value.replace("\\", "/").split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise AssuranceError(f"path traversal is not allowed: {raw_path!r}")
        parts.append(part)
    if not parts:
        raise AssuranceError("changed path must identify a repository entry")
    return "/".join(parts)


def _string_list(value: Any, field: str, *, allow_empty: bool = False) -> list[str]:
    if not isinstance(value, list) or (not value and not allow_empty):
        qualifier = "a list" if allow_empty else "a non-empty list"
        raise AssuranceError(f"manifest {field} must be {qualifier}")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise AssuranceError(f"manifest {field} contains a non-string or empty value")
    if len(value) != len(set(value)):
        raise AssuranceError(f"manifest {field} contains duplicates")
    return value


def _validate_matcher(matcher: Any, field: str) -> None:
    if not isinstance(matcher, dict) or set(matcher) != {"kind", "value"}:
        raise AssuranceError(f"manifest {field} matcher must contain only kind and value")
    kind = matcher["kind"]
    value = matcher["value"]
    if kind not in {"exact", "prefix", "root_glob"}:
        raise AssuranceError(f"manifest {field} has unsupported matcher kind: {kind!r}")
    if not isinstance(value, str) or not value:
        raise AssuranceError(f"manifest {field} matcher value must be non-empty")
    if "\\" in value or ".." in value.split("/") or value.startswith("/"):
        raise AssuranceError(f"manifest {field} matcher is not safely repo-relative")
    if kind == "prefix" and not value.endswith("/"):
        raise AssuranceError(f"manifest {field} prefix matcher must end with '/'")
    if kind == "exact" and normalize_repo_path(value) != value:
        raise AssuranceError(f"manifest {field} exact matcher must already be normalized")
    if kind == "root_glob" and ("/" in value or value in {"*", "**"}):
        raise AssuranceError(f"manifest {field} root_glob must be a bounded root pattern")


def validate_manifest(manifest: Any) -> dict[str, Any]:
    """Validate and return a manifest object."""
    if not isinstance(manifest, dict):
        raise AssuranceError("manifest root must be an object")
    if manifest.get("schema_version") != 1:
        raise AssuranceError("manifest schema_version must be 1")
    if not isinstance(manifest.get("manifest_id"), str) or not manifest["manifest_id"]:
        raise AssuranceError("manifest_id must be a non-empty string")

    job_order = _string_list(manifest.get("job_order"), "job_order")
    evidence_order = _string_list(
        manifest.get("evidence_order"), "evidence_order", allow_empty=True
    )
    catalog = manifest.get("evidence_catalog")
    if not isinstance(catalog, dict) or set(catalog) != set(evidence_order):
        raise AssuranceError("evidence_catalog keys must exactly match evidence_order")
    for evidence_id, definition in catalog.items():
        if not isinstance(definition, dict) or definition.get("type") != "non_job":
            raise AssuranceError(f"evidence {evidence_id!r} must have type 'non_job'")
        if not isinstance(definition.get("description"), str) or not definition["description"]:
            raise AssuranceError(f"evidence {evidence_id!r} must have a description")
        if evidence_id in job_order:
            raise AssuranceError(f"evidence {evidence_id!r} must be distinct from jobs")

    classes = manifest.get("path_classes")
    if not isinstance(classes, list) or not classes:
        raise AssuranceError("manifest path_classes must be a non-empty list")
    fallback = manifest.get("docs_fallback")
    all_classes = [*classes, fallback]
    if not isinstance(fallback, dict):
        raise AssuranceError("manifest docs_fallback must be an object")

    class_ids: list[str] = []
    for index, path_class in enumerate(all_classes):
        field = "docs_fallback" if index == len(classes) else f"path_classes[{index}]"
        if not isinstance(path_class, dict):
            raise AssuranceError(f"manifest {field} must be an object")
        class_id = path_class.get("id")
        if not isinstance(class_id, str) or not class_id:
            raise AssuranceError(f"manifest {field}.id must be non-empty")
        class_ids.append(class_id)
        matchers = path_class.get("matchers")
        if not isinstance(matchers, list) or not matchers:
            raise AssuranceError(f"manifest {field}.matchers must be non-empty")
        for matcher in matchers:
            _validate_matcher(matcher, field)
        jobs = _string_list(
            path_class.get("required_jobs"), f"{field}.required_jobs", allow_empty=True
        )
        evidence = _string_list(
            path_class.get("required_evidence"),
            f"{field}.required_evidence",
            allow_empty=True,
        )
        if not jobs and not evidence:
            raise AssuranceError(f"manifest {field} must require a job or evidence")
        unknown_jobs = set(jobs) - set(job_order)
        unknown_evidence = set(evidence) - set(evidence_order)
        if unknown_jobs:
            raise AssuranceError(f"manifest {field} references unknown jobs: {sorted(unknown_jobs)}")
        if unknown_evidence:
            raise AssuranceError(
                f"manifest {field} references unknown evidence: {sorted(unknown_evidence)}"
            )
    if len(class_ids) != len(set(class_ids)):
        raise AssuranceError("manifest path class ids must be unique")
    return manifest


def load_manifest(path: Path | str = DEFAULT_MANIFEST) -> dict[str, Any]:
    manifest_path = Path(path)
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AssuranceError(f"cannot load manifest {manifest_path}: {exc}") from exc
    return validate_manifest(data)


def _matches(path: str, matcher: dict[str, str]) -> bool:
    kind = matcher["kind"]
    value = matcher["value"]
    if kind == "exact":
        return path == value
    if kind == "prefix":
        return path.startswith(value)
    return "/" not in path and fnmatch.fnmatchcase(path, value)


def _class_matches(path: str, path_class: dict[str, Any]) -> bool:
    return any(_matches(path, matcher) for matcher in path_class["matchers"])


def is_classified(path: str, manifest: dict[str, Any]) -> bool:
    """True when a primary class or the docs fallback claims ``path``."""
    return any(_class_matches(path, item) for item in manifest["path_classes"]) or (
        _class_matches(path, manifest["docs_fallback"])
    )


def load_unclassified_baseline(path: Path | str = DEFAULT_UNCLASSIFIED_BASELINE) -> list[str]:
    """Load the ratchet baseline; fail closed unless it is normalized, sorted and unique.

    An entry is either one tracked path or a FAMILY prefix ending in ``/`` that covers every
    tracked path below it (for a directory with no assurance job by design, see the file).
    """
    baseline_path = Path(path)
    try:
        lines = baseline_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise AssuranceError(f"cannot load unclassified baseline {baseline_path}: {exc}") from exc
    entries = [line for line in lines if line and not line.startswith("#")]
    for entry in entries:
        bare = entry.removesuffix("/")
        if not bare or normalize_repo_path(bare) != bare:
            raise AssuranceError(f"unclassified baseline entry is not normalized: {entry!r}")
    if entries != sorted(set(entries)):
        raise AssuranceError("unclassified baseline must be sorted and free of duplicates")
    return entries


def check_unclassified_baseline(
    tracked_paths: Iterable[str], manifest: dict[str, Any], baseline: Sequence[str]
) -> dict[str, list[str]]:
    """Compare tracked-but-unclassified paths with the ratchet baseline.

    ``new``   — unclassified tracked paths no baseline entry covers (classify them).
    ``stale`` — entries to delete: a path no longer tracked or now classified, a path already
    covered by a family prefix, or a family prefix that covers no unclassified tracked path.
    Both empty means the ratchet holds (hold-or-shrink).
    """
    unclassified = {path for path in set(tracked_paths) if not is_classified(path, manifest)}
    families = [entry for entry in baseline if entry.endswith("/")]
    exact = {entry for entry in baseline if not entry.endswith("/")}

    def in_family(path: str) -> bool:
        return any(path.startswith(family) for family in families)

    new = sorted(path for path in unclassified if path not in exact and not in_family(path))
    stale = {path for path in exact if path not in unclassified or in_family(path)}
    stale |= {fam for fam in families if not any(p.startswith(fam) for p in unclassified)}
    return {"new": new, "stale": sorted(stale)}


def select_requirements(
    changed_paths: Sequence[str], manifest: dict[str, Any]
) -> dict[str, Any]:
    """Map changed paths to an ordered additive assurance requirement union."""
    validate_manifest(manifest)
    if isinstance(changed_paths, (str, bytes)) or not changed_paths:
        raise AssuranceError("at least one explicit changed path is required")
    normalized_paths = sorted({normalize_repo_path(path) for path in changed_paths})
    if not normalized_paths:
        raise AssuranceError("at least one explicit changed path is required")

    classes = manifest["path_classes"]
    fallback = manifest["docs_fallback"]
    evaluations: list[dict[str, Any]] = []
    unknown: list[str] = []
    any_primary = False
    for path in normalized_paths:
        matched = [item["id"] for item in classes if _class_matches(path, item)]
        docs_candidate = _class_matches(path, fallback)
        if matched:
            any_primary = True
        elif not docs_candidate:
            unknown.append(path)
        evaluations.append(
            {
                "path": path,
                "primary_classes": matched,
                "docs_candidate": docs_candidate,
            }
        )
    if unknown:
        raise AssuranceError(f"unknown changed path(s): {', '.join(unknown)}")

    selected: list[dict[str, Any]]
    docs_fallback_applied = not any_primary
    if any_primary:
        matched_ids = {
            class_id
            for evaluation in evaluations
            for class_id in evaluation["primary_classes"]
        }
        selected = [item for item in classes if item["id"] in matched_ids]
    else:
        selected = [fallback]

    required_job_ids = {
        job for path_class in selected for job in path_class["required_jobs"]
    }
    required_evidence_ids = {
        evidence
        for path_class in selected
        for evidence in path_class["required_evidence"]
    }
    jobs = [job for job in manifest["job_order"] if job in required_job_ids]
    evidence_ids = [
        item for item in manifest["evidence_order"] if item in required_evidence_ids
    ]
    if not jobs and not evidence_ids:
        raise AssuranceError("selection produced no assurance requirements")

    for evaluation in evaluations:
        evaluation["contributes_requirements"] = bool(evaluation["primary_classes"]) or (
            docs_fallback_applied and evaluation["docs_candidate"]
        )
    evidence = [
        {"id": item, **manifest["evidence_catalog"][item]} for item in evidence_ids
    ]
    return {
        "ok": True,
        "schema_version": manifest["schema_version"],
        "manifest_id": manifest["manifest_id"],
        "changed_paths": normalized_paths,
        "path_evaluations": evaluations,
        "selected_path_classes": [item["id"] for item in selected],
        "docs_fallback_applied": docs_fallback_applied,
        "required_jobs": jobs,
        "required_evidence": evidence,
    }


def _top_level_sections(text: str) -> dict[str, list[str]]:
    if "\t" in text:
        raise AssuranceError("CI config contains tab indentation")
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        top_level = bool(line) and not line[0].isspace()
        match = _TOP_LEVEL_KEY.match(line) if top_level else None
        if match:
            current = match.group(1)
            if current in sections:
                raise AssuranceError(f"CI config contains duplicate top-level key: {current}")
            sections[current] = []
        elif top_level and not line.lstrip().startswith("#"):
            raise AssuranceError(f"CI config contains unsupported top-level syntax: {line!r}")
        elif current is not None:
            sections[current].append(line)
        elif line.strip() and not line.lstrip().startswith("#"):
            raise AssuranceError("CI config contains content before its first top-level key")
    return sections


def _field_block(lines: list[str], field: str) -> tuple[str, list[str]] | None:
    pattern = re.compile(rf"^  {re.escape(field)}:(.*)$")
    for index, line in enumerate(lines):
        match = pattern.match(line)
        if not match:
            continue
        end = index + 1
        while end < len(lines):
            candidate = lines[end]
            if candidate.strip() and not candidate.lstrip().startswith("#"):
                indent = len(candidate) - len(candidate.lstrip(" "))
                if indent <= 2:
                    break
            end += 1
        return match.group(1).strip(), lines[index + 1 : end]
    return None


def _has_executable_script(lines: list[str]) -> bool:
    script = _field_block(lines, "script")
    if script is None:
        return False
    inline, body = script
    if inline and inline not in {"[]", "{}", "null", "~"}:
        return True
    return any(
        line.strip() and not line.lstrip().startswith("#") and line.strip() != "-"
        for line in body
    )


def _is_universally_skipped(lines: list[str]) -> bool:
    direct_when = _field_block(lines, "when")
    if direct_when and direct_when[0].split("#", 1)[0].strip(" '\"") == "never":
        return True
    rules = _field_block(lines, "rules")
    if rules is None:
        return False
    inline, body = rules
    if inline in {"[]", "{}", "null", "~"}:
        return True

    rule_groups: list[list[str]] = []
    current: list[str] | None = None
    for line in body:
        if re.match(r"^    -(?:\s|$)", line):
            current = [line]
            rule_groups.append(current)
        elif current is not None:
            current.append(line)
    if not rule_groups:
        raise AssuranceError("required CI job has unsupported or empty rules")
    for group in rule_groups:
        when_never = any(
            re.match(r"^\s*(?:-\s*)?when:\s*['\"]?never['\"]?(?:\s*#.*)?$", line)
            for line in group
        )
        if not when_never:
            return False
    return True


def validate_required_jobs(required_jobs: Iterable[str], ci_text: str) -> list[str]:
    """Validate that required jobs exist, can run, and have a non-empty script."""
    ordered_jobs = list(dict.fromkeys(required_jobs))
    if not ordered_jobs:
        raise AssuranceError("CI validation requires at least one job")
    sections = _top_level_sections(ci_text)
    errors: list[str] = []
    for job in ordered_jobs:
        body = sections.get(job)
        if body is None:
            errors.append(f"{job}: missing")
            continue
        if not any(line.strip() and not line.lstrip().startswith("#") for line in body):
            errors.append(f"{job}: empty definition")
            continue
        if not _has_executable_script(body):
            errors.append(f"{job}: missing or empty script")
        try:
            if _is_universally_skipped(body):
                errors.append(f"{job}: universally skipped")
        except AssuranceError as exc:
            errors.append(f"{job}: {exc}")
    if errors:
        raise AssuranceError("invalid required CI jobs: " + "; ".join(errors))
    return ordered_jobs


def validate_ci_config(
    manifest: dict[str, Any], ci_config: Path | str = DEFAULT_CI_CONFIG
) -> dict[str, Any]:
    """Validate every job referenced by the canonical manifest against local CI."""
    validate_manifest(manifest)
    referenced = {
        job
        for path_class in [*manifest["path_classes"], manifest["docs_fallback"]]
        for job in path_class["required_jobs"]
    }
    ordered = [job for job in manifest["job_order"] if job in referenced]
    path = Path(ci_config)
    try:
        ci_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise AssuranceError(f"cannot read CI config {path}: {exc}") from exc
    validated = validate_required_jobs(ordered, ci_text)
    return {
        "ok": True,
        "validation": "local-stdlib-structural",
        "ci_config": path.name,
        "required_job_count": len(validated),
        "required_jobs_validated": validated,
    }


def _emit(payload: dict[str, Any], *, pretty: bool, stream: Any = sys.stdout) -> None:
    kwargs = {"ensure_ascii": False, "sort_keys": True}
    if pretty:
        kwargs["indent"] = 2
    else:
        kwargs["separators"] = (",", ":")
    print(json.dumps(payload, **kwargs), file=stream)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--pretty", action="store_true")
    commands = parser.add_subparsers(dest="command")

    select = commands.add_parser("select", help="select requirements for changed paths")
    select.add_argument("paths", nargs="*", help="explicit repository-relative changed paths")
    select.add_argument("--validate-ci", action="store_true")
    select.add_argument("--ci-config", type=Path, default=DEFAULT_CI_CONFIG)

    validate = commands.add_parser("validate-ci", help="validate manifest jobs in local CI")
    validate.add_argument("--ci-config", type=Path, default=DEFAULT_CI_CONFIG)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        manifest = load_manifest(args.manifest)
        if args.command == "select":
            payload = select_requirements(args.paths, manifest)
            if args.validate_ci:
                payload["ci_validation"] = validate_ci_config(manifest, args.ci_config)
        elif args.command == "validate-ci":
            payload = validate_ci_config(manifest, args.ci_config)
        else:
            raise AssuranceError("a command and at least one explicit changed path are required")
    except AssuranceError as exc:
        _emit({"ok": False, "error": str(exc)}, pretty=False, stream=sys.stderr)
        return 2
    _emit(payload, pretty=args.pretty)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
