"""Section 1 ("Cách đọc + cách nộp") and the per-tool rule text of the tool contract spec.

Every number and header name is IMPORTED from the code that enforces it (wire client, hub,
file ingest, gateway identity), so the document cannot drift from the platform.
"""
from __future__ import annotations

import html
import json
import sys

import _mcp_contracts_model as mm

if str(mm.ROOT) not in sys.path:
    sys.path.insert(0, str(mm.ROOT))

from services.infra.object_key_scope import RUN_HEADER, TENANT_HEADER  # noqa: E402
from services.runtime.tools.mcp_client_hub import (  # noqa: E402
    MCP_RESPONSE_MAX_BYTES,
    MCP_TIMEOUT_DEFAULT_S,
)
from services.runtime.tools.mcp_file_ingest import (  # noqa: E402
    ALLOWED_CONTENT_TYPES,
    INGEST_MAX_BYTES,
    ZIP_MAX_RATIO,
    ZIP_MAX_UNCOMPRESSED,
)
from services.runtime.tools.mcp_gateway_identity import ACTING_AS_HEADER  # noqa: E402
from services.runtime.tools.mcp_wire import (  # noqa: E402
    ERROR_META_KEY,
    IDEMPOTENCY_META_KEY,
    MAX_LIST_PAGES,
    MAX_RETRIES,
    PROTOCOL_VERSION,
)

e = html.escape
CHECKER = "connectors/agentos-mcps-template/conformance/mcp_conformance.py"
MIB = 1024 * 1024

#: (code, when, retryable) — docs/conventions/tool-mcp-protocol.md rule 7.
ERRORS = {
    "invalid_arguments": ("Tham số sai inputSchema (kiểm TRƯỚC khi gọi upstream) hoặc upstream 400/422",
                          "không"),
    "not_found": ("Không có bản ghi ứng với khoá đã gửi (upstream 404)", "không"),
    "conflict": ("Ghi trùng / trạng thái không cho phép (upstream 409)", "không"),
    "upstream_unauthorized": ("Upstream từ chối token (401)", "không"),
    "upstream_forbidden": ("Người / tenant không có quyền với bản ghi này (403)", "không"),
    "upstream_rate_limited": ("Upstream 429", "có (chỉ với tool đọc)"),
    "upstream_unavailable": ("Upstream 5xx / không tới được", "có (chỉ với tool đọc)"),
    "upstream_timeout": ("Upstream không trả lời kịp", "có (chỉ với tool đọc)"),
    "upstream_bad_response": ("Kết quả upstream sai outputSchema / không phải JSON", "không"),
}
LIST_PREFIXES = ("list_", "search_", "export_", "classify_", "get_dependents")


def _code_rows(rows: list[tuple[str, str, str]]) -> str:
    return "".join(f"<tr><td><code>{e(a)}</code></td><td>{b}</td><td>{c}</td></tr>"
                   for a, b, c in rows)


