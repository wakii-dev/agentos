"""Build the 2-team onboarding plan (greedy: fewest NEW real systems first, read-only before writes)."""
import json,re,datetime as dt
from pathlib import Path
T=Path(__file__).resolve().parent; H=T.parents[1]
W=json.load(open(T/'workflows.json'))
OQ=(T.parents[3]/'docs/integrations/open-questions-hr-ams.md').read_text()
def code(wf):
    m=re.match(r'wf_ams_(inc|sr)_(\d+)_(\d+)',wf)
    if m: return f"{m.group(1).upper()}-{m.group(2)}.{m.group(3)}"
    m=re.match(r'wf_hr_(\d+)',wf)
    if m: return f"WF-HR-{m.group(1)}"
    m=re.match(r'wf_ams_w1_(\d+)',wf); return f"WF-W1-{m.group(1)}" if m else wf
WORKER=lambda p:p.split('-')[1].upper()
oq_lines=[l for l in OQ.splitlines() if l.startswith('- [')]
def oqs(w):
    c=code(w['wf']); wk=WORKER(w['pack']); out=[]
    for l in oq_lines:
        m=re.search(r'\*\*([A-Z]+-\d+)\*\*',l)
        if not m: continue
        specific=re.search(r'(WF-HR-\d+|INC-\d+\.\d|SR-\d+\.\d|WF-W1-\d+)',l)
        hit=re.search(rf'(?<![\w.]){re.escape(c)}(?![\w.])',l) or re.search(rf'(?<![\w.]){re.escape(c.rsplit(".",1)[0])}\.x(?![\w.])',l)
        if hit or (not specific and re.search(rf'\b{wk}\b',l)) or (re.search(r'mọi workflow AMS',l) and w['pack'].startswith('ams')):
            out.append(m.group(1)+(' ⛔' if 'chặn dữ liệu thật' in l else ''))
    return out
# ADR-0095: every internal system is reached through aegis. Jira is the day-1 condition
# (registered on aegis by its owner / the platform team before W1), so it is not counted as a
# NEW system of any workflow. Inside is NOT here: the tools WF-HR-* need (server `inside`) are
# not on aegis yet (aegis CI only has the LC leave tools lc-leave / lc-leave-request).
REAL_READY={'jira-confluence':'điều kiện ngày 1: Jira đăng ký lên aegis (chủ Jira / team nền tảng) + PAT của người dùng'}
LAST={'wf_hr_10'}  # chặn dữ liệu thật tới khi có LG-03 (căn cứ dữ liệu trẻ em)
BLOCK={ # not deployable yet: reason
 'wf_ams_inc_02_1':'chờ MCP Web/App FPTShop (team FPTShop)','wf_ams_inc_02_2':'chờ MCP Web/App FPTShop','wf_ams_inc_02_3':'chờ MCP Web/App FPTShop',
 'wf_ams_inc_04_1':'chờ Ban công nghệ cấp app Meta + chuyển pack sang meta-pages (TD-2067)','wf_ams_inc_04_2':'chờ Ban công nghệ cấp app Meta + chuyển pack sang meta-pages (TD-2067)',
 'wf_ams_inc_06_1':'chờ bản ghi thao tác portal NVC (Cowork) hoặc API NVC',
 'wf_hr_15':'chờ TA-08 SLA + TA-09 headcount (bước logic chưa có)','wf_hr_11':'chờ định dạng import EHO (QH)',
 'wf_hr_04':'chờ TA-01/02/04/05/06 (pool ứng viên, tiêu chí JD, nhóm đo, thông báo ứng viên) — rủi ro cao'}
EXTRA_HR=[dict(pack='hr-h1-recruitment-data',wf='wf_hr_01',title='Tổng hợp dữ liệu ứng viên (SharePoint/Bapp)',servers=['sharepoint','bapp'],max_level='L1',approvals=0,writes=[],status='chưa triển khai',triggers=['chat'],steps=0,data_classes=['personal_data']),
          dict(pack='hr-h1-recruitment-data',wf='wf_hr_03',title='Đối chiếu danh sách đen ứng viên',servers=['iviec'],max_level='L1',approvals=0,writes=[],status='chưa triển khai',triggers=['chat'],steps=0,data_classes=['personal_data']),
          dict(pack='hr-h5-labor-contract-review',wf='wf_hr_06',title='Đánh giá 360',servers=['survey-tool'],max_level='L2',approvals=0,writes=[],status='chưa triển khai',triggers=['chat'],steps=0,data_classes=['personal_data'])]
BLOCK.update({'wf_hr_01':'chờ TA-01 nơi lưu ứng viên + TA-06 thông báo + DPIA C-7','wf_hr_03':'chờ TA-03 căn cứ pháp lý blacklist + MCP Iviec','wf_hr_06':'chờ sub-system khảo sát của AgentOS'})
def plan(team):
    ws=[w for w in W if w['pack'].startswith(team)]+([*EXTRA_HR] if team=='hr' else [])
    ready=[w for w in ws if w['wf'] not in BLOCK]; blocked=[w for w in ws if w['wf'] in BLOCK]
    have=set(REAL_READY); order=[]
    # AMS: W1 first (intake/dispatcher every other workflow hands back to)
    if team=='ams':
        for w in [x for x in ready if x['pack'].startswith('ams-w1')]: order.append(w); have|=set(w['servers'])
        ready=[x for x in ready if x not in order]
    lv=lambda w:int(w['max_level'][1])
    while ready:
        ready.sort(key=lambda w:(len(set(w['servers'])-have), lv(w)>=3, lv(w), len(w['servers']), w['steps']))
        w=ready.pop(0); order.append(w); have|=set(w['servers'])
    # workflow có dữ liệu "chặn dữ liệu thật" (⛔: DPIA/Pháp chế) xếp sau, để kịp xin duyệt
    hard=lambda w: w['wf'] in LAST or any(o.endswith('⛔') for o in oqs(w))
    order=[w for w in order if not hard(w)]+[w for w in order if hard(w)]
    return order,blocked
def days(n,start=dt.date(2026,10,28)):
    d=start; out=[]
    while len(out)<n:
        if d.weekday()<5: out.append(d)
        d+=dt.timedelta(days=1)
    return out
res={}
for team in ('ams','hr'):
    order,blocked=plan(team); ds=days((len(order)+1)//2)
    seen=set(REAL_READY); rows=[]
    for i,w in enumerate(order):
        new=[s for s in w['servers'] if s not in seen]; seen|=set(w['servers'])
        rows.append(dict(day=ds[i//2].isoformat(),n=i+1,code=code(w['wf']),new_systems=new,oq=oqs(w),**w))
    res[team]=dict(rows=rows,blocked=[dict(code=code(w['wf']),reason=BLOCK[w['wf']],oq=oqs(w),**w) for w in blocked])
json.dump(res,open(T/'plan.json','w'),ensure_ascii=False,indent=1)
for t in res:
    print(t,len(res[t]['rows']),'ready',len(res[t]['blocked']),'blocked', res[t]['rows'][-1]['day'] if res[t]['rows'] else '')
    for r in res[t]['rows']: print(' ',r['day'],r['code'],r['servers'],'NEW:',r['new_systems'],r['max_level'],r['oq'][:4])
