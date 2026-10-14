"""Deterministic MOCK for the intake extractor (Lane A2 — mock parity for CI).

``config.llm_mock_enabled`` (env ``LLM_MOCK=1`` or per-call ``mock=True``) routes
the extractor here instead of the live LLM, so tests/CI fill a plausible,
schema-valid :data:`~services.runtime.ai.intake_schema.INTAKE_SCHEMA` WITHOUT an
API key. Split out of ``intake_extractor.py`` to keep that module under the
500-LOC guardrail (mirrors the ``job_analyzer_mock`` convention).

CONTRACT (the properties the tests assert):
  * DETERMINISTIC — the same input text yields the SAME structured output (no
    randomness, no clock, no I/O); same input → same SHAPE.
  * SCHEMA-VALID — the output passes :func:`validate_intake` for any input,
    including the empty string (then a minimal manual-mode skeleton).
  * EXTRACT-ONLY (R-01) — it fills the intake schema; it NEVER emits agents,
    edges, or a graph. The keys are exactly the intake fields.

The heuristic is intentionally simple (keyword matches on the ORIGINAL text), like
``job_analyzer_mock`` — enough for a realistic fixture, never a real analyzer.
"""
from __future__ import annotations

import re
from typing import Any

# Keyword cues (case-insensitive). Vietnamese + English, matching the pilot copy.
_PORTAL_RE = re.compile(
    r"(?i)(cổng|portal|đăng nhập|login|bi\b|hệ thống|website|web\b|trang web)",
)
_LOGIN_RE = re.compile(r"(?i)(đăng nhập|login|tài khoản|username|mật khẩu|password|sso)")
_OTP_RE = re.compile(r"(?i)(otp|one[- ]?time|mã xác thực|2fa|two[- ]?factor)")
_FILE_RE = re.compile(r"(?i)(file|tệp|excel|xlsx|xls|csv|upload|tải lên|bảng tính)")
#: A file that the USER uploads directly (not one a portal downloads). Only these
#: cues justify a SEPARATE kind=file input source when a portal is also present —
#: otherwise the file is the portal's OWN download (the fetch output), not an
#: independent upload, and modelling it as a second input is the double-model bug.
_UPLOAD_RE = re.compile(r"(?i)(tải lên|upload|đính kèm|attach|người dùng (cung cấp|gửi|tải)|do người dùng|gửi kèm)")
_FOLDER_RE = re.compile(r"(?i)(thư mục|folder|nhiều file|multi[- ]?file|hàng loạt|batch)")
_EMAIL_RE = re.compile(r"(?i)(email|e-mail|hộp thư|inbox|gửi mail|nhận mail)")
_API_RE = re.compile(r"(?i)(api|rest|graphql|endpoint|webhook)")
_DOCUMENT_RE = re.compile(r"(?i)(tài liệu|document|pdf|docx|markdown|\.md\b|html|đọc nguyên văn)")

# ── Transform cues ────────────────────────────────────────────────────────────
# A đối-soát BRD reads "gộp/ghép N nguồn theo <khóa> → (tổng hợp) → tính chênh
# lệch → lọc dòng lệch". We classify the verbs that prose IMPLIES, generalized:
#   * COMBINE language that targets sources on a key ⇒ join (the đối-soát first
#     step). "gộp/ghép ... theo ..." is a JOIN-on-key, NOT a group-by aggregate —
#     this is the common mis-read that left the chain starting at group.
#   * AGGREGATE language ("nhóm theo / tổng hợp / cộng tổng / theo ngày|kỳ") ⇒ group.
#   * COMPUTE-a-difference language ⇒ derive (the discrepancy column).
#   * KEEP-the-different-rows language ⇒ filter.
#   * RECONCILE is the keyed 3-bucket match — used INSTEAD OF derive+filter, never
#     stacked on top of them (see the mutual-exclusion in mock_extract_intake).
_COMBINE_RE = re.compile(r"(?i)(đối chiếu|đối soát|so khớp|gộp|ghép|hợp nhất|join|vlookup|khớp|match)")
_JOIN_KEY_RE = re.compile(
    r"(?i)(theo (số|mã|khóa|key|cột|id|hóa đơn|hđ)|on (key|column)|theo [\wÀ-ỹ]+ (hđ|hóa đơn|đơn))",
)
_RECON_WORD_RE = re.compile(r"(?i)(đối soát|đối chiếu|reconcil|so sánh số liệu|so sánh kết quả)")
_GROUP_RE = re.compile(r"(?i)(nhóm theo|nhóm|group|tổng hợp|cộng tổng|cộng dồn|tổng tiền|theo ngày|theo kỳ)")
_FILTER_RE = re.compile(r"(?i)(lọc|filter|chỉ giữ|loại bỏ|điều kiện|khác 0|≠ 0|!= 0|dòng lệch|dòng chênh)")
_DERIVE_RE = re.compile(r"(?i)(tính|derive|công thức|formula|chênh lệch|chênh|hiệu|so với)")
_RECONCILE_RE = re.compile(r"(?i)(đối soát|reconcil|so sánh kết quả|khác biệt|discrepan)")