def section_one() -> str:
    headers = [
        ("Authorization: Bearer &lt;token&gt;", "Luôn có. Có người: token của người đang dùng "
         "(passthrough hoặc exchange RFC 8693). Không người: JWT dịch vụ "
         "<code>agentos-runtime-&lt;tenant&gt;</code> (client-credentials) — chỉ chứng minh “đây là "
         "AgentOS”.", "aegis / hệ thống xác thực"),
        ("MCP-Protocol-Version", f"<code>{PROTOCOL_VERSION}</code> (stateless: không "
         "<code>initialize</code>, không <code>Mcp-Session-Id</code>)", "server MCP"),
        ("Mcp-Method · Mcp-Name", "<code>tools/call</code> · tên tool", "server MCP"),
        (e(ACTING_AS_HEADER), "Người mà lượt chạy hành động thay (sub của owner kỹ năng hoặc người "
         "dùng). Để ghi log / audit, không phải để cấp quyền.", "ghi log"),
        (e(TENANT_HEADER), "Tenant của lượt chạy (<code>fptshop</code> / <code>long_chau</code>).",
         "lọc dữ liệu theo tenant"),
        (e(RUN_HEADER), "Mã lượt chạy AgentOS — dùng để nối log hai bên.", "ghi log"),
        ("Header credential riêng của hệ thống", "Chỉ khi hợp đồng khai <code>credential_headers</code>"
         " (vd <code>X-Jira-Token</code>): PAT của owner kỹ năng, gắn theo từng lượt dùng.",
         "upstream"),
        ("traceparent (W3C)", "AgentOS đang bổ sung trên đường MCP; aegis cần chuyển tiếp nguyên "
         "header tới API đích (checklist aegis mục 7). Hệ thống nên ghi nó vào log.", "ghi log"),
        (f"params._meta[\"{e(IDEMPOTENCY_META_KEY)}\"]", "Chỉ với tool ghi: "
         "<code>sha256(run_id, step_id)</code>, ổn định qua mọi lần thử lại của cùng một bước.",
         "chống ghi trùng"),
    ]
    head_rows = "".join(f"<tr><td><code>{a}</code></td><td>{b}</td><td>{c}</td></tr>"
                        for a, b, c in headers)
    errors = _code_rows([(c, e(w), e(r)) for c, (w, r) in ERRORS.items()])
    return f"""
<h2 id="doc">1. Cách đọc + cách nộp</h2>
<h3>1.1 “Cung cấp một MCP tool” ở FRT nghĩa là gì</h3>
<ol><li>Theo ADR-0095, AgentOS <b>không gọi thẳng</b> hệ thống nội bộ. Chủ hệ thống đăng ký hệ thống
lên <b>aegis</b> (AI gateway của team nền tảng) theo quy trình aegis: MR vào <code>kong-routes</code>
(REST → MCP, file <code>apis/&lt;api&gt;/tools.yaml</code>) hoặc một MCP server đăng ký trên Nacos.</li>
<li>Mở <b>đúng các tool</b> trong tài liệu này, với <b>đúng tên, inputSchema, outputSchema</b> như mục 2.
Hợp đồng gốc của từng hệ thống là <code>tools/mcp_mock/fixtures/&lt;server&gt;.json</code> — AgentOS
đã chạy mọi workflow trên mock theo đúng hợp đồng đó.</li>
<li>Làm cho cả ba môi trường <code>ci</code> / <code>uat</code> / <code>prod</code>; gửi URL aegis của
từng môi trường vào sheet <b>Môi trường</b> của <code>docs/integrations/mcp-requirements.xlsx</code>
(cột <code>base_url</code>). Không gửi mật khẩu / token trong file.</li>
<li>Hạn: <b>2 ngày làm việc trước ngày onboarding</b> của workflow đầu tiên dùng hệ thống (cột “Ngày
cần” ở mục 2). Tới khi hệ thống có trên aegis, workflow chạy trên mock (không dùng dữ liệu thật).</li>
<li>Việc cần team nền tảng aegis (client v3, token cho lượt chạy không người, quyền theo tool, CA/DNS,
UAT/PROD, kill-switch, traceparent): <code>docs/integrations/aegis-platform-checklist.md</code>.</li></ol>
<h3>1.2 Quy tắc đặt tên và mô tả</h3>
<ul><li>Server key: <code>^[a-z][a-z0-9-]{{0,62}}$</code>, <b>không có <code>_</code></b> (gateway dùng
<code>_</code> để ghép <code>&lt;server&gt;_&lt;tool&gt;</code>).</li>
<li>Tên tool: <code>^[a-z][a-z0-9_]{{1,63}}$</code>, snake_case dạng động_từ_danh_từ, duy nhất trong
server. Giữ <b>đúng tên</b> trong tài liệu này — workflow đã gắn tên đó.</li>
<li>Mô tả tiếng Việt ≥ 10 ký tự, nói tool làm gì cho người dùng (Dạy việc dựa vào câu này).</li>
<li>inputSchema / outputSchema: JSON Schema Draft 2020-12, <code>"type": "object"</code>;
inputSchema có <code>"additionalProperties": false</code>; outputSchema là bắt buộc.</li>
<li>Annotations: <code>readOnlyHint</code> cho mọi tool; <code>destructiveHint</code> +
<code>idempotentHint</code> cho mọi tool ghi. AgentOS coi annotation là không tin cậy: tool ghi không
bao giờ dưới L3 nếu không có lý do được duyệt.</li>
<li>Từ khoá riêng AgentOS (giữ nguyên trong schema): <code>x-agentos-bind: initiator</code> (AgentOS tự
điền người đang hỏi), <code>x-agentos-tenant-scope</code> (tham số mã công ty / tenant),
<code>format: agentos-object-ref</code> + <code>x-agentos-download-tool</code> (trường là ref tệp).</li></ul>
<h3>1.3 AgentOS gửi gì trong mỗi lời gọi</h3>
<table><tr><th>Header / trường</th><th>Giá trị</th><th>Dùng để</th></tr>{head_rows}</table>
<p><b>Hai chế độ token.</b></p>
<ul><li><b>Có người (chat):</b> token của người đang đăng nhập Portal; hệ thống trả dữ liệu theo quyền
của chính người đó.</li>
<li><b>Không người</b> — lịch (cron), poll ticket, handoff giữa nhân viên số, và bước ghi chạy
<b>sau khi người duyệt</b> (có thể sau nhiều giờ, phiên của người duyệt đã hết): không có token người
dùng còn sống. AgentOS gửi JWT dịch vụ của tenant + PAT / định danh của <b>owner kỹ năng</b> (người chịu
trách nhiệm nhân viên số) + <code>{e(ACTING_AS_HEADER)}</code>. aegis phải có chế độ token này (checklist
mục 2) — nếu không, các workflow tương ứng chỉ chạy được trên mock. Mục 2 ghi rõ hệ thống nào cần.</li></ul>
<h3>1.4 Lỗi, timeout, phân trang</h3>
<p>Lỗi nghiệp vụ trả <code>result.isError: true</code>, một khối text tiếng Việt (không stack trace, không
secret) và <code>result._meta["{e(ERROR_META_KEY)}"] = {{"code", "retryable"}}</code>. Lỗi giao thức:
method lạ <code>-32601</code>, JSON hỏng <code>-32700</code>, tool lạ <code>-32602</code>.</p>
<table><tr><th>code</th><th>Khi nào</th><th>retryable</th></tr>{errors}</table>
<ul><li><b>Timeout:</b> AgentOS chờ mặc định <b>{MCP_TIMEOUT_DEFAULT_S} giây</b> mỗi lời gọi (chỉnh theo
server). Tool chậm hơn phải báo trước để chỉnh, không treo.</li>
<li><b>Thử lại:</b> chỉ tool đọc, tối đa {MAX_RETRIES} lần, khi 502/503/504 hoặc lỗi mạng, backoff có jitter.
Tool ghi <b>không bao giờ</b> được AgentOS gọi lại tự động (sổ <code>tool_invocations</code> giữ một lần
gọi cho mỗi lượt chạy × bước).</li>
<li><b>Kích thước:</b> mỗi response tối đa <b>{MCP_RESPONSE_MAX_BYTES // MIB} MiB</b>.</li>
<li><b>Phân trang:</b> <code>tools/list</code> theo <code>nextCursor</code> (AgentOS đọc tối đa
{MAX_LIST_PAGES} trang). Tool trả danh sách phải có giới hạn (vd <code>top_k</code>) và báo khi cắt
(<code>total</code> / <code>truncated</code> / <code>next</code> nếu hợp đồng có) — không cắt im lặng.
Danh sách rỗng là kết quả hợp lệ, không phải <code>not_found</code>.</li></ul>
<h3>1.5 Checklist “xong” cho mỗi tool</h3>
<ol><li>Tool có trên aegis CI với đúng tên; <code>tools/list</code> trả đúng inputSchema / outputSchema /
annotations (so với mục 2).</li>
<li>Chạy <code>python {CHECKER} --url &lt;URL aegis&gt; --server-key &lt;key&gt; --token-file &lt;file&gt;
--strict</code> không FAIL.</li>
<li>Lệnh kiểm thử nghiệm thu của tool (mục 2) trả <code>structuredContent</code> hợp lệ với outputSchema,
các trường “AgentOS dùng” có giá trị đúng với bản ghi test.</li>
<li>Các lỗi ở bảng “Lỗi phải trả” trả đúng <code>code</code>; tool ghi: gửi lại cùng idempotency key
không tạo bản ghi thứ hai.</li>
<li>URL aegis của ci / uat / prod đã điền vào sheet Môi trường; AgentOS nạp được bằng
<code>scripts/import_mcp_endpoints.py</code> (dry-run sạch).</li></ol>
<h3>1.6 Cách đọc mục 2</h3>
<ul><li><b>AgentOS dùng</b> ở bảng output = một bước sau trong workflow đọc trường này (ghi rõ
<code>workflow/bước</code>) — <b>phải có và đúng</b>. “Bắt buộc theo schema” = nằm trong
<code>required</code> của outputSchema nhưng chưa bước nào đọc. “không bắt buộc” = được phép thiếu.</li>
<li><b>Mức L:</b> L0–L1 đọc, chạy ngay; L2 ghi nhẹ (thông báo, bình luận); <b>L3 = luôn chạy sau khi người
duyệt</b> nội dung ghi.</li>
<li><b>Lưu lượng là ước lượng:</b> {mm.CHAT_RUNS_PER_DAY} lượt/ngày cho mỗi workflow chạy bằng chat;
{mm.TICKET_RUNS_PER_DAY} ticket/ngày/tenant cho workflow chạy theo ticket; workflow theo lịch tính từ cron;
poll ticket chạy cả ngày theo chu kỳ khai trong trigger; mỗi bước 1 lời gọi (cận trên = vòng lặp đầy
<code>max_items</code>); tool qua alias RSA chia đều cho các RSA đích.</li>
<li>Ví dụ request / response dùng dữ liệu <b>synthetic</b> của mock, không phải dữ liệu thật.</li></ul>
"""


