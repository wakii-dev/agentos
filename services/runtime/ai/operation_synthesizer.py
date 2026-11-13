"""Per-skill operation synthesis (spec: skill-spec-detail-and-io-presentation R-01/R-06).

Replaces the skeleton-op fallback (a lone `dedupe` that looked complete but was empty)
with a real, ordered chain of parameterized operations derived from the skill's mission +
the relevant business rules + its inputs/outputs — so the spec reflects the requirement
and is verifiable. Multi-file inputs ALWAYS get a leading `merge` op (R-06).

Reuses the Wave-1 plumbing (forced tool_use + server-side jsonschema validate + one
repair pass); the model output is never trusted blind. If synthesis still can't produce a
valid chain it emits an explicit `needs_detail` op — visible, never a silent dedupe.
"""
from __future__ import annotations

import logging
from typing import Any

from services.runtime.specs.fetch_sources import DEVICE_ACCESS_METHOD, FETCH_SOURCES
from services.runtime.specs.validator import validate_skill_spec
from services.runtime.text_utils import slugify_vi

from .gateway import call_tool, capture_spec_policy
from .llm_service import LLMService, LLMUnavailableError

logger = logging.getLogger(__name__)

# ── Browser/portal fetch convention ──────────────────────────────────────────
# A fetch whose data comes from a web UI (a portal you log into and download from,
# with no API) is replayed from a *recording*. The valid shape per
# operation_kinds.schema.json#/$defs/params_fetch is:
#   {source:"recording", recording_id:<id>, access_method:"browser_recording"}
# (source∈{recording,live,upload,api}; source=recording ⇒ recording_id REQUIRED;
#  additionalProperties:false ⇒ NO action/file_pattern/etc.)
#
# Until a real recording is taught, the recording_id is a PENDING SENTINEL —
# `rec_pending_<skill_id>` — which keeps the op schema-valid AND lets the
# team-builder surface the skill as "Cần dạy" (needs teaching). The sentinel lives
# ONLY in skill_spec.operations[].params.recording_id; it is deliberately NOT the
# same field as the team-draft `config_draft.recording_id` (the latter is hydrated
# from a REAL taught recording in skills.config_json — F-31 — and drives the
# "Đã dạy"/"Cần dạy" badge in TeamCreation). So a pending sentinel never wrongly
# flips an untaught skill to "taught".
BROWSER_ACCESS_METHOD = "browser_recording"
_REC_PENDING_PREFIX = "rec_pending_"

# Sources the schema accepts.
_VALID_FETCH_SOURCES = frozenset(FETCH_SOURCES)
# Keys params_fetch permits (additionalProperties:false) — anything else is stripped.
_ALLOWED_FETCH_PARAM_KEYS = frozenset({"source", "recording_id", "access_method", "url", "params",
                                       "dynamic_params"})

# Mission/data-source signals that the fetch is a web-UI/portal download (no API),
# i.e. it must be replayed from a browser recording rather than uploaded.
_BROWSER_KEYWORDS = (
    "browser", "portal", "web ui", "web-ui", "web_ui", "website", "web site",
    "download", "tải xuống", "tải về", "tải file", "đăng nhập", "trình duyệt",
    "cổng", "đăng nhập cổng", "login", "log in", "scrape", "crawl",
)
# data_source.access_method values that mean "replay a browser recording".
_BROWSER_ACCESS_METHODS = frozenset({"browser", "portal", "web_ui", "browser_recording"})


def _slug(text: str) -> str:
    """A stable, schema-safe id fragment for a pending-recording sentinel.

    Vietnamese-aware (BUG #1): transliterate accents before slugging so a
    Vietnamese skill label (e.g. "An Tài Xuất") does not drop letters.
    """
    return slugify_vi(text, fallback="skill")


def _pending_recording_id(skill_id: str) -> str:
    return f"{_REC_PENDING_PREFIX}{_slug(skill_id)}"


def is_pending_recording(recording_id: str | None) -> bool:
    """True when a recording_id is the not-yet-taught sentinel (needs teaching)."""
    return bool(recording_id) and str(recording_id).startswith(_REC_PENDING_PREFIX)


