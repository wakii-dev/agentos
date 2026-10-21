"""Input-source scoping for a generated skill_spec.

Resolves WHICH external data source(s) a given skill operates on (instead of
handing every skill every source — the "An Khoa merged all 6 sources incl. 2
pipeline outputs" bug), builds its declared inputs, and maps a detailed-operation
sketch onto a concrete operation dict. Deterministic and never empty (falls back
to declaration order / a positional guess, logged — never silent).

Extracted from ``spec_generator`` to keep that module focused on the public
generate/assemble API (file-size guardrail).
"""

from __future__ import annotations

import copy
import logging
import re
from typing import Any

from services.runtime.specs.fetch_sources import DEVICE_ACCESS_METHOD
from services.runtime.specs.ids import slug_skill_id as _slug  # canonical dual-id slug
from services.runtime.text_utils import slugify_vi, strip_accents_vi

logger = logging.getLogger("agentos.ai.spec_inputs")


def source_part_count(src: dict) -> int | None:
    """File count for a multi-file source ('6 file CQT'), if the analyzer knew it."""
    for k in ("expected_parts", "file_count", "parts"):
        n = src.get(k)
        if isinstance(n, int) and n > 0:
            return n
    return None


#: Phrases that flag a "data source" the LLM actually means as a pipeline OUTPUT
#: (a file produced mid-process), not an external input. Such a source must never
#: become a skill input — declaring it would make a transform skill "merge" a file
#: that does not exist yet (the An Khoa "merge all 6 sources incl. 2 outputs" bug).
#: HIGH-CONFIDENCE multi-word phrases only — bare words like "đầu ra"/"được tạo"
#: were dropped because they false-match REAL inputs ("Báo cáo đầu ra kỳ trước",
#: "Hóa đơn được tạo trên cổng CQT"). The authoritative signal is a STRUCTURED
#: field the analyzer can set (role/origin); the phrase scan is the fallback.
#: 2026-06-11 — added the FORWARD-OUTPUT phrases below. Each is anchored to a
#: PRODUCING VERB ("sau khi"/"của quá trình"/"của việc"), so it catches a deliverable
#: described as the result of THIS process ("File đầu ra sau khi thu thập và xử lý")
#: WITHOUT re-matching real inputs that merely contain the bare "đầu ra" token.
#: Senior review (Pass 1) REJECTED the standalone "file đầu ra" — it false-matched a
#: real INPUT "File đầu ra của hệ thống ERP cũ, dùng làm baseline so sánh" (a prior
#: output reused AS an input). Verified must-KEEP (real inputs):
#:   • "Báo cáo đầu ra kỳ trước"                         (accounting noun "đầu ra")
#:   • "Thuế GTGT đầu ra kỳ trước"
#:   • "Hóa đơn được tạo trên cổng CQT"                  ("được tạo")
#:   • "File kết quả kinh doanh kỳ trước"                (rejected "file kết quả")
#:   • "File xuất ra từ hệ thống POS"                    (rejected "file xuất ra" = fetched)
#:   • "File đầu ra của hệ thống ERP cũ, dùng làm baseline" (no verb anchor → kept)
#: Verified must-MATCH (the live deliverable):
#:   • "File đầu ra sau khi thu thập và xử lý dữ liệu"   → "đầu ra sau khi"
#: The authoritative signal is the analyzer's structured ``role: output`` (below);
#: this phrase scan is only the deterministic fallback for the mock path + any LLM
#: that omits role.
_GENERATED_SOURCE_MARKERS = (
    "sinh ra tự động", "tự động trong quá trình", "trong quá trình xử lý",
    "kết quả xử lý", "generated in", "phase 3", "phase3", "output file",
    "đầu ra sau khi", "đầu ra của quá trình", "đầu ra của việc",
)


def _is_generated_source(src: dict) -> bool:
    # Structured signal first (authoritative, future-proof): the analyzer may tag a
    # source as a pipeline output explicitly.
    if str(src.get("role") or src.get("origin") or "").lower() in ("output", "pipeline", "generated"):
        return True
    if src.get("generated") is True:
        return True
    # Match each field SEPARATELY (not a space-joined blob): a marker must appear
    # wholly within one field, so it can never straddle a field boundary (e.g. a
    # description ending "...file" + a name starting "đầu ra của..." must NOT fabricate
    # a cross-field "file đầu ra..." hit). Senior-review P2 hardening.
    for field in (src.get("access_method"), src.get("description"), src.get("name")):
        fl = str(field or "").lower()
        if fl and any(m in fl for m in _GENERATED_SOURCE_MARKERS):
            logger.debug("excluding pipeline-generated source %r from skill inputs", src.get("name"))
            return True
    return False


#: Tokens too generic to identify which source a skill owns (skill_type words,
#: the "An" persona prefix, sequence numbers). Stripped before token matching.
_GENERIC_SKILL_TOKENS = frozenset({
    "skill", "an", "transform", "upload", "fetch", "reconcile", "detect", "report",
    "mapping", "aggregate", "action", "approval", "notify", "form", "data", "file",
    "xu", "ly", "cho", "va",
    *(f"{i:02d}" for i in range(0, 40)), *(str(i) for i in range(0, 40)),
})


def _input_sources(analysis: dict) -> list[dict]:
    """External INPUT sources only — pipeline-generated outputs excluded."""
    srcs = analysis.get("data_sources") or []
    real = [s for s in srcs if not _is_generated_source(s)]
    return real or srcs  # never strip everything to empty


def _src_tokens(s: str) -> set[str]:
    # Accent-fold BEFORE splitting (BUG #1 follow-through): skill ids are now cleanly
    # transliterated ("an_doi_soat" → {"doi","soat"}), so a raw-Vietnamese source name
    # must fold the same way ("Đối soát ví" → {"doi","soat","vi"}) or the token overlap
    # silently degrades to fragments ({"so"}) and source routing falls back positional.
    return {t for t in re.split(r"[^a-z0-9]+", strip_accents_vi(s or "").lower()) if len(t) >= 2}


def _score_source(src: dict, toks: set[str]) -> int:
    """Token-overlap score between a skill's identifying tokens and a source name.
    Exact token hit = 2, substring hit (len≥3) = 1. 0 ⇒ no relationship."""
    stoks = _src_tokens(src.get("name", ""))
    score = 0
    for a in toks:
        for s in stoks:
            if a == s:
                score += 2
            elif len(a) >= 3 and len(s) >= 3 and (a in s or s in a):
                score += 1
    return score


def _rank_sources(pool: list[dict], toks: set[str]) -> list[dict]:
    """Sources that share a token with ``toks``, best match first (stable on ties)."""
    if not toks:
        return []
    scored = [(s, _score_source(s, toks)) for s in pool]
    return [s for s, sc in sorted(scored, key=lambda x: -x[1]) if sc > 0]


