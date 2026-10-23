"""FPT Chat Bot API connector — httpx client với circuit breaker + rate limit.
Connector cho FPT Chat Bot API — HTTP wrapper với circuit breaker + in-memory rate limit.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import httpx
from prometheus_client import Counter, Histogram

from services.api.config import settings as _settings

from .exceptions import FPTChatError, FPTChatTimeoutError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Metrics (rules §6.7: every external call has a latency metric + error counter)
# ---------------------------------------------------------------------------

#: Latency of one HTTP call to the bot API, by endpoint (``send-message`` …).
FPTCHAT_REQUEST_SECONDS = Histogram(
    "agentos_fptchat_request_seconds",
    "FPT Chat bot API call latency (seconds)",
    ["endpoint"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30),
)
#: Every call that did not deliver, by a closed code: ``circuit_open`` ·
#: ``rate_limited`` · ``http_<status>`` · ``timeout`` · ``transport``.
FPTCHAT_ERRORS_TOTAL = Counter(
    "agentos_fptchat_errors_total",
    "FPT Chat bot API calls that did not deliver, by error code",
    ["code"],
)


def _count_error(code: str) -> None:
    """Never raises: a metrics backend problem must not change a send outcome."""
    try:
        FPTCHAT_ERRORS_TOTAL.labels(code).inc()
    except Exception:  # noqa: BLE001 - metrics are best-effort
        logger.debug("fptchat error metric failed", exc_info=True)


def _observe(endpoint: str, seconds: float) -> None:
    try:
        FPTCHAT_REQUEST_SECONDS.labels(endpoint).observe(seconds)
    except Exception:  # noqa: BLE001 - metrics are best-effort
        logger.debug("fptchat latency metric failed", exc_info=True)



# ---------------------------------------------------------------------------
# Response Model / Model phản hồi
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class FPTChatResponse:
    """Response from FPT Chat API call. Phản hồi từ FPT Chat API."""

    success: bool
    status_code: int
    message_id: int | None = None


# ---------------------------------------------------------------------------
# Circuit Breaker (in-memory per pod) / Cầu dao tự động (in-memory mỗi pod)
# ---------------------------------------------------------------------------

_CB_FAILURE_THRESHOLD = 5
_CB_RECOVERY_TIMEOUT_S = 60.0

_cb_failure_count: int = 0
_cb_open_since: float = 0.0
_cb_lock = threading.Lock()


def _cb_is_open() -> bool:
    """Kiểm tra cầu dao có đang mở không."""
    global _cb_failure_count, _cb_open_since
    with _cb_lock:
        if _cb_failure_count < _CB_FAILURE_THRESHOLD:
            return False
        if time.time() - _cb_open_since >= _CB_RECOVERY_TIMEOUT_S:
            _cb_failure_count = 0
            _cb_open_since = 0.0
            return False
        return True


def _cb_record_success() -> None:
    """Ghi nhận gọi thành công."""
    global _cb_failure_count, _cb_open_since
    with _cb_lock:
        _cb_failure_count = 0
        _cb_open_since = 0.0


def _cb_record_failure() -> None:
    """Ghi nhận gọi thất bại."""
    global _cb_failure_count, _cb_open_since
    with _cb_lock:
        _cb_failure_count += 1
        if _cb_failure_count >= _CB_FAILURE_THRESHOLD and _cb_open_since == 0.0:
            _cb_open_since = time.time()
            logger.warning("fptchat_circuit_open", extra={"failure_count": _cb_failure_count})


# ---------------------------------------------------------------------------
# Rate Limit (in-memory time bucket) / Giới hạn tốc độ (in-memory)
# ---------------------------------------------------------------------------

_rate_buckets: dict[int, int] = {}
_rate_lock = threading.Lock()


def _check_rate_limit(rpm: int) -> bool:
    """Kiểm tra rate limit in-memory. True nếu được phép gửi."""
    minute_bucket = int(time.time() // 60)
    with _rate_lock:
        # Cleanup old buckets
        stale = [k for k in _rate_buckets if k < minute_bucket - 1]
        for k in stale:
            del _rate_buckets[k]
        count = _rate_buckets.get(minute_bucket, 0)
        if count >= rpm:
            return False
        _rate_buckets[minute_bucket] = count + 1
        return True


# ---------------------------------------------------------------------------
# Truncation / Cắt ngắn tin nhắn
# ---------------------------------------------------------------------------

_MAX_MESSAGE_LEN = 2000
_TRUNCATION_SUFFIX = "… (truncated)"


def _truncate(text: str) -> str:
    """Cắt ngắn tin nhắn xuống 2000 ký tự."""
    if len(text) <= _MAX_MESSAGE_LEN:
        return text
    cut = _MAX_MESSAGE_LEN - len(_TRUNCATION_SUFFIX)
    return text[:cut] + _TRUNCATION_SUFFIX


# ---------------------------------------------------------------------------
# Delivery certainty (review NE-4)
# ---------------------------------------------------------------------------

#: Transport faults raised BEFORE the request left this process — the message was
#: certainly not delivered, so a retry cannot duplicate it. Every other transport
#: fault (read/write timeout, broken connection, protocol error from the server) may
#: follow a delivered POST and is reported as ``ambiguous``.
_NOT_SENT_ERRORS: tuple[type[BaseException], ...] = (
    httpx.ConnectTimeout, httpx.PoolTimeout, httpx.ConnectError, httpx.ProxyError,
    httpx.UnsupportedProtocol, httpx.LocalProtocolError,
)


# ---------------------------------------------------------------------------
# FPTChatClient / Client FPT Chat
# ---------------------------------------------------------------------------


class FPTChatClient:
    """HTTP client cho FPT Chat Bot External API.

    Dùng httpx.Client với HTTPTransport(retries=3) cho built-in retry.
    Circuit breaker + in-memory rate limit + truncation.
    """

    def __init__(
        self,
        base_url: str | None = None,
        bot_token: str | None = None,
        timeout_s: int | None = None,
        rate_limit_rpm: int | None = None,
    ) -> None:
        self._base_url = (base_url or _settings.fptchat_base_url or "https://api-chat.fpt.com/bot-external-api/ext-bot").rstrip("/")
        self._bot_token = bot_token or _settings.fptchat_bot_token
        self._timeout_s = timeout_s or int(_settings.fptchat_timeout_s) or 10
        self._rate_limit_rpm = rate_limit_rpm or _settings.fptchat_rate_limit_rpm or 150
        transport = httpx.HTTPTransport(retries=_settings.fptchat_max_retries or 3)
        self._client = httpx.Client(transport=transport, timeout=self._timeout_s)

    @property
    def _url(self) -> str:
        return f"{self._base_url}/bot/{self._bot_token}"

    def send_message(
        self,
        *,
        user_emails: list[str] | None = None,
        group_id: str | None = None,
        text: str,
        reply_markup: dict | None = None,
    ) -> FPTChatResponse:
        """Gửi tin nhắn cho users (qua email) hoặc group (qua groupId)."""
        if not user_emails and not group_id:
            raise ValueError("Either user_emails or group_id must be provided")

        text = _truncate(text)
        payload: dict = {"text": text}
        if user_emails:
            payload["userEmails"] = user_emails
        if group_id:
            payload["groupId"] = group_id
        if reply_markup:
            payload["replyMarkup"] = reply_markup

        return self._post("/send-message", payload)

    def send_photo(
        self,
        *,
        user_email: str,
        image_url: str,
        caption: str = "",
        width: int = 300,
        height: int = 300,
        caption_position: str = "ABOVE",
    ) -> FPTChatResponse:
        """Gửi ảnh cho user qua email (upload multipart qua URL)."""
        if _cb_is_open():
            _count_error("circuit_open")
            return FPTChatResponse(success=False, status_code=0)
        if not _check_rate_limit(self._rate_limit_rpm):
            _count_error("rate_limited")
            return FPTChatResponse(success=False, status_code=429)

        try:
            img_resp = self._client.get(image_url)
            img_resp.raise_for_status()
            img_bytes = img_resp.content
            filename = image_url.rsplit("/", 1)[-1] or "image.png"
        except Exception as exc:
            logger.warning("fptchat_photo_download_failed", extra={"url": image_url, "error": str(exc)})
            return FPTChatResponse(success=False, status_code=0)

        t0 = time.perf_counter()
        try:
            resp = self._client.post(
                f"{self._url}/send-photo",
                files={"file": (filename, img_bytes, "image/png")},
                data={
                    "userEmail": user_email,
                    "width": str(width),
                    "height": str(height),
                    "captionName": caption or filename,
                    "captionPosition": caption_position,
                },
                headers={"accept": "*/*"},
            )
            _observe("send-photo", time.perf_counter() - t0)
            if resp.status_code < 300:
                _cb_record_success()
                return FPTChatResponse(success=True, status_code=resp.status_code)
            _cb_record_failure()
            _count_error(f"http_{resp.status_code}")
            return FPTChatResponse(success=False, status_code=resp.status_code)
        except httpx.TimeoutException:
            _cb_record_failure()
            _observe("send-photo", time.perf_counter() - t0)
            _count_error("timeout")
            return FPTChatResponse(success=False, status_code=0)
        except Exception:
            _cb_record_failure()
            _count_error("transport")
            return FPTChatResponse(success=False, status_code=0)

    def health_check(self) -> bool:
        """Kiểm tra FPT Chat API có reachable không."""
        try:
            resp = self._client.post(
                f"{self._url}/get-me",
                json={},
                headers={"accept": "*/*", "Content-Type": "application/json"},
            )
            return resp.status_code == 200
        except Exception:
            return False

    def _post(self, endpoint: str, payload: dict) -> FPTChatResponse:
        """POST với circuit breaker + rate limit. Retry handled by httpx transport."""
        endpoint_label = endpoint.strip("/") or "root"
        if _cb_is_open():
            _count_error("circuit_open")
            return FPTChatResponse(success=False, status_code=0)
        if not _check_rate_limit(self._rate_limit_rpm):
            _count_error("rate_limited")
            return FPTChatResponse(success=False, status_code=429)

        import time as _time
        from services.infra.metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY
        t0 = _time.perf_counter()
        try:
            resp = self._client.post(
                f"{self._url}{endpoint}",
                json=payload,
                headers={"accept": "*/*", "Content-Type": "application/json"},
            )
            EXTERNAL_LATENCY.labels("fptchat", "post").observe(_time.perf_counter() - t0)
            _observe(endpoint_label, _time.perf_counter() - t0)
            if resp.status_code < 300:
                _cb_record_success()
                EXTERNAL_CALLS.labels("fptchat", "post", "ok").inc()
                msg_id = None
                try:
                    body = resp.json()
                    result = body.get("result", {})
                    if isinstance(result, dict):
                        msg_id = result.get("messageId")
                except Exception:
                    pass
                return FPTChatResponse(success=True, status_code=resp.status_code, message_id=msg_id)
            _cb_record_failure()
            EXTERNAL_CALLS.labels("fptchat", "post", "error").inc()
            _count_error(f"http_{resp.status_code}")
            return FPTChatResponse(success=False, status_code=resp.status_code)
        except httpx.TimeoutException as exc:
            _cb_record_failure()
            EXTERNAL_LATENCY.labels("fptchat", "post").observe(_time.perf_counter() - t0)
            EXTERNAL_CALLS.labels("fptchat", "post", "error").inc()
            _observe(endpoint_label, _time.perf_counter() - t0)
            _count_error("timeout")
            raise FPTChatTimeoutError(ambiguous=not isinstance(exc, _NOT_SENT_ERRORS))
        except Exception as exc:
            _cb_record_failure()
            EXTERNAL_CALLS.labels("fptchat", "post", "error").inc()
            _count_error("transport")
            # Sanitize: never include bot token in error messages
            err_msg = str(exc).replace(self._bot_token, "***") if self._bot_token else str(exc)
            raise FPTChatError(0, err_msg, ambiguous=not isinstance(exc, _NOT_SENT_ERRORS))