def _is_browser_fetch(mission: str, data_sources: list | None) -> bool:
    """Detect a web-UI/portal/download fetch from the mission text or a data source's
    declared access_method — the trigger for the recording+browser_recording shape."""
    for ds in data_sources or []:
        if not isinstance(ds, dict):
            continue
        am = str(ds.get("access_method") or "").strip().lower()
        if am in _BROWSER_ACCESS_METHODS:
            return True
        src = str(ds.get("source") or ds.get("type") or "").strip().lower()
        if src in _BROWSER_ACCESS_METHODS:
            return True
    text = (mission or "").lower()
    return any(kw in text for kw in _BROWSER_KEYWORDS)

OPS_TOOL: dict[str, Any] = {
    "name": "submit_operations",
    "description": "Submit the ordered, parameterized operations that implement this skill's job.",
    "input_schema": {
        "type": "object",
        "required": ["operations"],
        "properties": {
            "operations": {
                "type": "array",
                "description": "Ordered ops. Each: {id, kind ∈ "
                "{merge,transform,reconcile,detect,report,fetch,aggregate,llm_generate}, input_ref, "
                "params (real params for the kind), description (1 line, human-readable, in the "
                "user's language), source_br (BR ids it implements)}. A file[] input MUST start with "
                "a merge {mode:concat, expected_parts:N, on_missing_part:fail}. Use `llm_generate` "
                "ONLY for genuinely language tasks a deterministic op cannot do — summarising free "
                "text, extracting fields from prose, or classifying a row into a fixed label set.",
            }
        },
    },
}

_SYS = (
    "You are an automation architect. Given ONE skill's mission, the relevant business rules, "
    "its data sources and typed inputs/outputs, output the ORDERED operations that implement the "
    "job — real params, NOT vague labels. Vocabulary (only): merge{mode,expected_parts,"
    "on_missing_part,dedupe_key} · transform{rules:[{type:drop_rows|keep_rows(+predicate)|rename"
    "(+map)|cast(+field,to_type)|derive|fill|dedupe}]} · reconcile{left_ref,right_ref,key,"
    "compare_fields,tolerance} · detect{checks:[{id,predicate,severity}]} · report{format,columns} · "
    "fetch{source ∈ recording|live|upload|api, recording_id, access_method, url, params} · "
    "aggregate{group_by,aggregations} · "
    "llm_generate{prompt, system?, output_var, output_schema?, tier?}. "
    "Use llm_generate ONLY for a genuine NATURAL-LANGUAGE task no deterministic op can do — "
    "summarise free text, extract structured fields from prose, or classify a row into a fixed "
    "label set; `prompt`/`system` may reference upstream data via ${ref}. Prefer the deterministic "
    "ops for anything tabular/numeric. "
    "FETCH RULES (strict — the schema forbids any other key): "
    "(a) source MUST be exactly one of recording|live|upload|api — NEVER 'browser', 'web', 'download'. "
    "(b) if source='recording' then recording_id is REQUIRED. "
    "(c) for data fetched through a web UI / portal you log into and download from (no API) — i.e. a "
    "replayed portal login+download — use source='recording', access_method='browser_recording', and a "
    "recording_id (use 'rec_pending_<skill_id>' when no recording exists yet, marking the skill as "
    "needing to be taught). (d) for an uploaded file use source='upload'; for a REST API use source='api' "
    "with a url. (e) DO NOT invent params like action/file_pattern — only {source,recording_id,"
    "access_method,url,params} are allowed. "
    "Rules: predicates/formulas are 'expr: <expr>'. A file[] (multi-file) input MUST start with a "
    "`merge`. EACH op carries a `description` (one human-readable line) and `source_br` tracing the rule "
    "it implements."
)


def _expected_parts(data_sources: list[dict], input_name: str) -> int | None:
    """Best-effort part count for a multi-file input (e.g. '6 file CQT').

    Returns None when the count is genuinely unknown — the caller then renders
    "Gộp các file đầu vào" rather than a fabricated "Gộp 1 file".
    """
    for ds in data_sources or []:
        n = ds.get("expected_parts") or ds.get("file_count") or ds.get("parts")
        if isinstance(n, int) and n > 0:
            return n
    return None