def sources_for_skill(analysis: dict, skill: dict, role: str) -> list[dict]:
    """The SUBSET of input sources THIS skill operates on — not every source.

    Root-cause fix for "every skill gets all N sources": an upload/transform skill
    handles ONE source, identified primarily by its skill **id** (e.g.
    ``skill_04_transform_bcbh`` → the BCBH source). The id is the reliable signal;
    the mission text is NOT (in a CQT-reconciliation job every skill's mission
    mentions "CQT", which would mis-route every skill to the CQT source). A
    reconcile/aggregate skill compares TWO sources. Generated outputs are excluded.
    Deterministic and never empty (falls back to declaration order).
    """
    pool = _input_sources(analysis)
    if not pool:
        return []
    aid = skill.get("id") or skill.get("name") or "?"

    # AUTHORITATIVE: the composer's explicit per-skill source binding. The LLM that
    # invented the skill knows which source it owns; when it declares `sources`
    # (data_source names), honour it directly — the token heuristic below is only the
    # fallback for proposals that predate the binding or omit it.
    declared = {str(n).strip().lower() for n in (skill.get("sources") or []) if n}
    if declared:
        bound = [s for s in pool if str(s.get("name", "")).strip().lower() in declared]
        if role in ("reconcile", "aggregate"):
            if len(bound) >= 2:
                return bound[:2]
        elif bound:
            return bound[:1]
        # an incomplete/unmatched binding falls through to the heuristic (never empty)

    id_toks = _src_tokens(skill.get("id", "")) - _GENERIC_SKILL_TOKENS
    aux_toks = (_src_tokens(skill.get("name", "")) | _src_tokens(skill.get("mission", ""))) - _GENERIC_SKILL_TOKENS

    if role in ("reconcile", "aggregate"):
        # A reconcile compares two DATA sources. Only trust the id to name them
        # (the mission mentions every source, so it can't disambiguate the pair).
        # When the id doesn't, default to the two primary FILE sources — the
        # transaction datasets — over a reference DB / portal API.
        id_ranked = _rank_sources(pool, id_toks)
        if len(id_ranked) >= 2:
            return id_ranked[:2]
        files = [s for s in pool if s.get("type") == "file"]
        base = files if len(files) >= 2 else pool
        # Never silent: the id didn't name the pair, so this is a positional guess.
        logger.info("source-scoping: %s [%s] id gave no source pair — defaulting to "
                    "first 2 of %s", aid, role, [s.get("name") for s in base[:2]])
        return base[:2] if len(base) >= 2 else base[:1]

    # single-source roles (upload/fetch/transform/mapping/detect/report/…): id first
    # (distinctive), name/mission only when the id says nothing.
    primary = _rank_sources(pool, id_toks) or _rank_sources(pool, aux_toks)
    if primary:
        return primary[:1]
    # Never silent: neither id nor mission matched a source — positional fallback.
    logger.info("source-scoping: %s [%s] matched no source by name — defaulting to %r",
                aid, role, (pool[0].get("name") if pool else None))
    return pool[:1]


def inputs_from_source_list(sources: list[dict]) -> list[dict]:
    """Build declared inputs from an explicit source list (slugged, de-duped, typed)."""
    inputs: list[dict] = []
    seen: set[str] = set()
    for src in sources:
        name = _slug(src.get("name", "input"), "input")
        base, n = name, 2
        while name in seen:
            name, n = f"{base}_{n}", n + 1
        seen.add(name)
        kind = "file[]" if (src.get("type") == "file") else "table"
        inputs.append({"name": name, "type": kind, "source": "user"})
    if not inputs:
        inputs.append({"name": "input_data", "type": "table", "source": "user"})
    return inputs


def operation_from_detailed(
    idx: int, dop: dict, input_ref: str, inputs: list[dict], merge_parts: int | None
) -> dict:
    kind = dop.get("kind")
    params = dict(dop.get("params_sketch") or {})
    op = {"id": f"op_{idx}_{kind}", "kind": kind, "params": params}
    # R-02: carry the human-readable description + BR trace from the analyzer so the
    # Đầu vào→Thao tác→Đầu ra view can show what each op does (and verify against the BR).
    if dop.get("description"):
        op["description"] = dop["description"]
    if dop.get("source_br"):
        op["source_br"] = dop["source_br"]
    input_names = [i["name"] for i in inputs]
    if kind == "reconcile":
        # Two DISTINCT sources: left = current stream, right = the second input.
        # Never collapse both refs onto the same ref (that compared a source to
        # itself and always reconciled clean).
        params.setdefault("left_ref", input_ref)
        params.setdefault("right_ref", input_names[1] if len(input_names) > 1 else input_ref)
    elif kind == "merge":
        # A merge combines parts into one table. With several declared inputs it
        # concatenates ALL of them (input_ref = list); with a single multi-file
        # input it consumes that input's N file parts. expected_parts is what the
        # UI shows ("Gộp N file") and what the interpreter fail-checks.
        if len(input_names) > 1:
            op["input_ref"] = list(input_names)
            params.setdefault("expected_parts", len(input_names))
        else:
            op["input_ref"] = input_ref
            if merge_parts:
                params.setdefault("expected_parts", merge_parts)
        params.setdefault("on_missing_part", "warn")
    else:
        op["input_ref"] = input_ref
    return op


# ── Output-deliverable exclusion (cross-path safety net) ─────────────────────
# Extracted from spec_generator (file-size guardrail). An OUTPUT-deliverable
# data_source must never become a run-time input; these helpers drop it from a
# generated spec and repair the op chain so no dangling ref survives.


def _ref_bare(ref: Any) -> tuple[str | None, str | None]:
    """Normalise ONE ref string into ``(input_name, upstream_op_id)``.

    A ``"${name}"`` / ``"name"`` ref consumes a declared input → ``(name, None)``.
    An ``"op_x.output"`` / ``"step.field"`` ref is an UPSTREAM op-chain link →
    ``(None, "op_x")``. A non-string or empty ref → ``(None, None)``."""
    if not isinstance(ref, str):
        return None, None
    name = ref.strip()
    if name.startswith("${") and name.endswith("}"):
        name = name[2:-1].strip()
    if not name:
        return None, None
    if "." in name:
        return None, name.split(".")[0]
    return name, None


def _op_sources(op: dict) -> tuple[set[str], set[str]]:
    """All sources an op depends on: ``(declared-input names, upstream op-ids)``.

    Considers ``input_ref`` (string OR list) AND a reconcile's ``params.left_ref`` /
    ``params.right_ref`` — a reconcile carries its two operands in ``params``, not in
    ``input_ref`` (the seam the first cut of the sanitizer missed, per senior review)."""
    consumed: set[str] = set()
    upstream: set[str] = set()
    ir = op.get("input_ref")
    refs = list(ir) if isinstance(ir, list) else [ir]
    params = op.get("params") or {}
    refs += [params.get("left_ref"), params.get("right_ref")]
    for r in refs:
        name, up = _ref_bare(r)
        if name:
            consumed.add(name)
        if up:
            upstream.add(up)
    return consumed, upstream


def _ref_names(input_ref: Any) -> set[str]:
    """Bare declared-input names an ``input_ref`` (string/list) consumes — excludes
    upstream ``op.output`` links. Retained for tests/callers; delegates to ``_ref_bare``."""
    refs = input_ref if isinstance(input_ref, list) else [input_ref]
    out: set[str] = set()
    for r in refs:
        name, _ = _ref_bare(r)
        if name:
            out.add(name)
    return out


