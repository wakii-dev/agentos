"""Single transaction writer for source samples and sample-column projections."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from ._intake_column_gate import apply_sheet_choice
from ._intake_sampling import merge_sample_columns
from ._source_sample_manifest import normalize_source_samples
from ._teams_trial_transitions import mutate_with_trial_invalidation

_SPEC_KEY = "intake_spec"


def _source_name(spec: dict, source_name: str, slot_id: str) -> str:
    if slot_id.startswith("intake:") and source_name.strip() and source_name.strip() != slot_id[len("intake:"):]:
        raise HTTPException(422, {"error": "SOURCE_SAMPLE_SOURCE_MISMATCH"})
    name = source_name.strip() or (
        slot_id[len("intake:"):] if slot_id.startswith("intake:") else ""
    )
    if not name:
        slot = (spec.get("sample_columns") or {}).get(slot_id)
        entries = slot.get("files") if isinstance(slot, dict) else None
        found = {
            file.get("source_name") for file in entries or []
            if isinstance(file, dict) and isinstance(file.get("source_name"), str)
        }
        if len(found) == 1:
            name = next(iter(found))
    if not name or len(name) > 240:
        raise HTTPException(422, {"error": "MISSING_SOURCE_IDENTITY"})
    intake = spec.get("intake") if isinstance(spec.get("intake"), dict) else {}
    sources = intake.get("sources") if isinstance(intake.get("sources"), list) else []
    if sources and not any(
        isinstance(src, dict) and src.get("name") == name and src.get("role") != "output"
        for src in sources
    ):
        raise HTTPException(422, {"error": "SOURCE_SAMPLE_SOURCE_MISMATCH", "source_name": name})
    return name


def _next_revision(spec: dict) -> int:
    prior = spec.get("source_sample_revision", 0)
    if isinstance(prior, bool) or not isinstance(prior, int) or prior < 0:
        raise HTTPException(409, {"error": "SOURCE_SAMPLE_REVISION_INVALID"})
    return prior + 1


def _source_kind(spec: dict, source_name: str, content_kind: str) -> str:
    intake = spec.get("intake") if isinstance(spec.get("intake"), dict) else {}
    sources = intake.get("sources") if isinstance(intake.get("sources"), list) else []
    source = next(
        (src for src in sources if isinstance(src, dict) and src.get("name") == source_name),
        None,
    )
    if isinstance(source, dict) and source.get("kind") not in {"file", "folder"}:
        if content_kind == "table":
            return "fetch_standin"
        raise HTTPException(422, {"error": "SOURCE_SAMPLE_SOURCE_MISMATCH", "source_name": source_name})
    return "upload"


def persist_uploaded_sample(
    store: Any, tenant_id: str, session_id: str, *, source_name: str,
    slot_id: str, file_entry: dict, projection: dict[str, Any], content_kind: str,
    upload_binding: dict[str, Any] | None = None,
) -> tuple[dict, list[dict]]:
    """Replace same-name sample or append a new file; invalidate verdict atomically.

    Returns the committed spec and obsolete object references to clean up after
    commit. Caller owns the object write and compensates if this transaction fails.
    """
    obsolete: list[dict] = []

    def mutate(blob: dict[str, Any]) -> dict[str, Any]:
        spec = blob.get(_SPEC_KEY)
        spec = dict(spec) if isinstance(spec, dict) else {}
        name = _source_name(spec, source_name, slot_id)
        manifest = normalize_source_samples(spec)
        prior = manifest.get(name, {})
        prior_files = prior.get("files") if isinstance(prior.get("files"), list) else []
        obsolete.extend(
            file for file in prior_files
            if isinstance(file, dict) and file.get("filename") == file_entry["filename"]
        )
        files = [
            file for file in prior_files
            if isinstance(file, dict) and file.get("filename") != file_entry["filename"]
        ] + [file_entry]
        revision = _next_revision(spec)
        manifest[name] = {
            "kind": _source_kind(spec, name, content_kind),
            "content_kind": content_kind,
            "revision": revision,
            "files": files,
        }
        # A legacy metadata-only slot has no durable bytes behind its old files.
        # The first durable upload replaces that projection instead of mixing stale
        # columns/files into a picker that would imply those old bytes are runnable.
        base_spec = spec
        if not prior_files:
            sample_map = dict(spec.get("sample_columns") or {})
            sample_map.pop(slot_id, None)
            base_spec = {**spec, "sample_columns": sample_map}
        next_spec = merge_sample_columns(base_spec, slot_id, projection)
        next_spec.update(source_samples=manifest, source_sample_revision=revision)
        patch: dict[str, Any] = {_SPEC_KEY: next_spec}
        if upload_binding is not None:
            bindings = dict(blob.get("upload_bindings") or {})
            bindings[name] = upload_binding
            patch["upload_bindings"] = bindings
            patch.update({
                "uploaded_file_name": file_entry["filename"],
                "uploaded_file_key": file_entry["object_key"],
                "uploaded_file_backend": "minio",
                "uploaded_file_path": None,
            })
        return patch

    patch = mutate_with_trial_invalidation(store, session_id, tenant_id, mutate)
    return patch[_SPEC_KEY], obsolete


def remove_source_sample(
    store: Any, tenant_id: str, session_id: str, *,
    slot_id: str, filename: str = "", source_name: str = "",
) -> tuple[dict, list[dict], str]:
    """Remove one file or a source set, including document-only manifest entries."""
    obsolete: list[dict] = []
    resolved: list[str] = []

    def mutate(blob: dict[str, Any]) -> dict[str, Any]:
        spec = blob.get(_SPEC_KEY)
        spec = dict(spec) if isinstance(spec, dict) else {}
        name = source_name.strip() or (
            slot_id[len("intake:"):] if slot_id.startswith("intake:") else ""
        )
        if not name:
            slot = (spec.get("sample_columns") or {}).get(slot_id)
            entries = slot.get("files") if isinstance(slot, dict) else None
            found = {
                file.get("source_name") for file in entries or []
                if isinstance(file, dict) and isinstance(file.get("source_name"), str)
            }
            if len(found) > 1:
                raise HTTPException(422, {"error": "AMBIGUOUS_SOURCE_SAMPLE"})
            name = next(iter(found)) if found else ""
        if name:
            name = _source_name(spec, name, slot_id)
        resolved.append(name)
        manifest = normalize_source_samples(spec)
        prior = manifest.get(name, {})
        prior_files = prior.get("files") if isinstance(prior.get("files"), list) else []
        obsolete.extend(
            file for file in prior_files if isinstance(file, dict)
            and (not filename or file.get("filename") == filename)
        )
        files = [
            file for file in prior_files if isinstance(file, dict)
            and filename and file.get("filename") != filename
        ]
        revision = _next_revision(spec)
        if files:
            manifest[name] = {**prior, "files": files, "revision": revision}
        else:
            manifest.pop(name, None)
        sample_map = dict(spec.get("sample_columns") or {})
        slot = sample_map.get(slot_id)
        if not filename:
            sample_map.pop(slot_id, None)
        elif isinstance(slot, dict):
            from ._intake_slot_shape import slot_column_meta, slot_columns

            entries = slot.get("files")
            if isinstance(entries, list):
                remaining = [
                    file for file in entries if isinstance(file, dict)
                    and file.get("filename") != filename
                ]
                if remaining:
                    sample_map[slot_id] = {
                        **slot, "files": remaining,
                        "columns": slot_columns(remaining),
                        "column_meta": slot_column_meta(remaining),
                    }
                else:
                    sample_map.pop(slot_id, None)
            elif not slot.get("filename") or slot.get("filename") == filename:
                # Legacy shapes (TD-0005): no ``files[]``. A single-file slot
                # (``{filename, columns}``) clears only on ITS filename; a columns-only
                # projection names no file at all, so no delete could ever target it —
                # it has no durable bytes behind it, so any delete on the slot clears
                # it instead of a silent no-op (GitLab #1599).
                sample_map.pop(slot_id, None)
        next_spec = {
            **spec, "sample_columns": sample_map,
            "source_samples": manifest, "source_sample_revision": revision,
        }
        patch: dict[str, Any] = {_SPEC_KEY: next_spec}
        if prior.get("content_kind") == "document":
            bindings = dict(blob.get("upload_bindings") or {})
            binding = bindings.get(name)
            if not filename or (
                isinstance(binding, dict) and binding.get("filename") == filename
            ):
                bindings.pop(name, None)
                patch["upload_bindings"] = bindings
                if any(file.get("object_key") == blob.get("uploaded_file_key") for file in obsolete):
                    patch.update({
                        "uploaded_file_name": None, "uploaded_file_key": None,
                        "uploaded_file_backend": None, "uploaded_file_path": None,
                    })
        return patch

    patch = mutate_with_trial_invalidation(store, session_id, tenant_id, mutate)
    return patch[_SPEC_KEY], obsolete, resolved[0]


def choose_source_sample_sheet(
    store: Any, tenant_id: str, session_id: str, *,
    slot_id: str, sheets: list[str], filename: str,
) -> dict:
    """Change column projection and artifact sheet(s) under one locked invalidation.

    Accepts ONE sheet or SEVERAL of the same workbook (a reference list + a data sheet
    feeding one flow). The pick is delegated to ``apply_sheet_choice`` — which unions the
    chosen sheets' headers and binds N sheets → N ingest producers (R-2) — then the
    source-sample manifest revision is bumped so a resumed trial re-reads the new
    projection. ``sheet_used`` is the first pick; ``sheets_used`` lists them all when > 1."""
    picked = [s.strip() for s in sheets if isinstance(s, str) and s.strip()]
    if not picked:
        raise HTTPException(400, {"error": "SHEET_NOT_SELECTABLE", "detail": "chưa chọn sheet nào"})

    def mutate(blob: dict[str, Any]) -> dict[str, Any]:
        spec = blob.get(_SPEC_KEY)
        spec = dict(spec) if isinstance(spec, dict) else {}
        name = _source_name(spec, "", slot_id)
        next_spec, error = apply_sheet_choice(spec, slot_id, picked, filename)
        if error or not isinstance(next_spec, dict):
            raise HTTPException(400, {"error": "SHEET_NOT_SELECTABLE", "detail": error})
        manifest = normalize_source_samples(next_spec)
        entry = manifest.get(name)
        if not isinstance(entry, dict) or not isinstance(entry.get("files"), list):
            raise HTTPException(409, {"error": "SOURCE_SAMPLE_NOT_DURABLE", "source_name": name})
        matched = [
            file for file in entry["files"] if isinstance(file, dict)
            and (not filename or file.get("filename") == filename)
        ]
        if len(matched) != 1:
            raise HTTPException(422, {"error": "AMBIGUOUS_SOURCE_SAMPLE", "source_name": name})
        revision = _next_revision(next_spec)

        def _mark(file: dict) -> dict:
            out = {**file, "sheet_used": picked[0]}
            if len(picked) > 1:
                out["sheets_used"] = picked
            else:
                out.pop("sheets_used", None)
            return out

        manifest[name] = {
            **entry, "revision": revision,
            "files": [
                _mark(file) if file is matched[0] else file
                for file in entry["files"]
            ],
        }
        next_spec.update(source_samples=manifest, source_sample_revision=revision)
        return {_SPEC_KEY: next_spec}

    patch = mutate_with_trial_invalidation(store, session_id, tenant_id, mutate)
    return patch[_SPEC_KEY]


def persist_source_url(
    store: Any, tenant_id: str, session_id: str, *,
    source_name: str, input_name: str, value: str, format: str,
) -> tuple[dict, list[dict]]:
    """Persist a URL source sample using the same revision/invalidation writer."""
    obsolete: list[dict] = []

    def mutate(blob: dict[str, Any]) -> dict[str, Any]:
        spec = blob.get(_SPEC_KEY)
        if not isinstance(spec, dict):
            raise HTTPException(409, {"error": "INTAKE_NOT_READY"})
        name = _source_name(spec, source_name, f"intake:{source_name}")
        manifest = normalize_source_samples(spec)
        prior = manifest.get(name, {})
        prior_files = prior.get("files") if isinstance(prior.get("files"), list) else []
        obsolete.extend(
            file for file in prior_files if isinstance(file, dict)
        )
        revision = _next_revision(spec)
        manifest[name] = {
            "kind": "url", "content_kind": "document", "revision": revision,
            "input_name": input_name, "value": value, "format": format,
        }
        sample_map = dict(spec.get("sample_columns") or {})
        sample_map.pop(f"intake:{name}", None)
        next_spec = {
            **spec, "sample_columns": sample_map,
            "source_samples": manifest, "source_sample_revision": revision,
        }
        patch: dict[str, Any] = {_SPEC_KEY: next_spec}
        if obsolete:
            bindings = dict(blob.get("upload_bindings") or {})
            bindings.pop(name, None)
            patch["upload_bindings"] = bindings
            if any(file.get("object_key") == blob.get("uploaded_file_key") for file in obsolete):
                patch.update({
                    "uploaded_file_name": None, "uploaded_file_key": None,
                    "uploaded_file_backend": None, "uploaded_file_path": None,
                })
        return patch

    patch = mutate_with_trial_invalidation(store, session_id, tenant_id, mutate)
    return patch[_SPEC_KEY], obsolete


__all__ = [
    "persist_uploaded_sample", "remove_source_sample", "choose_source_sample_sheet",
    "persist_source_url",
]