def _brs(business_rules: list) -> list[str]:
    out: list[str] = []
    for br in business_rules or []:
        bid = br.get("id") if isinstance(br, dict) else (br if isinstance(br, str) else None)
        if bid:
            out.append(bid)
    return out[:3]


# ── Generic reconciliation column hints + the SHARED op-param generator moved to
#    ``_synth_params`` (the 500-LOC guardrail). ``synthesize_op_params`` is re-imported here
#    so ``_mock_synthesize`` (below) keeps using it unchanged; ``team_compose`` imports it
#    from here too. (``_reconcile_key_compare`` now lives in ``_synth_params`` —
#    ``test_generic_autobuild`` imports it from there.) ──────────────────────────────────
from ._synth_params import synthesize_op_params  # noqa: E402


def _mock_synthesize(skill_type: str | None, mission: str, business_rules: list,
                     data_sources: list, inputs: list[dict], *,
                     skill_id: str = "skill") -> list[dict]:
    """Deterministic richer-than-skeleton chain, RESPECTING the skill's skill_type/role.
    transform → merge(if file[])→clean→filter→normalise; fetch/detect/report/reconcile/
    aggregate → the one op of that role. Schema-valid; carries descriptions."""
    a = (skill_type or "transform").lower()
    ref = inputs[0]["name"] if inputs else "input"
    brs = _brs(business_rules)
    if a in ("fetch", "form_upload", "upload"):
        # A web-UI/portal download (no API) is REPLAYED from a browser recording —
        # source=recording + access_method=browser_recording. With no recording yet,
        # use the pending sentinel so the op is schema-valid AND the team-builder
        # surfaces the skill as "Cần dạy" (needs teaching). Otherwise it's an upload.
        if _is_browser_fetch(mission, data_sources):
            return [{"id": "op_0_fetch", "kind": "fetch", "input_ref": ref,
                     "params": {"source": "recording",
                                "access_method": BROWSER_ACCESS_METHOD,
                                "recording_id": _pending_recording_id(skill_id)},
                     "description": "Phát lại phiên ghi để đăng nhập cổng và tải dữ liệu (cần dạy).",
                     "source_br": []}]
        return [{"id": "op_0_fetch", "kind": "fetch", "input_ref": ref,
                 "params": {"source": "upload"},
                 "description": "Thu thập / nạp file dữ liệu đầu vào.", "source_br": []}]
    if a == "detect":
        return [{"id": "op_0_detect", "kind": "detect", "input_ref": ref,
                 "params": synthesize_op_params("detect"),
                 "description": "Kiểm tra/phát hiện lỗi theo quy tắc nghiệp vụ.", "source_br": brs}]
    if a == "report":
        return [{"id": "op_0_report", "kind": "report", "input_ref": ref,
                 "params": {"format": "xlsx"},
                 "description": "Xuất báo cáo kết quả đối soát.", "source_br": []}]
    if a == "reconcile":
        # Two DISTINCT sources — left = first input, right = second. Falling back to
        # the same ref on both sides (the old bug) reconciled a source against itself
        # and always reported clean.
        names = [i["name"] for i in inputs] or [ref]
        left = names[0]
        right = names[1] if len(names) > 1 else names[0]
        # Generic scaffold: derive a plausible join key + compare column from the
        # mission/business-rule text (case-agnostic vocab), else the generic defaults,
        # via the SHARED synthesize_op_params (one param-gen SoT — also used by the
        # classic analysis-lane composer). key_normalize folds cosmetic key differences
        # (zero-padded invoice numbers, whitespace, case) so they don't false-"missing".
        # The user confirms/edits in the Đặc tả form; the golden-gate verifies.
        return [{"id": "op_0_reconcile", "kind": "reconcile",
                 "params": {"left_ref": left, "right_ref": right,
                            **synthesize_op_params("reconcile", mission=mission,
                                                   business_rules=business_rules)},
                 "description": (f"Đối soát hai nguồn ({left} ↔ {right}) theo khóa giao dịch."
                                 if len(names) > 1
                                 else "Đối soát theo khóa giao dịch (⚠ cần nguồn thứ hai để so khớp)."),
                 "source_br": brs}]
    if a == "aggregate":
        return [{"id": "op_0_aggregate", "kind": "aggregate", "input_ref": ref,
                 "params": synthesize_op_params("aggregate"),
                 "description": "Tổng hợp dữ liệu theo nhóm.", "source_br": []}]
    # transform (default) — the multi-step data-prep chain
    file_inputs = [i for i in inputs if str(i.get("type", "")).startswith("file")]
    all_names = [i["name"] for i in inputs]
    ops: list[dict] = []
    i = 0
    # Leading merge when there are several sources to combine OR a single multi-file
    # source. With >1 input the merge concatenates ALL declared inputs (input_ref is a
    # list); with one file[] input it consumes that input's N parts.
    if len(all_names) > 1:
        n = len(all_names)
        ops.append({"id": f"op_{i}_merge", "kind": "merge", "input_ref": list(all_names),
                    "params": {"mode": "concat", "expected_parts": n, "on_missing_part": "warn"},
                    "description": f"Gộp {n} nguồn dữ liệu đầu vào thành một bảng.",
                    "source_br": []})
        ref = f"op_{i}_merge.output"
        i += 1
    elif file_inputs:
        n = _expected_parts(data_sources, file_inputs[0].get("name", ""))
        params: dict[str, Any] = {"mode": "concat", "on_missing_part": "warn"}
        if n:
            params["expected_parts"] = n
        ops.append({"id": f"op_{i}_merge", "kind": "merge", "input_ref": file_inputs[0]["name"],
                    "params": params,
                    "description": (f"Gộp {n} file đầu vào thành một bảng." if n
                                    else "Gộp các file đầu vào thành một bảng."),
                    "source_br": []})
        ref = f"op_{i}_merge.output"
        i += 1
    ops.append({"id": f"op_{i}_transform", "kind": "transform", "input_ref": ref,
                "params": synthesize_op_params("transform"),
                "description": "Làm sạch: bỏ dòng rỗng/rác và khử trùng lặp.", "source_br": []})
    ref = f"op_{i}_transform.output"
    i += 1
    # NOTE: deliberately no keyword-triggered "keep_rows expr:True" filter here — a
    # no-op predicate that LOOKS like a business filter is the kind of misleading
    # placeholder this synthesizer exists to avoid. A real filter (with a real
    # predicate) comes from the LLM path or an explicit edit, never invented.
    ops.append({"id": f"op_{i}_transform", "kind": "transform", "input_ref": ref,
                "params": {"rules": [{"type": "dedupe"}]},
                "description": "Chuẩn hóa cột về schema chuẩn phục vụ đối soát.", "source_br": []})
    return ops


