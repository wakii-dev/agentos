"""Jira tools of the jira-confluence server (spec mcp-enabler T-3, T-8).

Ported from AI Context Engine (AIN @5b8f1c86, read-only port source):
``app/connectors/jira.py`` (REST v2 paths, createmeta newer→legacy fallback) and
``app/mcp/jira_tools.py`` (tool shapes, transition-by-name, attachment text/base64).
What changed in the port (handoff ``digital-worker-factory-stage-0a-port.md``):

* FastMCP v1 tools → plain async handlers for ``agentos_mcp_sdk`` (mcp 2.3.0);
* ``requests`` + own retry → ``Upstream`` (timeout, retry with jitter for reads only,
  metrics, no redirects, status → contract error code);
* errors are ``ToolFailure`` with contract codes, never ``{"error": …}`` dicts;
* no Redis cache/coalescing, no vector-search branch of ``jira_search`` (JQL only, a
  bare keyword becomes ``text ~ "…"`` as AIN's fallback did), no AIN custom-field map;
* the PAT comes from ``X-Jira-Token`` per call (``credentials.owner_token``), never env;
* an attachment is downloaded only from the configured Jira origin (``egress``).
"""
from __future__ import annotations

import base64
from typing import Any

from agentos_mcp_sdk.contract import ToolFailure
from agentos_mcp_sdk.server import CallContext, Handler
from agentos_mcp_sdk.upstream import Upstream
from credentials import JIRA_TOKEN_HEADER, owner_token
from egress import Origin, same_origin_path

API = "/rest/api/2"
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 1024 * 1024
MAX_CREATEMETA_PAGES = 20
_SEARCH_FIELDS = "summary,status,priority,duedate,updated,assignee,reporter"
_TEXT_EXT = frozenset({".txt", ".log", ".json", ".csv", ".xml", ".yaml", ".yml", ".md",
                       ".html", ".htm", ".sql", ".ini", ".properties", ".toml"})


def _name(obj: Any) -> str | None:
    if not isinstance(obj, dict):
        return None
    return obj.get("name") or obj.get("displayName") or obj.get("key") or None


def _simple(value: Any) -> Any:
    """A custom-field value as plain JSON (option → its value, user → its name)."""
    if isinstance(value, dict):
        return value.get("value") or value.get("name") or value.get("displayName") \
            or value.get("key")
    if isinstance(value, list):
        return [_simple(v) for v in value]
    return value


def _jql_for_keyword(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace('"', '\\"')
    return f'text ~ "{escaped}" ORDER BY updated DESC'


def _is_text(filename: str, mime: str) -> bool:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in _TEXT_EXT or mime.startswith("text/")


def _decode_text(data: bytes) -> tuple[str, bool] | None:
    try:
        text = data.removeprefix(b"\xef\xbb\xbf").decode("utf-8")
    except UnicodeDecodeError:
        return None
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS].rsplit("\n", 1)[0], True
    return text, False


