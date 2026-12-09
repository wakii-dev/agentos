import json,html,datetime as dt
from pathlib import Path
T=Path(__file__).resolve().parent; H=T.parents[1]; P=json.load(open(T/'plan.json'))
NAMES={'ams-w1':'W1 Điều phối ticket','ams-w2':'W2 Điều tra đơn hàng & thanh toán','ams-w3':'W3 Đối soát tài chính','ams-w4':'W4 Kênh & tích hợp',
'ams-w5':'W5 Dữ liệu KH & tiêm chủng','ams-w6':'W6 Truy cập & cấu hình','ams-w7':'W7 Xuất dữ liệu','hr-h1':'H1 Dữ liệu tuyển dụng','hr-h2':'H2 Sàng lọc CV',
'hr-h4':'H4 Kiểm dữ liệu lương','hr-h5':'H5 Hợp đồng lao động','hr-h6':'H6 BHXH','hr-h7':'H7 Hỗ trợ nhân viên','hr-h8':'H8 Phân tích HR'}
def nm(pack):
    return NAMES.get('-'.join(pack.split('-', 2)[:2]), pack)

# ADR-0095: which MCP servers are already on aegis (CI). Default 'chưa'. Known on aegis CI: the
# Long Châu leave tools lc-leave / lc-leave-request (not used by these packs).
AEGIS={'lc-leave':'có (CI)','lc-leave-request':'có (CI)',
       'inside':'chưa — aegis CI mới có tool nghỉ phép LC (lc-leave, lc-leave-request); tool Inside mà workflow HR cần (server inside) chưa có'}
on_aegis=lambda s:AEGIS.get(s,'chưa')
aegis_cell=lambda ss:'; '.join(f'{s}: {on_aegis(s).split(" — ")[0]}' for s in ss) or '—'
e=html.escape
def wd_back(d,n):
    d=dt.date.fromisoformat(d)
    while n:
        d-=dt.timedelta(days=1)
        if d.weekday()<5: n-=1
    return d.isoformat()
def fri_after(d,weeks=0):
    d=dt.date.fromisoformat(d)+dt.timedelta(days=3)  # ≥3 ngày chạy song song trên CI
    while d.weekday()!=4: d+=dt.timedelta(days=1)
    return (d+dt.timedelta(days=7*weeks)).isoformat()
def table(rows):
    out=['<table><thead><tr><th>Ngày</th><th>#</th><th>DW</th><th>Workflow</th><th>Hệ thống (MCP)</th><th>Đã có trên aegis?</th><th>Hệ thống MỚI — hạn đăng ký lên aegis (CI)</th><th>Mức ghi · duyệt</th><th>Dữ liệu nghiệp vụ cần</th><th>UAT</th><th>Prod</th></tr></thead><tbody>']
    for r in rows:
        new=', '.join(f'<b>{e(s)}</b> (trước {wd_back(r["day"],2)})' for s in r['new_systems']) or '—'
        lvl=f"{r['max_level']} · {r['approvals']} duyệt"+(' · <span class="w">ghi</span>' if r['writes'] else ' · chỉ đọc')
        out.append(f"<tr><td>{r['day']}</td><td>{r['n']}</td><td>{e(nm(r['pack']))}</td><td><b>{e(r['code'])}</b><br><small>{e(r['title'] or '')}</small><br><code>{e(r['wf'])}</code></td>"
                   f"<td>{e(', '.join(r['servers']) or 'không (dữ liệu nội bộ)')}</td><td>{e(aegis_cell(r['servers']))}</td><td>{new}</td><td>{lvl}</td><td>{e(', '.join(r['oq']) or '—')}</td>"
                   f"<td>{fri_after(r['day'])}</td><td>{fri_after(r['day'],1)}</td></tr>")
    out.append('</tbody></table>'); return '\n'.join(out)
def blocked(rows):
    out=['<table><thead><tr><th>DW</th><th>Workflow</th><th>Chặn bởi</th><th>Dữ liệu cần</th><th>Việc của team khi mở khoá</th></tr></thead><tbody>']
    for r in rows:
        out.append(f"<tr><td>{e(nm(r['pack']))}</td><td><b>{e(r['code'])}</b><br><small>{e(r.get('title') or '')}</small></td><td>{e(r['reason'])}</td><td>{e(', '.join(r['oq']) or '—')}</td><td>Đủ dữ liệu → cắm vào pack → golden → onboarding như bảng trên (1 slot/ngày)</td></tr>")
    out.append('</tbody></table>'); return '\n'.join(out)