def _needs_detail_op(inputs: list[dict]) -> dict:
    # Only point at a REAL declared input; with no inputs, omit input_ref entirely
    # (a detect op needs none) so this marker is always schema-valid — the
    # never-silent guarantee must never itself emit an unresolvable ref.
    op: dict[str, Any] = {
        "id": "op_needs_detail", "kind": "detect",
        "params": {"checks": [{"id": "needs_detail", "predicate": "expr: False", "severity": "error"}]},
        "description": "⚠ Chưa sinh được chi tiết thao tác — cần bổ sung trước khi kích hoạt.",
        "source_br": []}
    if inputs:
        op["input_ref"] = inputs[0]["name"]
    return op


def _repair_recording_params(params: dict[str, Any], skill_id: str) -> dict[str, Any]:
    """Deterministic repair of a ``source=recording`` op: a known recording mode (the
    ``device_recording`` mode is KEPT — it decides where the browser runs), an unknown
    mode falls back to the server-side replay, the pending sentinel when no id, and
    ``dynamic_params`` reduced to the string map the schema accepts (scalars become
    strings; anything else is dropped rather than failing the whole skill)."""
    from ._device_source import fixed_params_of
    from services.runtime.specs.fetch_sources import RECORDING_ACCESS_METHODS

    out = dict(params)
    if out.get("access_method") not in RECORDING_ACCESS_METHODS:
        out["access_method"] = BROWSER_ACCESS_METHOD
    if not out.get("recording_id"):
        out["recording_id"] = _pending_recording_id(skill_id)
    if "dynamic_params" in out:
        fixed = fixed_params_of(out.get("dynamic_params"))
        if fixed:
            out["dynamic_params"] = fixed
        else:
            out.pop("dynamic_params")
    return out


