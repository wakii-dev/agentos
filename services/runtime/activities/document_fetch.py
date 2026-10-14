"""Resolve public document URL fetch sources into document envelopes."""
from __future__ import annotations

from urllib.parse import urlparse
import time
import re

from services.runtime.content_formats import classify_content
from services.runtime.document_content import materialize_document
from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.tools.http_gateway import HttpFetchPolicy, fetch
from services.runtime.metrics.document_metrics import DOCUMENT_FETCH_ERRORS, DOCUMENT_FETCH_SECONDS
from services.api.config import settings


async def fetch_document_url(
    params: dict, *, store: object = None, run_id: str = "unscoped", step_id: str = "fetch",
) -> dict:
    import httpx

    url = str(params.get("url") or "").strip()
    timeout = int(params.get("timeout_seconds") or settings.doc_fetch_timeout_seconds)
    filename = urlparse(url).path.rsplit("/", 1)[-1]
    # Extension gives us a pre-fetch cap. Unknown extensions use the largest doc cap,
    # then content sniffing applies the exact descriptor cap before parsing.
    try:
        hinted = classify_content(filename)
        cap = hinted.limits.max_bytes if hinted.limits else settings.doc_limit_pdf_bytes
        fmt = hinted.id
    except Exception:
        cap = max(settings.doc_limit_html_bytes, settings.doc_limit_md_bytes,
                  settings.doc_limit_pdf_bytes, settings.doc_limit_docx_bytes)
        fmt = "unknown"
    started = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        try:
            result = await fetch(client, "GET", url, cap=cap,
                policy=HttpFetchPolicy(redirect="follow_public", max_hops=3))
        except Exception as exc:
            # by-construct: the gateway/SSRF guard tags ``reason`` at the raise site
            # (ssrf/oversize/redirect); no brittle substring matching on the message.
            DOCUMENT_FETCH_ERRORS.labels("acquire", fmt, getattr(exc, "reason", "error")).inc()
            raise
        finally:
            DOCUMENT_FETCH_SECONDS.labels("acquire", fmt).observe(time.perf_counter() - started)
    if result.status_code >= 400:
        raise ApiFetchError(f"Document URL returned HTTP {result.status_code}.")
    body = result.body
    # Classify by the FINAL url (after any followed redirect) → server Content-Type →
    # body sniff — the documented (đuôi → content-type → sniff) order. Threading the
    # server content-type here is what lets an extensionless article URL resolve as a
    # document instead of failing sniff-only (F-1).
    final_name = urlparse(result.final_url or url).path.rsplit("/", 1)[-1]
    descriptor = classify_content(
        final_name, content_type=result.content_type,
        prefix=body[:settings.doc_sniff_prefix_bytes],
    )
    if descriptor.shape != "document":
        raise ApiFetchError(f"URL content is {descriptor.shape}, not a document.")
    if descriptor.limits and len(body) > descriptor.limits.max_bytes:
        raise ApiFetchError(f"Document vượt giới hạn {descriptor.limits.max_bytes} bytes.", reason="oversize")
    envelope = materialize_document(
        body, format_id=descriptor.id, filename=final_name,
        store=store, run_id=run_id, step_id=step_id,
    )
    envelope["metadata"]["source_url"] = url.split("?", 1)[0]
    return envelope


async def resolve_document_fetch_data(
    agent_spec: dict, fetch: dict | None, *,
    run_id: str = "unscoped", task_id: str = "fetch", store: object = None,
    inputs: dict | None = None, **_: object,
) -> dict:
    out = dict(fetch or {})
    fetch_data = dict(out.get("fetch_data") or {})
    for op in (agent_spec or {}).get("operations") or []:
        params = op.get("params") or {}
        if op.get("kind") != "fetch" or params.get("source") != "url" or op.get("id") in fetch_data:
            continue
        resolved_params = dict(params)
        raw_url = str(params.get("url") or "").strip()
        match = re.fullmatch(r"\$\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}", raw_url)
        if match:
            value = (inputs or {}).get(match.group(1))
            if not isinstance(value, str) or not value.strip():
                raise ApiFetchError(
                    f"Thiếu URL tài liệu bắt buộc: {match.group(1)}.", reason="validation"
                )
            resolved_params["url"] = value.strip()
        # Spill scope: large documents are content-addressed under this run/step so a
        # >inline-cap fetch doesn't bloat outputs_json (R-4) and stays run-scoped.
        fetch_data[op["id"]] = await fetch_document_url(
            resolved_params, store=store, run_id=run_id, step_id=task_id,
        )
    out["fetch_data"] = fetch_data
    return out


__all__ = ["fetch_document_url", "resolve_document_fetch_data"]