def strip_output_deliverable_inputs(specs: list[dict], analysis: dict) -> list[dict]:
    """Cross-path safety net: an OUTPUT-deliverable data_source must NEVER become a
    run-time input. The mock path already excludes it (``_input_sources`` /
    ``mock_compose`` skip), but the LLM path can declare a produced deliverable as a
    ``source: "user"`` input — that is exactly how ``wf_e5277286c1a2`` came to demand
    the HDBR output file as a required upload.

    For each spec, drop any declared input whose name (or its slug) matches an analysis
    data_source flagged a pipeline output (``role=="output"`` or a forward-output
    marker, via ``_is_generated_source``). ``build_workflow_definition`` wires the run
    form's top-level inputs from ``spec["inputs"]`` (``_wire_inputs`` →
    ``derive_run_inputs``), so dropping it here removes the impossible upload.

    The op chain is then repaired so we never leave a DANGLING ref that
    ``validate_skill_spec`` would reject (silently killing a legitimate skill):
      * a LIST ``input_ref`` (e.g. a merge over ``[real_input, output]``) has the
        dropped names (and links to cascade-killed ops) PRUNED — the op keeps its real
        operand(s); a merge's ``expected_parts`` is recomputed and a single survivor
        unwrapped to a scalar;
      * a ``reconcile`` whose ``left_ref``/``right_ref`` was dropped (or points at a
        dead op) CANNOT run → the op is dropped;
      * any op left with NO live source, and every op transitively chained off a
        dropped op's output, is dropped (fixpoint cascade).
    A spec reduced to zero operations is a hallucinated skill that only "processed" a
    deliverable that never existed as an input — it is MARKED ``_excluded_reason`` so
    ``generate_skill_specs`` surfaces it in ``rejected`` (not a silent noop node).
    Mutates the freshly-built spec dicts in place (before hashing); ``analysis`` is
    read-only. Returns the same list.
    """
    output_slugs: set[str] = set()
    for ds in (analysis.get("data_sources") or []):
        if not _is_generated_source(ds):
            continue
        sl = _slug(ds.get("name", "") or "", "input")
        # Never let a name-less output (whose slug collapses to the bare "input"
        # fallback) sweep a real input literally named "input" (senior-review P2).
        if sl and sl != "input":
            output_slugs.add(sl)
    if not output_slugs:
        return specs

    def _is_output_name(nm: Any) -> bool:
        # Match the declared name directly AND its slug — robust to an LLM that declared
        # the input under a not-yet-slugged name (senior-review P1 name divergence).
        return bool(nm) and (nm in output_slugs or _slug(str(nm), "input") in output_slugs)

    for spec in specs:
        decl_inputs = spec.get("inputs") or []
        dropped = {i.get("name") for i in decl_inputs if _is_output_name(i.get("name"))}
        if not dropped:
            continue
        spec["inputs"] = [i for i in decl_inputs if i.get("name") not in dropped]

        # Repair the op chain to a FIXPOINT — pruning and death are interleaved so a
        # cascade-killed op's ``.output`` link is removed from a LATER op's list
        # input_ref too (a stale dead-op link would otherwise dangle and get the whole
        # skill rejected by the validator — senior-review re-pass P1).
        ops = list(spec.get("operations") or [])
        dead: set[str] = set()
        changed = True
        while changed:
            changed = False
            for op in ops:
                oid = op.get("id")
                if oid in dead:
                    continue
                params = op.get("params") if isinstance(op.get("params"), dict) else {}
                # Prune a LIST input_ref of dropped declared-inputs AND links to dead
                # ops. A list that collapses to one survivor unwraps to a scalar; a
                # merge's expected_parts is recomputed. A list emptied entirely is
                # left as [] and the op is killed below (no live source).
                ir = op.get("input_ref")
                if isinstance(ir, list):
                    pruned = []
                    for r in ir:
                        nm, up = _ref_bare(r)
                        if nm in dropped or (up and up in dead):
                            continue
                        pruned.append(r)
                    if len(pruned) != len(ir):
                        op["input_ref"] = pruned[0] if len(pruned) == 1 else pruned
                        if op.get("kind") == "merge" and "expected_parts" in params:
                            params["expected_parts"] = max(1, len(pruned))
                        changed = True
                # Decide death (recompute sources after any prune).
                consumed, upstream = _op_sources(op)
                # A reconcile needs BOTH operands; if EITHER references a dropped input
                # or a dead op, it cannot run → drop it (operands live in params).
                recon_dead = op.get("kind") == "reconcile" and any(
                    (nm in dropped) or (up and up in dead)
                    for nm, up in (_ref_bare(params.get("left_ref")), _ref_bare(params.get("right_ref")))
                )
                live_consumed = consumed - dropped
                live_upstream = upstream - dead
                ir = op.get("input_ref")
                is_list = isinstance(ir, list)
                list_survivor = is_list and len(ir) > 0
                # "Had a source but none live now" — a scalar pointing at a dropped
                # input, an emptied list, or every upstream link dead.
                had_source = bool(consumed or upstream) or is_list
                no_live = not live_consumed and not live_upstream and not list_survivor
                if recon_dead or (had_source and no_live):
                    if oid:
                        dead.add(oid)
                    changed = True
        ops = [op for op in ops if op.get("id") not in dead]
        spec["operations"] = ops
        logger.info(
            "spec sanitize: dropped output-deliverable input(s) %s from skill %r (%d ops remain)",
            sorted(dropped), spec.get("skill_id"), len(ops),
        )
        if not ops:
            # Surface, don't bury — generate_skill_specs partitions this into `rejected`.
            spec["_excluded_reason"] = (
                "every operation consumed an output deliverable, never a real input"
            )
    return specs


# ── Recording runtime-param promotion (BUG #2 — recording run-params not surfaced)
# A browser-recording fetch op declares only ``{source:"recording", recording_id,
# access_method}`` in its skill_spec. The recording's REQUIRED runtime parameters —
# ``{{runtime.from_Date}}`` / ``{{runtime.to_Date}}`` etc. — live ONLY inside the
# recording's ``recorded_steps`` rows (the ``value``/``url`` text the replay engine
# substitutes via ``_substitute``). They were never promoted to the skill_spec inputs
# nor to the workflow's declared ``inputs``, so ``derive_run_inputs`` (which only
# scans spec inputs + ``${ref}`` wiring) produced nothing for them and the run form
# (RunNew) had NO field to enter ``from_Date``/``to_Date``. That is the live
# ``wf_e5277286c1a2`` symptom.
#
# These helpers extract a recording's runtime param keys from its steps and turn them
# into typed declared run-inputs so the run form renders a field per param. They are
# pure (no I/O): the caller supplies the loaded ``recorded_steps`` (the API reads the
# ``skill_recordings`` row), keeping this module import-safe everywhere.

#: ``{{runtime.<key>}}`` placeholder in a recorded step's ``value``/``url`` — the same
#: shape ``replay_engine._substitute`` consumes and the FE ``RUNTIME_PARAM_RE`` mirrors.
_RECORDING_PARAM_RE = re.compile(r"\{\{runtime\.([^}]+)\}\}")

#: A recording fetch op uses these param markers to mean "ask the user at run time".
_RECORDING_SOURCE = "recording"
_RECORDING_ACCESS_METHOD = "browser_recording"

#: A not-yet-taught recording sentinel (``rec_pending_<skill>``). Kept in lock-step
#: with ``operation_synthesizer._REC_PENDING_PREFIX`` — a recording_id starting with
#: this prefix means the skill still needs a recording taught ("Cần dạy").
_REC_PENDING_PREFIX = "rec_pending"


def _is_date_param(key: str) -> bool:
    """A param key that names a date (so the run form renders a date picker). Mirrors
    the FE ``isDateParam`` (``date``/``ngay`` substrings, case-insensitive)."""
    k = key.lower()
    return "date" in k or "ngay" in k


def humanize_param_name(name: str) -> str:
    """A human-readable label for a param/input id (``from_Date`` → ``From Date``).

    Splits on ``_``/``-``/``.``/whitespace AND camelCase boundaries, then title-cases.
    Used both to LABEL a derived recording param and (mirrored on the FE) as the
    run-form's display fallback when no i18n key + no description exists — so the user
    never sees a raw ``from_Date`` id or a ``runNew.hint.<name>`` key. Does NOT re-slug
    the id (the slug fix is a separate lane); it only renders a friendlier label."""
    if not name:
        return ""
    # Split camelCase ("fromDate" → "from Date") before the separator split so a
    # mixed id like "from_Date" / "fromDate" both humanize cleanly.
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(name))
    parts = [p for p in re.split(r"[\s_.\-]+", spaced) if p]
    if not parts:
        return ""
    return " ".join(w[:1].upper() + w[1:] for w in parts)


def extract_recording_param_keys(steps: list[dict] | None) -> list[str]:
    """Runtime param keys a recording binds at replay — the ``{{runtime.<key>}}``
    placeholders in each step's ``value``/``url``. Deterministic first-seen order
    (so the derived run-inputs are stable). The backend twin of the FE
    ``extractDynamicParams`` in ``RecordingReview.tsx`` — kept in lock-step so the
    Test-Run params and the live run form prompt for the SAME keys."""
    seen: list[str] = []
    have: set[str] = set()
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        for field in ("value", "url"):
            text = step.get(field)
            if not isinstance(text, str) or "{{runtime." not in text:
                continue
            for m in _RECORDING_PARAM_RE.finditer(text):
                key = m.group(1).strip()
                if key and key not in have:
                    have.add(key)
                    seen.append(key)
    return seen


def recording_param_inputs(keys: list[str], formats: dict[str, str] | None = None) -> list[dict]:
    """Typed, labelled run-input declarations for a recording's runtime param keys.

    A date-like key (``from_Date``/``to_date``/``tu_ngay``) gets ``type:"date"`` so the
    run form renders a date picker; everything else is a required ``string``. The
    humanized ``description`` is the run form's label fallback (RunNew shows
    ``description`` when no ``runNew.label.<name>`` i18n key exists). ``source:"user"``
    marks it as user-supplied at run time. Required by default — the replay's
    ``_substitute`` RAISES on a missing key, so an unfilled param fails the run.

    ``formats`` (RD-3) maps a date param key → the portal's captured format token
    (e.g. ``dd/MM/yyyy``); when present it is attached as ``format`` on the declared
    date input so the schedule UI can render a relative date in the right format and
    the resolver can format the resolved date to match."""
    formats = formats or {}
    out: list[dict] = []
    for key in keys:
        if not key:
            continue
        is_date = _is_date_param(key)
        item = {
            "name": key,
            "type": "date" if is_date else "string",
            "required": True,
            "source": "user",
            "description": humanize_param_name(key),
        }
        if is_date and formats.get(key):
            item["format"] = formats[key]
        out.append(item)
    return out


