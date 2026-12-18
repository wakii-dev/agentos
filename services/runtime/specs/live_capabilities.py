"""Generic LIVE-fetch capability registry — the teams/new 'live' source picker (model A).

A ``fetch`` op with ``params.source == 'live'`` pulls its data at run time from a
registered LIVE CAPABILITY: a named backend activity (a competitor-price crawl, a
tax-portal export, …) the user selects from a dropdown — a *capability picker* (model
A), NOT steered through LLM chat. This module is the SINGLE, declarative, GENERIC
registry that drives:

  * the FE dropdown (``GET …/fetch/live-capabilities`` → id / label / description /
    param form / needs_session),
  * the canonicalizer (``canonical_fetch_params('live', …)`` keeps only a *registered*
    access_method + its declared params), and
  * the generic run-path resolver (``resolve_live_fetch_data`` looks the op's
    access_method up here to dispatch the bound activity).

GENERIC tier (rules.md §3): price / tax are REGISTERED capabilities
(DATA in this table), never hardcoded composer/resolver branches. Adding a new live
source is a new :class:`LiveCapability` entry here + (if generically resolvable) a
records-returning activity — no new ``if/else`` anywhere.

Pure data + dict transforms (no I/O) — safe to import anywhere.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


class FetchConfigError(ValueError):
    """A user-facing fetch-config validation error (unknown live capability, a bad/
    missing param, a malformed recording/upload config).

    A subclass of :class:`ValueError` so existing ``except ValueError`` callers still
    catch it; the route layer maps it to HTTP 422 (fail-loud, never silent). Distinct
    from the plain ``ValueError`` ``apply_fetch_*`` raise for *op-not-found* (→ 404)."""


# ── parameter + capability shapes ─────────────────────────────────────────────


@dataclass(frozen=True)
class LiveParam:
    """One configurable argument of a live capability — drives a FE form field.

    ``type`` is one of ``string`` | ``number`` | ``date`` | ``boolean`` | ``array`` |
    ``object``. For ``array`` params, ``item_fields`` declares the per-item sub-form (a
    repeatable row of scalar fields), so a list-of-objects input (e.g. price ``targets``)
    stays fully declarative. ``object`` is a free-form JSON object kept as-is (HR-07b
    AD-6: a portal API ``query`` whose values may be nested objects/lists)."""

    name: str
    type: str
    label: str
    required: bool = False
    placeholder: str = ""
    item_fields: tuple["LiveParam", ...] = ()

    def to_public_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "type": self.type,
            "label": self.label,
            "required": self.required,
            "placeholder": self.placeholder,
        }
        if self.item_fields:
            out["item_fields"] = [f.to_public_dict() for f in self.item_fields]
        return out


@dataclass(frozen=True)
class LiveCapability:
    """A registered live data source a user can pick for a ``source=='live'`` fetch op.

    ``access_method`` is BOTH the dropdown id AND the runtime binding (the activity name
    defaults to it; override via ``activity``).

    Resolution metadata (declarative — drives ``resolve_live_fetch_data`` with NO
    per-usecase branch):
      * ``generic_resolvable`` — the GENERIC resolver threads this op's data by invoking
        ``activity`` (which MUST return ``{records_key: [row, …]}``). ``False`` ⇒ the
        generic resolver SKIPS it, either because a dedicated resolver owns it
        (``dedicated_resolver``), or because its wiring is a follow-up (see SDD).
      * ``dedicated_resolver`` — the resolver that already threads this op (e.g. price →
        ``resolve_price_fetch_data``, wired earlier in ``workflow.py``). Documentation
        for the double-resolution guard; informational.
      * ``activity`` — runtime activity name to invoke (defaults to ``access_method``).
      * ``records_key`` — which key in the activity result carries the row list.

    ``needs_session`` / ``session_role`` tell the FE whether the capability needs a
    bound login session (a tax portal) and which fetch capability binds it."""

    access_method: str
    label: str
    description: str
    params: tuple[LiveParam, ...] = ()
    needs_session: bool = False
    session_role: str | None = None
    generic_resolvable: bool = False
    dedicated_resolver: str | None = None
    activity: str | None = None
    records_key: str = "records"
    #: ``True`` ⇒ zero rows is a valid answer (an empty table), not a fetch failure — only
    #: for a capability whose "nothing found" is itself the fact (``prior_run_table``).
    allow_empty: bool = False

    @property
    def activity_name(self) -> str:
        return self.activity or self.access_method

    def to_public_dict(self) -> dict[str, Any]:
        """FE-facing view — drops the internal resolution wiring (generic_resolvable /
        dedicated_resolver / activity / records_key), which the dropdown must not see."""
        return {
            "id": self.access_method,
            "access_method": self.access_method,
            "label": self.label,
            "description": self.description,
            "params": [p.to_public_dict() for p in self.params],
            "needs_session": self.needs_session,
            "session_role": self.session_role,
        }


# ── Registered capabilities (DATA, not code) ──────────────────────────────────

#: Competitor-price crawl targets — an optional repeatable list. Empty ⇒ the activity
#: uses the run-time ``targets`` injected at run start (``_resolve_targets`` order).
_PRICE_TARGETS_PARAM = LiveParam(
    name="targets",
    type="array",
    label="SKU cần dò giá (để trống = dùng mục tiêu lúc chạy)",
    required=False,
    item_fields=(
        LiveParam("sku", "string", "Mã SKU của ta", required=True, placeholder="VD: SP123456"),
        LiveParam("url", "string", "URL trang đối thủ", required=True, placeholder="https://tiki.vn/..."),
        LiveParam("competitor", "string", "Tên đối thủ", required=False, placeholder="VD: tiki"),
    ),
)

LIVE_CAPABILITIES: tuple[LiveCapability, ...] = (
    # ── Price intelligence — the clean, fully-wired live source ──
    # Public competitor pages need no captured session (needs_session=False). Price has
    # a DEDICATED resolver (resolve_price_fetch_data — target resolution + ToS allowlist
    # + fail-closed, wired earlier in workflow.py), so the generic resolver SKIPS it
    # (generic_resolvable=False) to avoid DOUBLE-resolution.
    LiveCapability(
        access_method="fetch_competitor_prices",
        label="Dò giá đối thủ (trang công khai)",
        description=(
            "Thu thập giá đối thủ trên các trang công khai đã được duyệt; trả về bảng "
            "theo SKU (sku, đối thủ, giá, tiền tệ, URL, thời điểm thu)."
        ),
        params=(_PRICE_TARGETS_PARAM,),
        needs_session=False,
        generic_resolvable=False,
        dedicated_resolver="resolve_price_fetch_data",
        activity="fetch_competitor_prices",
    ),
    # ── Tax portal exports — registered for the FE picker; resolver wiring is a
    # FOLLOW-UP (see SDD "tax-capability feasibility"). These need a run-start BOUND
    # login session AND return FILE PATHS (cqt_files / bi_file / einvoice_results), not
    # a single row table — so they do NOT fit the records→fetch_data[op_id] frame
    # contract cleanly. needs_session=True, generic_resolvable=False ⇒ the generic
    # resolver skips them; a live tax op fail-closes (FetchNotAvailable) downstream
    # until its resolver is wired. Honest + bounded: no fragile forced path.
    LiveCapability(
        access_method="fetch_cqt_sources",
        label="Cổng CQT — hoá đơn điện tử (HDDT/MTT)",
        description=(
            "Tải nguồn HDDT/MTT từ cổng Cơ quan Thuế. Cần phiên đăng nhập đã gắn lúc "
            "chạy (chưa nối resolver — xem tài liệu thiết kế)."
        ),
        needs_session=True,
        session_role="fetch.cqt",
        generic_resolvable=False,
        activity="fetch_cqt_sources",
    ),
    LiveCapability(
        access_method="fetch_bi_source",
        label="Báo cáo BI nội bộ (FAF001)",
        description=(
            "Tải báo cáo BI nội bộ (FAF001). Cần phiên đăng nhập đã gắn lúc chạy "
            "(chưa nối resolver — xem tài liệu thiết kế)."
        ),
        needs_session=True,
        session_role="fetch.bi",
        generic_resolvable=False,
        activity="fetch_bi_source",
    ),
    # ── Reuse an earlier run's result table (GitLab #1851) — the platform's OWN record
    # (run_steps outputs of a succeeded run of the same workflow, same tenant, same
    # anchor), never an outside system; "no saved run" is an empty table (allow_empty).
    LiveCapability(
        access_method="prior_run_table",
        label="Bảng kết quả đã lưu của lượt chạy trước",
        description=(
            "Lấy lại bảng kết quả của lượt chạy thành công gần nhất của CHÍNH quy trình "
            "này với cùng mốc tra (cùng tenant); chỉ bước kết quả quy trình đã khai báo. "
            "Không có lượt nào ⇒ bảng rỗng."
        ),
        params=(
            LiveParam("step", "string", "Bước kết quả cần dùng lại (thuộc result_steps)",
                      required=True),
            LiveParam("anchor_input", "string", "Đầu vào của bước này làm mốc so khớp",
                      required=True, placeholder="VD: anchor"),
            LiveParam("output", "string", "Tên đầu ra bảng của bước (để trống = tự chọn)"),
            LiveParam("max_age_days", "number", "Chỉ dùng lượt chạy trong số ngày gần nhất"),
        ),
        generic_resolvable=True,
        activity="prior_run_table",
        allow_empty=True,
    ),
    LiveCapability(
        access_method="ticket_agent_comments",
        label="Lịch sử bình luận đã ghi trên ticket",
        description="Đọc sổ bình luận Jira thành công của tenant và ticket; UTC giữ mili giây.",
        params=(LiveParam("issue_key_input", "string", "Đầu vào chứa mã ticket", required=True),),
        generic_resolvable=True,
        allow_empty=True,
    ),
    # ── A portal's own JSON API read with the RUNNER's saved login session (HR-07b
    # G-1, ADR-0108): GET only, same origin as the catalog login_url, cookies of that
    # host only; an expired token is refreshed in the browser pool, else awaiting_login.
    # "Nothing to remind" is an empty list, so zero rows is a valid answer (allow_empty).
    LiveCapability(
        access_method="portal_session_api",
        label="Cổng web qua phiên đăng nhập",
        description=(
            "Đọc danh sách từ API của một cổng web bằng phiên đăng nhập đã lưu của "
            "chính người chạy (chỉ GET, đúng địa chỉ của cổng). Phiên hết hạn ⇒ tự làm "
            "mới; không làm mới được ⇒ chờ người chạy đăng nhập lại. Có thể gọi theo "
            "từng dòng của một bảng đầu vào."
        ),
        params=(
            LiveParam("portal", "string", "Cổng trong danh mục (mã hệ thống)",
                      required=True, placeholder="VD: econtract_fpt_com"),
            LiveParam("path", "string", "Đường dẫn API trên cổng", required=True,
                      placeholder="/app/services/..."),
            LiveParam("query", "object", "Tham số truy vấn (giá trị lấy từ phiên: "
                      "{{session.claim.<đường>}})"),
            LiveParam("rows_path", "string", "Đường tới danh sách dòng trong JSON "
                      "(dấu . = cả thân JSON là danh sách)", required=True,
                      placeholder="VD: content hoặc ."),
            LiveParam("token_cookie", "string", "Cookie chứa token đăng nhập (JWT)",
                      required=True, placeholder="VD: access_token"),
            LiveParam("refresh_url", "string", "Trang mở để làm mới phiên (cùng cổng)",
                      required=True, placeholder="https://.../app/"),
            LiveParam("page_size", "number", "Số dòng mỗi trang (mặc định 50)"),
            LiveParam("max_pages", "number", "Số trang tối đa (mặc định 20)"),
            LiveParam("max_rows", "number", "Số dòng tối đa (mặc định 1000)"),
            # R-22: one GET per row of an input table, ``{column}`` slots in ``path``.
            LiveParam("each_input", "string", "Gọi theo từng dòng của bảng đầu vào này "
                      "(đường dẫn dùng {cột} của dòng)", placeholder="VD: rows"),
            LiveParam("max_items", "number", "Số dòng tối đa khi gọi theo từng dòng "
                      "(mặc định 50, tối đa 200)"),
        ),
        needs_session=True,
        session_role="fetch.portal_api",
        generic_resolvable=True,
        activity="portal_session_api",
        allow_empty=True,
    ),
    # ── One PUBLIC web page opened in the server browser pool, kept as a full-page PNG
    # (GitLab #2895). No login session; host allowlist + SSRF + request guard live in the
    # activity. A page that cannot be shot is an error, never an empty table (allow_empty
    # stays False).
    LiveCapability(
        access_method="web_page_screenshot",
        label="Chụp ảnh trang web công khai",
        description=(
            "Mở một trang web công khai (https, thuộc danh sách trang được phép) trên "
            "trình duyệt của máy chủ và lưu ảnh chụp toàn trang vào kho tệp của lượt chạy; "
            "trả về bảng một dòng (tên, tham chiếu tệp, kích thước, sha256, địa chỉ, mã "
            "trả về, tiêu đề, có bị cắt không). Không mở được ⇒ dừng."
        ),
        params=(
            LiveParam("url", "string", "Địa chỉ trang cần chụp (https)", required=True,
                      placeholder="https://fptshop.com.vn/..."),
            LiveParam("filename", "string", "Tên tệp ảnh (a-z, 0-9, . _ -; đuôi .png)",
                      required=True, placeholder="product-page.png"),
        ),
        needs_session=False,
        generic_resolvable=True,
        activity="web_page_screenshot",
        records_key="shots",
        allow_empty=False,
    ),
    LiveCapability(
        access_method="fetch_einvoice_sources",
        label="Cổng hoá đơn điện tử — tra cứu MTT",
        description=(
            "Tra cứu hoá đơn không hợp lệ trên cổng hoá đơn điện tử. Cần phiên đăng "
            "nhập đã gắn lúc chạy (chưa nối resolver — xem tài liệu thiết kế)."
        ),
        needs_session=True,
        session_role="fetch.einvoice",
        generic_resolvable=False,
        activity="fetch_einvoice_sources",
    ),
)

#: access_method → capability (the resolver + canonicalizer lookup).
LIVE_CAPABILITY_BY_METHOD: dict[str, LiveCapability] = {
    c.access_method: c for c in LIVE_CAPABILITIES
}


def live_capability(access_method: Any) -> LiveCapability | None:
    """The registered capability for ``access_method``, or ``None`` if unknown/not a str."""
    if not isinstance(access_method, str):
        return None
    return LIVE_CAPABILITY_BY_METHOD.get(access_method)


def list_live_capabilities() -> list[dict[str, Any]]:
    """FE-facing list for the live-source dropdown (public view — no internal wiring)."""
    return [c.to_public_dict() for c in LIVE_CAPABILITIES]


# ── parameter validation ──────────────────────────────────────────────────────


def _coerce_scalar(value: Any, ptype: str, path: str) -> Any:
    """Type-check ONE scalar param value; raise :class:`FetchConfigError` on mismatch."""
    if ptype in ("string", "date"):
        if not isinstance(value, str):
            raise FetchConfigError(f"tham số {path} phải là chuỗi")
        return value
    if ptype == "number":
        # bool is an int subclass — reject it explicitly so True is not read as 1.
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise FetchConfigError(f"tham số {path} phải là số")
        return value
    if ptype == "boolean":
        if not isinstance(value, bool):
            raise FetchConfigError(f"tham số {path} phải là true/false")
        return value
    if ptype == "object":
        if not isinstance(value, dict):
            raise FetchConfigError(f"tham số {path} phải là đối tượng")
        try:  # the op config is stored as JSON — refuse what cannot round-trip
            json.dumps(value)
        except (TypeError, ValueError) as exc:
            raise FetchConfigError(f"tham số {path} phải là JSON hợp lệ") from exc
        return value
    raise FetchConfigError(f"tham số {path}: kiểu không hỗ trợ {ptype!r}")


def _validate_against(declared: tuple[LiveParam, ...], raw: dict | None, *, path: str) -> dict[str, Any]:
    """Validate ``raw`` against the ``declared`` params (recursive for ``array`` items).

    STRICT: a missing required param or a wrong-typed value raises
    :class:`FetchConfigError`. Unknown keys are DROPPED (clean discipline — same as the
    api-config whitelist), so the stored params carry ONLY the capability's schema."""
    raw = raw or {}
    if not isinstance(raw, dict):
        raise FetchConfigError(f"{path or 'params'} phải là đối tượng")
    out: dict[str, Any] = {}
    for p in declared:
        present = p.name in raw and raw[p.name] is not None
        if not present:
            if p.required:
                raise FetchConfigError(f"thiếu tham số bắt buộc {path}{p.name!r}")
            continue
        val = raw[p.name]
        if p.type == "array":
            if not isinstance(val, list):
                raise FetchConfigError(f"tham số {path}{p.name!r} phải là danh sách")
            items: list[dict[str, Any]] = []
            for i, item in enumerate(val):
                if not isinstance(item, dict):
                    raise FetchConfigError(f"{path}{p.name}[{i}] phải là đối tượng")
                items.append(_validate_against(p.item_fields, item, path=f"{path}{p.name}[{i}]."))
            out[p.name] = items
        else:
            out[p.name] = _coerce_scalar(val, p.type, f"{path}{p.name!r}")
    return out


