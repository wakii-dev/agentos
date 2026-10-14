// Mock data shared across the prototype.
// UI Parity Pass-1 Phase E (2026-05-21): DEPARTMENTS/TEMPLATES aligned with
// runtime — added `longchau` + `bank` to match registered domains; replaced
// `soon: true` placeholders. TEMPLATES carry a `version` badge per
// `services/ui/src/pages-next/Templates.tsx` TemplateCard rendering.

export const DEPARTMENTS = [
  { key: "all",         label: "Tất cả",          count: 5 },
  { key: "finance",     label: "Tài chính",       count: 1, icon: "💰" },
  { key: "hr",          label: "Nhân sự",         count: 1, icon: "👥" },
  { key: "procurement", label: "Mua hàng",        count: 1, icon: "📦" },
  { key: "longchau",    label: "Long Châu",       count: 1, icon: "💊" },
  { key: "bank",        label: "Ngân hàng",       count: 1, icon: "🏦" },
];

export const TEMPLATES = [
  {
    id: "finance.tax_reconciliation.v2",
    version: "2.0.0",
    dept: "finance",
    icon: "🧾",
    name: "Đối soát thuế CQT vs BI",
    desc: "Đối soát hoá đơn điện tử lên CQT với báo cáo BI hàng tháng, sinh 3 báo cáo lệch/lỗi.",
    runsThisMonth: 47,
    avgDuration: "3 phút",
    owner: "Phòng Kế toán",
    inputs: 4, steps: 11,
  },
  {
    id: "hr.payroll_delta.v1",
    version: "1.0.0",
    dept: "hr",
    icon: "💼",
    name: "Đối soát biến động lương",
    desc: "So sánh bảng lương kỳ này với kỳ trước, phát hiện thay đổi bất thường (±10%) và nhân viên mới/nghỉ.",
    runsThisMonth: 12,
    avgDuration: "2 phút",
    owner: "Phòng Nhân sự",
    inputs: 2, steps: 5,
  },
  {
    id: "procurement.po_invoice.v1",
    version: "1.0.0",
    dept: "procurement",
    icon: "🧾",
    name: "Đối soát PO vs hoá đơn NCC",
    desc: "Khớp purchase order với hoá đơn nhà cung cấp, phát hiện chênh lệch số lượng/đơn giá và hoá đơn chưa có PO.",
    runsThisMonth: 23,
    avgDuration: "4 phút",
    owner: "Phòng Mua hàng",
    inputs: 3, steps: 7,
  },
  {
    id: "longchau.af_reconciliation.v1",
    version: "1.0.0",
    dept: "longchau",
    icon: "💊",
    name: "Đối soát Anh-Phá Long Châu",
    desc: "Khớp lệnh mua-bán giữa hệ thống POS Long Châu và sổ kế toán trung tâm, phát hiện gap kỳ T.",
    runsThisMonth: 18,
    avgDuration: "5 phút",
    owner: "Phòng Kế toán Long Châu",
    inputs: 3, steps: 8,
  },
  {
    id: "bank.reconciliation.v1",
    version: "1.0.0",
    dept: "bank",
    icon: "🏦",
    name: "Đối soát sao kê ngân hàng",
    desc: "Đối khớp sao kê ngân hàng với phiếu chi/thu nội bộ, phát hiện khoản chưa khớp và phí lạ.",
    runsThisMonth: 9,
    avgDuration: "4 phút",
    owner: "Phòng Tài chính",
    inputs: 2, steps: 6,
  },
];

export const RECENT_RUNS = [
  { id: "r_82b5307695c54164", template: "Đối soát thuế CQT vs BI", dept: "finance",
    status: "ok", startedAt: "Hôm nay 09:12", duration: "3m 04s", initiator: "Trần Thu Hà" },
  { id: "r_06dcc790d9684285", template: "Đối soát biến động lương", dept: "hr",
    status: "warn", startedAt: "Hôm nay 08:30", duration: "1m 48s", initiator: "Lê Minh", note: "Chờ duyệt" },
  { id: "r_5b2c1947e9a14ff0", template: "Đối soát PO vs hoá đơn NCC", dept: "procurement",
    status: "run", startedAt: "Hôm nay 08:14", duration: "đang chạy 1m 22s", initiator: "Phạm Đăng Khôi" },
  { id: "r_e91a7c2dab3f4521", template: "Đối soát thuế CQT vs BI", dept: "finance",
    status: "err", startedAt: "Hôm qua 17:40", duration: "0m 32s", initiator: "Trần Thu Hà", note: "Thiếu file BI" },
  { id: "r_3d8e0fbc15b04d3a", template: "Đối soát thuế CQT vs BI", dept: "finance",
    status: "ok", startedAt: "Hôm qua 14:05", duration: "2m 58s", initiator: "Trần Thu Hà" },
];

