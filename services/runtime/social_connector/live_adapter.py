"""LIVE FB / Zalo social connector (W6 T-6.1) — INTERFACE ONLY (OQ-2).

This is the real-publish adapter, selected ONLY when ``social_publish_live`` is ON.
Per OQ-2 the production Facebook Page app + Zalo Official-Account app and their
long-lived page tokens are owned by FRT and are NOT built here — so the actual
Graph API / Zalo OA HTTP calls are deliberately left as a single ``NotImplemented``
seam. What IS wired:

  * the page access TOKEN is loaded from :class:`SessionVault` (Fernet at rest) via
    ``token_vault.load_token`` — reusing the existing vault, never hand-rolled crypto;
  * if the flag is ON but NO token is stored (the expected state until FRT
    provisions the app), publish raises a CLEAR :class:`SocialNotConfiguredError`
    instead of a vague crash, so an operator knows exactly what is missing.

When FRT supplies the app + token, the ``_call_platform_api`` seam is the single
place to drop in the real HTTP call — the interface, token loading, validation,
metrics, and the pre_action gate around it all stay unchanged.
"""
from __future__ import annotations

from typing import Any

from .connector import (
    SocialConnector,
    SocialNotConfiguredError,
    UnsupportedPlatformError,
)
from .metrics import measure_publish
from .models import SUPPORTED_PLATFORMS, PostResult, SocialPost
from .token_vault import load_token


class LiveSocialConnector(SocialConnector):
    """Real FB/Zalo publisher (interface only; token from vault, OQ-2 stub call)."""

    adapter_name = "live"

    def __init__(
        self,
        *,
        tenant_id: str,
        vault: Any | None = None,
        actor: str | None = None,
        caller_worker_id: str | None = None,
    ) -> None:
        self._tenant_id = tenant_id
        self._actor = actor
        self._caller_worker_id = caller_worker_id
        # Lazy vault construction: a real ``SessionVault`` needs the DB + vault key,
        # so it is only built when not injected (tests inject a fake / in-memory one).
        self._vault = vault

    def _get_vault(self) -> Any:
        if self._vault is None:
            from services.runtime.session_vault import SessionVault

            self._vault = SessionVault()
        return self._vault

    def _load_page_token(self, platform: str, page: str) -> str:
        """Load the page token from the vault, or raise a clear not-configured error."""
        token = load_token(
            self._get_vault(),
            tenant_id=self._tenant_id,
            platform=platform,
            page=page,
            actor=self._actor,
            caller_kind="service",
            caller_worker_id=self._caller_worker_id,
        )
        if not token:
            raise SocialNotConfiguredError(
                f"no {platform} page token configured for page {page!r} "
                f"(tenant {self._tenant_id}). Store the FRT-owned app/OA token in the "
                f"vault before enabling live publishing (OQ-2)."
            )
        return token

    async def _call_platform_api(
        self, post: SocialPost, token: str
    ) -> PostResult:  # pragma: no cover - OQ-2 seam, no real app/token yet
        """The single seam for the real Graph API / Zalo OA HTTP call.

        Left unimplemented on purpose (OQ-2): FRT owns the app + token. Drop the real
        HTTP publish here; it must return a :class:`PostResult` with the real
        platform ``post_id`` + ``status="published"``."""
        raise NotImplementedError(
            "live FB/Zalo publish is not implemented yet — the production app/token is "
            "owned by FRT (OQ-2). Implement _call_platform_api once provisioned."
        )

    async def publish_post(self, post: SocialPost) -> PostResult:
        post = SocialPost.from_obj(post)
        if post.platform not in SUPPORTED_PLATFORMS:
            raise UnsupportedPlatformError(
                f"unsupported platform {post.platform!r}; "
                f"expected one of {SUPPORTED_PLATFORMS}"
            )
        with measure_publish(self.adapter_name, post.platform):
            # Token load happens INSIDE measure_publish so a not-configured failure is
            # counted on the error counter (it is a real publish-path failure).
            token = self._load_page_token(post.platform, post.page)
            return await self._call_platform_api(post, token)
