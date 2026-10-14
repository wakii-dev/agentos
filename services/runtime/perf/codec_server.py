"""Temporal **Codec Server** for the Tier-2 offload codec (perf.payload_codec).

Temporal's Web UI / CLI cannot render a payload this codec offloaded to object
storage (they only see the compact ``binary/agentops-remote-ref-gzip`` claim-ref).
A Codec Server is a small HTTP service that runs the SAME codec's ``decode``
remotely so the UI/CLI can fetch + show the original payload on demand.

Protocol (Temporal-standard, see web-ui-configuration docs):
  * ``POST /decode`` and ``POST /encode`` — body ``{"payloads": [...]}`` in the
    Temporal JSON proto form; respond with the transformed ``{"payloads": [...]}``.

Deploy notes (see docs/runbook/temporal-payload-codec.md):
  * runs where it can reach object storage (same S3 creds as the worker);
  * point the Temporal Web UI at it via ``codec.endpoint`` (per-namespace);
  * CORS is restricted to the configured UI origin(s) — NEVER ``*`` (a codec server
    decodes payloads, so an open CORS + no auth would leak them). Set
    ``AGENTOPS_CODEC_SERVER_ORIGINS`` (comma-separated) to the Temporal UI origin(s).

This module only DEFINES the app; the cluster deploy (Deployment + Temporal UI
``codec.endpoint`` config + S3 retention lifecycle) is a DevOps step tracked in the
runbook — it is NOT activated by importing this module.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from google.protobuf import json_format
from temporalio.api.common.v1 import Payloads

from services.runtime.perf.payload_codec import SafeSizePayloadCodec

logger = logging.getLogger("agentops.runtime.codec_server")

_codec = SafeSizePayloadCodec()


def _origins() -> list[str]:
    """Explicit UI origin allowlist (never ``*`` — this endpoint decodes payloads)."""
    from services.api.config import settings
    raw = getattr(settings, "codec_server_origins", "") or ""
    return [o.strip() for o in raw.split(",") if o.strip()]


def build_codec_server() -> FastAPI:
    app = FastAPI(title="AgentOps Temporal Codec Server", docs_url=None, redoc_url=None)
    origins = _origins()
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["POST"],
            allow_headers=["content-type", "x-namespace", "authorization"],
        )
    else:
        logger.warning(
            "Codec server has no CORS origins configured (AGENTOPS_CODEC_SERVER_ORIGINS) "
            "— the Temporal Web UI browser call will be blocked until set.")

    async def _decode(request: Request) -> dict:
        # Decode-only: the Web UI only READS offloaded payloads. There is deliberately
        # NO /encode (it would let a caller WRITE the object bucket). This endpoint
        # returns sensitive (finance) payloads, so the DEPLOY MUST place it behind auth
        # + a NetworkPolicy that admits only the Temporal Web UI (see runbook §Codec
        # Server) — CORS alone guards only browsers, not direct HTTP.
        body = await request.json()
        payloads = json_format.ParseDict(body, Payloads())
        out = await _codec.decode(list(payloads.payloads))
        return json_format.MessageToDict(Payloads(payloads=out))

    @app.post("/decode")
    async def decode(request: Request) -> dict:  # noqa: D401
        return await _decode(request)

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    return app


# Uvicorn entrypoint: ``uvicorn services.runtime.perf.codec_server:app``
app = build_codec_server()