export const APPROVALS = [
  {
    id: "appr_ff50e7f5dd9349d9",
    runId: "r_06dcc790d9684285",
    title: "Duyệt gửi lại 27 hoá đơn lỗi lên CQT",
    template: "Đối soát thuế CQT vs BI",
    dept: "finance",
    risk: "high",
    age: "2 giờ trước",
    submittedBy: "Trần Thu Hà · Kế toán",
    deadline: "Trong hôm nay",
    summary: "Hệ thống đã phát hiện 27 hoá đơn bị lỗi MST và muốn gửi lại lên cổng CQT để cập nhật.",
    why: "Hành động gửi lại lên cổng CQT là không thể hoàn tác. Cần lãnh đạo phê duyệt.",
    diff: [
      { label: "Số lượng hoá đơn", before: "0", after: "27" },
      { label: "Tổng giá trị (VND)", before: "—", after: "1.245.387.000" },
      { label: "Trạng thái CQT", before: "lỗi MST", after: "đã sửa MST + gửi lại" },
      { label: "Trường thay đổi", before: "—", after: "mst_nguoi_mua (27 dòng)" },
    ],
    artifacts: [
      { name: "DS_HD_Lech.xlsx", size: "184 KB" },
      { name: "HD_CQT_Loi.xlsx", size: "92 KB" },
      { name: "Bản đồ cột (snapshot)", size: "4 KB" },
    ],
    pastDecisions: [
      { when: "12/05/2026", count: 19, by: "Nguyễn V.A. (Trưởng phòng)", outcome: "approved" },
      { when: "05/05/2026", count: 31, by: "Nguyễn V.A.", outcome: "approved" },
      { when: "28/04/2026", count: 8, by: "Trần T.B. (PTP)", outcome: "rejected", note: "Sai chi nhánh" },
    ],
  },
  {
    id: "appr_b8d0ad65ef6f4610",
    runId: "r_06dcc790d9684285",
    title: "Duyệt điều chỉnh lương 3 nhân viên (+12% bất thường)",
    template: "Đối soát biến động lương",
    dept: "hr",
    risk: "med",
    age: "30 phút trước",
    submittedBy: "Lê Minh · HR Specialist",
    deadline: "T7 17:00",
    summary: "3 nhân viên có mức tăng lương > 10% so với kỳ trước. Cần xác nhận có đúng quyết định bổ nhiệm/tăng lương đã được phê duyệt không.",
    why: "Thay đổi lương > 10% phải có lãnh đạo nhân sự phê duyệt theo quy chế #HR-2025-04.",
    diff: [
      { label: "NV: Nguyễn T. C.", before: "18.500.000", after: "21.000.000 (+13.5%)" },
      { label: "NV: Trần V. D.",   before: "15.200.000", after: "17.100.000 (+12.5%)" },
      { label: "NV: Lê T. E.",     before: "22.000.000", after: "25.000.000 (+13.6%)" },
    ],
    artifacts: [
      { name: "BienDong_Luong_05_2026.xlsx", size: "76 KB" },
    ],
    pastDecisions: [
      { when: "12/04/2026", count: 2, by: "Phạm L. (Giám đốc NS)", outcome: "approved" },
      { when: "08/03/2026", count: 5, by: "Phạm L.", outcome: "approved" },
    ],
  },
  {
    id: "appr_a1b2c3d4e5f6g7h8",
    runId: "r_5b2c1947e9a14ff0",
    title: "Duyệt thanh toán 4 PO vượt ngân sách quý",
    template: "Đối soát PO vs hoá đơn NCC",
    dept: "procurement",
    risk: "med",
    age: "45 phút trước",
    submittedBy: "Phạm Đăng Khôi · Procurement",
    deadline: "T6 12:00",
    summary: "4 hoá đơn NCC vượt giá trị PO gốc 5–8%. Cần xác nhận trước khi thanh toán.",
    why: "Chênh lệch giữa PO và hoá đơn > 3% phải có trưởng phòng phê duyệt.",
    diff: [
      { label: "PO-2026-0412", before: "85.000.000", after: "89.250.000 (+5.0%)" },
      { label: "PO-2026-0418", before: "120.000.000", after: "128.400.000 (+7.0%)" },
      { label: "PO-2026-0421", before: "45.500.000", after: "49.140.000 (+8.0%)" },
      { label: "PO-2026-0425", before: "67.800.000", after: "71.529.000 (+5.5%)" },
    ],
    artifacts: [
      { name: "PO_vs_Invoice_T05.xlsx", size: "248 KB" },
    ],
    pastDecisions: [
      { when: "30/04/2026", count: 2, by: "Vũ T. F. (Trưởng PMH)", outcome: "approved" },
    ],
  },
];

