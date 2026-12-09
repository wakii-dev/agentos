"""HTML writer of the MCP requirements: the workbook's content, self-contained (inline CSS,
light/dark, no external dependency), for a non-engineer reader. Row texts come from the
xlsx module so the two outputs never disagree."""
from __future__ import annotations

import html
from pathlib import Path

import mcp_endpoint_sheet as sheet
from _mcp_req_xlsx import (DEFER_COLS, EXTERNAL_COLS, EXTERNAL_TITLE, external_rows, QUESTION_COLS, SYSTEM_COLS, TOOL_COLS, deferred_rows,
                           question_rows, system_rows, tool_rows)

CSS = """
:root{--bg:#ffffff;--fg:#1d1d1f;--mut:#6e6e73;--line:#d2d2d7;--card:#f5f5f7;--acc:#0a5bd3;
--warn:#b25000;--team:#eeeeee}
@media (prefers-color-scheme:dark){:root{--bg:#121214;--fg:#f5f5f7;--mut:#a1a1a6;
--line:#3a3a3c;--card:#1c1c1e;--acc:#5aa2ff;--warn:#ffb35c;--team:#2a2a2d}}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,"Segoe UI",Roboto,
sans-serif;margin:0 auto;padding:24px 16px 64px;max-width:1280px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:36px 0 10px;padding-bottom:6px;
border-bottom:1px solid var(--line)}
.mut{color:var(--mut)}nav a{color:var(--acc);margin-right:14px;text-decoration:none}
.kpi{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}
.kpi div{background:var(--card);border-radius:12px;padding:10px 16px;min-width:120px}
.kpi b{display:block;font-size:24px}
dl{display:grid;grid-template-columns:minmax(140px,220px) 1fr;gap:8px 18px}
dt{font-weight:600}dd{margin:0}
.note{background:var(--card);border-left:4px solid var(--acc);padding:10px 14px;
border-radius:8px}
.tw{overflow-x:auto;border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid var(--line);padding:6px 8px;vertical-align:top;text-align:left;
white-space:pre-line}
th{background:var(--card);position:sticky;top:0}
.w{color:var(--warn);font-weight:600}code{font-size:12px;word-break:break-all}
@media (max-width:640px){dl{grid-template-columns:1fr}}
"""


def _e(value) -> str:
    return html.escape(str(value), quote=True)


def _table(cols, rows, code_cols=(), warn_col=None) -> str:
    head = "".join(f"<th>{_e(c)}</th>" for c in cols)
    body = []
    for r in rows:
        cells = []
        for i, v in enumerate(r):
            text = f"<code>{_e(v)}</code>" if i in code_cols else _e(v)
            cls = " class=w" if warn_col is not None and i == warn_col and v == "Ghi" else ""
            cells.append(f"<td{cls}>{text}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f"<div class=tw><table><tr>{head}</tr>{''.join(body)}</table></div>"


def write_html(model, tot, path: Path) -> None:
    c = model.content
    env_rows = [[r["server_key"], r["environment"]] + [""] * (len(sheet.COLUMNS) - 2)
                for r in model.env_rows]
    out = [
        "<!doctype html><html lang=vi><head><meta charset=utf-8>",
        "<meta name=viewport content='width=device-width,initial-scale=1'>",
        f"<title>{_e(c['title'])}</title><style>{CSS}</style></head><body>",
        f"<h1>{_e(c['title'])}</h1><p class=mut>{_e(c['subtitle'])} · {_e(c['version'])} · "
        f"{_e(c['requester'])}</p>",
        "<p class=note>Bản để điền là file <code>mcp-requirements.xlsx</code> cùng thư mục "
        "(cột nền xám = team điền). Trang này chỉ để đọc.</p>",
        "<nav><a href=#overview>Tổng quan</a><a href=#systems>Hệ thống</a><a href=#tools>Tools"
        "</a><a href=#env>Môi trường</a><a href=#deferred>Không làm đợt này</a>"
        "<a href=#external>Hệ thống ngoài</a>"
        "<a href=#questions>Câu hỏi mở</a></nav>",
        "<div class=kpi>"
        f"<div><b>{tot['systems']}</b>hệ thống</div><div><b>{tot['tools']}</b>tool cần làm</div>"
        f"<div><b>{tot['reads']}</b>đọc</div><div><b>{tot['writes']}</b>ghi</div>"
        f"<div><b>{tot['workflows']}</b>workflow dùng</div>"
        f"<div><b>{tot['deferred']}</b>không làm đợt này</div></div>",
        "<h2 id=overview>Tổng quan</h2><dl>",
    ]
    out += [f"<dt>{_e(k)}</dt><dd>{_e(v)}</dd>" for k, v in c["overview"]]
    out.append(f"<dt>Cột đầu mối</dt><dd>{_e(' · '.join(c['contact_columns']))}</dd></dl>")
    out.append("<h2 id=systems>Hệ thống</h2><p class=mut>Mỗi hệ thống một dòng. Ưu tiên theo "
               "số workflow phụ thuộc đã xác định. Workflow gọi alias RSA được liệt kê ở các đích "
               "có thể nhận nên số workflow của các đích này là giới hạn trên. Trong file Excel, team điền thêm: "
               f"{_e(', '.join(c['contact_columns']))}.</p>")
    out.append(_table(SYSTEM_COLS, system_rows(model), code_cols=(0,)))
    out.append("<h2 id=tools>Tools</h2><p class=mut>Mỗi thao tác một dòng: dữ liệu vào/ra, "
               "đọc hay ghi, mức uỷ quyền, workflow dùng và một ví dụ lời gọi bằng dữ liệu "
               "giả.</p>")
    out.append(_table(TOOL_COLS, tool_rows(model), code_cols=(0, 1, 11), warn_col=2))
    out.append(f"<h2 id=env>Môi trường</h2><p class=note>{_e(c['env_rule'])}</p>"
               "<p class=mut>Trong file Excel, sheet này có đúng các cột dưới đây; mỗi hệ "
               "thống ba dòng (ci / uat / prod). Không ghi mật khẩu hay mã truy cập.</p>")
    out.append("<dl>" + "".join(f"<dt><code>{_e(k)}</code></dt><dd>{_e(v)}</dd>"
                                for k, v in sheet.HELP.items()) + "</dl>")
    out.append(_table(list(sheet.COLUMNS), env_rows, code_cols=(0, 1)))
    out.append("<h2 id=deferred>Không làm đợt này</h2>")
    out.append(_table(DEFER_COLS, deferred_rows(model), code_cols=(0,)))
    out.append(f"<h2 id=external>{_e(EXTERNAL_TITLE)}</h2><p class=mut>Nền tảng bên ngoài công "
               "ty gọi bằng API chính thức qua MCP gateway ngoài (tách biệt gateway nội bộ, "
               "spec mcp-external-gateway) — KHÔNG phải yêu cầu gửi team nội bộ.</p>")
    out.append(_table(EXTERNAL_COLS, external_rows(model), code_cols=(0, 1)))
    out.append("<h2 id=questions>Câu hỏi mở</h2><p class=mut>Dữ liệu còn thiếu — nhờ team "
               "trả lời trong file Excel.</p>")
    out.append(_table(QUESTION_COLS, question_rows(model), code_cols=(0,)))
    out.append("</body></html>\n")
    path.write_text("\n".join(out), encoding="utf-8")
