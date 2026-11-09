/** Shared display labels (vi/en) used by every panel — ONE source so states/kinds never drift. */
import { t, defineMessages, type Message } from "@/i18n";
import { MODEL_PRICING } from "@/domain/pricing";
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
  // Live Mode: the platform's roster does not say whether a worker uses a language model, so nothing is claimed.
  unknown: { vi: "Nhân viên số · chưa rõ loại", en: "Digital worker · kind not known" },
});

/** The chip tone of each kind; a kind not known is neutral. */
export const KIND_TONE: Record<WorkerKind, "ai" | "automation" | "neutral"> = { ai: "ai", automation: "automation", unknown: "neutral" };

/** A Live worker whose org unit maps to none of our departments (`Worker.department` null). */
export const DEPARTMENT_UNKNOWN: Message = { vi: "Chưa rõ khối", en: "Department not known" };

/**
 * The kind colours for three.js: the same as styles.css --color-ai / --color-automation (one palette; kindPalette.test.ts).
 * A kind not known (Live) takes the neutral "no data" grey, --color-xray-na, never one of the two kinds' colours.
 */
export const KIND_HEX: Record<WorkerKind, string> = { ai: "#5ce1f0", automation: "#e879f9", unknown: "#4b5568" };

/**
 * A digital worker's LEDs (owner design sheet 2026-11-08): their colour is the status, and only the status (never the
 * kind). Green online and ready, blue processing, yellow waiting for approval, red error or blocked, purple updating its
 * capabilities, dim white resting. Clear hues for a light seen across the floor (the panels' status tokens are softer
 * tints: as an LED their green read as cyan and their red as pink). `updating` is defined for the design but no
 * WorkerState maps to it: the data has no such state, so it is never shown.
 */
export type LedStatus = "online" | "processing" | "approval" | "error" | "updating" | "resting";
export const LED_HEX: Record<LedStatus, string> = {
  online: "#22d65e", processing: "#3b8cff", approval: "#ffc21a", error: "#ff3b3b", updating: "#a970ff", resting: "#e6ebf2",
};
/** Each state's LED status and colour: total over WorkerState (labels.test.ts). */
export const LED_STATE_HEX: Record<WorkerState, { status: LedStatus; hex: string }> = {
  IDLE: { status: "online", hex: LED_HEX.online },
  COMPLETED: { status: "online", hex: LED_HEX.online },
  WORKING: { status: "processing", hex: LED_HEX.processing },
  COLLABORATING: { status: "processing", hex: LED_HEX.processing },
  WAITING_APPROVAL: { status: "approval", hex: LED_HEX.approval },
  FAILED: { status: "error", hex: LED_HEX.error },
  OFFLINE: { status: "resting", hex: LED_HEX.resting },
};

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

const MODEL_KIND = defineMessages({
  "self-hosted": { vi: "Mô hình AI nội bộ", en: "In-house AI model" },
  api: { vi: "Mô hình AI bên ngoài", en: "External AI model" },
  unknown: { vi: "Mô hình AI", en: "AI model" },
});

/**
 * What a reader is told a model is: where it runs, never its product, size or the machines under it (review r3-2: "Gemma 4 26B (H100
 * nội bộ)" in a panel for executives). The product names stay in domain/pricing.ts, for the rates.
 */
export function modelLabel(model: string): string {
  return t(MODEL_KIND[MODEL_PRICING[model]?.kind ?? "unknown"]);
}