_REPORT_RE = re.compile(
    r"(?i)(báo cáo|report|export|file đầu ra|output file|deliverable|"
    r"\bxuất\s+(?:ra\s+)?(?:báo cáo|file|kết quả|pdf|xlsx?|csv|docx?|markdown|txt|excel|word))"
)
_CRON_RE = re.compile(
    r"(?i)(hàng ngày|daily|hàng tuần|weekly|hàng tháng|monthly|hàng kỳ|định kỳ|"
    r"mỗi ngày|mỗi tuần|mỗi tháng|cuối tháng|đầu tháng|theo lịch|schedule)",
)
_MONTHLY_RE = re.compile(r"(?i)(hàng tháng|monthly|cuối tháng|đầu tháng|theo tháng|mỗi tháng)")
_WEEKLY_RE = re.compile(r"(?i)(hàng tuần|weekly|mỗi tuần|thứ hai|thứ 2|monday)")

#: Best-effort join-key cues → a default key column name the JOIN builds on. The
#: real key is confirmed by the user; this only keeps the mock's join non-empty so
#: the extract→build chain is exercisable (an empty ``on`` makes the builder refuse).
#: Ordered: a more specific cue wins (số HĐ over a bare id).
_JOIN_KEY_HINTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(số hóa đơn|số hđ|hóa đơn|hđ\b|invoice)"), "So_HD"),
    (re.compile(r"(?i)(mã (kh|khách|đơn|sp|sản phẩm)|mã\b|code)"), "Ma"),
    (re.compile(r"(?i)(id\b|khóa|key)"), "ID"),
)


def _best_effort_join_key(text: str) -> list[str]:
    """A plausible default join-key column from the doc's key cues (đối-soát BRDs say
    'theo số HĐ / mã / khóa'). Deterministic; returns ``["So_HD"]`` as the đối-soát
    fallback so the mock's JOIN is always non-empty + buildable (the user confirms the
    real column later). NEVER returns ``[]`` for a join (that would make the deterministic
    builder refuse with MISSING_OP_PARAM, defeating the CI chain-coverage this fixture
    exists for)."""
    for pattern, key in _JOIN_KEY_HINTS:
        if pattern.search(text):
            return [key]
    return ["So_HD"]