def extract_recording_param_formats(steps: list[dict] | None) -> dict[str, str]:
    """Map each recording runtime date-param key → the step's captured ``date_format``
    (RD-3). A recording step carries both its ``{{runtime.<key>}}`` placeholder (in
    ``value``/``url``) and the ``date_format`` inferred at capture time
    (``smart_detection.infer_date_format``). First-seen wins. Empty when no format was
    captured. Pure — the backend twin the run-form + schedule UI read the format from."""
    out: dict[str, str] = {}
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        fmt = step.get("date_format")
        if not isinstance(fmt, str) or not fmt:
            continue
        for field in ("value", "url"):
            text = step.get(field)
            if not isinstance(text, str) or "{{runtime." not in text:
                continue
            for m in _RECORDING_PARAM_RE.finditer(text):
                key = m.group(1).strip()
                if key and key not in out:
                    out[key] = fmt
    return out


def recording_fetch_ops(definition: dict) -> list[dict]:
    """Every recording fetch op (server ``browser_recording`` or machine
    ``device_recording`` — spec teach-recorded-workflow-e2e R-5) in a built definition's
    ``steps[].config.skill_spec.operations`` that carries a ``recording_id``. The caller
    loads each recording to enumerate the run params to surface."""
    ops: list[dict] = []
    for step in (definition.get("steps") or []):
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec")
        if not isinstance(spec, dict):
            continue
        skill_id = spec.get("skill_id")
        for op in (spec.get("operations") or []):
            if not isinstance(op, dict) or op.get("kind") != "fetch":
                continue
            params = op.get("params") or {}
            if (params.get("source") == _RECORDING_SOURCE and params.get("access_method")
                    in (_RECORDING_ACCESS_METHOD, DEVICE_ACCESS_METHOD)):
                rid = params.get("recording_id")
                if rid:
                    ops.append({"op_id": op.get("id"), "recording_id": rid,
                                "skill_id": skill_id})
    return ops


def enrich_inputs_with_recording_params(
    definition: dict,
    declared_inputs: list[dict],
    load_recording_steps,
) -> list[dict]:
    """Append the run-inputs a workflow's recording fetch ops require but that are NOT
    already declared (BUG #2; ``declared_inputs`` = definition inputs / free-vars). Per
    fetch op, ``load_recording_steps(recording_id, skill_id)`` returns that recording's
    ``recorded_steps`` — or the row ``{recorded_steps, dynamic_param_config}``, whose
    typed v2 schema then IS the source (``recording_params.workflow_inputs``, R-5) — or
    ``None`` (pending / lookup miss). Placeholders become inputs otherwise; de-duped by
    name. I/O-free (loader injected); a loader failing adds nothing (fail-open here, the
    replay still fail-closes on a genuinely missing value)."""
    from ..recording_params import RecordingParamError, workflow_inputs
    existing = {i.get("name") for i in declared_inputs if isinstance(i, dict)}
    extra: list[dict] = []
    added: set[str] = set()
    for ro in recording_fetch_ops(definition):
        rid, aid = ro.get("recording_id"), ro.get("skill_id")
        try:
            steps = load_recording_steps(rid, aid)
        except Exception:  # pragma: no cover - loader is caller-supplied
            logger.warning("recording-param enrich: failed to load recording %r for "
                           "skill %r — skipping its run params", rid, aid)
            continue
        row = steps if isinstance(steps, dict) else {"recorded_steps": steps}
        steps = row.get("recorded_steps") if isinstance(row.get("recorded_steps"), list) else []
        cfg = row.get("dynamic_param_config")
        try:  # only a typed v2 schema replaces placeholder-derived inputs (legacy kept)
            typed = workflow_inputs(cfg) if isinstance(cfg, dict) else []
        except RecordingParamError:  # unreadable schema: placeholders still surface
            typed = []
        _formats = extract_recording_param_formats(steps)
        for inp in typed or recording_param_inputs(extract_recording_param_keys(steps), _formats):
            n = inp["name"]
            if n in existing or n in added:
                continue
            added.add(n)
            extra.append(inp)
    return list(declared_inputs) + extra


# ── Recording-fetch garbage-input correction (BUG-v2 — fetch-recording run form) ─
# A browser-recording FETCH skill composed by teams/new wrongly minted a USER-UPLOAD
# input (``inputs_from_source_list`` types every source as ``table``/``file[]``) and
# used it as the recording op's ``input_ref`` — e.g. wf_fc501dcd01c5's
#   inputs = [{name:"h_th_ng_bi_fptshop", type:"table", required:true, source:"user"}]
#   op = {kind:"fetch", params:{source:"recording", recording_id:"rec_pending_…"},
#         input_ref:"h_th_ng_bi_fptshop"}
# A recording fetch's data comes from the recording DOWNLOAD, never a user upload — so
# that spurious table input must NOT be a run-form field. Where the mission describes a
# date-range report ("kỳ báo cáo (dd/MM/yyyy – dd/MM/yyyy)" / from-to), the skill really
# needs ``from_Date`` + ``to_Date`` (typed ``date``) instead. These helpers (a) detect
# that intent from the mission and (b) correct an ALREADY-stored definition on read so a
# garbage template auto-fixes without re-creation. Pure + fail-open; they touch ONLY the
# recording-fetch garbage pattern (never a legitimate file/table input of another skill).

#: Canonical date-range run inputs for a recording report (mirrors the recording's
#: own ``{{runtime.from_Date}}``/``{{runtime.to_Date}}`` params and the FE convention).
_DATE_RANGE_KEYS = ("from_Date", "to_Date")

#: skill_spec ``inputs`` items are CLOSED (additionalProperties:false) — only
#: {name,type,source,constraint,schema} are allowed (NOT required/description, which the
#: WORKFLOW run-form inputs carry). The WRITE-path correction (which mutates the
#: skill_spec) must emit this restricted shape; the READ-path correction (which builds
#: the run-form inputs) uses the richer ``date_range_inputs``.
_SPEC_INPUT_KEYS = frozenset({"name", "type", "source", "constraint", "schema"})


def _spec_date_range_inputs() -> list[dict]:
    """Schema-valid (closed) skill_spec date inputs for ``from_Date``/``to_Date``."""
    return [{"name": k, "type": "date", "source": "user"} for k in _DATE_RANGE_KEYS]

#: Mission signals of a from→to date-range report. Accent-folded before matching so a
#: Vietnamese mission ("kỳ báo cáo", "từ ngày … đến ngày") matches without diacritics.
_DATE_RANGE_MARKERS = (
    "ky bao cao",                       # "kỳ báo cáo"
    "tu ngay", "den ngay",              # "từ ngày … đến ngày"
    "dd/mm/yyyy", "dd/mm",              # an explicit dd/MM date format
    "from-to", "from - to", "date range", "reporting period",
)
#: An explicit "<date> – <date>" range (a dash/tilde/en-dash between two date-ish runs).
_DATE_RANGE_RE = re.compile(
    r"dd/mm/yyyy\s*[–\-~]\s*dd/mm/yyyy|"
    r"\d{1,2}/\d{1,2}(?:/\d{2,4})?\s*[–\-~]\s*\d{1,2}/\d{1,2}(?:/\d{2,4})?"
)


def mission_indicates_date_range(mission: str | None) -> bool:
    """True when a skill's mission describes a from→to date-range report — the signal
    to surface ``from_Date``/``to_Date`` instead of a user-upload input. Accent-folded
    + lower-cased so the Vietnamese mission text matches deterministically."""
    folded = strip_accents_vi(mission or "").lower()
    if not folded:
        return False
    if any(m in folded for m in _DATE_RANGE_MARKERS):
        return True
    return bool(_DATE_RANGE_RE.search(folded))


