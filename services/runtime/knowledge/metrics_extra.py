"""KB knowledge-layer metrics ported from v2 (spec kb-v2-port T-3 / R-22).

v2 (``frt-aix-bo`` @ ``a51e47ba``) declared these series INLINE in the module that
emits them (``pdf_ocr``, ``pdf_pages``, ``table_verify``, ``approval_consistency``,
``faq_unservable``, ``faq_revise``, ``rerank``, ``tools/kb_table_tools``) and the
infra-error series in ``knowledge/metrics.py``. In v3 every series is declared ONCE,
here, and the ported modules only import it — a second ``Counter("agentos_kb_…")``
would raise ``Duplicated timeseries`` at import. Sibling of :mod:`.metrics` (which
is at its size budget); same rules: import-light (``prometheus_client`` only), label
values bounded by construction, never query or document text as a label (``tenant``
on the governance gauges is the tenant slug, as in v2).
"""
from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

# ── Turn infrastructure failures (v2 kb-harness-hardening R-1) ──────────────
# A failed harness LEG inside a turn (retrieval / embedding / rerank / DB / LLM out
# of retries). Without it an outage reads as a hole in the corpus. Mirror of
# ``ai.kb_turn_outcome.INFRA_STAGES`` (a test pins the two together); an unknown
# value folds to ``other``.
INFRA_STAGES = ("retrieval", "embedding", "rerank", "db", "llm")
INFRA_ERROR_TOTAL = Counter(
    "agentos_kb_infra_error_total",
    "KB turns ended by an infrastructure failure, by the harness leg that failed",
    ["stage"],
)


def record_infra_error(stage: str) -> None:
    """Count one turn lost to an infrastructure failure (bounded ``stage``)."""
    INFRA_ERROR_TOTAL.labels(stage=stage if stage in INFRA_STAGES else "other").inc()


# ── Scanned-PDF OCR via the vision tier (v2 kb-ocr-scanned-pdf; ``pdf_ocr``) ─
OCR_PAGES = Counter(
    "agentos_kb_ocr_pages_total",
    "OCR page reads sent to the vision tier (a PDF page, an image, or one tile of a "
    "tiled image — R-10), by outcome",
    ["outcome"],  # ok | empty
)
OCR_STAGE_SECONDS = Histogram(
    "agentos_kb_ocr_stage_seconds",
    "Latency of one OCR stage for a single page",
    ["stage"],  # render | store | model
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120],
)
OCR_DOCUMENT_SECONDS = Histogram(
    "agentos_kb_ocr_document_seconds",
    "End-to-end latency of OCR-ing one scanned document",
    buckets=[1, 5, 10, 30, 60, 120, 300, 600],
)
OCR_TOKENS = Counter(
    "agentos_kb_ocr_tokens_total",
    "Tokens billed to the OCR feature, by direction",
    ["direction"],  # input | output
)
OCR_SANITIZED = Counter(
    "agentos_kb_ocr_sanitized_total",
    "Model-produced artefacts removed from OCR pages by the deterministic sanitiser",
    # fabricated_image | token_cap_hit | degenerate_detected | degenerate_recovered |
    # degenerate_truncated (ocr_page + ocr_degenerate, R-4)
    ["kind"],
)
OCR_TILED_IMAGES = Counter(
    "agentos_kb_ocr_tiled_images_total",
    "Page images read as a grid of tiles (ocr-core-quality R-10), by layout and outcome",
    # layout = a kb.ocr.tile_layout choice other than ``off``;
    # outcome = tiled | failed (a tile failed ⇒ the image fails) | crop_failed (Pillow
    # could not cut ⇒ read whole, logged)
    ["layout", "outcome"],
)
OCR_FAILURES = Counter(
    "agentos_kb_ocr_failures_total",
    "Scanned documents whose OCR could not complete, by reason",
    # pymupdf_missing | open_failed | page_cap | store_failed | model_failed |
    # image_undelivered | no_text
    ["reason"],
)

