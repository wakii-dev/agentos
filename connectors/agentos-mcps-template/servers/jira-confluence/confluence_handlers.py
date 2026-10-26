"""Confluence tools + the access tools of the jira-confluence server (spec mcp-enabler T-3, T-8).

``get_confluence_page`` is ported from AI Context Engine (AIN @5b8f1c86)
``app/connectors/confluence.py::get_page`` + ``app/mcp/context_tools.py::
_fetch_confluence_page_from_api``: same ``/rest/api/content/{id}?expand=body.storage,…``
call and storage-HTML → plain text, WITHOUT the AIN catalog/S3 freshness cache, the
``/wiki/rest/api`` root probing or the Basic-auth retry (one configured base URL, one
PAT from ``X-Confluence-Token``).

Written new (not in AI Context Engine — spec §Port/copy, T-8): ``update_page``,
``get_user_access``, ``grant_user_access`` (``add_attachment`` lives with Jira).
``update_page`` reuses the AIN ``update_page`` payload shape (version + 1, storage body).
"""
from __future__ import annotations

from html.parser import HTMLParser
from typing import Any

from agentos_mcp_sdk.contract import ToolFailure
from agentos_mcp_sdk.server import CallContext, Handler
from agentos_mcp_sdk.upstream import Upstream
from credentials import CONFLUENCE_TOKEN_HEADER, JIRA_TOKEN_HEADER, owner_token
from egress import Origin, same_origin_path

API = "/rest/api"
JIRA_API = "/rest/api/2"
MAX_BODY_BYTES = 5 * 1024 * 1024
_BLOCK_TAGS = frozenset({"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
                         "table", "ul", "ol", "pre", "blockquote"})


class _TextOf(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:  # noqa: ARG002
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def storage_to_text(html: str) -> str:
    """Confluence storage XHTML → readable plain text (stdlib only, no markup kept)."""
    parser = _TextOf()
    parser.feed(html or "")
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).splitlines()]
    return "\n".join(line for line in lines if line)


def _page_out(page: dict[str, Any]) -> dict[str, Any]:
    body = ((page.get("body") or {}).get("storage") or {}).get("value") or ""
    out = {"page_id": str(page.get("id", "")), "title": page.get("title") or "",
           "space_key": (page.get("space") or {}).get("key"), "text": storage_to_text(body)}
    version = (page.get("version") or {}).get("number")
    return {**out, "version": int(version)} if version else out


def make_confluence_handlers(confluence: Upstream, jira: Upstream, artifacts: Upstream,
                             artifact_origin: Origin) -> dict[str, Handler]:

    def cf_token(ctx: CallContext) -> str:
        return owner_token(ctx, CONFLUENCE_TOKEN_HEADER)

    async def get_confluence_page(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        token = cf_token(ctx)
        expand = "body.storage,space,version"
        if args.get("page_id"):
            page = await confluence.request("get_confluence_page", "GET",
                                            f"{API}/content/{args['page_id']}", token=token,
                                            params={"expand": expand}) or {}
            return _page_out(page)
        found = await confluence.request("get_confluence_page", "GET", f"{API}/content",
                                         token=token, params={
                                             "spaceKey": args["space"], "title": args["title"],
                                             "type": "page", "expand": expand}) or {}
        results = found.get("results") or []
        if not results:
            raise ToolFailure("not_found", "Không tìm thấy trang Confluence với tiêu đề này.")
        return _page_out(results[0])

    async def update_page(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        token = cf_token(ctx)  # before fetching anything
        path = same_origin_path(args["body_ref"], artifact_origin, allow_query=True)
        if path is None:
            raise ToolFailure("invalid_arguments", "body_ref không thuộc kho artifact đã cấu hình.")
        page_path = f"{API}/content/{args['page_id']}"
        page = await confluence.request("update_page", "GET", page_path, token=token,
                                        params={"expand": "version,space"}) or {}
        current = int((page.get("version") or {}).get("number") or 0)
        if current < 1:
            raise ToolFailure("upstream_bad_response", "Confluence không trả phiên bản trang.")
        raw, _ = await artifacts.request_bytes("update_page", "GET", path, token=None,
                                               max_bytes=MAX_BODY_BYTES)
        try:
            body = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ToolFailure("invalid_arguments", "Nội dung trang phải là UTF-8.") from exc
        payload = {"id": args["page_id"], "type": page.get("type") or "page",
                   "title": page.get("title") or "",
                   "version": {"number": current + 1, "minorEdit": False},
                   "body": {"storage": {"value": body, "representation": "storage"}}}
        if (page.get("space") or {}).get("key"):
            payload["space"] = {"key": page["space"]["key"]}
        data = await confluence.request("update_page", "PUT", page_path, token=token,
                                        json_body=payload) or {}
        version = int((data.get("version") or {}).get("number") or current + 1)
        return {"page_id": args["page_id"], "version": version}

    async def get_user_access(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        user = args["username"]
        if args.get("project_key"):
            data = await jira.request("get_user_access", "GET", f"{JIRA_API}/user",
                                      token=owner_token(ctx, JIRA_TOKEN_HEADER),
                                      params={"username": user, "expand": "groups"}) or {}
            active = data.get("active")
            status = "unknown" if active is None else ("active" if active else "inactive")
            groups = [str(g.get("name")) for g in (data.get("groups") or {}).get("items") or []
                      if g.get("name")]
            return {"system": "jira", "account_status": status, "first_login_at": None,
                    "groups": groups}
        token = cf_token(ctx)
        data = await confluence.request("get_user_access", "GET", f"{API}/user", token=token,
                                        params={"username": user}) or {}
        status = str(data.get("status") or "").lower()
        account = status if status in ("active", "inactive") else "unknown"
        member = await confluence.request("get_user_access", "GET", f"{API}/user/memberof",
                                          token=token, params={"username": user}) or {}
        groups = [str(g.get("name")) for g in member.get("results") or [] if g.get("name")]
        return {"system": "confluence", "account_status": account, "first_login_at": None,
                "groups": groups}

    async def grant_user_access(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        user, group = args["username"], args["group"]
        if args.get("space_key"):
            cf_token(ctx)  # same fail-closed order as every other tool
            # No Confluence Server/DC REST endpoint for group membership was verified
            # (Context7 shows only the deprecated XML-RPC addUserToGroup) → refuse loudly
            # instead of guessing a path. Open question in the stage-0a-port handoff.
            raise ToolFailure("upstream_forbidden",
                              "Cấp nhóm quyền Confluence qua API chưa được hỗ trợ — cần quản "
                              "trị Confluence thực hiện.")
        await jira.request("grant_user_access", "POST", f"{JIRA_API}/group/user",
                           token=owner_token(ctx, JIRA_TOKEN_HEADER),
                           params={"groupname": group}, json_body={"name": user})
        return {"granted": True, "audit_ref": f"jira:group-add:{group}:{user}"}

    return {"get_confluence_page": get_confluence_page, "update_page": update_page,
            "get_user_access": get_user_access, "grant_user_access": grant_user_access}


__all__ = ["make_confluence_handlers", "storage_to_text"]
