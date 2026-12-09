"""Score a FAQ-generation golden run — deterministic, no LLM (kb-faq-admin-restore R-1, T-2).

    python -m services.runtime.ai.eval.kb_faq_golden_score --run tmp/kb-faq-golden-runs/<ts>/

Reads ``results.jsonl`` + ``run.json`` + ``variant.json`` (written by
``kb_faq_golden_run``), the golden data dir and the tracked held-out aspects; writes
``scores.json`` and exits:

* ``0`` — every gate of ``thresholds.yaml: kb_faq_golden.gates`` PASSes;
* ``1`` — any gate FAILs or is NOT_CHECKABLE (a metric that could not be measured is
  never a pass — the same three-outcome rule as ``kb_release_check``);
* ``2`` — the run dir cannot be scored at all (no results, broken manifest).

The served set of a document is what a reader would get after ``kb_derive``: status in
``served_statuses`` and not held by the gate for a ``held_reasons`` reason (R-4). Every
rate is a ratio of sums over the manifest's documents. The v2-Sonnet reference is scored
by the SAME functions (report-only floors, RCA §6). Embeddings are cached in
``embeddings.jsonl`` so scoring twice yields a byte-identical ``scores.json``.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import kb_faq_golden_data as gd
from . import kb_faq_golden_metrics as gm
from .kb_faq_golden_build import map_reference_section
from .kb_release_check import CEILING_SUFFIX, FAIL, NOT_CHECKABLE, PASS, classify_limit

_SUMS = ("served", "heading_only", "not_self_contained", "grounded", "near_dup",
         "sections", "sections_covered", "sonnet_refs", "sonnet_covered", "gemma_refs",
         "gemma_covered", "aspects", "aspects_covered")


class ProviderEmbedder:
    """The production embedding provider (``knowledge.embedding``) as an :class:`Embedder`.

    A ``mock`` backend is refused: hash vectors would report noise as coverage."""

    def __init__(self) -> None:
        from services.runtime.knowledge.embedding import (
            MockEmbeddingProvider, get_embedding_provider)

        self._provider = get_embedding_provider()
        if isinstance(self._provider, MockEmbeddingProvider):
            raise RuntimeError("embedding backend is 'mock' — coverage would be noise")
        self.model_id = str(getattr(self._provider, "model_id", "?"))

    def embed(self, texts: list[str], kind: str) -> list[list[float]]:
        return self._provider.embed(texts, kind=kind)


def _served(record: Mapping[str, Any], matching: Mapping[str, Any]) -> list[dict[str, Any]]:
    served = set(matching.get("served_statuses") or ())
    held = set(matching.get("held_reasons") or ())
    latest: dict[str, str] = {}
    for entry in sorted(record.get("gate_log") or [], key=lambda e: int(e.get("id") or 0)):
        if entry.get("subject_kind") in (None, "faq"):
            latest[str(entry.get("subject_id"))] = str(entry.get("reason_code") or "")
    return [dict(f) for f in record.get("faqs") or []
            if f.get("status") in served and latest.get(str(f.get("id"))) not in held]


def _attach_sections(faqs: list[dict[str, Any]], sections: list[dict[str, Any]]) -> None:
    for faq in faqs:
        faq["section"] = map_reference_section(faq, sections)


def score_document(doc: Mapping[str, Any], record: Mapping[str, Any], *, data_dir: Path,
                   aspects: Mapping[str, Sequence[str]], cache: gm.VectorCache | None,
                   matching: Mapping[str, Any], min_words: int | None,
                   tau: float | None) -> dict[str, Any]:
    """All counts for one positive document (sums, so overall rates are exact)."""
    sections = gd.read_json(data_dir / gd.rel_sections(doc["key"]))
    served = _served(record, matching)
    _attach_sections(served, sections)
    doc_text = gm.DocText(sections)
    run_norm = gd.norm_text("\n".join(str(s.get("text") or "")
                                      for s in record.get("sections") or [])) or doc_text.norm
    st = gm.structure(served, sections, min_words=min_words)
    row: dict[str, Any] = {
        "key": doc["key"], "job_status": record.get("job_status"),
        "served": len(served), "faqs_total": len(record.get("faqs") or []),
        "heading_only": st["heading_only"], "not_self_contained": st["not_self_contained"],
        "heading_only_ids": st["heading_only_ids"],
        "not_self_contained_ids": st["not_self_contained_ids"],
        "grounded": sum(1 for f in served if gm.grounded(f, run_norm)),
        "sections": st["sections"], "sections_covered": st["sections_covered"],
        "unmapped": sum(1 for f in served if not f.get("section"))}
    sonnet_from = doc.get("sonnet_reference_from")
    sonnet = gm.usable_references(
        gd.read_json(data_dir / gd.rel_references(sonnet_from)).get(gd.REF_SONNET) or []
        if sonnet_from else [], matching)
    gemma = gm.usable_references(
        gd.read_json(data_dir / gd.rel_references(doc["key"])).get(gd.REF_GEMMA) or [],
        matching)
    doc_aspects = [a for s in sections for a in aspects.get(s["id"], [])]
    if cache is None:
        row.update({k: None for k in ("near_dup", "sonnet_covered", "gemma_covered",
                                      "aspects_covered")})
        row.update({"sonnet_refs": len(sonnet), "gemma_refs": len(gemma),
                    "aspects": len(doc_aspects), "near_dup_ids": []})
        return row
    kw = {"cosine_min": float(matching["question_cosine_min"]),
          "token_overlap_min": float(matching["span_token_overlap_min"])}
    son = gm.coverage(served, sonnet, doc_text.norm, cache, **kw)
    gem = gm.coverage(served, gemma, doc_text.norm, cache, **kw)
    asp = gm.aspects_covered(served, doc_aspects, cache,
                             cosine_min=float(matching["aspect_cosine_min"]))
    dup = (gm.near_duplicates(served, cache, tau=tau, doc_norm=run_norm,
                              token_overlap_min=float(matching["span_token_overlap_min"]))
           if tau is not None
           else {"near_dup": None, "near_dup_ids": []})
    row.update({"sonnet_refs": son["references"], "sonnet_covered": son["covered"],
                "gemma_refs": gem["references"], "gemma_covered": gem["covered"],
                "aspects": asp["aspects"], "aspects_covered": asp["covered"],
                "near_dup": dup["near_dup"], "near_dup_ids": dup["near_dup_ids"]})
    return row


def _ratio(num: Any, den: Any) -> float | None:
    if num is None or den is None or not den:
        return None
    return round(float(num) / float(den), 4)


def _sum(rows: Sequence[Mapping[str, Any]], key: str) -> int | None:
    values = [r.get(key) for r in rows]
    return None if any(v is None for v in values) else int(sum(values))


def aggregate(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    s = {k: _sum(rows, k) for k in _SUMS}
    served = s["served"]
    return {**{f"{k}_total": v for k, v in s.items()},
            "documents": len(rows),
            "v2_coverage": _ratio(s["sonnet_covered"], s["sonnet_refs"]),
            "v2_gemma_coverage": _ratio(s["gemma_covered"], s["gemma_refs"]),
            "heading_only_rate": _ratio(s["heading_only"], served),
            "self_contained_rate": None if not served else _ratio(
                served - s["not_self_contained"], served),
            "intra_doc_duplicate_rate": _ratio(s["near_dup"], served),
            "grounded_rate": _ratio(s["grounded"], served),
            "section_coverage": _ratio(s["sections_covered"], s["sections"]),
            "faq_per_section": _ratio(served, s["sections"]),
            "heldout_aspect_coverage": _ratio(s["aspects_covered"], s["aspects"])}


def sonnet_baseline(manifest: Mapping[str, Any], data_dir: Path,
                    aspects: Mapping[str, Sequence[str]], cache: gm.VectorCache | None,
                    matching: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The v2-Sonnet reference scored by the same functions, on the documents that own
    a Sonnet set (the subset the report-only floors compare on)."""
    rows, keys = [], []
    for doc in gd.documents(manifest, role=gd.ROLE_POSITIVE):
        if doc.get("sonnet_reference_mode") != "own":
            continue
        refs = gm.usable_references(
            gd.read_json(data_dir / gd.rel_references(doc["key"])).get(gd.REF_SONNET) or [],
            matching)
        sections = gd.read_json(data_dir / gd.rel_sections(doc["key"]))
        st = gm.structure(refs, sections, min_words=None)
        doc_aspects = [a for s in sections for a in aspects.get(s["id"], [])]
        asp = (gm.aspects_covered(refs, doc_aspects, cache,
                                  cosine_min=float(matching["aspect_cosine_min"]))
               if cache is not None else {"covered": None})
        rows.append({"served": len(refs), "sections": st["sections"],
                     "sections_covered": st["sections_covered"],
                     "aspects": len(doc_aspects), "aspects_covered": asp["covered"]})
        keys.append(doc["key"])
    s = {k: _sum(rows, k) for k in ("served", "sections", "sections_covered", "aspects",
                                    "aspects_covered")}
    return {"documents": len(rows), "faq_per_section": _ratio(s["served"], s["sections"]),
            "section_coverage": _ratio(s["sections_covered"], s["sections"]),
            "heldout_aspect_coverage": _ratio(s["aspects_covered"], s["aspects"])}, keys


