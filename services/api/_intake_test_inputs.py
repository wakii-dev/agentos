"""Session-scoped scalar samples used only by Trial, parallel to uploaded samples."""
from __future__ import annotations

from urllib.parse import urlsplit
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import Principal, current_principal
from ._intake_routes_helpers import _INTAKE_SPEC_KEY, _require_intake_session
from ._teams_helpers import _record_audit
from ._source_sample_manifest import public_source_samples
from ._source_sample_storage import delete_source_sample_objects
from ._source_sample_writer import persist_source_url
import asyncio
from services.runtime.ai._intake_build_parts import slugify

test_input_router = APIRouter(tags=["teams-intake"])


class TestInputBody(BaseModel):
    source_name: str = Field(min_length=1, max_length=240)
    value: str = Field(min_length=1, max_length=4096)
    format: str = Field(default="uri", pattern="^(uri)$")
    purpose: Literal["source_sample", "trial"] = "trial"


def _public_http_url(value: str) -> str:
    cleaned = value.strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(422, {"error": "INVALID_TEST_INPUT", "detail": "URL phải dùng HTTP(S) hợp lệ."})
    return cleaned


@test_input_router.put("/{session_id}/intake/test-input")
async def put_test_input(
    session_id: str, body: TestInputBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Persist an ephemeral Trial sample without mutating intake or the built spec."""
    tenant_id, store, sess = _require_intake_session(session_id, p)
    spec = sess.get(_INTAKE_SPEC_KEY)
    if not isinstance(spec, dict):
        raise HTTPException(409, {"error": "INTAKE_NOT_READY"})
    intake = spec.get("intake") if isinstance(spec.get("intake"), dict) else {}
    sources = intake.get("sources") if isinstance(intake, dict) else []
    source = next((item for item in sources or [] if isinstance(item, dict)
                   and item.get("name") == body.source_name), None)
    if not source or source.get("kind") != "api" or source.get("content_kind") != "document":
        raise HTTPException(422, {"error": "TEST_INPUT_SOURCE_MISMATCH"})
    value = _public_http_url(body.value)
    input_name = f"{slugify(body.source_name, fallback='src_api')}_url"
    if body.purpose == "source_sample":
        next_spec, obsolete = await asyncio.to_thread(
            persist_source_url, store, tenant_id, session_id,
            source_name=body.source_name, input_name=input_name,
            value=value, format=body.format,
        )
        if obsolete:
            await asyncio.to_thread(
                delete_source_sample_objects,
                tenant_id, session_id, body.source_name, obsolete,
            )
        data = public_source_samples(next_spec)[body.source_name]
    else:
        test_inputs = dict(spec.get("test_inputs") or {})
        test_inputs[body.source_name] = {
            "input_name": input_name, "value": value, "format": body.format,
        }
        next_spec = {**spec, "test_inputs": test_inputs}
        store.update(session_id, expect_tenant=tenant_id, **{_INTAKE_SPEC_KEY: next_spec})
        data = test_inputs[body.source_name]
    _record_audit(
        tenant_id, session_id, p, action="intake.test_input", phase="intake",
        after_state={"source_name": body.source_name, "input_name": input_name,
                     "purpose": body.purpose},
    )
    return {
        "ok": True, "data": data,
        "source_samples": public_source_samples(next_spec),
        "source_sample_revision": next_spec.get("source_sample_revision", 0),
    }


__all__ = ["test_input_router"]