def error_cases(doc: mm.ToolDoc) -> list[tuple[str, str, str]]:
    t = doc.tool
    schema = doc.contract.get("input_schema") or {}
    keyed = bool(schema.get("required")) and not t.name.startswith(LIST_PREFIXES)
    codes = ["invalid_arguments"] + (["not_found"] if keyed else [])
    codes += (["conflict"] if t.effect == "write" else [])
    codes += ["upstream_forbidden", "upstream_unauthorized", "upstream_unavailable",
              "upstream_timeout"]
    rows = []
    for code in codes:
        when, retry = ERRORS[code]
        if t.effect == "write" and retry.startswith("có"):
            retry = "không (tool ghi — AgentOS không tự gọi lại)"
        rows.append((code, when, retry))
    return rows


def error_example(code: str) -> dict:
    return {"jsonrpc": "2.0", "id": 1, "result": {
        "isError": True,
        "content": [{"type": "text", "text": "<mô tả lỗi bằng tiếng Việt, không lộ dữ liệu nội bộ>"}],
        "_meta": {ERROR_META_KEY: {"code": code, "retryable": False}}}}


def idempotency_text(doc: mm.ToolDoc) -> str:
    mode = doc.contract.get("idempotency", "none")
    return (f"Lớp idempotency của hợp đồng: <code>{e(mode)}</code>. Mỗi lời gọi mang "
            f"<code>params._meta[\"{e(IDEMPOTENCY_META_KEY)}\"]</code>. Hệ thống phải: (1) chuyển key "
            "xuống upstream (vd header <code>Idempotency-Key</code>) hoặc tự lưu; (2) nhận lại cùng key ⇒ "
            "trả <b>kết quả của lần đầu</b>, không tạo hiệu ứng thứ hai; (3) cùng key nhưng tham số khác ⇒ "
            "<code>conflict</code>.")