def date_range_inputs() -> list[dict]:
    """The ``from_Date`` + ``to_Date`` run-input declarations (typed ``date``, required,
    user-supplied, labelled) for a recording date-range report. Same shape
    ``recording_param_inputs`` produces, so a later real recording's params de-dupe
    cleanly against these. Carries the VN-default format ``dd/MM/yyyy`` (RD-3) — this
    is the mission-GUESS fallback (no real recording yet), overridable in the editor;
    once a real recording is taught its captured format wins via
    ``enrich_inputs_with_recording_params``."""
    return recording_param_inputs(
        list(_DATE_RANGE_KEYS),
        {k: "dd/MM/yyyy" for k in _DATE_RANGE_KEYS},
    )


def _is_recording_fetch_op(op: Any) -> bool:
    """True for a browser-recording fetch op (``source==recording`` AND
    ``access_method==browser_recording``) — the op whose data is a recording download,
    not a user upload."""
    if not isinstance(op, dict) or op.get("kind") != "fetch":
        return False
    params = op.get("params") or {}
    return (params.get("source") == _RECORDING_SOURCE
            and params.get("access_method") == _RECORDING_ACCESS_METHOD)


def is_pending_recording_id(recording_id: Any) -> bool:
    """True when a recording_id is the not-yet-taught sentinel (``rec_pending…``).
    Local twin of ``operation_synthesizer.is_pending_recording`` (kept here so this
    module stays import-light)."""
    return bool(recording_id) and str(recording_id).startswith(_REC_PENDING_PREFIX)


def _is_real_recording_id(recording_id: Any) -> bool:
    """True for a genuinely-taught recording id — non-empty AND not the pending
    sentinel. A real recording's data the replay engine can actually fetch."""
    return bool(recording_id) and not is_pending_recording_id(recording_id)


# ── Recording-binding propagation (BUG-v3 — pending sentinel not resolved) ───────
# A skill taught a real browser recording carries that recording id in its
# team-draft ``config_draft.recording_id`` (hydrated from the authoritative
# ``skills.config_json`` — F-31). But the skill_spec operation minted at compose time
# keeps the UNTAUGHT sentinel ``rec_pending_<skill>`` in ``params.recording_id`` and is
# never re-bound at build/activate — so the published workflow keeps ``rec_pending``.
# Consequences: (a) ``pending_recordings_from_definition`` reports a FALSE "cần dạy" for
# an already-taught recording, and (b) a real run replays ``rec_pending`` (a non-existent
# recording) and fails. These helpers build a ``{spec skill_id → real recording id}`` map
# from a team_proposal's skills and resolve a definition's pending recording-fetch ops
# against it. Pure (no I/O); the caller supplies the proposal skills.


def recording_bindings_from_proposal(skills: Any) -> dict[str, str]:
    """``{spec skill_id (slug) → real recording id}`` from a team_proposal's skills.

    Each proposal skill's ``config_draft.recording_id`` is the authoritative taught
    recording id (hydrated from ``skills.config_json``). The skill_spec op carries the
    SLUGGED ``skill_id`` (``slug_skill_id(raw id)``), so we key the binding under BOTH the
    raw proposal id and its slug (and any ``config_draft.skill_id``) — a definition op
    matches by whichever the spec carries. ONLY real (non-pending, non-empty) ids are kept
    so a draft that itself still holds a sentinel never "resolves" to another sentinel.
    Pure + fail-open: a malformed proposal yields ``{}``."""
    out: dict[str, str] = {}
    if not isinstance(skills, list):
        return out
    for skill in skills:
        if not isinstance(skill, dict):
            continue
        cd = skill.get("config_draft")
        if not isinstance(cd, dict):
            continue
        rid = cd.get("recording_id")
        if not _is_real_recording_id(rid):
            continue
        keys = {skill.get("id"), cd.get("skill_id")}
        raw = skill.get("id")
        if isinstance(raw, str) and raw:
            keys.add(_slug(raw))
        for k in keys:
            if isinstance(k, str) and k and k not in out:
                out[k] = rid
    return out


def strip_recording_fetch_step_inputs(definition: dict) -> dict:
    """A browser-recording fetch op's data comes from the recording DOWNLOAD, not a user
    input — so a recording-fetch STEP that still maps a step-input to its OWN op input_ref
    (``{name: "${name}"}`` — the garbage upload ``correct_recording_fetch_inputs`` already
    drops from the run form) carries a DANGLING ``${name}`` that fails at RUN time with
    UNRESOLVED_REFERENCE (the live wf_fc501dcd01c5 run). Strip that self-referential step
    input and clear the op's ``input_ref`` for every recording-fetch step.

    Downstream steps that chain off the fetch OUTPUT (e.g. ``{name: "${skill_fetch_out}"}``)
    are NOT touched — only a recording op's own ``${name}`` self-ref is removed. Pure (a NEW
    definition when something changed, the SAME object otherwise); fail-open."""
    steps = definition.get("steps")
    if not isinstance(steps, list):
        return definition
    # Every recording-op input_ref across the definition = the garbage upload names.
    all_rec_refs: set[str] = set()
    for step in steps:
        if isinstance(step, dict):
            spec = (step.get("config") or {}).get("skill_spec")
            if isinstance(spec, dict):
                for op in (spec.get("operations") or []):
                    if _is_recording_fetch_op(op):
                        all_rec_refs |= _ref_names(op.get("input_ref"))
    if not all_rec_refs:
        return definition
    changed = False
    new_steps: list[Any] = []
    for step in steps:
        if not isinstance(step, dict):
            new_steps.append(step)
            continue
        spec = (step.get("config") or {}).get("skill_spec")
        step_rec_refs: set[str] = set()
        if isinstance(spec, dict):
            for op in (spec.get("operations") or []):
                if _is_recording_fetch_op(op):
                    step_rec_refs |= _ref_names(op.get("input_ref"))
        if not step_rec_refs:
            new_steps.append(step)
            continue
        s = copy.deepcopy(step)
        inputs = s.get("inputs")
        if isinstance(inputs, dict):
            for k in list(inputs.keys()):
                v = inputs.get(k)
                # Only a recording op's OWN self-ref (``${k}``) is the garbage upload; an
                # upstream-output ref (``${..._out}``) is a legitimate chained input — keep it.
                if k in step_rec_refs and isinstance(v, str) and v.strip() == "${" + str(k) + "}":
                    del inputs[k]
                    changed = True
        sp = (s.get("config") or {}).get("skill_spec")
        if isinstance(sp, dict):
            for op in (sp.get("operations") or []):
                if _is_recording_fetch_op(op) and op.get("input_ref") is not None:
                    op["input_ref"] = None
                    changed = True
        new_steps.append(s)
    out = dict(definition)
    out["steps"] = new_steps
    # Drop the garbage TOP-LEVEL input(s) too (a recording-op input_ref of an upload type) so a
    # re-read has nothing left for correct_recording_fetch_inputs to need the (now-cleared) op
    # input_ref for — the IDEMPOTENCY fix (else the dropped upload reappears in the run form
    # after the heal-persist: the wf_fc501dcd01c5 regression).
    decl = definition.get("inputs")
    if isinstance(decl, list):
        new_decl = [i for i in decl if not (
            isinstance(i, dict)
            and i.get("name") in all_rec_refs
            and (i.get("type") or "table") in ("table", "file", "file[]")
        )]
        if len(new_decl) != len(decl):
            out["inputs"] = new_decl
            changed = True
    if not changed:
        return definition
    return out


def drop_unreferenced_recording_upload_inputs(definition: dict, inputs: list) -> list:
    """Drop a top-level UPLOAD-type run-form input that NO step references via ``${name}``,
    when the definition has a recording-fetch op.

    This is the IDEMPOTENCY safety net for an already-heal-persisted definition whose recording
    op ``input_ref`` was cleared (by ``strip_recording_fetch_step_inputs``): once the input_ref
    is gone, ``correct_recording_fetch_inputs`` can no longer identify the garbage upload, so an
    ORPHANED upload input (in ``definition.inputs`` but referenced by nothing — the
    wf_fc501dcd01c5 regression) would reappear in the run form. Scoped to recording workflows +
    upload types + TRULY-unreferenced names, so a legitimate required input (any step consumes it
    via ``${name}``) is never dropped. Pure; returns the SAME list when nothing drops."""
    if not isinstance(inputs, list):
        return inputs
    steps = definition.get("steps")
    if not isinstance(steps, list):
        return inputs
    has_recording = any(
        _is_recording_fetch_op(op)
        for s in steps if isinstance(s, dict)
        for op in (((s.get("config") or {}).get("skill_spec") or {}).get("operations") or [])
    )
    if not has_recording:
        return inputs
    referenced: set[str] = set()
    for s in steps:
        if not isinstance(s, dict):
            continue
        for v in (s.get("inputs") or {}).values():
            if isinstance(v, str):
                referenced |= set(re.findall(r"\$\{\s*([A-Za-z0-9_]+)", v))
    kept = [
        i for i in inputs
        if not (
            isinstance(i, dict)
            and (i.get("type") or "table") in ("table", "file", "file[]")
            and i.get("source") in (None, "user")
            and i.get("name") not in referenced
        )
    ]
    return kept if len(kept) != len(inputs) else inputs


