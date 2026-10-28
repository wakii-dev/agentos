/**
 * Nhãn tiếng Việt cho **Chỉ số AI sinh FAQ** (M1–M9), **Cấu hình vòng đời** và các tab
 * đọc v2 — phòng ban, nguồn trả lời, sub-tab Cấu hình (spec kb-doc-faq-lifecycle R-19, R-20,
 * D-7, D-11; v2 R-26, R-27, R-32, R-37, R-39, OQ-15, OQ-16).
 *
 * Tên + "ý nghĩa" lấy từ tài liệu nghiệp vụ `docs/requirements/Workflow-VanBan-FAQ_final.html`
 * §11.2 (cột "Ý nghĩa"); công thức là cách server tính (handoff stage-3-G). Màn chỉ HIỂN
 * THỊ số server trả — không tính lại ở FE (tái lập được, một nguồn: D-11).
 */
import type { KbFeedbackSourceKind } from "@/lib/kbFeedbackTypes";
import type {
  KbLifecycleSettingKey, KbQualityBreach, KbQualityPeriod, KbRatio,
} from "@/lib/kbLifecycleTypes";

export type KbMetricCode = "M1" | "M2" | "M3" | "M3a" | "M4" | "M5" | "M6" | "M7" | "M8" | "M9";

export interface KbMetricInfo {
  name: string;
  /** Tử số / mẫu số bằng lời. */
  formula: string;
  /** "Ý nghĩa" — câu cho người không đọc công thức. */
  meaning: string;
}

export const METRIC_INFO: Record<KbMetricCode, KbMetricInfo> = {
  M1: {
    name: "Tỷ lệ huỷ tổng",
    formula: "FAQ Huỷ / FAQ đã có quyết định",
    meaning: "Chất lượng AI tổng thể.",
  },
  M2: {
    name: "Tỷ lệ Cấp 1 huỷ",
    formula: "FAQ Cấp 1 huỷ / FAQ Cấp 1 đã ra quyết định",
    meaning: "Chất lượng bản AI sinh, qua mắt người duyệt đầu.",
  },
  M3: {
    name: "Tỷ lệ Cấp 2 huỷ ở bước 2",
    formula: "FAQ Cấp 2 huỷ ở bước 2 / FAQ Cấp 2 đã ra quyết định ở bước 2",
    meaning: "Lỗi AI lọt qua Cấp 1.",
  },
  M3a: {
    name: "M3 tách theo đã sửa trước khi huỷ",
    formula: "M3 chia 2 nhóm: nguyên bản AI / đã bị sửa",
    meaning: "Phân biệt lỗi AI với lỗi do người sửa.",
  },
  M4: {
    name: "Tỷ lệ Cấp 2 huỷ ở bước 1",
    formula: "FAQ Cấp 2 huỷ khi còn Mở / FAQ Cấp 2 đã ra quyết định khi còn Mở",
    meaning: "Chất lượng AI khi Cấp 2 duyệt trực tiếp ở Mở.",
  },
  M5: {
    name: "Tỷ lệ duyệt nguyên bản",
    formula: "FAQ Đã duyệt không sửa lần nào trước lần duyệt đầu / FAQ đã có quyết định",
    meaning: "Mức AI dùng được ngay, không cần người can thiệp.",
  },
  M6: {
    name: "Tỷ lệ sửa",
    formula: "FAQ Đã duyệt có ≥ 1 lần sửa trước lần duyệt đầu / FAQ Đã duyệt",
    meaning: "AI sinh đúng ý nhưng chưa đạt chất lượng.",
  },
  M7: {
    name: "Phân bổ lý do huỷ",
    formula: "Số FAQ Huỷ theo từng mã lý do / tổng FAQ Huỷ do AI sinh",
    meaning: "Xác định điểm cần sửa trong luồng AI.",
  },
  M8: {
    name: "Tỷ lệ huỷ theo văn bản",
    formula: "FAQ Huỷ / FAQ đã có quyết định, tính riêng từng văn bản",
    meaning: "Phát hiện văn bản AI xử lý kém.",
  },
  M9: {
    name: "Tỷ lệ bổ sung thủ công",
    formula: "FAQ thêm lẻ Đã duyệt / tổng FAQ Đã duyệt",
    meaning: "Cao nghĩa là AI bỏ sót nhiều nội dung người dùng cần hỏi.",
  },
};