// UI Parity Pass-1 Phase E (D-Audit-context / D-Prototype-update):
// each session now carries a `targetUrl` so the prototype can render the
// portal hostname as a clickable ↗ link, matching the runtime SessionTile.
export const SESSIONS = [
  { key: "sess_cqt_hni_2026_05", name: "CQT Hà Nội kỳ T05", system: "CQT Portal", entity: "HNI",
    status: "captured", capturedAt: "13/05 09:14", expiresIn: 5, holder: "Trần Thu Hà",
    targetUrl: "https://hoadondientu.gdt.gov.vn" },
  { key: "sess_cqt_hcm_2026_05", name: "CQT Hồ Chí Minh kỳ T05", system: "CQT Portal", entity: "HCM",
    status: "captured", capturedAt: "13/05 09:32", expiresIn: 1, holder: "Trần Thu Hà",
    targetUrl: "https://hoadondientu.gdt.gov.vn" },
  { key: "sess_cqt_dag_2026_05", name: "CQT Đà Nẵng kỳ T05", system: "CQT Portal", entity: "DAG",
    status: "expired", capturedAt: "06/05 10:01", expiresIn: -1, holder: "Trần Thu Hà",
    targetUrl: "https://hoadondientu.gdt.gov.vn" },
  { key: "sess_bi_2026_05",      name: "BI Report kỳ T05", system: "BI Internal", entity: null,
    status: "captured", capturedAt: "13/05 10:00", expiresIn: 22, holder: "Trần Thu Hà",
    targetUrl: "https://bi.fptshop.com.vn" },
  { key: "sess_einv_2026_05",    name: "E-Invoice Portal", system: "E-Invoice", entity: null,
    status: "captured", capturedAt: "10/05 14:20", expiresIn: 8, holder: "Trần Thu Hà",
    targetUrl: "https://einvoice-app.frt.vn" },
];

// Detected columns for the column-mapper demo (Finance reconciliation).
export const MAPPING_DEMO = {
  targets: [
    { key: "ngay_lap",          label: "Ngày lập hoá đơn",  required: true },
    { key: "ma_hd",             label: "Mã hoá đơn",        required: true },
    { key: "mst_nguoi_mua",     label: "MST người mua",     required: true },
    { key: "ten_nguoi_mua",     label: "Tên người mua",     required: false },
    { key: "thanh_tien",        label: "Thành tiền",        required: true },
    { key: "thue_suat",         label: "Thuế suất",         required: false },
    { key: "tien_thue",         label: "Tiền thuế",         required: true },
    { key: "ghi_chu",           label: "Ghi chú",           required: false },
  ],
  sources: [
    "Ngay_HD", "So_HD", "MaSoThue_NM", "Ten_KhachHang", "Thanh_Tien_VND",
    "Thue_Suat_%", "Thue_VND", "Ghi_Chu", "ID_HD", "Trang_Thai",
  ],
  // AI-suggested mapping with confidence.
  suggestions: {
    "ngay_lap":       { src: "Ngay_HD",        conf: 0.96 },
    "ma_hd":          { src: "So_HD",          conf: 0.91 },
    "mst_nguoi_mua":  { src: "MaSoThue_NM",    conf: 0.98 },
    "ten_nguoi_mua":  { src: "Ten_KhachHang",  conf: 0.88 },
    "thanh_tien":     { src: "Thanh_Tien_VND", conf: 0.94 },
    "thue_suat":      { src: "Thue_Suat_%",    conf: 0.84 },
    "tien_thue":      { src: "Thue_VND",       conf: 0.92 },
    "ghi_chu":        { src: "Ghi_Chu",        conf: 0.71 },
  },
};
