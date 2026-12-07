"""Test doubles: key files, the allowed domain, in-memory object store, a counting mock connector
and a header-injecting wrapper (what the platform client hub adds per call). Synthetic
example.com / example.invalid addresses only."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from agentos_mcp_sdk.contract import ToolFailure
from m365_connector import MockM365Connector

TENANT = "tenant-a"
OTHER_TENANT = "tenant-b"
MAILBOX = "bot@example.com"
BUCKET = "agentos"
KEYS = {"send": "key-send-0001", "dispatch": "key-dispatch-0002", "replies": "key-replies-0003"}
#: The server's ``--allowed-domain`` in these tests (the platform passes ``fpt.com``).
ALLOWED = ["example.com"]
BODY_KEY = f"tenants/{TENANT}/runs/r1/body.html"
ATT_KEY = f"tenants/{TENANT}/runs/r1/data.csv"
BODY_TEXT = "<p>Noi dung thu mau BODY-MARKER</p>"


def write_files(tmp: Path) -> dict[str, Any]:
    paths = {}
    for route, key in KEYS.items():
        f = tmp / f"{route}.key"
        f.write_text(key + "\n", encoding="utf-8")
        paths[f"{route}_key_file"] = str(f)
    return {**paths, "allowed_domains": list(ALLOWED)}


class MemoryStore:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {
            (BUCKET, BODY_KEY): BODY_TEXT.encode(),
            (BUCKET, ATT_KEY): b"a,b\n1,2\n",
        }
        self.puts: list[str] = []

    async def get(self, bucket: str, key: str, *, max_bytes: int) -> bytes:
        if (bucket, key) not in self.objects:
            raise ToolFailure("not_found", "Không tìm thấy tệp trong kho.")
        return self.objects[(bucket, key)][:max_bytes]

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        self.objects[(bucket, key)] = data
        self.puts.append(key)


class CountingMock(MockM365Connector):
    """The sandbox adapter, counting writes (the exactly-once assertions)."""

    def __init__(self) -> None:
        super().__init__()
        self.created = 0
        self.sent = 0
        self.requests: list = []

    async def create_draft(self, request, *, mailbox=None) -> str:
        self.created += 1
        self.requests.append(request)
        return await super().create_draft(request, mailbox=mailbox)

    async def send_draft(self, message_id, *, mailbox=None) -> None:
        self.sent += 1
        await super().send_draft(message_id, mailbox=mailbox)


def with_tenant(app: Any, tenant: str | None = TENANT) -> Any:
    extra = [(b"x-agentos-tenant", tenant.encode())] if tenant else []

    async def wrapped(scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") == "http":
            scope = {**scope, "headers": [*scope.get("headers", []), *extra]}
        await app(scope, receive, send)

    return wrapped


def send_args(**over: Any) -> dict[str, Any]:
    args = {"dispatch_id": "d-0001", "to": ["to.one@example.com"], "subject": "Xin duyet",
            "body_ref": f"minio://{BUCKET}/{BODY_KEY}",
            "attachments": [f"minio://{BUCKET}/{ATT_KEY}"], "cc": ["cc.one@example.com"]}
    args.update(over)
    return args