def build_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Tool ``fields`` → Jira REST v2 ``fields`` payload (shared by create/update)."""
    out: dict[str, Any] = {}
    for key in ("summary", "description", "duedate", "labels"):
        if key in fields:
            out[key] = fields[key]
    if "assignee" in fields:
        out["assignee"] = {"name": fields["assignee"]}
    if "priority" in fields:
        out["priority"] = {"name": fields["priority"]}
    out.update(fields.get("custom_fields") or {})
    return out


def make_jira_handlers(jira: Upstream, origin: Origin, artifacts: Upstream,
                       artifact_origin: Origin) -> dict[str, Handler]:

    async def call(op: str, method: str, path: str, ctx: CallContext, **kw: Any) -> Any:
        return await jira.request(op, method, f"{API}{path}",
                                  token=owner_token(ctx, JIRA_TOKEN_HEADER), **kw)

    async def jira_search(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        jql = args.get("jql") or _jql_for_keyword(args["query"])
        data = await call("jira_search", "GET", "/search", ctx, params={
            "jql": jql, "startAt": 0, "maxResults": args.get("top_k", 20),
            "fields": _SEARCH_FIELDS}) or {}
        issues = []
        for issue in data.get("issues") or []:
            f = issue.get("fields") or {}
            issues.append({"key": issue.get("key", ""), "summary": f.get("summary") or "",
                           "status": _name(f.get("status")) or "",
                           "priority": _name(f.get("priority")), "duedate": f.get("duedate"),
                           "updated": f.get("updated"), "assignee": _name(f.get("assignee")),
                           "reporter": _name(f.get("reporter"))})
        return {"issues": issues, "total": int(data.get("total", len(issues)))}

    async def jira_get_issue(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        raw = await call("jira_get_issue", "GET", f"/issue/{args['issue_key']}", ctx,
                         params={"fields": "*all", "expand": "names"}) or {}
        f, names = raw.get("fields") or {}, raw.get("names") or {}
        custom = {fid: {"name": str(names.get(fid) or fid), "value": _simple(val)}
                  for fid, val in f.items() if fid.startswith("customfield_") and val is not None}
        links = []
        for lnk in f.get("issuelinks") or []:
            direction = "outward" if lnk.get("outwardIssue") else "inward"
            target = lnk.get("outwardIssue") or lnk.get("inwardIssue") or {}
            links.append({"type": _name(lnk.get("type")) or "", "direction": direction,
                          "issue_key": target.get("key", "")})
        return {
            "key": raw.get("key", args["issue_key"]),
            "fields": {
                "summary": f.get("summary") or "", "description": f.get("description"),
                "status": _name(f.get("status")) or "", "priority": _name(f.get("priority")),
                "issue_type": _name(f.get("issuetype")),
                "project_key": (f.get("project") or {}).get("key"),
                "labels": list(f.get("labels") or []), "duedate": f.get("duedate"),
                "assignee": _name(f.get("assignee")), "reporter": _name(f.get("reporter")),
                "created": f.get("created"), "updated": f.get("updated"), "custom": custom},
            "comments": [{"id": str(c.get("id", "")), "author": _name(c.get("author")) or "",
                          "created": c.get("created") or "", "body": c.get("body") or ""}
                         for c in (f.get("comment") or {}).get("comments") or []],
            "attachments": [{"id": str(a.get("id", "")), "filename": a.get("filename") or "",
                             "mime_type": a.get("mimeType") or "",
                             "size_bytes": int(a.get("size") or 0)}
                            for a in f.get("attachment") or []],
            "links": links,
        }

    async def jira_get_attachment(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        token = owner_token(ctx, JIRA_TOKEN_HEADER)
        raw = await jira.request("jira_get_attachment", "GET",
                                 f"{API}/issue/{args['issue_key']}", token=token,
                                 params={"fields": "attachment"}) or {}
        meta = next((a for a in (raw.get("fields") or {}).get("attachment") or []
                     if str(a.get("id")) == args["attachment_id"]), None)
        if meta is None:
            raise ToolFailure("not_found", "Ticket không có tệp đính kèm với id này.")
        if int(meta.get("size") or 0) > MAX_ATTACHMENT_BYTES:
            raise ToolFailure("upstream_bad_response", "Tệp đính kèm vượt giới hạn 10 MB.")
        path = same_origin_path(str(meta.get("content") or ""), origin,
                                prefix="/secure/attachment/")
        if path is None:  # an upstream-supplied URL never chooses where we connect
            raise ToolFailure("upstream_bad_response",
                              "Link tải tệp không thuộc máy chủ Jira đã cấu hình.")
        data, ctype = await jira.request_bytes("jira_get_attachment", "GET", path,
                                               token=token, max_bytes=MAX_ATTACHMENT_BYTES)
        filename = meta.get("filename") or ""
        mime = meta.get("mimeType") or ctype.split(";")[0].strip()
        out = {"attachment_id": args["attachment_id"], "filename": filename, "mime_type": mime,
               "size_bytes": len(data)}
        decoded = _decode_text(data) if _is_text(filename, mime) else None
        if decoded is not None:
            return {**out, "encoding": "text", "text": decoded[0], "truncated": decoded[1]}
        return {**out, "encoding": "base64", "base64": base64.b64encode(data).decode("ascii")}

    async def jira_add_comment(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        data = await call("jira_add_comment", "POST", f"/issue/{args['issue_key']}/comment",
                          ctx, json_body={"body": args["comment_body"]}) or {}
        out = {"comment_id": str(data.get("id", ""))}
        return {**out, "created": data["created"]} if data.get("created") else out

    async def jira_update_issue(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        fields = build_fields(args["fields"])
        if not fields:
            raise ToolFailure("invalid_arguments", "Cần ít nhất một trường để cập nhật.")
        await call("jira_update_issue", "PUT", f"/issue/{args['issue_key']}", ctx,
                   json_body={"fields": fields})
        return {"issue_key": args["issue_key"], "updated": sorted(fields)}

    async def jira_transition(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        path = f"/issue/{args['issue_key']}/transitions"
        data = await call("jira_transition", "GET", path, ctx) or {}
        wanted = args["transition_name"].strip().lower()
        match = next((t for t in data.get("transitions") or []
                      if str(t.get("name", "")).lower() == wanted), None)
        if match is None:
            available = ", ".join(str(t.get("name", "")) for t in data.get("transitions") or [])
            raise ToolFailure("conflict", f"Ticket không có bước chuyển "
                                          f"'{args['transition_name']}'. Có: {available or '—'}.")
        await call("jira_transition", "POST", path, ctx,
                   json_body={"transition": {"id": str(match["id"])}})
        return {"issue_key": args["issue_key"],
                "status": _name(match.get("to")) or str(match.get("name", ""))}

    async def _createmeta_newer(project: str, issue_type: str,
                                ctx: CallContext) -> list[dict] | None:
        try:
            types = await call("jira_list_project_fields", "GET",
                               f"/issue/createmeta/{project}/issuetypes", ctx) or {}
        except ToolFailure as exc:
            if exc.code == "not_found":
                return None  # Jira < 8.4: no paginated endpoint → legacy
            raise
        type_id = next((str(t["id"]) for t in types.get("values") or []
                        if str(t.get("name", "")).lower() == issue_type.lower()), None)
        if type_id is None:
            raise ToolFailure("not_found", f"Dự án {project} không có loại ticket '{issue_type}'.")
        values: list[dict] = []
        start = 0
        for _ in range(MAX_CREATEMETA_PAGES):
            page = await call("jira_list_project_fields", "GET",
                              f"/issue/createmeta/{project}/issuetypes/{type_id}", ctx,
                              params={"startAt": start, "maxResults": 50}) or {}
            values += page.get("values") or []
            if page.get("isLast", True):
                return values
            start += int(page.get("maxResults") or 50)
        raise ToolFailure("upstream_bad_response", "Danh sách trường Jira quá dài.")

    async def _createmeta_legacy(project: str, issue_type: str,
                                 ctx: CallContext) -> list[dict]:
        raw = await call("jira_list_project_fields", "GET", "/issue/createmeta", ctx, params={
            "projectKeys": project, "issuetypeNames": issue_type,
            "expand": "projects.issuetypes.fields"}) or {}
        projects = raw.get("projects") or []
        types = projects[0].get("issuetypes") or [] if projects else []
        if not types:
            raise ToolFailure("not_found", f"Dự án {project} không có loại ticket '{issue_type}'.")
        return [{"fieldId": fid, **meta} for fid, meta in (types[0].get("fields") or {}).items()]

    async def jira_list_project_fields(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        project, issue_type = args["project_key"], args["issue_type"]
        values = await _createmeta_newer(project, issue_type, ctx)
        if values is None:
            values = await _createmeta_legacy(project, issue_type, ctx)
        fields = []
        for v in values:
            fid = str(v.get("fieldId") or v.get("key") or "")
            if not fid:
                continue
            allowed = [{"id": str(a.get("id", "")), "value": str(a.get("value") or
                                                                 a.get("name") or "")}
                       for a in v.get("allowedValues") or [] if isinstance(a, dict)]
            fields.append({"id": fid, "name": str(v.get("name") or fid),
                           "required": bool(v.get("required")),
                           "schema_type": str((v.get("schema") or {}).get("type") or ""),
                           "allowed_values": allowed})
        return {"fields": fields}

    async def jira_create_issue(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        fields = build_fields(args.get("fields") or {})
        if args.get("labels"):  # top-level labels ∪ fields.labels, order kept, no repeat
            fields["labels"] = list(dict.fromkeys([*(fields.get("labels") or []),
                                                   *args["labels"]]))
        fields = {**fields, "project": {"key": args["project_key"]},
                  "issuetype": {"name": args["issue_type"]}, "summary": args["summary"]}
        data = await call("jira_create_issue", "POST", "/issue", ctx,
                          json_body={"fields": fields}) or {}
        if not data.get("key"):
            raise ToolFailure("upstream_bad_response", "Jira không trả mã ticket vừa tạo.")
        return {"issue_key": str(data["key"]), "issue_id": str(data.get("id", ""))}

    async def add_attachment(args: dict[str, Any], ctx: CallContext) -> dict[str, Any]:
        token = owner_token(ctx, JIRA_TOKEN_HEADER)  # before fetching anything
        path = same_origin_path(args["artifact_ref"], artifact_origin, allow_query=True)
        if path is None:
            raise ToolFailure("invalid_arguments",
                              "artifact_ref không thuộc kho artifact đã cấu hình.")
        # The presigned GET carries its own grant: NO Authorization (never the PAT).
        data, _ = await artifacts.request_bytes("add_attachment", "GET", path, token=None,
                                                max_bytes=MAX_ATTACHMENT_BYTES)
        result = await jira.request(
            "add_attachment", "POST", f"{API}/issue/{args['issue_key']}/attachments",
            token=token, headers={"X-Atlassian-Token": "no-check"},
            files={"file": (args["filename"], data, args["mime_type"])})
        first = result[0] if isinstance(result, list) and result else None
        if not isinstance(first, dict) or not first.get("id"):
            raise ToolFailure("upstream_bad_response", "Jira không trả id tệp vừa đính kèm.")
        return {"attachment_id": str(first["id"])}

    return {"jira_search": jira_search, "jira_get_issue": jira_get_issue,
            "jira_get_attachment": jira_get_attachment, "jira_add_comment": jira_add_comment,
            "jira_update_issue": jira_update_issue, "jira_transition": jira_transition,
            "jira_list_project_fields": jira_list_project_fields,
            "jira_create_issue": jira_create_issue, "add_attachment": add_attachment}


__all__ = ["MAX_ATTACHMENT_BYTES", "build_fields", "make_jira_handlers"]
