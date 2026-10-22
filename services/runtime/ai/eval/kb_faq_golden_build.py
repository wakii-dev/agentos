"""Build the FAQ-generation golden (kb-faq-admin-restore R-1, T-1).

    # 1. extract — READ-ONLY from the v3 CI DB + source bucket into the local data dir,
    #    then rewrite the tracked manifest with hashes / sizes / section counts:
    KB_FAQ_GOLDEN_SOURCE_DSN=… KB_FAQ_GOLDEN_SOURCE_S3_{ENDPOINT,BUCKET,ACCESS_KEY,SECRET_KEY}=… \
    python -m services.runtime.ai.eval.kb_faq_golden_build extract --data-dir tmp/kb-faq-golden-data
    # 2. push / pull the bundle to / from the access-controlled eval bucket (OQ-3):
    KB_FAQ_GOLDEN_EVAL_S3_{ENDPOINT,ACCESS_KEY,SECRET_KEY}=… … kb_faq_golden_build push|pull
    # 3. check — manifest valid, data dir matches it; print the v2-Sonnet baseline:
    python -m services.runtime.ai.eval.kb_faq_golden_build check --data-dir tmp/kb-faq-golden-data

The manifest's hand-written part is the SELECTION (which v3 document ids, their role
and pair group, the reference periods). ``extract`` adds the derived metadata only —
no title, no text (OQ-3). Everything the run and the scorer need beyond that lives in
the data dir, laid out by :mod:`.kb_faq_golden_data`.

Reference sets come from ``kb_faq`` rows with ``origin='generated'`` that the ETL
carried from v2, split by creation time (``reference_periods``): ``v2_sonnet`` (the
10-09 batch, RCA §2.2 period A), ``v2_gemma`` (period B) and ``v3_gemma`` (doc 308).
A document with no Sonnet set of its own borrows the set of a pair partner whose
extracted content is byte-identical (``sonnet_reference_from``) — the same words, so
the same reference.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

from . import kb_faq_golden_data as gd
from . import kb_faq_golden_source as src


def map_reference_section(faq: Mapping[str, Any],
                          sections: list[dict[str, Any]]) -> str | None:
    """Golden section id of a reference FAQ: stored ord (path-checked), else the first
    section that contains one of its answer spans verbatim, else ``None``."""
    ord_ = faq.get("section_ord")
    if isinstance(ord_, int) and 0 <= ord_ < len(sections):
        sec = sections[ord_]
        if not faq.get("section_path") or gd.norm_text(sec["path"]) == gd.norm_text(
                faq.get("section_path")):
            return sec["id"]
    spans = [gd.norm_text(s) for s in faq.get("answer_spans") or [] if str(s).strip()]
    for sec in sections:
        body = gd.norm_text(sec["text"])
        if any(span and span in body for span in spans):
            return sec["id"]
    return None


def _ext(object_key: str) -> str:
    return PurePosixPath(str(object_key or "")).suffix.lower()


def assemble(selection: Mapping[str, Any], rows: src.SourceRows,
             files: Mapping[int, bytes]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Pure core of ``extract``: ``(manifest, {data-dir relative path: bytes})``.

    ``files`` maps v3 id → original bytes. Deterministic: same input, same bytes.
    """
    gd.validate_manifest(selection)
    periods = selection.get("reference_periods") or {}
    prefix = str((selection.get("object_store") or {}).get("prefix") or "")
    docs_by_id = {int(d["id"]): d for d in rows.documents}
    bundle: dict[str, bytes] = {}
    meta: dict[str, Any] = {}
    out_docs: list[dict[str, Any]] = []
    sections_of: dict[str, list[dict[str, Any]]] = {}
    for doc in selection["documents"]:
        key, v3 = doc["key"], int(doc["v3_id"])
        row = docs_by_id[v3]
        data = files.get(v3)
        if data is None:
            raise src.SourceError(f"{key}: original file missing from the source bucket")
        sections = gd.sections_from_content(key, str(row.get("content") or ""))
        sections_of[key] = sections
        refs: dict[str, list[dict[str, Any]]] = {name: [] for name in gd.REFERENCE_SETS}
        for faq in (f for f in rows.faqs if int(f["source_document_id"]) == v3):
            name = src.reference_set(faq.get("created_at"), periods)
            if name not in refs:
                continue
            refs[name].append({
                "id": int(faq["id"]), "question": faq["question"], "answer": faq["answer"],
                "answer_spans": list(faq.get("answer_spans") or []),
                "section": map_reference_section(faq, sections),
                "status": faq["status"], "edited": bool(faq.get("edited"))})
        entry = {**{k: v for k, v in doc.items()},
                 "ext": _ext(row.get("object_key")), "mime": str(row.get("mime_type") or ""),
                 "sha256": gd.sha256_bytes(data), "size": len(data),
                 "content_sha256": gd.sha256_text(str(row.get("content") or "")),
                 "sections": len(sections), "v2_id": rows.idmap.get(v3),
                 "reference_counts": {n: len(v) for n, v in refs.items()}}
        entry["objects"] = {"file": prefix + gd.rel_file(entry),
                            "sections": prefix + gd.rel_sections(key),
                            "references": prefix + gd.rel_references(key)}
        out_docs.append(entry)
        bundle[gd.rel_file(entry)] = data
        bundle[gd.rel_sections(key)] = gd.dumps(sections).encode("utf-8")
        bundle[gd.rel_references(key)] = gd.dumps(refs).encode("utf-8")
        meta[key] = {"title": row.get("title") or "",
                     "filename": PurePosixPath(str(row.get("object_key") or key)).name,
                     "mime": entry["mime"]}
    _borrow_sonnet(out_docs, selection)
    bundle[gd.rel_meta()] = gd.dumps(meta).encode("utf-8")
    manifest = {**{k: v for k, v in selection.items() if k != "documents"},
                "documents": out_docs}
    gd.validate_manifest(manifest, require_derived=True)
    return manifest, bundle