def _normalize_fetch_ops(ops: list[dict] | None, *, skill_id: str = "skill",
                         mission: str = "", data_sources: list | None = None) -> list[dict] | None:
    """R-4 REPAIR: coerce every fetch op into the valid params_fetch shape.

    The LLM (or a hand-edit) loves to invent ``source:'browser'`` plus ad-hoc
    params (``action``/``file_pattern``) — none of which the schema accepts, so the
    user would otherwise hit a raw jsonschema dump. This pass maps the exact error
    the user reported into a BUILDABLE skill:

    - ``source`` outside {recording,live,upload,api} → the browser-recording shape
      (source=recording, access_method=browser_recording, recording_id sentinel) when
      the source/intent looks web-UI (browser/portal/web_ui/download/scrape); a bare
      unknown source with no browser signal still falls back to that shape so it's
      never schema-invalid (a fetch the skill can't run is worse than one to teach).
    - ``source=recording`` with no ``recording_id`` → inject the pending sentinel
      (marks the skill "needs teaching" rather than failing validation).
    - strip every key the schema forbids (additionalProperties:false) — only
      {source,recording_id,access_method,url,params} survive.

    Mutates copies; returns a new list (or the input unchanged when no fetch op).
    """
    if not ops:
        return ops
    out: list[dict] = []
    for op in ops:
        if not isinstance(op, dict) or op.get("kind") != "fetch":
            out.append(op)
            continue
        op = dict(op)
        params = dict(op.get("params") or {})
        source = str(params.get("source") or "").strip().lower()
        am = str(params.get("access_method") or "").strip().lower()

        # Decide whether this fetch must become the replay-a-recording shape:
        #  - an explicit browser source/access_method ('browser', 'browser_recording', …),
        #  - OR a recognised out-of-enum source whose mission/data-source signals a web UI.
        # An out-of-enum source we DON'T recognise as browser-ish (a typo, or a missing
        # source) without any browser signal falls back to `upload` — the safe default for
        # a user-provided file — instead of forcing an unnecessary recording-teach step.
        explicit_browser = (am in _BROWSER_ACCESS_METHODS or source in _BROWSER_ACCESS_METHODS)
        wants_browser = explicit_browser or (
            source not in _VALID_FETCH_SOURCES and _is_browser_fetch(mission, data_sources)
        )

        if wants_browser:
            rid = params.get("recording_id") or _pending_recording_id(skill_id)
            new_params: dict[str, Any] = {
                "source": "recording",
                # A device replay stays on the device — only WHERE differs (stage 1b §0).
                "access_method": am if am == DEVICE_ACCESS_METHOD else BROWSER_ACCESS_METHOD,
                "recording_id": rid,
            }
            # Preserve a real URL if one was given (harmless, schema-allowed).
            if params.get("url"):
                new_params["url"] = params["url"]
            params = new_params
        elif source not in _VALID_FETCH_SOURCES:
            # Out-of-enum and not browser → the safe upload default (a user file).
            params = {"source": "upload"}
        else:
            # Keep an already-valid source; drop unknown keys (additionalProperties:false).
            params = {k: v for k, v in params.items() if k in _ALLOWED_FETCH_PARAM_KEYS}
            if params.get("source") == "recording":
                params = _repair_recording_params(params, skill_id)
        op["params"] = params
        out.append(op)
    return out


