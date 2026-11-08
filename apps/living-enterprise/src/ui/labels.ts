/** Shared display labels (vi/en) used by every panel — ONE source so states/kinds never drift. */
import { defineMessages, type Message } from "@/i18n";
import type { DepartmentId, WorkerKind, WorkerState, StepStatus } from "@/domain/types";
import type { View } from "@/engine/store";

export const STATE_LABEL: Record<WorkerState, Message> = defineMessages({
  IDLE: { vi: "Sẵn sàng", en: "Idle" },
  WORKING: { vi: "Đang làm việc", en: "Working" },
  COLLABORATING: { vi: "Đang phối hợp", en: "Collaborating" },
  WAITING_APPROVAL: { vi: "Chờ phê duyệt", en: "Waiting approval" },
  COMPLETED: { vi: "Hoàn thành", en: "Completed" },
  FAILED: { vi: "Lỗi", en: "Failed" },
  OFFLINE: { vi: "Ngoại tuyến", en: "Offline" },
});

/** Token suffix for status colours: text-status-<x>, bg-status-<x>-bg. */
export const STATE_TONE: Record<WorkerState, "ok" | "warn" | "err" | "info" | "idle" | "offline" | "ai"> = {
  IDLE: "idle", WORKING: "info", COLLABORATING: "info", WAITING_APPROVAL: "warn", COMPLETED: "ok", FAILED: "err", OFFLINE: "offline",
};

/**
 * Hex colours for the 3D renderer (CSS tokens are not reachable from three.js materials). No state shares a
 * hue with a kind (KINDS): collaborating is indigo, not the AI colour (humanDigital.test.ts checks the distance).
 */
export const STATE_HEX: Record<WorkerState, string> = {
  IDLE: "#94a3b8", WORKING: "#60a5fa", COLLABORATING: "#818cf8", WAITING_APPROVAL: "#fbbf24", COMPLETED: "#34d399", FAILED: "#fb7185", OFFLINE: "#475569",
};

export const KIND_LABEL: Record<WorkerKind, Message> = defineMessages({
  ai: { vi: "Nhân viên AI", en: "AI worker" },
  automation: { vi: "Nhân viên tự động hoá", en: "Automation worker" },
});

/** The kind colours for three.js: the same as styles.css --color-ai / --color-automation (one palette; humanDigital.test.ts). */
export const KIND_HEX: Record<WorkerKind, string> = { ai: "#5ce1f0", automation: "#e879f9" };

export const STEP_LABEL: Record<StepStatus, Message> = defineMessages({
  pending: { vi: "Chờ", en: "Pending" },
  running: { vi: "Đang chạy", en: "Running" },
  awaiting_approval: { vi: "Chờ duyệt", en: "Awaiting approval" },
  succeeded: { vi: "Xong", en: "Succeeded" },
  failed: { vi: "Lỗi", en: "Failed" },
});

export const DEPARTMENT_SHORT: Record<DepartmentId, Message> = defineMessages({
  executive: { vi: "Điều hành", en: "Executive" },
  it_ops: { vi: "Vận hành CNTT", en: "IT Ops" },
  finance: { vi: "Tài chính", en: "Finance" },
  hr: { vi: "Nhân sự", en: "HR" },
  legal: { vi: "Pháp chế", en: "Legal" },
  business_ops: { vi: "Vận hành chuỗi", en: "Store Ops" },
  fpt_shop: { vi: "FPT Shop", en: "FPT Shop" },
  pharmacy: { vi: "Nhà thuốc", en: "Pharmacies" },
  vaccination: { vi: "Tiêm chủng", en: "Vaccination" },
});

export const VIEW_LABEL: Record<View, Message> = defineMessages({
  office: { vi: "Văn phòng sống", en: "Living Office" },
  colleagues: { vi: "Đồng nghiệp", en: "Colleagues" },
  mission: { vi: "Điều hành nhiệm vụ", en: "Mission Control" },
  collaboration: { vi: "Phối hợp trực tiếp", en: "Live Collaboration" },
  performance: { vi: "Hiệu suất", en: "Performance" },
  economy: { vi: "Kinh tế nhân lực số", en: "Workforce Economy" },
  tokens: { vi: "Phân tích token", en: "Token Intelligence" },
  "time-travel": { vi: "Du hành thời gian", en: "Time Travel" },
  settings: { vi: "Cài đặt", en: "Settings" },
});

export const PRODUCT = defineMessages({
  context: { vi: "FPT Retail · TP. Hồ Chí Minh", en: "FPT Retail · Ho Chi Minh City" },
  title: { vi: "DIGITAL WORKFORCE — LIVING ENTERPRISE", en: "DIGITAL WORKFORCE — LIVING ENTERPRISE" },
  subtitle: { vi: "Gặp đồng nghiệp số của bạn. Xem họ làm việc. Đo giá trị họ tạo ra.", en: "Meet your digital colleagues. Watch them work. Measure their value." },
  tagline: { vi: "ĐỪNG CHỈ TRIỂN KHAI AI. HÃY XÂY DỰNG MỘT ĐỘI NGŨ NHÂN VIÊN SỐ.", en: "DON'T JUST DEPLOY AI. BUILD A DIGITAL WORKFORCE." },
});