# ── Text-layer PDFs with unread image pages (v2 ``pdf_pages``) ───────────────
IMAGE_PAGES_UNREAD = Counter(
    "agentos_kb_pdf_image_pages_unread_total",
    "PDF pages that draw an image but carry no readable text, in documents kept on "
    "the text-layer path (recorded as a quality flag, deliberately not OCR'd)",
)
DOCS_WITH_IMAGE_PAGES_UNREAD = Counter(
    "agentos_kb_pdf_docs_image_pages_unread_total",
    "Documents kept on the text-layer path with at least one unread image page",
)

# ── Table knowledge layer gate (v2 ADR-0070; ``table_verify``) ──────────────
TABLE_QUARANTINED = Counter(
    "agentos_kb_table_quarantined_total",
    "Tables held out of service by the deterministic ingest table gate",
    ["reason"],
)
TABLE_FINDINGS = Counter(
    "agentos_kb_table_verify_findings_total",
    "Findings raised by the deterministic table gate, by rule and grid provenance",
    ["reason", "grid_source"],
)

# ── Table tools + planner (v2 R-6; ``tools/kb_table_tools``) ────────────────
KB_TOOL_CALLS = Counter(
    "agentos_kb_tool_calls_total",
    "KB table tool executions, by tool and outcome (R-6)",
    ["tool", "outcome"],
)
KB_TOOL_PLANNER = Counter(
    "agentos_kb_tool_planner_total",
    "KB table planner turns, by terminal reason (R-6)",
    ["reason"],
)
#: #2835 — answered turns with no proven computed total; ``stage`` = why:
#: ``no_total`` (kb_calc attempted, refused — gap line shown), ``block_guarded``
#: (output guard held the block — gap line shown), ``intent_only`` (the question
#: only LOOKS like a calculation, nothing attempted — counted, NOT said).
KB_CALC_NOT_COMPUTED = Counter(
    "agentos_kb_calc_not_computed_total",
    "KB answered turns with calculation intent and no proven computed total (#2835)",
    ["stage"],
)
#: #2867/#2871 — a ``kb_calc`` total WITHHELD because its formula could not be fully
#: checked (units or structure); ``kind`` ∈ ``kb_number_operands.DOUBT_KINDS``.
KB_CALC_UNIT_DOUBT = Counter(
    "agentos_kb_calc_unit_doubt_total",
    "KB computed totals withheld: formula not fully checkable (#2867, #2871)",
    ["kind"],
)
#: #2871 — one per ``kb_calc`` run a turn kept and did NOT show; ``reason`` is the
#: verdict without its detail (``display_off`` = passed every check, withheld only by
#: ``AGENTOS_KB_CALC_DISPLAY``; ``unproven_formula``; a ``kb_number_operands.REJECT_*``).
KB_CALC_WITHHELD = Counter(
    "agentos_kb_calc_withheld_total",
    "KB kb_calc totals computed and not shown, by verdict (#2871)",
    ["reason"],
)

# ── Rerank payload script (v2 ``rerank``) ───────────────────────────────────
RERANK_QUERY_FOLD = Counter(
    "agentos_kb_rerank_query_fold_total",
    "Rerank payloads by script: folded (unaccented question, both sides folded) "
    "vs as_typed",
    ["mode"],
)

# ── FAQ governance (v2 kb-governance waves; ``faq_*`` / ``approval_*``) ─────
FAQ_PUBLISHED_UNSERVABLE = Gauge(
    "agentos_kb_faq_published_unservable",
    "Published FAQ whose source document is not live (ready + inside its effective "
    "window) and which therefore cannot be served by T1",
    ["tenant"],
)
FAQ_REVISE_TOTAL = Counter(
    "agentos_kb_faq_revise_total",
    "Gate-refused FAQ proposals re-asked of the model, by what the retry produced",
    ["result"],
)
#: #2789 — what the levels rule (``faq_levels.complete``) did to one generated proposal:
#: ``expanded`` (one row ⇒ the whole block), ``kept`` (the question names the row),
#: ``over_cap`` / ``prose`` / ``partial`` / ``section_levels`` (#2813) — a visible note,
#: nothing changed.
FAQ_LEVELS_TOTAL = Counter(
    "agentos_kb_faq_levels_total",
    "Generated FAQ proposals quoting one row of a levels block, by what the rule did",
    ["state"],
)
APPROVAL_STAGE_UNACTIONABLE = Gauge(
    "agentos_kb_approval_stage_unactionable",
    "Active kb_approval_stage rows whose role is not granted kb.faq.edit, so no "
    "holder of that role can give the stage's verdict",
    ["tenant"],
)
APPROVAL_STAGE_PENDING_BLOCKED = Gauge(
    "agentos_kb_approval_stage_pending_blocked",
    "FAQ waiting in the approval chain at a stage whose role cannot act "
    "(frozen content, not merely a misconfiguration)",
    ["tenant"],
)

