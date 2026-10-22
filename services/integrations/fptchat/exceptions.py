"""FPT Chat exceptions. Ngoại lệ cho FPT Chat API."""

from __future__ import annotations


class FPTChatError(Exception):
    """FPT Chat API error (non-2xx response). Lỗi API FPT Chat (response không phải 2xx).

    ``ambiguous`` — the request may have reached the bot API (it timed out or broke
    AFTER it was sent), so the message may have been delivered: a caller that must
    not send twice treats it as "unknown", never as "not sent" (review NE-4)."""

    def __init__(self, status_code: int, body: str, *, ambiguous: bool = False) -> None:
        self.status_code = status_code
        self.body = body
        self.ambiguous = ambiguous
        super().__init__(f"FPTChat API error {status_code}: {body}")


class FPTChatTimeoutError(FPTChatError):
    """Request timeout. Timeout khi gọi API. Ambiguous unless it timed out before the
    request left (connect / pool timeout)."""

    def __init__(self, *, ambiguous: bool = True) -> None:
        super().__init__(status_code=0, body="timeout", ambiguous=ambiguous)
