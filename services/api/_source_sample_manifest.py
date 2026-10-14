"""Canonical source-sample manifest and safe restore projection."""
from __future__ import annotations

import hashlib
import json
from typing import Any


def normalize_source_samples(spec: dict | None) -> dict[str, dict[str, Any]]:
    """Read the discriminated manifest, including pre-feature URL entries.

    Legacy ``{input_name, value, format}`` remains readable as ``kind=url`` and
    keeps its original input identity. The input is never mutated.
    """
    raw = spec.get("source_samples") if isinstance(spec, dict) else None
    if not isinstance(raw, dict):
        return {}
    normalized: dict[str, dict[str, Any]] = {}
    for source_name, entry in raw.items():
        if not isinstance(source_name, str) or not isinstance(entry, dict):
            continue
        if entry.get("kind") in {"upload", "url", "fetch_standin"}:
            normalized[source_name] = dict(entry)
        elif isinstance(entry.get("value"), str) and entry.get("format") == "uri":
            normalized[source_name] = {
                **entry, "kind": "url", "content_kind": "document", "revision": 0,
            }
    return normalized


def public_source_samples(spec: dict | None) -> dict[str, dict[str, Any]]:
    """Return display/readiness metadata without a storage locator or credential."""
    public: dict[str, dict[str, Any]] = {}
    for source_name, entry in normalize_source_samples(spec).items():
        if entry.get("kind") == "url":
            public[source_name] = {
                key: entry[key] for key in
                ("kind", "content_kind", "revision", "input_name", "value", "format")
                if key in entry
            }
            continue
        files = entry.get("files") if isinstance(entry.get("files"), list) else []
        public[source_name] = {
            "kind": entry.get("kind"),
            "content_kind": entry.get("content_kind"),
            "revision": entry.get("revision", 0),
            "files": [
                {key: file[key] for key in
                 ("sample_id", "filename", "sha256", "size_bytes", "content_type", "sheet_used")
                 if key in file}
                for file in files if isinstance(file, dict)
            ],
        }
    return public


def source_sample_fingerprint(spec: dict | None) -> str:
    """Stable content fingerprint; object locators are intentionally excluded."""
    entries: list[dict[str, Any]] = []
    for source_name, entry in sorted(normalize_source_samples(spec).items()):
        files = entry.get("files") if isinstance(entry.get("files"), list) else []
        entries.append({
            "source_name": source_name,
            "kind": entry.get("kind"),
            "revision": entry.get("revision", 0),
            "value": entry.get("value") if entry.get("kind") == "url" else None,
            "files": [
                {"sha256": file.get("sha256"), "sheet_used": file.get("sheet_used")}
                for file in files if isinstance(file, dict)
            ],
        })
    encoded = json.dumps(entries, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


__all__ = ["normalize_source_samples", "public_source_samples", "source_sample_fingerprint"]