# ── FAQ derivation truncated at the output cap (kb-faq-admin-restore R-7, F-5) ─
# v2 hit ``max_tokens`` 7 times under Gemma; target is 0. A truncated forced-tool
# turn returns no / partial tool input, so the section silently yields fewer FAQ —
# this makes the loss a number. Detected from the call's own usage (``output_tokens``
# reaching the cap the call was made with), which the gateway already surfaces on
# ``ToolCallOutcome.usage`` — no provider-specific ``finish_reason`` parsing.
DERIVE_MAX_TOKENS_HIT = Counter(
    "agentos_kb_derive_max_tokens_hit_total",
    "KB knowledge-derivation LLM calls whose output reached max_tokens (truncated)",
    ["feature"],
)
# Pre-create the derive child so the series scrapes as 0 (the R-7 target) from worker
# start, instead of being absent until the first truncation.
DERIVE_MAX_TOKENS_HIT.labels(feature="kb_derive")


def record_derive_max_tokens_hit(
    usage: dict | None, *, max_tokens: int, feature: str = "kb_derive",
) -> bool:
    """Count one derivation call that ran into its output cap. Returns whether it did.

    ``usage`` is the call's usage dict (``output_tokens``); ``max_tokens`` is the cap the
    call was made with. A missing/garbled usage or a non-positive cap counts nothing
    (never raises on the derive path). ``feature`` is the bounded LLM feature id.
    """
    try:
        out = int((usage or {}).get("output_tokens") or 0)
        cap = int(max_tokens)
    except (TypeError, ValueError, AttributeError):
        return False
    hit = cap > 0 and out >= cap
    if hit:
        DERIVE_MAX_TOKENS_HIT.labels(feature=str(feature or "kb_derive")).inc()
    return hit


# ── Two-pass aspect FAQ generation (kb-faq-admin-restore R-16, T-17) ─────────
# ``outcome`` ∈ kept | unverified (evidence span not verbatim in the section) |
# over_k (beyond ``kb.faq.aspect_k``) | invalid (unknown kind / empty span) |
# duplicate (same kind + span listed twice) | failed (a kept aspect's pass-2 call raised
# or failed closed) — bounded.
FAQ_ASPECT_OUTCOMES = ("kept", "unverified", "over_k", "invalid", "duplicate", "failed")
FAQ_ASPECTS_TOTAL = Counter(
    "agentos_kb_faq_aspects_total",
    "Aspects proposed by pass 1 of aspect-mode FAQ generation, by what the harness did",
    ["outcome"],
)
DERIVE_CALLS_PER_SECTION = Histogram(
    "agentos_kb_derive_calls_per_section",
    "LLM calls spent deriving FAQ for one section, by generation mode",
    ["mode"],  # single | aspect
    buckets=[1, 2, 3, 5, 9, 13, 17, 21, 30],
)


def record_aspect_outcome(outcome: str, count: int = 1) -> None:
    """Count pass-1 aspects by outcome (unknown outcome folds to ``invalid``)."""
    if count > 0:
        FAQ_ASPECTS_TOTAL.labels(
            outcome=outcome if outcome in FAQ_ASPECT_OUTCOMES else "invalid").inc(count)


def record_derive_calls(mode: str, calls: int) -> None:
    """Observe the LLM calls one section took (``mode`` single | aspect)."""
    DERIVE_CALLS_PER_SECTION.labels(mode="aspect" if mode == "aspect" else "single").observe(
        max(0, int(calls)))