def normalize_upload_input_types(definition: dict, inputs: list) -> list:
    """Retroactively fix a STORED run-form input that a user UPLOAD skill_spec declares
    as ``source:"upload"`` but whose top-level ``type`` is a RUNTIME frame shape
    (``table``/``string``) rather than the FORM's file type.

    The run form (RunNew) renders a FileDrop ONLY for ``file``/``file[]``; a ``table``
    upload (the intake builder types a single-file source ``table`` for runtime coercion —
    a folder becomes ``file[]``) was therefore drawn as a plain TEXT FIELD. Cross-reference
    the embedded skill_specs: for each run input whose name matches a ``source:"upload"``
    spec input, coerce its ``type`` to ``file[]`` (folder/multi — spec type ends ``[]``) or
    ``file`` (single), and stamp ``source:"upload"`` so the FE can defend too.

    This fixes an ALREADY-STORED definition WITHOUT re-activation (mirrors the recording
    read-time corrections). The skill_spec input ``type`` is left untouched, so RUNTIME
    coercion (``interpreter._coerce_table_inputs`` + ``merge``) is unchanged. Pure;
    fail-open; returns the SAME list when nothing changes (the hot path for a workflow
    with no upload skill)."""
    if not isinstance(inputs, list):
        return inputs
    steps = definition.get("steps")
    if not isinstance(steps, list):
        return inputs
    upload_types: dict[str, str] = {}
    for s in steps:
        if not isinstance(s, dict):
            continue
        spec = (s.get("config") or {}).get("skill_spec") or {}
        for inp in spec.get("inputs", []) or []:
            if not isinstance(inp, dict):
                continue
            name = inp.get("name")
            if inp.get("source") == "upload" and name:
                t = str(inp.get("type") or "")
                upload_types[name] = "file[]" if t.endswith("[]") else "file"
    if not upload_types:
        return inputs
    out: list = []
    changed = False
    for i in inputs:
        if (
            isinstance(i, dict)
            and i.get("name") in upload_types
            and i.get("type") not in ("file", "file[]")
        ):
            i = {**i, "type": upload_types[i["name"]], "source": "upload"}
            changed = True
        out.append(i)
    return out if changed else inputs


def resolve_pending_recording_ops(
    definition: dict, bindings: dict[str, str],
) -> dict:
    """Resolve a definition's PENDING recording-fetch ops to their real recording id
    using ``bindings`` (``{skill id → real recording id}`` from a team_proposal).

    For each recording-fetch op whose ``params.recording_id`` is the pending sentinel, if
    the step's spec ``skill_id`` (or the step id) has a real binding, rewrite the op's
    ``recording_id`` to it. After this, ``pending_recordings_from_definition`` no longer
    reports a genuinely-taught recording, and a run replays the real recording (not the
    non-existent sentinel). Pure: returns a NEW definition dict when something changed, the
    SAME object when nothing did (no binding, or no pending op). Fail-open — an op with no
    matching real binding is left pending (it is genuinely untaught)."""
    if not bindings:
        return definition
    steps = definition.get("steps")
    if not isinstance(steps, list):
        return definition
    changed = False
    new_steps: list[Any] = []
    for step in steps:
        if not isinstance(step, dict):
            new_steps.append(step)
            continue
        spec = (step.get("config") or {}).get("skill_spec")
        if not isinstance(spec, dict):
            new_steps.append(step)
            continue
        skill_id = spec.get("skill_id")
        step_id = step.get("id")
        # isinstance guards: a stored definition is client-writable (PUT /workflows) —
        # a non-str (even unhashable) skill_id/step id must degrade to "no binding",
        # never TypeError the hot GET read path.
        real_id = (bindings.get(skill_id) if isinstance(skill_id, str) else None) or (
            bindings.get(step_id) if isinstance(step_id, str) else None)
        ops = spec.get("operations")
        if not real_id or not isinstance(ops, list):
            new_steps.append(step)
            continue
        new_ops: list[Any] = []
        op_changed = False
        for op in ops:
            if _is_recording_fetch_op(op) and is_pending_recording_id(
                (op.get("params") or {}).get("recording_id")
            ):
                new_op = dict(op)
                new_op["params"] = {**(op.get("params") or {}), "recording_id": real_id}
                new_ops.append(new_op)
                op_changed = True
                logger.info(
                    "recording-binding: resolved pending op %r of skill %r → real "
                    "recording %r", op.get("id"), skill_id, real_id,
                )
            else:
                new_ops.append(op)
        if not op_changed:
            new_steps.append(step)
            continue
        new_spec = {**spec, "operations": new_ops}
        new_config = {**(step.get("config") or {}), "skill_spec": new_spec}
        new_steps.append({**step, "config": new_config})
        changed = True
    if not changed:
        return definition
    out = dict(definition)
    out["steps"] = new_steps
    return out


def pending_recordings_from_definition(definition: dict) -> list[dict]:
    """Steps carrying an UNTAUGHT browser recording — ``[{step_id, skill_id,
    recording_id}]`` for every recording-fetch op whose ``recording_id`` is the pending
    sentinel. The FE (RunNew) uses this to show "cần dạy" + a "Dạy" link. Deterministic
    first-seen order; de-duped by ``recording_id`` so one recording shared across steps
    is reported once. Pure + fail-open (a malformed definition yields ``[]``)."""
    out: list[dict] = []
    seen: set[str] = set()
    for step in (definition.get("steps") or []):
        if not isinstance(step, dict):
            continue
        step_id = step.get("id")
        spec = (step.get("config") or {}).get("skill_spec")
        if not isinstance(spec, dict):
            continue
        skill_id = spec.get("skill_id")
        for op in (spec.get("operations") or []):
            if not _is_recording_fetch_op(op):
                continue
            rid = (op.get("params") or {}).get("recording_id")
            if is_pending_recording_id(rid) and rid not in seen:
                seen.add(rid)
                out.append({"step_id": step_id, "skill_id": skill_id, "recording_id": rid})
    return out


def _recording_op_upload_refs(definition: dict) -> set[str]:
    """Declared-input names consumed (only) by a recording-fetch op's ``input_ref`` — the
    candidate garbage-upload inputs a recording op wrongly points at. A recording fetch's
    data comes from the download, so any user-upload input it references is spurious."""
    refs: set[str] = set()
    for step in (definition.get("steps") or []):
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec")
        if not isinstance(spec, dict):
            continue
        for op in (spec.get("operations") or []):
            if not _is_recording_fetch_op(op):
                continue
            for nm in _ref_names(op.get("input_ref")):
                refs.add(nm)
    return refs


def _input_refs_excluding(definition: dict, exclude_recording_refs: bool) -> set[str]:
    """Every declared-input name referenced across ALL step op input_refs/params. When
    ``exclude_recording_refs`` is True, refs that come ONLY from a recording-fetch op are
    omitted — so we can tell whether a candidate garbage input is referenced by anything
    OTHER than the recording op (if so, it is NOT garbage and we leave it alone)."""
    refs: set[str] = set()
    for step in (definition.get("steps") or []):
        if not isinstance(step, dict):
            continue
        spec = (step.get("config") or {}).get("skill_spec")
        if not isinstance(spec, dict):
            continue
        for op in (spec.get("operations") or []):
            if not isinstance(op, dict):
                continue
            if exclude_recording_refs and _is_recording_fetch_op(op):
                continue
            consumed, _ = _op_sources(op)
            refs |= consumed
    return refs


