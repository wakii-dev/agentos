# hr-07-fptshop — Stage 1 done: data contract + fixture (T-13)

> Spec `docs/specs/hr-07-fptshop.html` (approved 2026-11-30) · orchestrator `docs/_handoff/hr-07-fptshop.md`

## Files (all new, synthetic — no real person: names "… Mock …", e-mails `@example.com`)

`services/tests/fixtures/workflow_golden/files/`
- `hr07a-fptshop-mapping-synthetic.xlsx` — the FPT Shop mapping file (stored input `hdld_mapping`):
  - **Pháp nhân** (D-1): `Pháp nhân | Tên tổ chức | Hậu tố | Kiểu tên tài liệu | Khối level mặc định` —
    FPT SHOP / Công ty Cổ phần Bán lẻ KTS FPT / FRT / `ins_sohd` / Khối FO; VIỆT HÀN / Công ty Cổ phần
    Hữu nghị Việt Hàn / FRTVH / `ins_hoten_sohd` / Khối FO.
  - **Hợp đồng** (D-2): the 6 BU columns + `Thời hạn tháng` (số | TV | KXĐ), `Loại HĐ ghi trên HĐ`,
    `Thời hạn ghi trên HĐ`, `Chặn 2 HĐ` (Có/Không); the 11 BU rows (0020 has no agent template; appendix
    rows have no code and Ký hiệu `PLHD` — AD-11).
  - **Rule warning HĐ** (D-3): the 8 BU rows, BU spelling kept (`"0024, 0005,0006,0007"`,
    `Không được kí tiếp`, `Loại nào cũng được`).
  - **Chức danh** (D-4): the BU columns (PHAPNHAN, STT, …, Email người đóng dấu 2), a `Mẫu` row first,
    JD-MOCK-01 (Khối FO) / JD-MOCK-02 (Khối BO) for FPTSHOP and VIETHAN; signer birth dates in both
    `dd-MM-yyyy` and `dd/MM/yyyy`; Số ủy quyền empty for Việt Hàn.
- `hr07a-fptshop-mapping-missing-sheet.xlsx` (no sheet Pháp nhân).
- `hr07a-fptshop-contract-list-synthetic.xlsx` — 20 rows, 14 columns (AD-11): Mã NV, Tên NV, Pháp nhân,
  Mã loại HĐ mới, Mã mẫu, Mức lương HĐ + 8 appendix columns. Bold header.
- `hr07a-fptshop-contract-list-missing-column.xlsx` (no "Mức lương chức danh").
- 5 marked templates `hr07a-fptshop-{hdtv,hdld12t,hdld36t-kxd,pl-chuc-danh,pl-bo-nhiem}-marked-template.xlsx`
  — sheet `Import`, row 1 = the BU header strings of the brief, row 2 = `{{marker}}` = marker rule of the
  header (slug, numbered on repeats). Marker counts 36 / 33 / 35 / 31 / 38.
- Inside rows: the existing `tools/mcp_mock/fixtures/ict-hr-profile.json` default (T-4, NV-MOCK-0701…0725,
  `companyStartDate`) — not changed.

## Exit gate
The fixture loads through every intake step of the workflow: golden case `h07af_batch_two_entities`
succeeds on the fake engine (real upload bridge, real ops) — see stage 3.

## Observation (not fixed, pre-existing)
`csv_io.detect_excel_header_row` picks a DATA row as header when the contract list lacks one of the
first-row-dense columns (e.g. "Pháp nhân") — the run still stops loud ("thiếu cột bắt buộc …") but names
every column. The missing-column fixture drops "Mức lương chức danh" so the stop names exactly that column.