def _borrow_sonnet(docs: list[dict[str, Any]], selection: Mapping[str, Any]) -> None:
    """``sonnet_reference_from`` + ``sonnet_reference_mode`` for every document.

    ``own`` — the document carries its own v2-Sonnet set. ``identical`` — a pair partner
    with byte-identical extracted content carries it. ``pair`` — the same policy in a
    different file (e.g. docx v2 ↔ PDF v3): the partner with the most Sonnet FAQ, ties
    by key; its spans may not be locatable verbatim, so coverage falls back to token
    overlap (``kb_faq_golden_metrics.spans_overlap``). ``None`` — no v2-Sonnet reference.
    """
    by_key = gd.by_key(docs)
    members = {m: g.get("members") or [] for g in selection.get("pairs") or []
               for m in g.get("members") or []}
    for doc in docs:
        doc["sonnet_reference_from"], doc["sonnet_reference_mode"] = None, None
        if doc["reference_counts"].get(gd.REF_SONNET):
            doc["sonnet_reference_from"], doc["sonnet_reference_mode"] = doc["key"], "own"
            continue
        partners = [by_key[o] for o in sorted(members.get(doc["key"], []))
                    if o != doc["key"] and by_key.get(o, {}).get(
                        "reference_counts", {}).get(gd.REF_SONNET)]
        same = [p for p in partners if p["content_sha256"] == doc["content_sha256"]]
        if same:
            doc["sonnet_reference_from"], doc["sonnet_reference_mode"] = same[0]["key"], \
                "identical"
        elif partners:
            best = sorted(partners, key=lambda p: (-p["reference_counts"][gd.REF_SONNET],
                                                   p["key"]))[0]
            doc["sonnet_reference_from"], doc["sonnet_reference_mode"] = best["key"], "pair"


def write_bundle(data_dir: Path, bundle: Mapping[str, bytes]) -> None:
    for rel, data in sorted(bundle.items()):
        path = data_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def read_bundle(data_dir: Path, manifest: Mapping[str, Any]) -> dict[str, bytes]:
    rels = [gd.rel_meta()]
    for doc in manifest["documents"]:
        rels += [gd.rel_file(doc), gd.rel_sections(doc["key"]), gd.rel_references(doc["key"])]
    return {rel: (data_dir / rel).read_bytes() for rel in rels}


