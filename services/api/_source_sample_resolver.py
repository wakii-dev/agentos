"""Resolve durable source samples by the intake builder's canonical source identity.

The same binding is consumed by intake dry-run and team trial. Object locators are
validated by the storage gateway before bytes are parsed; filenames never identify a
source. Recording-backed samples are dry-run stand-ins only.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from typing import Any

from fastapi import HTTPException

from ._intake_archive import expand_zip_single
from ._intake_dry_run_read import _read_capped_frame
from ._intake_sampling import sanitize_sample_filename
from ._source_sample_manifest import normalize_source_samples
from ._source_sample_storage import SourceSampleStorageError, get_source_sample_bytes
from services.runtime.ai._intake_build_parts import slugify
from services.runtime.content_formats import classify_content
from services.runtime.document_content import materialize_document
from services.runtime.operation_errors import OperationError


class SourceSampleResolutionError(ValueError):
    """An actionable source-keyed error; safe to translate to an HTTP detail."""

    def __init__(self, code: str, source_name: str, status_code: int = 422):
        super().__init__(f"{code}: {source_name}")
        self.code = code
        self.source_name = source_name
        self.status_code = status_code


@dataclass(frozen=True)
class SourceContract:
    name: str
    skill_id: str
    kind: str
    content_kind: str
    input_name: str | None
    output_name: str


@dataclass(frozen=True)
class LoadedSampleFile:
    filename: str
    content: bytes
    sheet_used: str | None
    value: Any


@dataclass
class SourceSampleBundle:
    contracts: dict[str, SourceContract]
    row_cap: int | None = None
    source_files: dict[str, list[LoadedSampleFile]] = field(default_factory=dict)
    source_values: dict[str, str] = field(default_factory=dict)
    headers: list[str] = field(default_factory=list)


@dataclass
class BoundSourceSamples:
    fixtures: dict[str, dict] = field(default_factory=dict)
    frames_by_source: dict[str, Any] = field(default_factory=dict)
    standin_outputs: dict[str, Any] = field(default_factory=dict)
    template_files: dict[str, bytes] = field(default_factory=dict)
    matched_inputs: list[str] = field(default_factory=list)
    raw_files: list[tuple[str, bytes]] = field(default_factory=list)


def _source_contracts(spec: dict) -> dict[str, SourceContract]:
    intake = spec.get("intake") if isinstance(spec.get("intake"), dict) else {}
    sources = intake.get("sources") if isinstance(intake.get("sources"), list) else []
    contracts: dict[str, SourceContract] = {}
    canonical_names: set[str] = set()
    for index, source in enumerate(sources):
        if not isinstance(source, dict) or source.get("role") == "output":
            continue
        kind = str(source.get("kind") or "")
        if kind not in {"file", "folder", "portal", "api"}:
            continue
        fallback = (f"file_{index}" if kind in {"file", "folder"} else
                    f"src_portal_{index}" if kind == "portal" else f"src_api_{index}")
        default_name = f"file {index}" if kind in {"file", "folder"} else (
            f"source {index}" if kind == "portal" else f"api {index}")
        name = str(source.get("name") or default_name)
        slug = slugify(name, fallback=fallback)
        if name in contracts or slug in canonical_names:
            raise SourceSampleResolutionError("AMBIGUOUS_SOURCE_SAMPLE", name)
        canonical_names.add(slug)
        content_kind = "document" if source.get("content_kind") == "document" else "table"
        input_name = f"{slug}_upload" if kind in {"file", "folder"} else (
            f"{slug}_url" if kind == "api" and content_kind == "document"
            and not str(source.get("url") or "").strip() else None)
        contracts[name] = SourceContract(
            name, slug, kind, content_kind, input_name, f"{slug}_data",
        )
    return contracts


def _read_value(filename: str, content: bytes, content_kind: str,
                sheet: str | None, row_cap: int | None, *,
                run_scope: str, source_name: str) -> Any:
    if content_kind == "document":
        descriptor = classify_content(filename, prefix=content[:512])
        if descriptor.shape != "document":
            raise SourceSampleResolutionError("SOURCE_SAMPLE_INVALID", filename, 409)
        return materialize_document(
            content, format_id=descriptor.id, filename=filename,
            run_id=run_scope,
            step_id=slugify(source_name, fallback="source"),
        )
    return _read_capped_frame(filename, content, row_cap=row_cap, sheet=sheet)


def _validated_filename(raw_name: Any, *, document: bool) -> str:
    if not isinstance(raw_name, str) or not raw_name or raw_name.startswith("."):
        raise ValueError("invalid sample filename")
    if "/" in raw_name or "\\" in raw_name or raw_name in {".", ".."}:
        raise ValueError("sample filename must be a basename")
    if document or raw_name.lower().endswith(".zip"):
        return raw_name
    return sanitize_sample_filename(raw_name)


def load_persisted_samples(
    spec: dict, tenant_id: str, session_id: str, *, phase: str = "dry_run",
    row_cap: int | None = None, source_names: set[str] | None = None,
) -> SourceSampleBundle:
    """Load and verify durable bytes, then parse each source's selected sheet.

    ``phase='trial'`` deliberately excludes portal stand-ins. A recording replay is
    authoritative in a real trial, including when a stand-in artifact exists.
    """
    if phase not in {"dry_run", "trial"}:
        raise ValueError("phase must be dry_run or trial")
    contracts = _source_contracts(spec)
    if source_names is not None:
        missing = source_names - contracts.keys()
        if missing:
            raise SourceSampleResolutionError("MISSING_SOURCE_BINDING", sorted(missing)[0])
        contracts = {name: contract for name, contract in contracts.items()
                     if name in source_names}
    manifest = normalize_source_samples(spec)
    bundle = SourceSampleBundle(contracts, row_cap=row_cap)
    run_scope = "source_sample_" + hashlib.sha256(
        f"{tenant_id}\0{session_id}".encode("utf-8")
    ).hexdigest()[:24]
    seen_headers: set[str] = set()
    file_count = 0
    for name, contract in contracts.items():
        entry = manifest.get(name)
        if (phase == "trial" and (contract.kind == "portal"
                or (contract.kind == "api" and contract.input_name is None))):
            continue
        if entry is None:
            legacy = (spec.get("sample_columns") or {}) if isinstance(spec.get("sample_columns"), dict) else {}
            legacy_key = f"intake:{name}"
            code = "SOURCE_SAMPLE_NOT_DURABLE" if legacy_key in legacy or contract.input_name in legacy else "MISSING_SOURCE_SAMPLE"
            raise SourceSampleResolutionError(code, name, 409 if code.endswith("NOT_DURABLE") else 422)
        kind = entry.get("kind")
        if kind == "url":
            if contract.kind != "api" or contract.content_kind != "document" or not contract.input_name:
                raise SourceSampleResolutionError("SOURCE_SAMPLE_INVALID", name, 409)
            input_name = entry.get("input_name")
            if input_name != contract.input_name:
                raise SourceSampleResolutionError("SOURCE_SAMPLE_INVALID", name, 409)
            value = entry.get("value")
            if not isinstance(value, str) or not value.strip():
                raise SourceSampleResolutionError("SOURCE_SAMPLE_INVALID", name, 409)
            bundle.source_values[name] = value.strip()
            continue
        expected_kind = "upload" if contract.kind in {"file", "folder"} else "fetch_standin"
        if kind != expected_kind or entry.get("content_kind") != contract.content_kind:
            raise SourceSampleResolutionError("SOURCE_SAMPLE_INVALID", name, 409)
        files = entry.get("files")
        if not isinstance(files, list) or not files:
            raise SourceSampleResolutionError("MISSING_SOURCE_SAMPLE", name)
        loaded: list[LoadedSampleFile] = []
        content_kind = str(entry.get("content_kind") or "table")
        for file_entry in files:
            if not isinstance(file_entry, dict):
                raise SourceSampleResolutionError("SOURCE_SAMPLE_INVALID", name, 409)
            file_count += 1
            if file_count > 12:
                raise SourceSampleResolutionError("TOO_MANY_FILES", name, 413)
            try:
                filename = _validated_filename(
                    file_entry.get("filename"), document=content_kind == "document",
                )
                content = get_source_sample_bytes(tenant_id, session_id, name, file_entry)
            except SourceSampleStorageError as exc:
                raise SourceSampleResolutionError(exc.code, name, exc.status_code) from exc
            except (HTTPException, ValueError) as exc:
                raise SourceSampleResolutionError("SOURCE_SAMPLE_INVALID", name, 409) from exc
            try:
                if content_kind != "document":
                    raw_name, content = expand_zip_single(filename, content)
                    filename = _validated_filename(raw_name, document=False)
                sheet = file_entry.get("sheet_used") or None
                value = _read_value(
                    filename, content, content_kind, sheet, row_cap,
                    run_scope=run_scope, source_name=name,
                )
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, dict) else {}
                raise SourceSampleResolutionError(
                    str(detail.get("error") or "SOURCE_SAMPLE_UNREADABLE"), name,
                    exc.status_code,
                ) from exc
            except (OperationError, ValueError) as exc:
                raise SourceSampleResolutionError("SOURCE_SAMPLE_UNREADABLE", name, 409) from exc
            loaded.append(LoadedSampleFile(filename, content, sheet, value))
            if hasattr(value, "columns"):
                for column in value.columns:
                    label = str(column)
                    if label not in seen_headers:
                        seen_headers.add(label)
                        bundle.headers.append(label)
        bundle.source_files[name] = loaded
    return bundle


def _selected_files(contract: SourceContract, files: list[LoadedSampleFile],
                    declaration: dict) -> list[LoadedSampleFile]:
    if str(declaration.get("type") or "").lower().endswith("[]"):
        return files
    if len(files) == 1:
        return files
    pattern = declaration.get("accept")
    if isinstance(pattern, str) and pattern.strip():
        matched = [item for item in files if fnmatchcase(item.filename, pattern.strip())]
        if len(matched) == 1:
            return matched
    raise SourceSampleResolutionError("AMBIGUOUS_SOURCE_SAMPLE", contract.name)


def bind_persisted_samples(bundle: SourceSampleBundle, definition: dict) -> BoundSourceSamples:
    """Bind loaded data to exact builder inputs and fetch outputs in a definition."""
    bound = BoundSourceSamples()
    steps = [s for s in definition.get("steps") or [] if isinstance(s, dict)]
    for name, contract in bundle.contracts.items():
        files = bundle.source_files.get(name)
        if name in bundle.source_values:
            matches = [
                (step, inp) for step in steps
                for inp in ((step.get("config") or {}).get("skill_spec") or {}).get("inputs") or []
                if isinstance(inp, dict) and inp.get("name") == contract.input_name
            ]
            if not matches:
                raise SourceSampleResolutionError("MISSING_SOURCE_BINDING", name)
            for step, _inp in matches:
                sid = str(step.get("id") or "")
                if sid:
                    bound.fixtures.setdefault(sid, {"inputs": {}})["inputs"][contract.input_name] = bundle.source_values[name]
                    bound.matched_inputs.append(contract.input_name)
            continue
        if not files:
            # Trial fetch inputs come from recording replay, never from a stand-in.
            continue
        bound.raw_files.extend((item.filename, item.content) for item in files)
        if contract.kind in {"portal", "api"}:
            matches = [
                step for step in steps
                if str(step.get("id") or "") == contract.skill_id
                and any(isinstance(out, dict) and out.get("name") == contract.output_name
                       for out in (((step.get("config") or {}).get("skill_spec") or {}).get("outputs") or []))
            ]
            if not matches:
                raise SourceSampleResolutionError("MISSING_SOURCE_BINDING", name)
            if len(matches) != 1 or len(files) != 1:
                raise SourceSampleResolutionError("AMBIGUOUS_SOURCE_SAMPLE", name)
            bound.standin_outputs[contract.output_name] = files[0].value
            bound.frames_by_source[name] = files[0].value
            continue
        matches = [
            (step, inp) for step in steps
            for inp in ((step.get("config") or {}).get("skill_spec") or {}).get("inputs") or []
            if isinstance(inp, dict) and inp.get("source") == "upload"
            and inp.get("name") == contract.input_name
        ]
        if not matches:
            raise SourceSampleResolutionError("MISSING_SOURCE_BINDING", name)
        for step, inp in matches:
            selected = _selected_files(contract, files, inp)
            values = []
            for item in selected:
                sheet = inp.get("sheet") or item.sheet_used
                pattern = inp.get("sheet_pattern")
                try:
                    value = (_read_capped_frame(item.filename, item.content,
                                                row_cap=bundle.row_cap, sheet=sheet,
                                                sheet_pattern=pattern)
                             if (sheet or pattern) and hasattr(item.value, "columns") else item.value)
                except HTTPException as exc:
                    detail = exc.detail if isinstance(exc.detail, dict) else {}
                    raise SourceSampleResolutionError(
                        str(detail.get("error") or "SOURCE_SAMPLE_UNREADABLE"), name,
                        exc.status_code,
                    ) from exc
                values.append(value)
            result = values if str(inp.get("type") or "").lower().endswith("[]") else values[0]
            sid = str(step.get("id") or "")
            if not sid:
                raise SourceSampleResolutionError("MISSING_SOURCE_BINDING", name)
            bound.fixtures.setdefault(sid, {"inputs": {}})["inputs"][contract.input_name] = result
            frame_key = name if name not in bound.frames_by_source else f"{name} · {sid}"
            if isinstance(result, list) and all(hasattr(item, "columns") for item in result):
                import pandas as pd

                # Header/duplicate-key validation needs one source-level view, including
                # keys repeated across two files in a folder source.
                bound.frames_by_source[frame_key] = pd.concat(result, ignore_index=True)
            else:
                bound.frames_by_source[frame_key] = result
            bound.matched_inputs.append(contract.input_name)
            if len(selected) == 1:
                bound.template_files[contract.input_name] = selected[0].content
    return bound


def trial_scalar_bindings(spec: dict | None) -> dict[str, dict]:
    """Trial-specific scalar values override reusable URL source samples by source."""
    samples = {
        name: entry for name, entry in normalize_source_samples(spec).items()
        if entry.get("kind") == "url"
    }
    explicit = spec.get("test_inputs") if isinstance(spec, dict) else None
    if isinstance(explicit, dict):
        samples.update({name: value for name, value in explicit.items()
                        if isinstance(name, str) and isinstance(value, dict)})
    return samples


__all__ = [
    "SourceSampleResolutionError", "SourceSampleBundle", "BoundSourceSamples",
    "load_persisted_samples", "bind_persisted_samples", "trial_scalar_bindings",
]
