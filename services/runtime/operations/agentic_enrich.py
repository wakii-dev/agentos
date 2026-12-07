"""``agentic_enrich`` — per-row portal-status lookup + an LLM Note decision (W7 scaffold).

The validated COD/XanhSM BRD Giai-đoạn-B: for each UNMATCHED order, look up its LIVE
delivery status on the portal and AGENTICALLY decide a reconciliation Note ("chưa thanh
toán" / "hoàn tất tay" …). That is a conditional judgment on a portal status SEQUENCE — not
a deterministic table op — so it iterates per row: fetch the status, then an llm_generate-
style decision.

SCAFFOLD (built against the in-cluster mock-portal as a proxy for the real RSA/XanhSM
portal — NOT yet verified against real portal data): the status is an HTTP GET to a
``status_url`` template (``…/order/{key}/status``); the decision is the same redacting LLM
gateway (``gateway.complete_text``) as ``llm_generate`` (mock-fallback in a trial / no-key
context, so a trial shows "simulated" rather than a real-LLM green). Bounded (``max_rows``)
and fail-soft per row on the LOOKUP — one lookup error becomes a recorded note, never a
chain crash — but fail-closed on the DECISION: a gateway/redaction error fails the op. The real-portal cutover replaces the
HTTP lookup with a per-entity browser-recording replay (the existing fetch mechanism).
"""
from __future__ import annotations

import asyncio
import re

import pandas as pd

from .base import OpContext, OperationError, register
from .llm_generate import _is_trial_or_mock, _mock_text, untrusted_flag

_PLACEHOLDER_RE = re.compile(r"\{(key|status)\}")


async def _fetch_status(client, url: str) -> str:
    """GET the order's portal status; a non-200 / network error becomes a recorded note
    (never raises) so one unreachable order does not kill the whole reconciliation."""
    try:
        resp = await client.get(url)
    except Exception as exc:  # noqa: BLE001 - per-row lookup is fail-soft by design
        return f"(lỗi tra cứu: {type(exc).__name__})"
    if resp.status_code != 200:
        return f"(không tra được: HTTP {resp.status_code})"
    return resp.text.strip()[:500]


def _decide(prompt: str, ctx: OpContext) -> str:
    """One agentic Note decision. Mock-fallback (trial / global mock / no API key) returns a
    deterministic labelled placeholder — the SAME fail-closed contract as llm_generate — so
    a trial never green-washes a real-LLM judgment; else the real gateway decides.

    The prompt carries row data (order key + portal status), so it goes through the ONE
    redacting door ``gateway.complete_text`` (redact → complete → unredact, fail-closed),
    exactly as ``llm_generate`` does (TD-1848, same class as TD-1341)."""
    reason = _is_trial_or_mock(ctx)
    if reason is not None:
        return _mock_text(prompt, reason=reason)
    from services.runtime.ai.gateway import capture_spec_policy, complete_text
    from services.runtime.ai.llm_service import LLMService

    tenant_id = ctx.extra.get("tenant_id") or ctx.extra.get("tenant_of") or ""
    resp = complete_text(
        LLMService(), feature="narrative", system_prompt="", user_prompt=prompt,
        policy=capture_spec_policy(), tenant_id=str(tenant_id),
        model_tier="auto", max_tokens=64,
    )
    return (resp.text or "").strip()


@register("agentic_enrich")
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    op_id = ctx.extra.get("_current_op_id")
    df = data if isinstance(data, pd.DataFrame) else (
        data.get("input") if isinstance(data, dict) else None
    )
    if not isinstance(df, pd.DataFrame):
        raise OperationError("agentic_enrich expects a DataFrame input", op_id=op_id, kind="agentic_enrich")

    key_col = params.get("key_column")
    if not key_col or key_col not in df.columns:
        raise OperationError(
            f"agentic_enrich: key_column {key_col!r} missing from input columns "
            f"{list(df.columns)[:10]}", op_id=op_id, kind="agentic_enrich",
        )
    status_url = str(params.get("status_url") or "")
    if "{key}" not in status_url:
        raise OperationError(
            "agentic_enrich requires status_url with a {key} placeholder "
            "(e.g. http://mock-portal.../order/{key}/status)", op_id=op_id, kind="agentic_enrich",
        )
    decide_tmpl = params.get("decide_prompt") or (
        "Đơn hàng {key} có trạng thái giao trên cổng: «{status}». Hãy quyết định GHI CHÚ "
        "đối soát COD ngắn gọn (ví dụ: 'đã thu tiền', 'chưa thanh toán', 'hoàn tất tay')."
    )
    out_col = params.get("output_column") or "Note"
    status_col = params.get("status_column") or "Trang_thai_portal"
    max_rows = max(1, min(int(params.get("max_rows") or 200), 1000))

    rows = df.head(max_rows).copy()
    statuses: list[str] = []
    notes: list[str] = []
    import httpx

    from services.runtime.tools.mcp_provenance import untrusted_block

    # R-8: a step fed by external data (page reader / machine) labels the row key and
    # the portal status in the prompt; the lookup URL keeps the raw key.
    label = untrusted_block if untrusted_flag(ctx) else str

    async with httpx.AsyncClient(timeout=10.0) as client:
        for _, row in rows.iterrows():
            key = str(row[key_col])
            status = await _fetch_status(client, status_url.replace("{key}", key))
            values = {"key": label(key), "status": label(status)}
            # One pass: a portal status holding "{key}" is not substituted again.
            prompt = _PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], decide_tmpl)
            try:
                notes.append(await asyncio.to_thread(_decide, prompt, ctx))
            except Exception as exc:  # gateway/redaction error — fail closed, op-scoped
                raise OperationError(
                    f"agentic_enrich decision failed: {exc}", op_id=op_id,
                    kind="agentic_enrich",
                ) from exc
            statuses.append(status)

    rows[status_col] = statuses
    rows[out_col] = notes
    # A mock decision must surface as "simulated" in a trial (same as llm_generate / fetch).
    if _is_trial_or_mock(ctx) is not None:
        ctx.extra.setdefault("_llm_simulated", []).append(op_id or "agentic_enrich")
    return rows