def check_data_dir(data_dir: Path, manifest: Mapping[str, Any]) -> list[str]:
    """Problems between the manifest and the local data dir (empty ⇒ consistent)."""
    problems: list[str] = []
    for doc in manifest["documents"]:
        path = data_dir / gd.rel_file(doc)
        if not path.is_file():
            problems.append(f"{doc['key']}: {gd.rel_file(doc)} missing")
            continue
        if gd.sha256_bytes(path.read_bytes()) != doc.get("sha256"):
            problems.append(f"{doc['key']}: file sha256 differs from the manifest")
        sec_path = data_dir / gd.rel_sections(doc["key"])
        if not sec_path.is_file() or len(gd.read_json(sec_path)) != doc.get("sections"):
            problems.append(f"{doc['key']}: section file missing or count differs")
    return problems


# ── CLI ──────────────────────────────────────────────────────────────────────


def _extract(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    selection = gd.read_json(Path(args.manifest))
    gd.validate_manifest(selection)
    ids = [int(d["v3_id"]) for d in selection["documents"]]
    conn = src.connect_read_only(src.require(env, src.SOURCE_DSN_ENV))
    try:
        rows = src.read_source(conn, ids)
    finally:
        conn.close()
    client = src.s3_client(src.require(env, src.SOURCE_S3_ENDPOINT_ENV),
                           src.require(env, src.SOURCE_S3_ACCESS_ENV),
                           src.require(env, src.SOURCE_S3_SECRET_ENV))
    bucket = src.require(env, src.SOURCE_S3_BUCKET_ENV)
    files = {int(d["id"]): src.get_object(client, bucket, str(d["object_key"]))
             for d in rows.documents}
    manifest, bundle = assemble(selection, rows, files)
    write_bundle(Path(args.data_dir), bundle)
    gd.write_json(Path(args.manifest), manifest)
    print(f"[build] {len(manifest['documents'])} documents → {args.data_dir}; "
          f"manifest rewritten ({args.manifest})", file=sys.stderr)
    return 0


def _push_pull(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    manifest = gd.load_manifest(Path(args.manifest))
    store = manifest.get("object_store") or {}
    bucket, prefix = str(store["bucket"]), str(store["prefix"])
    client = src.s3_client(src.require(env, src.EVAL_S3_ENDPOINT_ENV),
                           src.require(env, src.EVAL_S3_ACCESS_ENV),
                           src.require(env, src.EVAL_S3_SECRET_ENV))
    data_dir = Path(args.data_dir)
    if args.command == "push":
        src.ensure_bucket(client, bucket)
        keys = src.put_files(client, bucket, prefix,
                             sorted(read_bundle(data_dir, manifest).items()))
        print(f"[build] pushed {len(keys)} objects to {bucket}/{prefix}", file=sys.stderr)
        return 0
    for key in src.list_keys(client, bucket, prefix):
        rel = key[len(prefix):]
        if not rel or ".." in PurePosixPath(rel).parts:
            continue
        write_bundle(data_dir, {rel: src.get_object(client, bucket, key)})
    problems = check_data_dir(data_dir, manifest)
    for line in problems:
        print(f"[build] {line}", file=sys.stderr)
    return 1 if problems else 0


def _check(args: argparse.Namespace) -> int:
    from .kb_faq_golden_metrics import structure_baseline

    manifest = gd.read_json(Path(args.manifest))
    gd.validate_manifest(manifest, require_derived=True)
    problems = check_data_dir(Path(args.data_dir), manifest)
    for line in problems:
        print(f"[check] {line}", file=sys.stderr)
    if problems:
        return 1
    print(gd.dumps(structure_baseline(manifest, Path(args.data_dir))), end="")
    return 0


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the KB FAQ-generation golden")
    parser.add_argument("command", choices=("extract", "push", "pull", "check"))
    parser.add_argument("--manifest", default=str(gd.MANIFEST_PATH))
    parser.add_argument("--data-dir", default=str(gd.DEFAULT_DATA_DIR))
    args = parser.parse_args(argv)
    environ = os.environ if env is None else env
    try:
        if args.command == "extract":
            return _extract(args, environ)
        if args.command in ("push", "pull"):
            return _push_pull(args, environ)
        return _check(args)
    except (src.SourceError, gd.ManifestError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