/** Nhãn của một mã chỉ số (cả `REASON_SHARE` của ngưỡng §11.3). */
export function metricLabel(code: string): string {
  if (code === "REASON_SHARE") return "Lý do tập trung (một mã chiếm tỷ lệ huỷ)";
  const info = METRIC_INFO[code as KbMetricCode];
  return info ? `${code} — ${info.name}` : code;
}

/** `value` null (mẫu số 0) ⇒ "—", KHÔNG BAO GIỜ "0 %". */
export function formatRatio(r: Pick<KbRatio, "value"> | null | undefined): string {
  if (!r || r.value === null || r.value === undefined) return "—";
  return formatShare(r.value);
}

/** 0..1 ⇒ "12,5 %" (vi-VN). */
export function formatShare(value: number): string {
  return `${(value * 100).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} %`;
}

export const PERIOD_LABELS: Record<KbQualityPeriod, string> = {
  week: "Theo tuần (hệ thống)",
  document: "Theo văn bản",
};

export const BREACH_KIND_LABELS: Record<KbQualityBreach["kind"], string> = {
  breach: "Vượt ngưỡng",
  not_configured: "Chưa cấu hình ngưỡng",
  not_supported: "Không áp dụng",
};

export const SOURCE_KIND_LABELS: Record<"TEXT" | "OCR", string> = {
  TEXT: "Văn bản chữ (TEXT)",
  OCR: "Văn bản quét (OCR)",
};

export interface KbSettingInfo {
  label: string;
  hint: string;
  /** `label` (v2 R-27) — chuỗi tự do, không rỗng, ≤ `max` ký tự (server kiểm lại). */
  kind: "int" | "cron" | "timezone" | "recipients" | "label";
  min?: number;
  max?: number;
}

/** Biên kiểm khớp server (handoff stage-3-H): sai vẫn bị server từ chối (422). */
export const SETTING_INFO: Record<KbLifecycleSettingKey, KbSettingInfo> = {
  ocr_sla_business_days: {
    label: "SLA duyệt OCR (ngày làm việc)", hint: "Từ 1 đến 30 ngày.", kind: "int", min: 1, max: 30,
  },
  expiry_notice_days: {
    label: "Nhắc trước khi hết hiệu lực (ngày)", hint: "Từ 0 đến 90 ngày.", kind: "int", min: 0, max: 90,
  },
  daily_job_cron: {
    label: "Giờ chạy job ngày (cron 5 trường)", hint: "Ví dụ: 5 0 * * * (00:05 mỗi ngày).", kind: "cron",
  },
  daily_job_timezone: {
    label: "Múi giờ job ngày", hint: "Tên múi giờ IANA, ví dụ Asia/Ho_Chi_Minh.", kind: "timezone",
  },
  ai_quality_recipients: {
    label: "Người nhận cảnh báo chất lượng AI",
    hint: "Tên đăng nhập (SSO) của người nhận khi chỉ số AI vượt ngưỡng; tối đa 50 người. Để trống = chỉ báo trên Portal.",
    kind: "recipients", max: 50,
  },
  // v2 R-32 / R-27.
  faq_review_sla_business_days: {
    label: "SLA duyệt FAQ (ngày làm việc)",
    hint: "Từ 1 đến 30 ngày — quá hạn thì nhắc người duyệt và hiện cảnh báo.",
    kind: "int", min: 1, max: 30,
  },
  role_label_author: {
    label: "Tên hiển thị Cấp 1",
    hint: "Ví dụ “Nhân viên soạn”; đặt riêng theo phòng ban được. Không để trống, tối đa 60 ký tự.",
    kind: "label", max: 60,
  },
  role_label_lead: {
    label: "Tên hiển thị Cấp 2",
    hint: "Ví dụ “Trưởng bộ phận”; đặt riêng theo phòng ban được. Không để trống, tối đa 60 ký tự.",
    kind: "label", max: 60,
  },
};

export function settingLabel(key: string): string {
  return SETTING_INFO[key as KbLifecycleSettingKey]?.label ?? key;
}

// ── Phòng ban (R-37, OQ-15) ─────────────────────────────────────────────────────