def correct_recording_fetch_inputs(
    definition: dict, declared_inputs: list[dict],
) -> list[dict]:
    """Re-derive on read: drop the spurious user-upload input a recording-fetch op wrongly
    points at, and surface ``from_Date``/``to_Date`` instead — the BUG-v2 read-path fix
    that auto-corrects an already-stored garbage definition (wf_fc501dcd01c5) WITHOUT
    re-creation.

    A declared input is dropped ONLY when ALL hold (so a legitimate file/table input of
    another skill is never touched):
      * it is a ``source:"user"`` upload referenced by a recording-fetch op's
        ``input_ref``;
      * it is referenced by NOTHING other than that recording op (a real upstream/transform
        skill does not consume it).
    When such a garbage input is dropped AND any recording step's mission indicates a
    from→to date-range report, ``from_Date``/``to_Date`` (typed ``date``) are appended
    (de-duped against what is already declared). Pure (returns a new list; never mutates)
    and fail-open — a definition with no recording garbage is returned unchanged."""
    garbage_refs = _recording_op_upload_refs(definition)
    if not garbage_refs:
        return declared_inputs
    drop: set[str] = set()
    for inp in declared_inputs:
        if not isinstance(inp, dict):
            continue
        name = inp.get("name")
        if not name or name not in garbage_refs:
            continue
        # A recording-fetch op's input_ref pointing at a user UPLOAD-type input is ALWAYS
        # garbage: the recording IS the data source, so the user must never be asked to
        # upload it — even when a mis-wired downstream transform/report op ALSO references
        # it (the real wf_fc501dcd01c5 shape; those are blackboard reads, not a run-form
        # upload, so the old non_recording_refs guard wrongly protected the garbage input).
        # Restrict to upload TYPES so a legitimate runtime param a recording substitutes
        # (e.g. a date) is never dropped.
        if inp.get("source") not in (None, "user"):
            continue
        if (inp.get("type") or "table") not in ("table", "file", "file[]"):
            continue
        drop.add(name)
    if not drop:
        return declared_inputs

    corrected = [i for i in declared_inputs
                 if not (isinstance(i, dict) and i.get("name") in drop)]

    # Surface date-range params when a recording step's mission asks for a from→to report.
    wants_dates = any(
        mission_indicates_date_range((
            (step.get("config") or {}).get("skill_spec") or {}
        ).get("mission"))
        for step in (definition.get("steps") or [])
        if isinstance(step, dict)
        # Only a STILL-PENDING (untaught) recording needs the mission-guessed from_Date/
        # to_Date fallback. Once the recording is resolved (taught), its REAL recorded
        # params (date_from/date_to via enrich_inputs_with_recording_params) are
        # authoritative — adding the guess too would show duplicate/confusing date fields
        # (the wf_fc501dcd01c5 shape after BUG-v3 resolution).
        and any(_is_recording_fetch_op(op)
                and is_pending_recording_id((op.get("params") or {}).get("recording_id"))
                for op in
                (((step.get("config") or {}).get("skill_spec") or {}).get("operations") or []))
    )
    if wants_dates:
        existing = {i.get("name") for i in corrected if isinstance(i, dict)}
        for di in date_range_inputs():
            if di["name"] not in existing:
                corrected.append(di)
                existing.add(di["name"])
    logger.info(
        "recording-fetch input correction: dropped spurious upload input(s) %s; "
        "surfaced date-range=%s", sorted(drop), wants_dates,
    )
    return corrected


def correct_recording_fetch_spec(
    inputs: list[dict], operations: list[dict], mission: str | None,
) -> tuple[list[dict], list[dict]]:
    """WRITE-path twin of ``correct_recording_fetch_inputs`` at the single-skill_spec
    level: when a skill's operations contain a browser-recording fetch op that points
    its ``input_ref`` at a USER-upload input (the spurious "table named after the
    description" the source-list builder mints), drop that input and clear the op's
    ``input_ref`` — a recording fetch's data comes from the recording DOWNLOAD, not a
    user upload. Surface ``from_Date``/``to_Date`` instead when the mission describes a
    from→to date-range report.

    Returns ``(corrected_inputs, corrected_operations)`` — NEW lists; never mutates the
    inputs. Surgical: a NON-recording fetch (``source:"upload"``) and a recording op
    whose input_ref already points at an upstream op output (not a user input) are left
    untouched. A user-upload input referenced by ANY non-recording op is preserved (it is
    a legitimate shared input, not garbage). ``input_ref`` is optional in the spec schema,
    so clearing it on the recording op keeps the spec valid."""
    rec_ops = [op for op in operations if _is_recording_fetch_op(op)]
    if not rec_ops:
        return inputs, operations

    # Names a recording op points at, restricted to declared USER-upload inputs.
    user_names = {i.get("name") for i in inputs
                  if isinstance(i, dict) and i.get("source") in (None, "user")}
    rec_upload_refs: set[str] = set()
    for op in rec_ops:
        rec_upload_refs |= (_ref_names(op.get("input_ref")) & user_names)
    if not rec_upload_refs:
        return inputs, operations

    # Keep any of those that a NON-recording op also consumes (shared legitimate input).
    other_refs: set[str] = set()
    for op in operations:
        if _is_recording_fetch_op(op):
            continue
        consumed, _ = _op_sources(op)
        other_refs |= consumed
    drop = rec_upload_refs - other_refs
    if not drop:
        return inputs, operations

    corrected_inputs = [i for i in inputs
                        if not (isinstance(i, dict) and i.get("name") in drop)]
    corrected_ops: list[dict] = []
    for op in operations:
        if _is_recording_fetch_op(op) and (_ref_names(op.get("input_ref")) & drop):
            op = {k: v for k, v in op.items() if k != "input_ref"}
        corrected_ops.append(op)

    if mission_indicates_date_range(mission):
        existing = {i.get("name") for i in corrected_inputs if isinstance(i, dict)}
        for di in _spec_date_range_inputs():
            if di["name"] not in existing:
                corrected_inputs.append(di)
                existing.add(di["name"])
    if not corrected_inputs:
        # Never strip a recording skill to zero inputs when it has no date range — the
        # recording IS the data source, so an empty inputs list is correct here.
        logger.info("recording-fetch spec correction: skill has no user inputs after "
                    "dropping spurious upload (recording is the data source)")
    return corrected_inputs, corrected_ops


def strip_dangling_recording_input_refs(skill_spec: dict, run_inputs: dict) -> dict:
    """RUN-path twin of the BUG-v2 correction (senior-review [P1] patch): an
    ALREADY-STORED garbage spec keeps a recording-fetch op whose ``input_ref`` names a
    user-upload input the corrected run form no longer collects. The interpreter
    resolves ``input_ref`` BEFORE dispatching the op (``_resolve_data``), so that
    dangling ref crashes the run (``unresolved input_ref``) even though the recording
    DOWNLOAD — injected as ``fetch_data[op_id]`` — is the op's real data source and the
    resolved input is ignored.

    Strip a ref ONLY when ALL hold (so every other spec runs bit-identically):
      * the op is a browser-recording fetch (``source=="recording"`` AND
        ``access_method=="browser_recording"``);
      * the ref is a BARE declared-input name — never an op id or an ``op.output``
        upstream link (those resolve from prior op outputs at run time);
      * the run inputs do NOT carry that name (an old-style run that DID upload the
        garbage table still resolves it → unchanged, backward-compatible).

    Pure: returns a NEW spec dict when something was stripped, the SAME object when
    nothing was (the hot path for every healthy spec)."""
    ops = (skill_spec or {}).get("operations") or []
    op_ids = {op.get("id") for op in ops if isinstance(op, dict)}
    changed = False
    new_ops: list[Any] = []
    for op in ops:
        if not _is_recording_fetch_op(op) or "input_ref" not in op:
            new_ops.append(op)
            continue
        ir = op.get("input_ref")
        refs = list(ir) if isinstance(ir, list) else [ir]
        keep = []
        for r in refs:
            name = next(iter(_ref_names(r)), None)  # bare input name; None for op.output
            dangling = (name is not None and name not in run_inputs
                        and name not in op_ids)
            if not dangling:
                keep.append(r)
        if len(keep) == len(refs):
            new_ops.append(op)
            continue
        changed = True
        stripped = {k: v for k, v in op.items() if k != "input_ref"}
        if keep:
            stripped["input_ref"] = keep if isinstance(ir, list) else keep[0]
        logger.info(
            "recording-fetch run correction: stripped dangling input_ref %r from op %r "
            "(recording download is the data source)", ir, op.get("id"))
        new_ops.append(stripped)
    if not changed:
        return skill_spec
    out = dict(skill_spec)
    out["operations"] = new_ops
    return out


