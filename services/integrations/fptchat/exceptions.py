"""FPT Chat exceptions. Ngoại lệ cho FPT Chat API."""

from __future__ import annotations


class FPTChatError(Exception):
    """FPT Chat API error (non-2xx response). Lỗi API FPT Chat (response không phải 2xx)."""

    def __init__(self, status_code: int, body: str) -> None:
        self.status_code = status_code
        self.body = body
        super().__init__(f"FPTChat API error {status_code}: {body}")


class FPTChatTimeoutError(FPTChatError):
    """Request timeout. Timeout khi gọi API."""

    def __init__(self) -> None:
        super().__init__(status_code=0, body="timeout")
