"""HTML of the per-system MCP tool contract spec (Vietnamese prose, English identifiers).

Pure rendering of ``_mcp_contracts_model.Model`` + the section-1 text in
``_mcp_contracts_intro``. Deterministic: no clock, sorted input, stable ids.
"""
from __future__ import annotations

import html
import json

import _mcp_contracts_intro as intro
import _mcp_contracts_model as mm

e = html.escape
LEVEL_NOTE = {"L0": "đọc, chạy ngay", "L1": "đọc, chạy ngay", "L2": "ghi nhẹ (thông báo)",
              "L3": "ghi — LUÔN chạy sau khi người duyệt", "L4": "người làm"}
CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--mut:#6e6e73;--line:#d2d2d7;--acc:#0071e3;--warn:#b25000;
--ok:#1b7f3b;--card:#f5f5f7;--code:#f0f0f3}
@media (prefers-color-scheme:dark){:root{--bg:#111;--fg:#f5f5f7;--mut:#a1a1a6;--line:#3a3a3c;
--acc:#2997ff;--warn:#ff9f0a;--ok:#30d158;--card:#1c1c1e;--code:#232326}}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--fg);font:14px/1.55 -apple-system,"Segoe UI",Roboto,sans-serif;
margin:0 auto;padding:24px 16px;max-width:1200px}
h1{font-size:26px;margin:0 0 4px}h2{margin-top:40px;border-bottom:2px solid var(--line);padding-bottom:6px}
h3{margin-top:30px;border-bottom:1px solid var(--line);padding-bottom:4px}h4{margin:26px 0 6px;font-size:16px}
h5{margin:14px 0 4px;font-size:13px;text-transform:uppercase;letter-spacing:.03em;color:var(--mut)}
a{color:var(--acc)}small,.m{color:var(--mut)}
table{border-collapse:collapse;width:100%;margin:8px 0;font-size:13px}
th,td{border:1px solid var(--line);padding:5px 7px;vertical-align:top;text-align:left}
th{background:var(--card)}code{font:12px ui-monospace,Menlo,monospace;background:var(--code);
padding:0 3px;border-radius:3px;word-break:break-word}
pre{background:var(--code);padding:10px;border-radius:6px;overflow-x:auto;font:12px/1.45 ui-monospace,Menlo,monospace;
white-space:pre-wrap;word-break:break-word}
.card{background:var(--card);border-radius:10px;padding:12px 16px;margin:12px 0}
.tool{border:1px solid var(--line);border-radius:10px;padding:4px 16px 12px;margin:18px 0}
.b{display:inline-block;border-radius:10px;padding:0 8px;font-size:12px;font-weight:600;
border:1px solid var(--line);margin-right:4px}.w{color:var(--warn)}.r{color:var(--ok)}
.used{color:var(--ok);font-weight:600}.wrap{overflow-x:auto}
nav ol{columns:2;column-gap:32px}nav li{break-inside:avoid}
@media print{body{max-width:none;font-size:11px}nav ol{columns:2}.tool,.card,table,pre{break-inside:avoid-page}
a{color:inherit;text-decoration:none}h2,h3{break-after:avoid}}
"""


def _j(value) -> str:
    return e(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def _anchor(server: str, tool: str = "") -> str:
    return f"t-{server}-{tool}" if tool else f"s-{server}"


def _allowed(prop: dict) -> str:
    out = []
    if "enum" in prop:
        out.append("một trong: " + ", ".join(f"<code>{e(str(v))}</code>" for v in prop["enum"]))
    for key, label in (("format", "định dạng"), ("pattern", "mẫu"), ("minLength", "dài ≥"),
                       ("maxLength", "dài ≤"), ("minimum", "≥"), ("maximum", "≤"),
                       ("minItems", "số phần tử ≥"), ("maxItems", "số phần tử ≤"),
                       ("default", "mặc định")):
        if key in prop:
            out.append(f"{label} <code>{e(json.dumps(prop[key], ensure_ascii=False))}</code>")
    if prop.get("x-agentos-bind") == "initiator":
        out.append("<b>AgentOS tự điền</b> người mà lượt chạy phục vụ (<code>x-agentos-bind: "
                   "initiator</code>)")
    if prop.get("x-agentos-tenant-scope"):
        out.append("<b>tham số tenant</b> (<code>x-agentos-tenant-scope</code>): mã công ty "
                   "của tenant đang chạy")
    if prop.get("x-agentos-download-tool"):
        out.append(f"ref tệp — tải bằng <code>{e(prop['x-agentos-download-tool'])}</code>")
    if prop.get("x-agentos-note"):
        out.append(e(str(prop["x-agentos-note"])))
    return "; ".join(out) or "—"


def _type(prop: dict) -> str:
    return e(mm.req._type(prop))


def _example_args(doc: mm.ToolDoc) -> dict:
    """Arguments of the example call: required + tenant-scope (builder rule) plus the first
    alternative of an ``anyOf`` of required groups."""
    schema = doc.contract.get("input_schema") or {}
    props = schema.get("properties") or {}
    args = dict(doc.tool.example.get("arguments") or {})
    for group in (schema.get("anyOf") or [])[:1]:
        for name in group.get("required") or []:
            args.setdefault(name, mm.req._sample(name, props.get(name, {})))
    return dict(sorted(args.items()))


def _required_text(name: str, schema: dict) -> str:
    if name in (schema.get("required") or []):
        return "<b>có</b>"
    groups = [g.get("required") or [] for g in schema.get("anyOf") or []]
    if any(name in g for g in groups):
        return "một trong: " + " | ".join(e(", ".join(g)) for g in groups)
    return "không"


def _input_rows(doc: mm.ToolDoc) -> str:
    schema = doc.contract.get("input_schema") or {}
    meaning = {i["name"]: i["meaning"] for i in doc.tool.inputs}
    example = _example_args(doc)
    rows = []
    for name, prop, _req in mm.output_fields(schema):
        top = name.split("[")[0].split(".")[0]
        ex = example.get(name, "") if name == top else ""
        rows.append(
            f'<tr data-input="{e(name)}"><td><code>{e(name)}</code></td><td>{_type(prop)}</td>'
            f"<td>{_required_text(name, schema) if name == top else '—'}</td>"
            f"<td>{e(meaning.get(name) or prop.get('description', '') or '—')}</td>"
            f"<td>{_allowed(prop)}</td><td>{'<code>' + e(json.dumps(ex, ensure_ascii=False)) + '</code>' if ex != '' else '—'}</td></tr>")
    if not rows:
        return "<p class=m>Không có tham số.</p>"
    return ("<table><tr><th>Trường</th><th>Kiểu</th><th>Bắt buộc</th><th>Ý nghĩa</th>"
            "<th>Giá trị / định dạng</th><th>Ví dụ</th></tr>" + "".join(rows) + "</table>")


def _output_rows(doc: mm.ToolDoc) -> str:
    rows = []
    for name, prop, req in mm.output_fields(doc.contract.get("output_schema") or {}):
        readers = doc.used_fields.get(name)
        if readers:
            mark = ('<span class="used">AgentOS dùng</span><br><small>'
                    + e(", ".join(readers)) + "</small>")
            used = "1"
        elif req:
            mark, used = "Bắt buộc theo schema (chưa bước nào đọc)", "0"
        else:
            mark, used = "không bắt buộc", "0"
        rows.append(f'<tr data-field="{e(name)}" data-used="{used}"><td><code>{e(name)}</code></td>'
                    f"<td>{_type(prop)}</td><td>{e(prop.get('description', '') or '—')}"
                    f"{'<br>' + _allowed(prop) if _allowed(prop) != '—' else ''}</td>"
                    f"<td>{mark}</td></tr>")
    return ("<table><tr><th>Trường</th><th>Kiểu</th><th>Ý nghĩa / ràng buộc</th>"
            "<th>AgentOS dùng?</th></tr>" + "".join(rows) + "</table>")


def _uses(doc: mm.ToolDoc, flows: dict) -> str:
    if not doc.uses:
        return f"<p class=m>{e(doc.implicit or 'Chưa có bước workflow nào gọi (chuẩn bị sẵn).')}</p>"
    rows = []
    for u in doc.uses:
        f = flows[u.workflow]
        loop = f" · lặp ≤ {u.for_each_max}" if u.for_each_max else ""
        rows.append(f"<tr><td><b>{e(f.code)}</b><br><small>{e(f.name)}</small></td>"
                    f"<td><code>{e(u.step)}</code><br><small>{e(u.title)}{loop}"
                    f"{' · sau bước duyệt' if u.after_approval else ''}</small></td>"
                    f"<td><code>{_j(u.params) if u.params else '—'}</code></td></tr>")
    extra = f"<p class=m>{e(doc.implicit)}</p>" if doc.implicit else ""
    return ("<table><tr><th>Workflow</th><th>Bước</th><th>Tham số AgentOS truyền</th></tr>"
            + "".join(rows) + "</table>" + extra)


def _request(doc: mm.ToolDoc) -> dict:
    meta = {}
    if doc.tool.effect == "write":
        meta = {intro.IDEMPOTENCY_META_KEY: "<sha256(run_id, step_id)>"}
    params = {"name": doc.tool.name, "arguments": _example_args(doc)}
    if meta:
        params["_meta"] = meta
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}


def _response(doc: mm.ToolDoc) -> dict:
    data = (doc.contract.get("fixtures") or {}).get("default") or {}
    return {"jsonrpc": "2.0", "id": 1, "result": {
        "content": [{"type": "text", "text": "<cùng JSON với structuredContent>"}],
        "structuredContent": data}}


def _errors(doc: mm.ToolDoc) -> str:
    rows = [r for r in intro.error_cases(doc) if r]
    body = "".join(f"<tr><td><code>{e(c)}</code></td><td>{e(w)}</td><td>{e(r)}</td></tr>"
                   for c, w, r in rows)
    sample = intro.error_example(rows[1][0] if len(rows) > 1 else rows[0][0])
    return ("<table><tr><th>code</th><th>Khi nào</th><th>retryable</th></tr>" + body
            + "</table><p class=m>Dạng trả về (ví dụ):</p><pre>" + _j(sample) + "</pre>")


def _tool(doc: mm.ToolDoc, flows: dict) -> str:
    t = doc.tool
    lvl = t.level
    rw = '<span class="b w">GHI</span>' if t.effect == "write" else '<span class="b r">ĐỌC</span>'
    via = (f" · <small>dùng qua alias <code>{e(t.via_alias)}</code> (AgentOS chọn RSA theo "
           f"project của ticket; cùng hợp đồng)</small>" if t.via_alias else "")
    parts = [
        f'<section class="tool" id="{_anchor(t.server, t.name)}" data-tool="{e(t.server)}.{e(t.name)}"'
        f' data-via="{e(t.via_alias)}">',
        f"<h4><code>{e(t.name)}</code></h4>",
        f"<p>{rw}<span class=b>{e(lvl)} — {e(LEVEL_NOTE.get(lvl, ''))}</span>"
        f"<span class=b>chế độ gọi: {e(', '.join(doc.modes) or '—')}</span>{via}</p>",
        f"<p><b>Phải làm gì.</b> {e(doc.contract.get('description', ''))}</p>",
        "<h5>AgentOS gọi ở đâu</h5>", _uses(doc, flows),
        "<h5>Input</h5>", _input_rows(doc),
        "<h5>Output</h5>", _output_rows(doc),
        "<h5>Ví dụ request (JSON-RPC <code>tools/call</code>)</h5><pre>" + _j(_request(doc))
        + "</pre>",
        "<h5>Ví dụ response (dữ liệu synthetic từ mock)</h5><pre>" + _j(_response(doc)) + "</pre>",
        "<h5>Lỗi phải trả</h5>", _errors(doc),
    ]
    modes = sorted(k for k in (doc.contract.get("fixtures") or {}) if k != "default")
    if modes:
        parts.append("<p class=m>Các trạng thái nghiệp vụ AgentOS đã test trên mock (hệ thống thật "
                     "cần trả được các tình huống tương đương): "
                     + ", ".join(f"<code>{e(m)}</code>" for m in modes) + "</p>")
    if t.effect == "write":
        parts.append("<h5>Idempotency</h5><p>" + intro.idempotency_text(doc) + "</p>")
    files = intro.files_text(doc)
    if files:
        parts.append("<h5>Tệp / đính kèm</h5><p>" + files + "</p>")
    parts.append("<h5>Kiểm thử nghiệm thu</h5>" + intro.acceptance(doc, _example_args(doc)))
    parts.append("</section>")
    return "\n".join(parts)


def _system(s: mm.SysDoc, flows: dict) -> str:
    sy = s.system
    wf_rows = "".join(
        f"<tr><td><b>{e(w.code)}</b> <small><code>{e(w.id)}</code></small><br>{e(w.name)}</td>"
        f"<td>{e(w.dw)}</td><td>{e(', '.join(t.get('kind', '') for t in w.triggers) or 'chat')}</td>"
        f"<td>{e(', '.join(w.tenants))}</td><td>{e(w.date or ('chưa xếp lịch — ' + w.blocked if w.blocked else 'chưa xếp lịch'))}</td></tr>"
        for w in s.workflows)
    date = (f"<b>{e(s.date)}</b> (hạn đăng ký lên aegis CI: <b>{e(s.deadline)}</b>)" if s.date
            else "chưa xếp lịch (workflow dùng hệ thống này đang chờ mở khoá — xem bảng dưới)")
    scope = sorted({f"{d.tool.name}.{i['name']}" for d in s.tools for i in d.tool.inputs if i["scope"]})
    binds = sorted({f"{d.tool.name}.{i['name']}" for d in s.tools for i in d.tool.inputs
                    if i["bind"] == "initiator"})
    unattended = sorted({m for d in s.tools for m in d.modes if m in mm.UNATTENDED})
    classes = sorted({c for w in s.workflows for c in w.data_classes})
    legal = "".join(f"<li>{e(x)}</li>" for x in s.legal_items)
    rows = [
        ("Mục đích với AgentOS", e(intro.purpose(s))),
        ("Ngày cần (CI)", date),
        ("Xác thực", intro.auth_text(sy.auth, unattended, sy.key)),
        ("Phạm vi tenant", intro.tenant_text(sy.tenant, s.tenants, scope, binds)),
        ("Lớp dữ liệu", e(sy.data_classes) + (f" <small>(workflow khai: {e(', '.join(classes))})</small>"
                                              if classes else "")
         + (f"<br><b>DPIA / Pháp chế:</b><ul>{legal}</ul>" if legal else "")
         + "<br><small>DPIA hiện hành: <code>docs/governance/dpia/hr-pilot-2026-10.md</code></small>"),
        ("Lưu lượng ước lượng", f"~{s.calls_day:,.0f} lời gọi/ngày (cận trên ~{s.calls_day_max:,.0f} "
                                "khi mọi vòng lặp đầy) — ước lượng, giả định ở mục 1.6"),
    ]
    head = "".join(f"<tr><th style='width:22%'>{k}</th><td>{v}</td></tr>" for k, v in rows)
    tools = "\n".join(_tool(d, flows) for d in s.tools)
    return (f'<h3 id="{_anchor(sy.key)}">{e(sy.name)} <small><code>{e(sy.key)}</code></small></h3>'
            f"<table>{head}</table><h5>Workflow dùng hệ thống</h5><div class=wrap><table><tr>"
            "<th>Workflow</th><th>Nhân viên số</th><th>Trigger</th><th>Tenant</th><th>Ngày (CI)</th>"
            f"</tr>{wf_rows or '<tr><td colspan=5>—</td></tr>'}</table></div>{tools}")


def _toc(model: mm.Model) -> str:
    items = "".join(
        f'<li><a href="#{_anchor(s.system.key)}">{e(s.system.key)}</a> <small>{e(s.date or "chưa xếp")}'
        f' · {len(s.tools)} tool</small><br><small>'
        + ", ".join(f'<a href="#{_anchor(s.system.key, d.tool.name)}">{e(d.tool.name)}</a>'
                    for d in s.tools) + "</small></li>" for s in model.systems)
    return ('<nav class=card><b>Mục lục</b><ol><li><a href="#doc">1. Cách đọc + cách nộp</a></li>'
            f'<li><a href="#systems">2. Hệ thống và tool</a><ol>{items}</ol></li>'
            '<li><a href="#matrix">Phụ lục A — Ma trận</a></li>'
            '<li><a href="#open">Phụ lục B — Dữ liệu còn mở</a></li>'
            '<li><a href="#out">Phụ lục C — Gọi trực tiếp và ngoài phạm vi yêu cầu</a></li></ol></nav>')


def _matrix(model: mm.Model) -> str:
    rows = []
    for s in model.systems:
        for d in s.tools:
            codes = sorted({model.flows[w].code for w in d.tool.workflows if w in model.flows})
            dws = sorted({model.flows[w].dw for w in d.tool.workflows if w in model.flows})
            rows.append(f'<tr><td><a href="#{_anchor(s.system.key)}">{e(s.system.key)}</a></td>'
                        f'<td><a href="#{_anchor(s.system.key, d.tool.name)}">{e(d.tool.name)}</a></td>'
                        f"<td>{'ghi' if d.tool.effect == 'write' else 'đọc'}</td><td>{e(d.tool.level)}</td>"
                        f"<td>{e(s.date or '—')}</td><td>{e(', '.join(dws) or '—')}</td>"
                        f"<td><small>{e(', '.join(codes) or (d.implicit or '—'))}</small></td></tr>")
    return ('<h2 id="matrix">Phụ lục A — Ma trận hệ thống × tool</h2><div class=wrap><table><tr>'
            "<th>Hệ thống</th><th>Tool</th><th>Đọc/ghi</th><th>Mức</th><th>Ngày (CI)</th>"
            "<th>Nhân viên số</th><th>Workflow</th></tr>" + "".join(rows) + "</table></div>")


def _open(model: mm.Model) -> str:
    blocks = []
    for s in model.systems:
        if s.data_items or s.legal_items:
            items = "".join(f"<li>{e(x)}</li>" for x in s.data_items + s.legal_items)
            blocks.append(f"<h4>{e(s.system.key)}</h4><ul>{items}</ul>")
    return ('<h2 id="open">Phụ lục B — Dữ liệu nghiệp vụ còn mở theo hệ thống</h2><p class=m>Nguồn: '
            "<code>docs/integrations/open-questions-hr-ams.md</code> (dòng nhắc tới hệ thống hoặc một "
            "workflow dùng hệ thống).</p>" + "".join(blocks))


def _out(model: mm.Model) -> str:
    rows = "".join(f"<tr><td><code>{e(d['server'])}</code></td><td>{e(d['tool'])}</td>"
                   f"<td>{e(d['effect'])}</td><td>{e(d['level'])}</td><td>{e(d['reason'])}</td></tr>"
                   for d in model.deferred if d["tool"] != "download_file")
    ext = "".join(f"<tr><td><code>{e(d.tool.server)}</code></td><td>{e(d.tool.name)}</td><td>{e(d.tool.effect)}"
                  f"</td><td>{e(d.tool.level)}</td><td>SaaS bên ngoài — đi gateway MCP ngoài "
                  "(spec <code>mcp-external-gateway</code>), không qua aegis.</td></tr>"
                  for d in model.external)
    direct = "".join(
        f"<tr><td><code>{e(server)}</code></td><td>{e(tool)}</td><td>—</td><td>—</td>"
        f"<td>Pack cấu hình gọi trực tiếp. "
        f"{f'Hợp đồng đối chiếu ngày {e(verified)}.' if verified else 'Chưa ghi nhận ngày đối chiếu hợp đồng.'}"
        "</td></tr>"
        for server, tool, verified in model.direct_tools
    )
    return ('<h2 id="out">Phụ lục C — Gọi trực tiếp và ngoài phạm vi yêu cầu</h2><table><tr><th>Hệ thống</th><th>Tool'
            "</th><th>Đọc/ghi</th><th>Mức</th><th>Lý do</th></tr>" + ext + direct + rows + "</table>")


def render(model: mm.Model) -> str:
    t = model.totals
    systems = "\n".join(_system(s, model.flows) for s in model.systems)
    return (
        '<!doctype html><html lang="vi"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Hợp đồng tool MCP</title><style>{CSS}</style></head><body>"
        "<h1>Hợp đồng tool MCP cho nhân viên số AMS + HR</h1>"
        "<p class=m>Tài liệu sinh tự động từ dữ liệu repo (catalog, mock contract, pack thư viện, pack "
        "nhân viên số, kế hoạch onboarding) bằng <code>docs/integrations/_tools/build_mcp_tool_contracts.py"
        "</code>. Không sửa tay — sửa nguồn rồi sinh lại.</p>"
        f"<div class=card><b>{t['systems']} hệ thống · {t['tools']} tool</b> ({t['reads']} đọc, "
        f"{t['writes']} ghi) · phục vụ {t['workflows']} workflow. Hệ thống xếp theo ngày cần trên CI. "
        "Mỗi tool có: input/output, ví dụ request/response, lỗi, idempotency, tệp và kiểm thử nghiệm thu."
        "</div>" + _toc(model) + intro.section_one()
        + '<h2 id="systems">2. Hệ thống và tool (theo ngày cần)</h2>' + systems
        + _matrix(model) + _open(model) + _out(model) + "</body></html>\n")