_USER_PARAM_REF = re.compile(r"\$\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}")
_NUMERIC_COND_OPS = frozenset({">", ">=", "<", "<="})

# ── RC1: normalize LLM-emitted {{name}} placeholders → canonical ${slug} ──────────
# The intake LLM sometimes emits a run-time parameter as a Handlebars-style
# ``{{năm sinh}}`` (curly braces, RAW Vietnamese with accents + spaces) inside a
# filter/detect comparison value — instead of the canonical ``${name}``. That format is
# INVISIBLE to the whole user-parameter rail (``sync_user_param_inputs`` /
# ``derive_run_inputs`` / interpreter ``_substitute_scalar_params`` all key on ``${…}``),
# so the param is treated as a LITERAL string: the run form never asks for it and the op
# compares against the placeholder text (silently wrong). Rewrite each such ``{{…}}`` to
# ``${slug}`` (accent/space-folded via ``slugify_vi``, mirroring the FE ``paramNameFor``)
# so the SAME rail that handles a toggled ``${param}`` picks it up.
#: A ``{{name}}`` placeholder. Non-greedy, no nested braces. A ``{{runtime.<key>}}``
#: recording placeholder is a DIFFERENT mechanism (replay dynamic_params) — left intact.
_CURLY_PARAM_REF = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def _slug_param_name(text: str) -> str:
    """Canonical run-param identifier from free text (mirrors the FE ``paramNameFor``):
    ``slugify_vi`` (accent/space-fold → snake_case) then ensure it starts with
    ``[a-z_]`` (prefix ``p_`` otherwise) so it is a valid ``${identifier}``.
    ``"năm sinh"`` → ``"nam_sinh"``; ``"2024"`` → ``"p_2024"``."""
    base = slugify_vi(text, "param")
    return base if re.match(r"^[a-z_]", base) else f"p_{base}"


def normalize_curly_user_params(spec: dict) -> dict:
    """Rewrite ``{{name}}`` user-parameter placeholders to canonical ``${slug}`` in
    transform/detect op params (RC1).

    Scoped to transform/detect (the comparison-value targets, same scope as
    ``sync_user_param_inputs``); SKIPS the data-ref keys (``input_ref``/``left_ref``/
    ``right_ref``) and any ``{{runtime.*}}`` recording placeholder. Pure: returns a NEW
    spec when it rewrote anything, else the SAME object (identity no-op for the common
    case where the placeholder is already ``${…}`` or absent). Run this BEFORE
    ``sync_user_param_inputs`` so the sync sees the canonical ``${slug}`` and declares it."""
    ops = spec.get("operations")
    if not isinstance(ops, list):
        return spec

    changed = False

    def _sub_str(s: str) -> str:
        nonlocal changed

        def _rep(m: "re.Match[str]") -> str:
            nonlocal changed
            inner = m.group(1).strip()
            if inner.startswith("runtime."):
                return m.group(0)  # recording dynamic-param — a different mechanism
            changed = True
            return "${" + _slug_param_name(inner) + "}"

        return _CURLY_PARAM_REF.sub(_rep, s)

    def _walk(v: Any) -> Any:
        if isinstance(v, str):
            return _sub_str(v)
        if isinstance(v, dict):
            return {
                k: (val if k in ("input_ref", "left_ref", "right_ref") else _walk(val))
                for k, val in v.items()
            }
        if isinstance(v, list):
            return [_walk(x) for x in v]
        return v

    new_ops: list[Any] = []
    for op in ops:
        if isinstance(op, dict) and op.get("kind") in ("transform", "detect"):
            params = op.get("params")
            if isinstance(params, dict):
                op = {**op, "params": _walk(params)}
        new_ops.append(op)
    if not changed:
        return spec
    return {**spec, "operations": new_ops}


def _infer_user_param_type(spec: dict, name: str) -> str:
    """Infer a run-time param's type from the filter/detect condition that references it.

    A ``${name}`` used with a numeric comparison (``>`` / ``>=`` / ``<`` / ``<=``) is a
    number (``decimal`` — B1 coerces, and a numeric compare works for int values too);
    anything else (``==`` / ``contains`` / …) is a ``string``. Deterministic; defaults to
    ``string`` when no comparison hint is found."""
    ref = "${" + name + "}"
    for op in spec.get("operations") or []:
        if not isinstance(op, dict) or op.get("kind") not in ("transform", "detect"):
            continue
        for rule in (op.get("params") or {}).get("rules") or []:
            for cond in (rule.get("conditions") or []) if isinstance(rule, dict) else []:
                if isinstance(cond, dict) and str(cond.get("value")).strip() == ref:
                    if str(cond.get("op") or "").strip() in _NUMERIC_COND_OPS:
                        return "decimal"
    return "string"


def sync_user_param_inputs(spec: dict) -> dict:
    """Ensure every ``${name}`` run-time parameter referenced in a transform/detect op's
    params has a matching ``source:"user"`` input declaration on the spec (B0).

    The edit surface writes ``${name}`` into a filter/detect comparison value when the
    user toggles "hỏi lúc chạy"; this sync DECLARES the run-input (type inferred from the
    comparison op) so the build rail (``_wire_inputs`` → ``derive_run_inputs`` →
    ``interpreter._substitute_scalar_params``) surfaces it on the run form and fills it at
    run time. Scoped to transform/detect refs (the B0 comparison-value targets). Only ADDS
    missing declarations — never removes (a manually-declared / typed input is honored) —
    and skips a name already declared as an input OR produced as an op output (an upstream
    ref, not a user param). Pure: returns a NEW spec dict when it added inputs, else the
    SAME object."""
    ops = spec.get("operations")
    if not isinstance(ops, list):
        return spec
    declared = {
        i.get("name") for i in (spec.get("inputs") or [])
        if isinstance(i, dict) and i.get("name")
    }
    produced = {
        o.get("name") for o in (spec.get("outputs") or [])
        if isinstance(o, dict) and o.get("name")
    }
    op_ids = {op.get("id") for op in ops if isinstance(op, dict) and op.get("id")}

    refs: list[str] = []
    seen: set[str] = set()
    for op in ops:
        if not isinstance(op, dict) or op.get("kind") not in ("transform", "detect"):
            continue
        params = op.get("params")
        if not isinstance(params, dict):
            continue
        for k, v in params.items():
            if k in ("input_ref", "left_ref", "right_ref"):
                continue
            for m in _USER_PARAM_REF.finditer(_json_str(v)):
                nm = m.group(1)
                if nm in seen or nm in declared or nm in produced or nm in op_ids:
                    continue
                seen.add(nm)
                refs.append(nm)
    if not refs:
        return spec

    new_inputs = list(spec.get("inputs") or [])
    for nm in refs:
        new_inputs.append({
            "name": nm, "type": _infer_user_param_type(spec, nm),
            "source": "user", "required": True,
        })
    return {**spec, "inputs": new_inputs}


def _json_str(v: Any) -> str:
    """Flatten any params value to a string so the ``${name}`` scan reaches refs nested in
    dicts/lists (a keep_rows ``rules[].conditions[].value``)."""
    if isinstance(v, str):
        return v
    import json as _json
    try:
        return _json.dumps(v, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(v)


__all__ = [
    "source_part_count",
    "sources_for_skill",
    "inputs_from_source_list",
    "operation_from_detailed",
    "strip_output_deliverable_inputs",
    "humanize_param_name",
    "extract_recording_param_keys",
    "extract_recording_param_formats",
    "recording_param_inputs",
    "recording_fetch_ops",
    "enrich_inputs_with_recording_params",
    "mission_indicates_date_range",
    "date_range_inputs",
    "is_pending_recording_id",
    "recording_bindings_from_proposal",
    "resolve_pending_recording_ops",
    "pending_recordings_from_definition",
    "correct_recording_fetch_inputs",
    "correct_recording_fetch_spec",
    "strip_dangling_recording_input_refs",
    "drop_unreferenced_recording_upload_inputs",
    "normalize_upload_input_types",
    "sync_user_param_inputs",
    "normalize_curly_user_params",
]
