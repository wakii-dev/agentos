/** Settings → "Bảng giả định" copy (spec R-32; vi source, en overlay). The "theo giả định" tag is ui/common/provenanceLabels.ts. */
import { defineMessages } from "@/i18n";

export const ASSUME = defineMessages({
  title: { vi: "Bảng giả định", en: "Assumption table" },
  intro: {
    vi: "Nền tảng không có bốn số này nên chế độ Trực tiếp hiện N/A. Nhập ở đây để dùng; mọi số suy ra từ bảng mang nhãn \"theo giả định\", không bao giờ là số đo được.",
    en: "The platform does not have these four numbers, so Live Mode shows N/A. Enter them here to use them; every number derived from the table is tagged \"assumed\", never shown as measured.",
  },
  localOnly: { vi: "Bảng chỉ lưu trên trình duyệt này và không được gửi đi đâu.", en: "The table is kept in this browser only and is never sent anywhere." },
  demoNote: { vi: "Demo dùng số kịch bản; bảng này chỉ áp cho chế độ Trực tiếp.", en: "Demo uses scripted numbers; this table applies to Live Mode only." },
  corrupt: { vi: "Bảng đã lưu bị hỏng nên đã bỏ; mọi ô hiện N/A. Lưu bản mới để dùng lại.", en: "The saved table was unreadable and was dropped; every cell shows N/A. Save a new version to use it again." },
  none: { vi: "Chưa có bản nào: mọi ô là N/A.", en: "No version yet: every cell is N/A." },
  edit: { vi: "Nhập bảng", en: "Edit the table" },
  colDept: { vi: "Khối", en: "Department" },
  colSla: { vi: "Mục tiêu SLA (giờ VN)", en: "SLA target (Vietnam time)" },
  colDelay: { vi: "Đơn giá trễ (USD/giờ)", en: "Delay rate (USD/hour)" },
  colTeam: { vi: "Chi phí khối (USD/tháng)", en: "Department cost (USD/month)" },
  setup: { vi: "Chi phí ban đầu một nhân viên số (USD)", en: "Setup cost of one digital worker (USD)" },
  role: { vi: "Người nhập (chức danh)", en: "Entered by (job title)" },
  rolePlaceholder: { vi: "Ví dụ: Giám đốc tài chính", en: "e.g. Finance director" },
  cell: { vi: "{column} · {department}", en: "{column} · {department}" },
  moneyHint: { vi: "Số USD, dấu chấm cho phần lẻ, tối đa 2 chữ số lẻ (ví dụ 42.5). Ô trống là N/A.", en: "USD amount, a dot for decimals, at most 2 decimals (e.g. 42.5). An empty cell is N/A." },
  invalid: { vi: "{count} ô chưa đúng", en: "{count} cells to fix" },
  roleRequired: { vi: "Cần chức danh người nhập", en: "The job title of the person entering is required" },
  save: { vi: "Lưu bản mới", en: "Save new version" },
  saved: { vi: "Đã lưu bản {version}", en: "Saved version {version}" },
  history: { vi: "Các bản đã lưu", en: "Saved versions" },
  version: { vi: "Bản {version} · {date} · {role}", en: "Version {version} · {date} · {role}" },
  inUse: { vi: "Đang dùng", en: "In use" },
  use: { vi: "Dùng bản này", en: "Use this version" },
  useAria: { vi: "Dùng bản {version}", en: "Use version {version}" },
  sessionOnly: { vi: "Chọn bản cũ chỉ có hiệu lực trong phiên này; tải lại trang dùng bản mới nhất.", en: "Picking an older version lasts for this visit; a reload uses the newest." },
});