def validate_live_config(access_method: Any, raw_params: dict | None) -> tuple[str, dict[str, Any]]:
    """Validate a CHOSEN live ``access_method`` + its ``params`` against the registry.

    Returns ``(access_method, clean_params)``. Raises :class:`FetchConfigError`
    (⊂ ValueError → 422) on an unknown capability or a bad/missing param. The explicit
    config-submit path (``apply_fetch_config``) uses this — fail-loud, never silent."""
    cap = live_capability(access_method)
    if cap is None:
        known = sorted(LIVE_CAPABILITY_BY_METHOD)
        raise FetchConfigError(
            f"không hỗ trợ năng lực live {access_method!r}; hợp lệ: {known}")
    clean = _validate_against(cap.params, raw_params or {}, path="")
    return cap.access_method, clean


def filter_live_params(cap: LiveCapability, raw_params: dict | None) -> dict[str, Any]:
    """LENIENT filter: keep ONLY declared param names (drop unknown), NO required-check.

    Used by ``canonical_fetch_params('live', …)`` during a source SWITCH, where the op
    may be incompletely configured — re-picking the source must not fail on a missing
    required param. The STRICT check happens in :func:`validate_live_config` at the
    explicit config-submit. Values are kept as-is (already validated when set)."""
    raw_params = raw_params or {}
    if not isinstance(raw_params, dict):
        return {}
    return {p.name: raw_params[p.name] for p in cap.params
            if p.name in raw_params and raw_params[p.name] is not None}


__all__ = [
    "FetchConfigError",
    "LiveParam",
    "LiveCapability",
    "LIVE_CAPABILITIES",
    "LIVE_CAPABILITY_BY_METHOD",
    "live_capability",
    "list_live_capabilities",
    "validate_live_config",
    "filter_live_params",
]