def mock_extract_intake(text: str, *, locale: str = "vi") -> dict[str, Any]:
    """Deterministic, schema-valid IntakeSchema from ``text`` (mock parity).

    Pure function: no randomness, no clock, no I/O — the same ``text`` always
    yields the same dict. Fills sources/sessions/transforms/output/schedule from
    keyword cues. EXTRACT-ONLY: no agents, no edges, no graph (R-01).
    """
    t = text or ""
    vi = not locale.startswith("en")

    sources: list[dict[str, Any]] = []
    sessions: list[dict[str, Any]] = []

    # ── Sources (ordered, deterministic by cue) ──────────────────────────────
    has_portal = bool(_PORTAL_RE.search(t))
    if has_portal:
        auth = "otp" if _OTP_RE.search(t) else ("login" if _LOGIN_RE.search(t) else "login")
        portal_name = "Cổng dữ liệu" if vi else "Data portal"
        sources.append({
            "name": portal_name,
            "kind": "portal",
            "auth": auth,
            "role": "input",
            "description": (
                "Cổng cần đăng nhập một lần để tải dữ liệu." if vi
                else "Portal requiring a one-time login to fetch data."
            ),
        })
        sessions.append({"portal": portal_name, "login_kind": auth})

    if _FOLDER_RE.search(t):
        sources.append({
            "name": "Thư mục dữ liệu" if vi else "Data folder",
            "kind": "folder",
            "auth": "none",
            "match": "*.xlsx",
            "role": "input",
            "description": (
                "Thư mục chứa nhiều file dữ liệu cùng định dạng." if vi
                else "Folder holding multiple data files of the same shape."
            ),
        })
    elif _FILE_RE.search(t):
        # A separate kind=file INPUT is justified only for a file the USER uploads
        # directly. When a portal is present and there is NO upload cue, the file
        # mention (báo cáo/CSV/Excel the portal downloads/exports) is the portal's
        # OWN download — the fetch output, not an independent input. Emitting a
        # second file input here is the double-model bug ("2 inputs but no join").
        # So suppress the file input UNLESS it is an explicit upload, OR there is no
        # portal at all (then the file IS the standalone uploaded source).
        if not has_portal or _UPLOAD_RE.search(t):
            sources.append({
                "name": "File dữ liệu" if vi else "Data file",
                "kind": "file",
                "auth": "none",
                "match": "*.xlsx",
                "role": "input",
                "description": (
                    "File dữ liệu do người dùng tải lên." if vi
                    else "Data file uploaded by the user."
                ),
                "content_kind": "document" if _DOCUMENT_RE.search(t) else "table",
            })

    if _EMAIL_RE.search(t):
        sources.append({
            "name": "Hộp thư" if vi else "Mailbox",
            "kind": "email",
            "auth": "login",
            "role": "input",
            "description": (
                "Nguồn dữ liệu nhận qua email." if vi
                else "Data received via email."
            ),
        })

    if _API_RE.search(t):
        sources.append({
            "name": "API hệ thống" if vi else "System API",
            "kind": "api",
            "auth": "none",
            "role": "input",
            "description": (
                "Nguồn dữ liệu qua API." if vi else "Data fetched via an API."
            ),
            "content_kind": "document" if _DOCUMENT_RE.search(t) else "table",
        })

    # Always at least one INPUT source so the intake is meaningful.
    if not sources:
        sources.append({
            "name": "Nguồn dữ liệu chính" if vi else "Primary data source",
            "kind": "file",
            "auth": "none",
            "role": "input",
            "description": (
                "Dữ liệu từ tài liệu đã cung cấp." if vi
                else "Data from the provided document."
            ),
        })

    # Absence is meaningful: the builder owns the content-kind-specific default.
    # Inventing an output here would erase the distinction between implicit and
    # explicitly requested delivery that Phase D needs.
    output = []
    if _REPORT_RE.search(t):
        out_name = "Báo cáo kết quả" if vi else "Result report"
        sources.append({
            "name": out_name,
            "kind": "file",
            "auth": "none",
            "role": "output",
            "description": (
                "File kết quả do quy trình tạo ra (không phải đầu vào)." if vi
                else "Result file the process produces (never an input)."
            ),
        })
        output = [{
            "name": out_name,
            "format": "text" if _DOCUMENT_RE.search(t) else "xlsx",
            "description": (
                "Kết quả cuối cùng của quy trình." if vi
                else "The final deliverable of the process."
            ),
        }]

    # ── Transforms (intake VERBS only; the mapper translates later) ───────────
    #
    # Build the ORDERED sequence a đối-soát BRD implies — generalized as
    # "combine → (aggregate) → compute-difference → compare → filter":
    #   join/merge → group → derive → reconcile → filter → pivot
    # never transforms=[] for a doc that clearly combines/compares/filters data.
    # The cues are heuristic, but the ORDER and the reconcile-vs-derive+filter
    # mutual-exclusion below are the đối-soát invariants the live prompt teaches.
    transforms: list[dict[str, Any]] = []

    combine = bool(_COMBINE_RE.search(t))
    has_key = bool(_JOIN_KEY_RE.search(t))
    derive = bool(_DERIVE_RE.search(t))
    filter_rows = bool(_FILTER_RE.search(t))
    # A standalone reconcile is the keyed 3-bucket match. Use it INSTEAD OF the
    # derive+filter decomposition (never both): only when the doc says đối soát /
    # reconcile but does NOT also spell out compute-then-filter the diff rows.
    reconcile = bool(_RECON_WORD_RE.search(t)) and not (derive and filter_rows)

    # 1. join (combine ON A KEY) vs merge (plain union of like-shaped parts).
    #    "gộp/ghép ... theo <khóa>" is a JOIN, not a group-by — the đối-soát chain
    #    starts here. Combine language WITHOUT a key cue is a plain merge/union.
    #
    #    Best-effort params (NOT empty): the live prompt teaches the LLM to fill
    #    APPROXIMATE columns/keys/expr the user later confirms — the mock mirrors
    #    that so the extract→build chain is EXERCISABLE in CI (an empty ``on``/
    #    ``expr``/``predicate`` would make the deterministic builder REFUSE, so CI
    #    would never reach the chain-wiring path this fixture exists to cover).
    if combine and has_key:
        transforms.append({
            "op": "join",
            "params": {"on": _best_effort_join_key(t), "how": "outer"},
            "description": (
                "Ghép dữ liệu hai nguồn theo khóa." if vi
                else "Join the two sources on a key."
            ),
        })
    elif combine:
        transforms.append({
            "op": "merge",
            "params": {"mode": "concat"},
            "description": (
                "Hợp nhất dữ liệu các nguồn cùng định dạng." if vi
                else "Merge like-shaped sources."
            ),
        })

    # 2. group — only when the prose aggregates ("nhóm theo / tổng hợp / cộng tổng").
    if _GROUP_RE.search(t):
        transforms.append({
            "op": "group",
            "params": {"by": [], "agg": {}},
            "description": (
                "Gộp theo khóa và cộng tổng." if vi
                else "Group by a key and sum."
            ),
        })

    # 3. derive — the discrepancy column ("tính chênh lệch / hiệu / so với"). Emit the
    #    STRUCTURED no-expression {as, kind, left, right} shape — the SAME contract the
    #    live prompt now teaches the LLM (parity: the no-key/test path agrees with the live
    #    path) and the one _normalize_derivations composes WITHOUT a free-text expr that
    #    could carry a bare spaced/diacritic column the engine refuses (the P1-D exposure).
    #    A best-effort difference (CL = Tien_trai − Tien_phai) so the derive_column op
    #    builds; the user refines the real columns at confirm.
    if derive:
        transforms.append({
            "op": "derive",
            "params": {"as": "CL", "kind": "sub", "left": "Tien_trai", "right": "Tien_phai"},
            "description": (
                "Tính giá trị suy ra (vd: chênh lệch)." if vi
                else "Derive a computed value (e.g. a difference)."
            ),
        })

    # 4. reconcile — keyed 3-bucket match, mutually exclusive with derive+filter.
    if reconcile:
        transforms.append({
            "op": "reconcile",
            "params": {"left": "", "right": "", "key": []},
            "description": (
                "Đối soát hai nguồn và liệt kê khác biệt." if vi
                else "Reconcile the two sources and list differences."
            ),
        })

    # 5. filter — keep only the discrepancy rows ("lọc dòng lệch / khác 0"). Emit the
    #    STRUCTURED {mode, match, conditions[]} shape — the SAME contract the live prompt
    #    now teaches the LLM (parity: no-key/test path agrees with the live path) and the
    #    one filter_rules_or_issue composes without ever falling back to the silent
    #    string-equality wipe. The đối-soát default keeps the non-zero discrepancy column
    #    ``CL`` (the rows that differ). conditions[] is non-empty so the transform op
    #    builds + actually filters (an empty filter would silently keep every row — the
    #    unfiltered-output bug); op is a SYMBOL ('!=') the engine recognises.
    if filter_rows:
        transforms.append({
            "op": "filter",
            "params": {
                "mode": "keep",
                "match": "all",
                "conditions": [{"column": "CL", "op": "!=", "value": "0"}],
            },
            "description": (
                "Lọc các dòng có chênh lệch khác 0." if vi
                else "Keep the rows whose discrepancy is non-zero."
            ),
        })

    # Always at least one transform so downstream mapping has something to map.
    if not transforms:
        transforms.append({
            "op": "merge",
            "params": {"mode": "concat"},
            "description": (
                "Hợp nhất dữ liệu các nguồn cùng định dạng." if vi
                else "Merge data from like-shaped sources."
            ),
        })

    # intake-dag-wiring R-3: wire the (linear) mock chain with explicit step refs so the
    # no-API-key path exercises normalize_transform_refs too. Each single-input op after the
    # first re-reads the immediately prior step "T{k}" — which resolves to the SAME producer
    # the linear default would pick, so the built definition is byte-identical, only now the
    # ref machinery is on the hot path in CI. Multi-input ops (join/merge/reconcile) keep the
    # linear source fan-in (the mock does not synthesize their left/right branch tails).
    _single_input_ops = {"filter", "group", "derive", "pivot"}
    for k in range(1, len(transforms)):
        if transforms[k].get("op") in _single_input_ops:
            transforms[k]["from_ref"] = f"T{k}"

    # ── Schedule (cron only when a recurring cadence is stated) ───────────────
    schedule: dict[str, Any]
    if _CRON_RE.search(t):
        if _MONTHLY_RE.search(t):
            cron = "0 9 1 * *"      # 09:00 on the 1st of each month
        elif _WEEKLY_RE.search(t):
            cron = "0 9 * * 1"      # 09:00 every Monday
        else:
            cron = "0 9 * * *"      # 09:00 daily
        schedule = {"mode": "cron", "cron": cron}
    else:
        schedule = {"mode": "manual"}

    # ── Goal (first meaningful line, truncated) ───────────────────────────────
    first_line = ""
    for line in t.splitlines():
        s = line.strip()
        if s:
            first_line = s
            break
    if first_line:
        goal = first_line[:160]
    else:
        goal = "Tự động hóa quy trình xử lý dữ liệu." if vi else "Automate the data process."

    return {
        "goal": goal,
        "sources": sources,
        "sessions": sessions,
        "transforms": transforms,
        "output": output,
        "schedule": schedule,
    }