def files_text(doc: mm.ToolDoc) -> str:
    out = doc.contract.get("output_schema") or {}
    refs = sorted(mm._download_tools(out))
    if doc.contract.get("serves_files"):
        types = ", ".join(f"<code>{e(t)}</code>" for t in sorted(ALLOWED_CONTENT_TYPES))
        return (f"Tool tải tệp: nhận <code>ref</code> do một tool khác của CHÍNH hệ thống này trả về, trả "
                "<code>content_base64</code> + <code>content_type</code> + <code>size_bytes</code>. AgentOS "
                f"nhận tối đa <b>{INGEST_MAX_BYTES // MIB} MiB</b> mỗi tệp (base64 nằm trong một response ≤ "
                f"{MCP_RESPONSE_MAX_BYTES // MIB} MiB; <code>size_bytes</code> khai báo không được tin, AgentOS "
                f"tự đo). Kiểu tệp chấp nhận: {types}. Tệp zip (xlsx/docx) ≤ {ZIP_MAX_UNCOMPRESSED // MIB} MiB "
                f"sau giải nén và tỉ lệ nén ≤ {ZIP_MAX_RATIO}. Ref của hệ thống khác / tenant khác ⇒ "
                "<code>not_found</code> hoặc <code>upstream_forbidden</code>. Vượt giới hạn ⇒ lượt chạy dừng "
                "có lý do (fail loud).")
    if refs:
        return ("Trường ref tệp (<code>format: agentos-object-ref</code>) là chuỗi mờ (opaque) do hệ thống "
                "cấp, sống ít nhất suốt lượt chạy. Trước bước kế tiếp, AgentOS tự gọi "
                + ", ".join(f"<code>{e(r)}</code>" for r in refs)
                + " của cùng hệ thống để nạp tệp vào kho của tenant — nên hệ thống <b>phải</b> mở cả tool đó.")
    return ""