def systems(rows):
    first={}
    for r in rows:
        for s in r['servers']: first.setdefault(s,(r['day'],r['code']))
    out=['<table><thead><tr><th>Hệ thống</th><th>Đã có trên aegis?</th><th>Workflow đầu tiên dùng</th><th>Ngày onboarding</th><th>Hạn đăng ký lên aegis (CI) + tài khoản</th></tr></thead><tbody>']
    for s,(d,c) in sorted(first.items(),key=lambda x:x[1][0]):
        note='chủ Jira / team nền tảng đăng ký Jira lên aegis (code server trong repo là hợp đồng tham chiếu) + PAT' if s=='jira-confluence' else 'chủ hệ thống đăng ký lên aegis, điền URL aegis vào file MCP'
        out.append(f"<tr><td><b>{e(s)}</b><br><small>{note}</small></td><td>{e(on_aegis(s))}</td><td>{e(c)}</td><td>{d}</td><td>{wd_back(d,2)}</td></tr>")
    out.append('</tbody></table>'); return '\n'.join(out)
A,Hh=P['ams'],P['hr']
doc=f"""<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kế hoạch onboarding DW</title><style>
:root{{--bg:#fff;--fg:#1d1d1f;--mut:#6e6e73;--line:#d2d2d7;--acc:#0071e3;--warn:#b25000;--card:#f5f5f7}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111;--fg:#f5f5f7;--mut:#a1a1a6;--line:#3a3a3c;--acc:#2997ff;--warn:#ff9f0a;--card:#1c1c1e}}}}
body{{background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;margin:0;padding:24px 16px;max-width:1400px;margin:auto}}
h1{{font-size:26px}}h2{{margin-top:36px;border-bottom:1px solid var(--line);padding-bottom:6px}}small,.m{{color:var(--mut)}}
table{{border-collapse:collapse;width:100%;margin:12px 0;font-size:13px}}th,td{{border:1px solid var(--line);padding:6px 8px;vertical-align:top;text-align:left}}
th{{background:var(--card)}}code{{font-size:12px}}.w{{color:var(--warn);font-weight:600}}.card{{background:var(--card);border-radius:10px;padding:12px 16px;margin:12px 0}}
.wrap{{overflow-x:auto}}ol li,ul li{{margin:4px 0}}</style>
<h1>Kế hoạch onboarding nhân viên số (DW) — 2 team xưởng</h1>
<p class="m">Lập 2026-10-26 · KhoiPD@fpt.com · Nguồn: pack đã publish trên <code>ci</code> (<code>e380bc43</code>), file <code>docs/integrations/mcp-requirements.xlsx</code>, checklist <code>docs/integrations/open-questions-hr-ams.md</code></p>
<div class="card"><b>Tóm tắt.</b> Mỗi team onboard <b>2 workflow/ngày</b> trên CI với hệ thống thật, xếp theo thứ tự <b>ít ràng buộc MCP trước</b>: Jira trước (điều kiện ngày 1), mỗi ngày thêm tối đa 1–2 hệ thống mới, chỉ-đọc trước, ghi L3 sau.<br><b>ADR-0095:</b> mọi hệ thống nội bộ được gọi <b>qua aegis</b> (AI gateway của team nền tảng); chủ hệ thống đăng ký hệ thống lên aegis trước hạn ở cột "hạn đăng ký lên aegis (CI)". <b>Tới khi một hệ thống có trên aegis, các workflow dùng nó chạy trên mock.</b> Việc cần team nền tảng: <code>docs/integrations/aegis-platform-checklist.md</code>.
<ul><li><b>Team AMS:</b> {len(A['rows'])} workflow sẵn sàng · {A['rows'][0]['day']} → {A['rows'][-1]['day']} ({(len(A['rows'])+1)//2} ngày làm việc) · {len(A['blocked'])} workflow chờ mở khoá (W4).</li>
<li><b>Team HR:</b> {len(Hh['rows'])} workflow sẵn sàng · {Hh['rows'][0]['day']} → {Hh['rows'][-1]['day']} · {len(Hh['blocked'])} workflow chờ dữ liệu HR → sau đó team HR chuyển sang mở khoá theo dữ liệu nhận được (mục 4).</li>
<li><b>Lên UAT:</b> thứ Sáu đầu tiên sau ≥ 3 ngày chạy song song đạt trên CI. <b>Lên production:</b> thứ Sáu tuần kế tiếp (sau ≥ 1 tuần UAT).</li></ul></div>

<h2>1. Quy trình chuẩn cho MỖI workflow (áp cho cả 2 team)</h2>
<table><thead><tr><th>Mốc</th><th>Việc</th><th>Ai</th><th>Xong khi</th></tr></thead><tbody>
<tr><td>D−2</td><td>Chủ hệ thống <b>đăng ký hệ thống lên aegis</b> (kong-routes MR hoặc MCP server trên Nacos) cho mọi hệ thống <b>mới</b> của workflow, điền URL aegis CI (+UAT/PROD) vào file MCP; cấp tài khoản/PAT test; xác nhận tool trả đúng hợp đồng</td><td>Team hệ thống + team nền tảng aegis + xưởng</td><td>Import URL aegis (<code>import_mcp_endpoints.py</code>) qua dry-run; gọi thử 1 tool đọc qua gateway → aegis OK. Chưa có trên aegis ⇒ workflow chạy trên mock</td></tr>
<tr><td>D−1</td><td>Gom dữ liệu nghiệp vụ (cột "Dữ liệu nghiệp vụ cần"): luật, mã, role duyệt, mẫu; gom ≥ 10 case thật đã đóng (ticket AMS / hồ sơ HR, đã ẩn danh nếu có PII)</td><td>Team nghiệp vụ + xưởng</td><td>Dữ liệu cắm vào pack (tham số / bảng pack / role); golden case thật ghi vào bộ golden</td></tr>
<tr><td>D sáng</td><td>Walk-through với người dùng chính: từng bước, nhánh đúng/sai, người duyệt; sửa overlay nếu lệch (không sửa tay cấu trúc)</td><td>Xưởng + người dùng</td><td>Lint 0 lỗi, golden case thật đạt ≥ 90% (case sai có lý do)</td></tr>
<tr><td>D chiều</td><td>Gắn credential (Kết nối), publish trên CI, bật trigger (nếu có), người dùng chạy thật ở chế độ <b>song song</b> (người vẫn làm như cũ, so kết quả)</td><td>Người dùng + xưởng</td><td>≥ 3 lượt chạy thật thành công, 0 ghi L3 sai</td></tr>
<tr><td>D+1…D+3</td><td>Theo dõi lượt chạy song song: so với kết quả người làm, ghi lỗi → sửa ở tầng generic (không vá riêng)</td><td>Xưởng</td><td>Khớp ≥ 95% lượt; lỗi còn lại ghi sổ nợ có hạn</td></tr>
<tr><td>Thứ Sáu</td><td>Ký xác nhận (chủ nghiệp vụ) → lên <b>UAT</b> (endpoint UAT từ file MCP); L3: RAI checklist đã ký trong repo</td><td>Chủ nghiệp vụ + khoipd</td><td>Golden xanh trên UAT</td></tr>
<tr><td>Thứ Sáu +1 tuần</td><td>Lên <b>production</b> (endpoint PROD), bật cho nhóm người dùng thật; theo dõi 1 tuần đầu</td><td>DevOps + xưởng</td><td>Không sự cố mức P1 trong 1 tuần</td></tr>
</tbody></table>
<p class="m"><b>⛔</b> trong cột "Dữ liệu nghiệp vụ cần" = mục chặn dữ liệu thật (không chạy dữ liệu thật trước khi có).</p>
<p class="m">Mỗi ngày mỗi team: 2 workflow ở mốc "D", đồng thời theo dõi các workflow D+1…D+3 của những ngày trước và chuẩn bị D−1/D−2 cho 2 ngày tới.</p>

<h2>2. Team AMS — {len(A['rows'])} workflow theo ngày</h2>
<p>Bắt đầu bằng <b>W1 Điều phối ticket</b> (chỉ cần Jira) vì mọi workflow AMS khác trả ticket về W1. Sau đó đi theo cụm hệ thống: Jira → RSA → RSA nhánh/POS → Quỹ/Bravo → Promotion/Fsell/PTT → DSMS → Mail/eCom/PIM → IAM/Tài liệu/Kho dữ liệu → MRP/ePayment; cuối cùng W5 (dữ liệu khách hàng + tiêm chủng, chờ DPIA LG-06).</p>
<div class="wrap">{table(A['rows'])}</div>
<h3>Lịch hệ thống AMS phải đăng ký lên aegis (CI) + tài khoản</h3><div class="wrap">{systems(A['rows'])}</div>

<h2>3. Team HR — {len(Hh['rows'])} workflow theo ngày</h2>
<p>Bắt đầu bằng báo cáo/đối chiếu chỉ-đọc (Inside, SSC, Payroll), rồi BHXH (có tin nhắn Long Chill), hợp đồng (eContract, ghi L3); cuối cùng HR-10 Fsmall (dữ liệu trẻ em, chờ Pháp chế LG-03).</p>
<div class="wrap">{table(Hh['rows'])}</div>
<h3>Lịch hệ thống HR phải đăng ký lên aegis (CI) + tài khoản</h3><div class="wrap">{systems(Hh['rows'])}</div>

<h2>4. Workflow chờ mở khoá (làm khi có dữ liệu / hệ thống)</h2>
<h3>AMS</h3><div class="wrap">{blocked(A['blocked'])}</div>
<h3>HR — team HR chuyển sang mục này từ {dt.date(2026,11,3).isoformat()}</h3><div class="wrap">{blocked(Hh['blocked'])}</div>
<p>Ngoài ra: <b>H3 Tư vấn ứng viên</b> cần spec riêng (bề mặt công khai) — chưa xếp lịch.</p>

<h2>5. Điều kiện chung trước ngày 1 ({A['rows'][0]['day']})</h2>
<ol><li><b>Jira đăng ký lên aegis</b> (chủ Jira hoặc team nền tảng; hợp đồng tham chiếu: <code>connectors/agentos-mcps-template/servers/jira-confluence</code> — AgentOS KHÔNG tự deploy server này ở FRT, ADR-0095) + mỗi người dùng AMS có PAT Jira — gateway CI hiện trỏ Jira vào mock; W1 (ngày 1) cần Jira thật.</li>
<li><b>Tới khi một hệ thống có trên aegis, các workflow dùng nó chạy trên mock</b> (không chạy dữ liệu thật). Điều kiện team nền tảng (client v3, token cho lượt chạy không người, CA/DNS, UAT/PROD): <code>docs/integrations/aegis-platform-checklist.md</code>.</li>
<li><b>Role duyệt AMS (AM-01)</b> trên realm và người được gán — tạm thời các bước duyệt AMS dùng <code>platform.admin</code>.</li>
<li><b>Mục ⛔ = chặn dữ liệu thật</b> (Pháp chế/DPO): LG-06 (DPIA khách hàng + tiêm chủng, toàn bộ W5) và LG-03 (dữ liệu trẻ em, HR-10) phải có trước ngày onboarding của các workflow đó — plan đã xếp các workflow này về cuối để kịp duyệt.</li>
<li>CI chạy bản mới + mock (đang chờ DevOps: Vault 2 key, service <code>mcp-mock</code>, limit worker) — tài liệu <code>docs/devops-deployment/ci-factory-deploy-steps.md</code>.</li>
<li>Người dùng 2 team đã test trên mock theo <code>docs/guide/digital-worker-team-test-guide.html</code>.</li>
<li>Chủ hệ thống nhận file <code>docs/integrations/mcp-requirements.xlsx</code> (đăng ký lên aegis, rồi đưa URL aegis cho ci/uat/prod) và lịch ở mục 2/3 (hạn đăng ký lên aegis CI = 2 ngày làm việc trước ngày onboarding).</li>
<li>Môi trường UAT/PROD của AgentOS v3 sẵn sàng trước đợt lên UAT đầu tiên ({fri_after(A['rows'][0]['day'])}) — gồm sizing theo <code>docs/devops-deployment/capacity-and-sizing.md</code> §12 (pool PG, worker 2 CPU/3Gi).</li></ol>

<h2>6. Rủi ro và cách xử lý</h2>
<table><thead><tr><th>Rủi ro</th><th>Xử lý</th></tr></thead><tbody>
<tr><td>Hệ thống chưa lên aegis đúng hạn D−2</td><td>Workflow chạy trên mock; đổi chỗ với workflow kế tiếp không cần hệ thống đó (bảng đã xếp theo cụm hệ thống nên đổi được); không chạy dữ liệu thật trên mock.</td></tr>
<tr><td>aegis chưa có UAT/PROD, hoặc chưa có token cho lượt chạy không người</td><td>Lên UAT/PROD chờ aegis (checklist team nền tảng); workflow theo lịch/handoff chạy trên mock tới khi có chế độ token dịch vụ / owner.</td></tr>
<tr><td>Thiếu dữ liệu nghiệp vụ (luật, mã, role)</td><td>Workflow vẫn onboard được với run input do người nhập / bước degraded có lý do; không tự đặt giá trị.</td></tr>
<tr><td>Ghi L3 sai trên hệ thống thật</td><td>L3 luôn qua người duyệt gắn hash nội dung; chạy song song ≥ 3 ngày trước UAT; lần đầu ghi thật chọn case nhỏ.</td></tr>
<tr><td>Dữ liệu cá nhân (HR, tiêm chủng)</td><td>Chỉ LLM nội bộ H100; DPIA v1.2; thông báo PII bắt buộc duyệt; golden case thật phải ẩn danh.</td></tr>
<tr><td>Tải tăng khi nhiều DW chạy nền (ticket poll, lịch)</td><td>Theo dõi bộ nhớ/CPU worker và pool PG theo §12 capacity; kiến trúc enterprise (tracker 0d) trước khi mở rộng cho toàn công ty.</td></tr>
</tbody></table></html>"""
(H/'factory-onboarding-plan.html').write_text(doc,encoding='utf-8'); print('ok')