def floors(run: Mapping[str, Any], base: Mapping[str, Any],
           spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for metric, rule in sorted((spec or {}).items()):
        ref = base.get(metric)
        if ref is None:
            limit = None
        elif "ratio" in rule:
            limit = round(float(ref) * float(rule["ratio"]), 4)
        else:
            limit = round(float(ref) + float(rule.get("delta", 0)), 4)
        observed = run.get(metric)
        status = NOT_CHECKABLE if limit is None or observed is None else (
            PASS if observed >= limit else FAIL)
        out.append({"metric": metric, "observed": observed, "v2_sonnet": ref,
                    "floor": limit, "status": status, "gated": False})
    return out


def gate_rows(overall: Mapping[str, Any], gates: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for key in sorted(gates):
        metric, suffix = classify_limit(key, where="thresholds.yaml:kb_faq_golden.gates")
        observed = overall.get(metric)
        limit = float(gates[key])
        if observed is None or isinstance(observed, bool):
            status = NOT_CHECKABLE
        elif suffix == CEILING_SUFFIX:
            status = PASS if float(observed) <= limit else FAIL
        else:
            status = PASS if float(observed) >= limit else FAIL
        rows.append({"metric": metric, "limit": f"{'<=' if suffix == CEILING_SUFFIX else '>='}"
                     f" {gates[key]}", "observed": observed, "status": status})
    return rows


def score_run(run_dir: Path, *, manifest: Mapping[str, Any], data_dir: Path,
              heldout: Mapping[str, Any], config: Mapping[str, Any],
              embedder: gm.Embedder | None, allow_partial: bool = False) -> dict[str, Any]:
    matching = config.get("matching") or {}
    results = {r["key"]: r for r in gd.read_jsonl(run_dir / "results.jsonl") if r.get("key")}
    run_meta = gd.read_json(run_dir / "run.json") if (run_dir / "run.json").is_file() else {}
    variant = gd.read_json(run_dir / "variant.json") if (
        run_dir / "variant.json").is_file() else {}
    settings = variant.get("kb_settings") or {}
    min_words = (settings.get("kb.faq.answer_min_words") or {}).get("value")
    # The similarity cut-off is a KB setting (R-26: never in thresholds.yaml). Only the
    # live value the runner captured counts; absent ⇒ the duplicate metric is unmeasured
    # (NOT_CHECKABLE), never a fallback constant.
    tau = (settings.get("kb.faq.near_dup_tau") or {}).get("value")
    tau = float(tau) if tau is not None else None
    cache = gm.VectorCache(embedder, run_dir / "embeddings.jsonl") if embedder else None
    aspects = heldout.get("aspects") or {}
    rows, missing_docs, negative = [], [], None
    settle_counts: Counter[str] = Counter()
    refused = set(matching.get("negative_refused_statuses") or ())
    for doc in gd.documents(manifest):
        record = results.get(doc["key"])
        if record is None:
            missing_docs.append(doc["key"])
            continue
        if settle := record.get("settle"):
            settle_counts[settle] += 1
        if doc["role"] == gd.ROLE_NEGATIVE:
            ok = bool({record.get("job_status"), record.get("document_status")} & refused
                      ) and not record.get("faqs")
            negative = 1.0 if ok else 0.0
            continue
        rows.append(score_document(doc, record, data_dir=data_dir, aspects=aspects,
                                   cache=cache, matching=matching,
                                   min_words=int(min_words) if min_words is not None else None,
                                   tau=tau))
    overall = {**aggregate(rows), "negative_rejected": negative,
               "max_tokens_hits": run_meta.get("max_tokens_hits"),
               "settle": dict(settle_counts)}
    base, subset = sonnet_baseline(manifest, data_dir, aspects, cache, matching)
    on_subset = aggregate([r for r in rows if r["key"] in subset])
    gates = gate_rows(overall, config["gates"])
    incomplete = settle_counts["timeout"] + settle_counts["truncated"]
    if incomplete:
        gates.append({"metric": "incomplete_derives", "limit": "== 0",
                      "observed": incomplete, "status": NOT_CHECKABLE})
    if missing_docs and not allow_partial:
        gates.append({"metric": "documents_scored", "limit": f"== {len(manifest['documents'])}",
                      "observed": len(manifest["documents"]) - len(missing_docs),
                      "status": NOT_CHECKABLE})
    passed = all(g["status"] == PASS for g in gates)
    return {"run": run_dir.name, "verdict": "PASS" if passed else "FAIL",
            "embedding_model": embedder.model_id if embedder else None,
            "near_dup_tau": tau, "answer_min_words": min_words,
            "variant": settings, "missing_documents": missing_docs,
            "overall": overall, "gates": gates,
            "floors_vs_sonnet": floors(on_subset, base, config.get("floors_vs_sonnet") or {}),
            "v2_sonnet": {**base, "documents_keys": subset},
            "run_on_sonnet_subset": on_subset,
            "documents": sorted(rows, key=lambda r: r["key"])}


def main(argv: list[str] | None = None, *, embedder: gm.Embedder | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score a KB FAQ-generation golden run")
    parser.add_argument("--run", required=True)
    parser.add_argument("--manifest", default=str(gd.MANIFEST_PATH))
    parser.add_argument("--data-dir", default=str(gd.DEFAULT_DATA_DIR))
    parser.add_argument("--heldout", default=str(gd.HELDOUT_PATH))
    parser.add_argument("--thresholds", default=str(gd.THRESHOLDS_PATH))
    parser.add_argument("--allow-partial", action="store_true",
                        help="score a run that covers only part of the manifest (smoke)")
    args = parser.parse_args(argv)
    run_dir = Path(args.run)
    if not (run_dir / "results.jsonl").is_file():
        print(f"ERROR: no results.jsonl in {run_dir}", file=sys.stderr)
        return 2
    try:
        manifest = gd.load_manifest(Path(args.manifest))
        config = gm.load_config(Path(args.thresholds))
        heldout = gd.read_json(Path(args.heldout))
    except (gd.ManifestError, ValueError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if embedder is None:
        try:
            embedder = ProviderEmbedder()
        except (ImportError, RuntimeError, ValueError, OSError) as exc:
            print(f"[score] embedding unavailable ({type(exc).__name__}: {str(exc)[:120]}) — "
                  "embedding metrics NOT_CHECKABLE", file=sys.stderr)
    report = score_run(run_dir, manifest=manifest, data_dir=Path(args.data_dir),
                       heldout=heldout, config=config, embedder=embedder,
                       allow_partial=args.allow_partial)
    gd.write_json(run_dir / "scores.json", report)
    for gate in report["gates"]:
        print(f"[score] {gate['status']:<13} {gate['metric']} = {gate['observed']} "
              f"(needs {gate['limit']})", file=sys.stderr)
    print(f"[score] verdict {report['verdict']} → {run_dir / 'scores.json'}", file=sys.stderr)
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