def acceptance(doc: mm.ToolDoc, args: dict) -> str:
    t = doc.tool
    call = json.dumps(args, ensure_ascii=False, sort_keys=True)
    cmd = (f"python {CHECKER} \\\n  --url <URL aegis CI>/mcp --server-key {t.server} "
           f"--token-file ./ci-token --strict \\\n")
    used = sorted(doc.used_fields)
    expect = ("các trường AgentOS dùng có mặt: " + ", ".join(f"<code>{e(f)}</code>" for f in used)
              if used else "kết quả hợp lệ với outputSchema")
    if t.effect == "write":
        return (f"<pre>{e(cmd)}  # không --probe-writes ngoài CI</pre><p>Kỳ vọng: không FAIL "
                "(tên, schema, annotations, lỗi giao thức). Sau đó AgentOS chạy bước ghi trên CI với "
                "<b>bản ghi test</b> do chủ hệ thống cấp, qua bước duyệt; kỳ vọng "
                f"<code>structuredContent</code> hợp lệ, {expect}; gửi lại cùng idempotency key ⇒ không có "
                "bản ghi thứ hai.</p>")
    return (f"<pre>{e(cmd)}  --call '{e(t.name)}={e(call)}'</pre><p>Trên mock: trả đúng ví dụ response "
            "ở trên. Trên aegis CI (thay tham số bằng bản ghi test thật do chủ hệ thống cấp): không FAIL, "
            f"<code>structuredContent</code> hợp lệ với outputSchema, {expect}.</p>")


def purpose(s: mm.SysDoc) -> str:
    reads = [d.tool.name for d in s.tools if d.tool.effect == "read"]
    writes = [d.tool.name for d in s.tools if d.tool.effect == "write"]
    dws = sorted({w.dw for w in s.workflows})
    text = (f"{s.system.name}. Dùng bởi {len(s.workflows)} workflow"
            + (f" của {', '.join(dws)}" if dws else "") + ". ")
    text += f"Đọc: {', '.join(reads) or '—'}. Ghi: {', '.join(writes) or 'không'}."
    return text


def _credential_headers(server: str) -> list[str]:
    path = mm.req.CONTRACT_DIR / f"{server}.json"
    if not path.exists():
        return []
    return list(json.loads(path.read_text(encoding="utf-8")).get("credential_headers") or [])


def auth_text(auth: str, unattended: list[str], server: str) -> str:
    out = [f"Catalog: {e(auth)}."]
    creds = _credential_headers(server)
    if creds:
        out.append("Header credential: " + ", ".join(f"<code>{e(c)}</code>" for c in creds) + ".")
    if unattended:
        out.append("<b>Cần chế độ token cho lượt chạy không người</b> (" + e(", ".join(unattended))
                   + "): JWT dịch vụ tenant + định danh owner kỹ năng (mục 1.3; checklist aegis mục 2).")
    else:
        out.append("Chỉ lượt có người (chat): token người dùng là đủ.")
    return " ".join(out)


def tenant_text(catalog: str, tenants: list[str], scope: list[str], binds: list[str]) -> str:
    out = [f"Catalog: {e(catalog)}. Workflow chạy ở tenant: "
           f"{e(', '.join(tenants) or '—')}."]
    if scope:
        out.append("Tham số tenant: " + ", ".join(f"<code>{e(x)}</code>" for x in scope)
                   + " (AgentOS truyền mã công ty của tenant đang chạy).")
    else:
        out.append(f"Không có tham số tenant: hệ thống lọc theo token và header <code>{e(TENANT_HEADER)}"
                   "</code>, chỉ trả dữ liệu của tenant đó.")
    if binds:
        out.append("AgentOS tự điền người đang hỏi: " + ", ".join(f"<code>{e(x)}</code>" for x in binds)
                   + ".")
    return " ".join(out)