def _probe_valid(ops: list[dict], inputs: list[dict], outputs: list[dict]) -> bool:
    spec = {"skill_id": "probe", "name": "probe", "skill_type": "transform", "version": 1,
            "inputs": inputs or [{"name": "input", "type": "table"}],
            "outputs": outputs or [{"name": "out", "type": "table"}], "operations": ops}
    return bool(ops) and validate_skill_spec(spec).ok


def _llm_call(system: str, payload: dict, tenant_id: str, locale: str,
              llm: LLMService | None) -> list[dict] | None:
    # Custom lang line (mentions `description`), so bake it in + omit locale.
    lang = ("\n\nText fields (description) in Vietnamese." if locale.startswith("vi")
            else "\n\nText fields in English.")
    outcome = call_tool(
        llm or LLMService(), feature="synthesize_operations", system_prompt=system + lang,
        payload=payload, tool=OPS_TOOL, policy=capture_spec_policy(), tenant_id=tenant_id,
    )
    ops = (outcome.data or {}).get("operations")  # already unredacted by the gateway
    if not isinstance(ops, list) or not ops:
        return None
    return ops


def synthesize_operations(skill_name: str, mission: str, business_rules: list,
                          data_sources: list, inputs: list[dict], outputs: list[dict], *,
                          skill_type: str | None = None, tenant_id: str = "", locale: str = "vi",
                          skill_id: str | None = None,
                          llm: LLMService | None = None, mock: bool | None = None) -> list[dict]:
    """Return the ordered, validated operations for one skill. Never returns a silent
    skeleton — a synthesis that can't be made valid yields an explicit needs_detail op."""
    from services.api.config import llm_mock_enabled

    use_mock = llm_mock_enabled(mock)
    aid = skill_id or _slug(skill_name)
    payload = {"skill": skill_name, "skill_type": skill_type, "mission": mission,
               "business_rules": business_rules, "data_sources": data_sources,
               "inputs": inputs, "outputs": outputs}

    def _repair_fetch(o: list[dict] | None) -> list[dict] | None:
        # R-4: locally coerce any out-of-enum fetch (source:'browser' + action/
        # file_pattern) into the valid recording+browser_recording shape BEFORE
        # validating — so the exact error the user hit becomes a buildable skill.
        return _normalize_fetch_ops(o, skill_id=aid, mission=mission, data_sources=data_sources)

    if use_mock:
        ops = _repair_fetch(_mock_synthesize(skill_type, mission, business_rules,
                                             data_sources, inputs, skill_id=aid))
        return ops if _probe_valid(ops, inputs, outputs) else [_needs_detail_op(inputs)]

    try:
        ops = _repair_fetch(_llm_call(_SYS, payload, tenant_id, locale, llm))
    except LLMUnavailableError as exc:
        logger.warning("operation synthesis LLM unavailable: %s", exc)
        ops = None

    if ops and _probe_valid(ops, inputs, outputs):
        return ops
    # one repair pass with the validator errors
    if ops:
        errs = [str(e) for e in validate_skill_spec(
            {"skill_id": "probe", "name": "p", "skill_type": "transform", "version": 1,
             "inputs": inputs or [{"name": "input", "type": "table"}],
             "outputs": outputs or [{"name": "out", "type": "table"}], "operations": ops}).errors]
        try:
            repaired = _repair_fetch(_llm_call(
                _SYS + "\n\nThe previous operations FAILED schema validation: "
                + "; ".join(errs) + ". Return corrected operations.",
                payload, tenant_id, locale, llm))
        except LLMUnavailableError:
            repaired = None
        if repaired and _probe_valid(repaired, inputs, outputs):
            return repaired
    # deterministic fallback (still richer than skeleton); else explicit marker
    det = _repair_fetch(_mock_synthesize(skill_type, mission, business_rules,
                                         data_sources, inputs, skill_id=aid))
    if _probe_valid(det, inputs, outputs):
        logger.info("operation synthesis fell back to deterministic chain for %s", skill_name)
        return det
    return [_needs_detail_op(inputs)]


__all__ = ["synthesize_operations", "synthesize_op_params", "OPS_TOOL",
           "is_pending_recording", "BROWSER_ACCESS_METHOD"]