/** Dòng không thuộc phòng ban nào (câu / lượt chưa phân loại) — mọi Cấp 1 / Cấp 2 đều thấy (OQ-15). */
export const NO_DEPARTMENT_LABEL = "Chưa phân loại";

export const departmentLabel = (slug: string | null | undefined): string => slug || NO_DEPARTMENT_LABEL;

/** Câu nói rõ phạm vi đang xem của một tab đọc (Quản trị = mọi phòng; vai khác = phòng mình). */
export function readScopeNote(isAdmin: boolean): string {
  return isAdmin
    ? "mọi phòng ban"
    : "thuộc danh mục phòng ban của anh chị + mục chưa phân loại";
}

/** OQ-16: phòng ban bị loại khỏi tổng mặc định của Dashboard AI (server gửi `excluded_departments`). */
export function excludedDepartmentsNote(excluded: string[] | undefined, isAdmin: boolean): string {
  if (!excluded?.length) return "";
  const list = excluded.join(", ");
  return isAdmin
    ? `Tổng mặc định không tính phòng ban ${list} (dữ liệu đo). Chọn riêng trong bộ lọc Phòng ban nếu cần xem.`
    : `Tổng không tính phòng ban ${list} (dữ liệu đo).`;
}

// ── Đánh giá — cột "Nguồn trả lời" (R-39) ───────────────────────────────────────

/** Chữ phía trên mã của ô "Nguồn trả lời" (theo mockup v2). */
export const ANSWER_SOURCE_CAPTIONS: Record<KbFeedbackSourceKind, string> = {
  faq: "FAQ",
  document: "Tìm trong văn bản",
  none: "Không có căn cứ",
};

export const answerSourceCaption = (kind: string | null | undefined): string =>
  (kind ? ANSWER_SOURCE_CAPTIONS[kind as KbFeedbackSourceKind] ?? kind : ANSWER_SOURCE_CAPTIONS.none);

// ── Cấu hình — sub-tab (R-48 thứ tự, R-26/R-27/R-32) ────────────────────────────

/** Id sub-tab Cấu hình (Kill switch là sub-tab riêng của `kbChatSwitchLabels`). */
export type ConfigSectionId =
  | "categories" | "scopes" | "approval-chain" | "cancel-reasons" | "thresholds" | "sla-schedule";

export const CONFIG_SECTION_LABELS: Record<ConfigSectionId, string> = {
  categories: "Danh mục",
  scopes: "Phạm vi",
  "approval-chain": "Chuỗi duyệt",
  "cancel-reasons": "Mã lý do huỷ",
  thresholds: "Ngưỡng cảnh báo AI",
  "sla-schedule": "SLA & lịch job",
};

/** Ghi chú "chỉ đọc" cho vai không có `kb.config` (mockup `roLock`). */
export const CONFIG_READ_ONLY_TEXT = "Chỉ xem — chỉ Quản trị (quyền kb.config) chỉnh cấu hình. Anh chị đang xem ở chế độ chỉ đọc.";

/** Khoá nhãn vai — sửa ở sub-tab Chuỗi duyệt, không ở SLA & lịch job (R-27). */
export const ROLE_LABEL_KEYS = ["role_label_author", "role_label_lead"] as const satisfies readonly KbLifecycleSettingKey[];
export type RoleLabelKey = (typeof ROLE_LABEL_KEYS)[number];

export const isRoleLabelKey = (key: string): key is RoleLabelKey =>
  (ROLE_LABEL_KEYS as readonly string[]).includes(key);

export interface FixedChainStep {
  level: string;
  stageKey: string;
  role: string;
  key: RoleLabelKey;
  fallback: string;
}

/** Hai bước cố định của chuỗi duyệt (R-27): cấp, mã bước, vai SSO, khoá nhãn, nhãn mặc định. */
export const FIXED_CHAIN: readonly FixedChainStep[] = [
  { level: "Cấp 1", stageKey: "author-review", role: "kb.author", key: "role_label_author", fallback: "Nhân viên soạn" },
  { level: "Cấp 2", stageKey: "lead-review", role: "kb.lead", key: "role_label_lead", fallback: "Trưởng bộ phận" },
];

/** Giới hạn độ dài nhãn vai (khớp `SETTING_INFO.role_label_*.max`, server kiểm lại). */
export const ROLE_LABEL_MAX = 60;
