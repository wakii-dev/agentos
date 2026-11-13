"""A local fake Jira + Confluence + artifact store behind ``httpx2.MockTransport`` (no
network). All data is synthetic. ``FakeAtlassian.calls`` records every request so tests
can assert what reached the upstream — and what did not."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx2
import server as jc

JIRA, WIKI, ART = "jira.test", "wiki.test", "artifacts.test"
JIRA_PAT, WIKI_PAT, GATEWAY_JWT = "pat-jira-owner-0001", "pat-wiki-owner-0001", "gw-jwt"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489")


def _issue() -> dict[str, Any]:
    return {"key": "AMS-101", "names": {"customfield_10100": "Chuỗi"}, "fields": {
        "summary": "Đơn mẫu lỗi", "description": "Mã đơn DH-MAU-0001", "status": {"name": "Open"},
        "priority": {"name": "High"}, "issuetype": {"name": "Incident"},
        "project": {"key": "AMS"}, "labels": ["payment"], "duedate": "2026-10-30",
        "assignee": {"name": "nv.mau01"}, "reporter": {"name": "nv.mau02"},
        "created": "2026-10-24T08:00:00.000+0700", "updated": "2026-10-24T09:00:00.000+0700",
        "customfield_10100": {"value": "Mẫu"}, "customfield_10200": None,
        "comment": {"comments": [{"id": 5001, "author": {"name": "nv.mau02"},
                                  "created": "2026-10-24T08:05:00.000+0700", "body": "ảnh"}]},
        "attachment": [
            {"id": "9001", "filename": "don.png", "mimeType": "image/png", "size": len(PNG),
             "content": f"https://{JIRA}/secure/attachment/9001/don.png"},
            {"id": "9002", "filename": "log.txt", "mimeType": "text/plain", "size": 12,
             "content": f"https://{JIRA}/secure/attachment/9002/log.txt"},
            {"id": "9003", "filename": "evil.png", "mimeType": "image/png", "size": 4,
             "content": "http://169.254.169.254/latest/meta-data"}],
        "issuelinks": [{"type": {"name": "Blocks"}, "outwardIssue": {"key": "AMS-7"}}]}}


@dataclass
class FakeAtlassian:
    calls: list[httpx2.Request] = field(default_factory=list)
    status: dict[tuple[str, str], int] = field(default_factory=dict)  # (method, path) → code
    newer_createmeta: bool = True

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self.handle)

    def app(self, **kw: Any) -> Any:
        return jc.create_app(mock=False, jira_url=f"https://{JIRA}",
                             confluence_url=f"https://{WIKI}", artifact_url=f"https://{ART}",
                             allowed_hosts=f"{JIRA},{WIKI},{ART}", transport=self.transport(),
                             **kw)

    def hits(self, host: str | None = None) -> list[httpx2.Request]:
        return [r for r in self.calls if host is None or r.url.host == host]

    def handle(self, req: httpx2.Request) -> httpx2.Response:
        self.calls.append(req)
        host, path, method = req.url.host, req.url.path, req.method
        if (method, path) in self.status:
            return httpx2.Response(self.status[(method, path)])
        if host == ART:
            return httpx2.Response(200, content=b"<p>Trang m\xe1\xba\xabu</p>",
                                   headers={"content-type": "application/octet-stream"})
        expected = {JIRA: JIRA_PAT, WIKI: WIKI_PAT}[host]
        if req.headers.get("authorization") != f"Bearer {expected}":
            return httpx2.Response(401)
        return (self._jira if host == JIRA else self._wiki)(req, method, path)

    def _jira(self, req: httpx2.Request, method: str, path: str) -> httpx2.Response:
        j = httpx2.Response
        if path == "/rest/api/2/search":
            return j(200, json={"total": 1, "issues": [{"key": "AMS-101", "fields": _issue()[
                "fields"]}]})
        if path == "/rest/api/2/issue/AMS-101" and method == "GET":
            return j(200, json=_issue())
        if path == "/rest/api/2/issue/AMS-101" and method == "PUT":
            return j(204)
        if path.startswith("/secure/attachment/9001/"):
            return j(200, content=PNG, headers={"content-type": "image/png"})
        if path.startswith("/secure/attachment/9002/"):
            return j(200, content="dòng log 1\n".encode(), headers={"content-type": "text/plain"})
        if path == "/rest/api/2/issue/AMS-101/comment":
            return j(201, json={"id": "5002", "created": "2026-10-24T10:00:00.000+0700"})
        if path == "/rest/api/2/issue/AMS-101/transitions" and method == "GET":
            return j(200, json={"transitions": [{"id": "21", "name": "Start Progress",
                                                 "to": {"name": "In Progress"}}]})
        if path == "/rest/api/2/issue/AMS-101/transitions":
            return j(204)
        if path == "/rest/api/2/issue/createmeta/AMS/issuetypes":
            if not self.newer_createmeta:
                return j(404)
            return j(200, json={"values": [{"id": "10001", "name": "Incident"}]})
        if path == "/rest/api/2/issue/createmeta/AMS/issuetypes/10001":
            return j(200, json={"isLast": True, "values": [
                {"fieldId": "summary", "name": "Summary", "required": True,
                 "schema": {"type": "string"}},
                {"fieldId": "customfield_10100", "name": "Chuỗi", "schema": {"type": "option"},
                 "allowedValues": [{"id": "1", "value": "Mẫu"}]}]})
        if path == "/rest/api/2/issue/createmeta":
            summary = {"name": "Summary", "required": True, "schema": {"type": "string"}}
            return j(200, json={"projects": [{"issuetypes": [{"fields": {"summary": summary}}]}]})
        if path == "/rest/api/2/issue" and method == "POST":
            return j(201, json={"id": "20002", "key": "AMS-102"})
        if path == "/rest/api/2/issue/AMS-101/attachments":
            return j(200, json=[{"id": "9100", "filename": "bang-chung.png"}])
        if path == "/rest/api/2/user":
            return j(200, json={"active": True, "groups": {"items": [{"name": "jira-users"}]}})
        if path == "/rest/api/2/group/user":
            return j(201, json={"name": req.url.params.get("groupname")})
        return j(404)

    def _wiki(self, req: httpx2.Request, method: str, path: str) -> httpx2.Response:
        page = {"id": "700001", "type": "page", "title": "Hướng dẫn mẫu",
                "space": {"key": "AMS"}, "version": {"number": 3},
                "body": {"storage": {"value": "<h1>Quy trình</h1><p>Bước&nbsp;1: tạo ticket</p>"}}}
        if path == "/rest/api/content/700001" and method == "GET":
            return httpx2.Response(200, json=page)
        if path == "/rest/api/content/700001" and method == "PUT":
            body = json.loads(req.content)
            return httpx2.Response(200, json={"id": "700001", "version": body["version"]})
        if path == "/rest/api/content":
            return httpx2.Response(200, json={"results": [page]})
        if path == "/rest/api/user":
            return httpx2.Response(200, json={"username": req.url.params.get("username")})
        if path == "/rest/api/user/memberof":
            return httpx2.Response(200, json={"results": [{"name": "confluence-users"}]})
        return httpx2.Response(404)


def with_owner_headers(app: Any, *, jira: str | None = JIRA_PAT,
                       confluence: str | None = WIKI_PAT) -> Any:
    """What the platform client hub does: add the owner's PAT headers to every call."""
    extra = [(b"x-jira-token", jira.encode())] if jira else []
    extra += [(b"x-confluence-token", confluence.encode())] if confluence else []

    async def wrapped(scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") == "http":
            scope = {**scope, "headers": [*scope.get("headers", []), *extra]}
        await app(scope, receive, send)

    return wrapped
