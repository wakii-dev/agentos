"""docs/project/factory-onboarding-plan.xlsx — the day-by-day tracking sheet for both teams."""
import json
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
T = Path(__file__).resolve().parent
P = json.load(open(T / 'plan.json'))
ns = {'__file__': str(T / 'render.py')}
exec((T / 'render.py').read_text(encoding='utf-8').split("A,Hh=P['ams'],P['hr']")[0], ns)
HDR = ['Ngày onboarding', '#', 'DW', 'Mã', 'Workflow id', 'Tên', 'Hệ thống (MCP)', 'Đã có trên aegis?',
       'Hệ thống MỚI', 'Hạn đăng ký lên aegis (CI)', 'Mức ghi', 'Số bước duyệt', 'Dữ liệu nghiệp vụ cần (⛔ = chặn dữ liệu thật)',
       'Lên UAT (dự kiến)', 'Lên PROD (dự kiến)', 'D−2 đã lên aegis + URL OK', 'D−1 dữ liệu + case thật OK',
       'D walk-through + publish CI', 'D+3 song song ≥95%', 'Ký xác nhận', 'UAT xong', 'PROD xong', 'Ghi chú']
wb = Workbook(); wb.remove(wb.active)
for team, label in (('ams', 'AMS'), ('hr', 'HR')):
    ws = wb.create_sheet(f'Team {label}'); ws.append(HDR)
    for r in P[team]['rows']:
        ws.append([r['day'], r['n'], ns['nm'](r['pack']), r['code'], r['wf'], r['title'], ', '.join(r['servers']),
                   ns['aegis_cell'](r['servers']), ', '.join(r['new_systems']), ns['wd_back'](r['day'], 2) if r['new_systems'] else '',
                   r['max_level'], r['approvals'], ', '.join(r['oq']), ns['fri_after'](r['day']),
                   ns['fri_after'](r['day'], 1)] + [''] * 8)
    ws2 = wb.create_sheet(f'{label} chờ mở khoá')
    ws2.append(['DW', 'Mã', 'Workflow id', 'Tên', 'Chặn bởi', 'Dữ liệu cần', 'Ngày nhận dữ liệu', 'Ngày onboarding'])
    for r in P[team]['blocked']:
        ws2.append([ns['nm'](r['pack']), r['code'], r['wf'], r.get('title'), r['reason'], ', '.join(r['oq']), '', ''])
    for s, color in ((ws, 'DDEBF7'), (ws2, 'FCE4D6')):
        for c in s[1]:
            c.font = Font(bold=True); c.fill = PatternFill('solid', fgColor=color); c.alignment = Alignment(wrap_text=True)
        for col in s.columns:
            s.column_dimensions[col[0].column_letter].width = min(45, max(10, max(len(str(c.value or '')) for c in col) + 2))
        s.freeze_panes = 'A2'
wb.save(T.parents[1] / 'factory-onboarding-plan.xlsx'); print('xlsx ok')
