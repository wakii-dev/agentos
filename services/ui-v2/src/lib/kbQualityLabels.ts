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
import { fmtNumber } from "@/lib/format";
import { translatedTable } from "@/lib/kbI18n";
import { QLM } from "@/lib/kbQualityLabels.messages";
import { t } from "@/lib/i18n";

export type KbMetricCode = "M1" | "M2" | "M3" | "M3a" | "M4" | "M5" | "M6" | "M7" | "M8" | "M9";

export interface KbMetricInfo {
  name: string;
  /** Tử số / mẫu số bằng lời. */
  formula: string;
  /** "Ý nghĩa" — câu cho người không đọc công thức. */
  meaning: string;
}

export const METRIC_INFO: Record<KbMetricCode, KbMetricInfo> = {
  M1: translatedTable({ name: QLM.nameM1, formula: QLM.formulaM1, meaning: QLM.meaningM1 }),
  M2: translatedTable({ name: QLM.nameM2, formula: QLM.formulaM2, meaning: QLM.meaningM2 }),
  M3: translatedTable({ name: QLM.nameM3, formula: QLM.formulaM3, meaning: QLM.meaningM3 }),
  M3a: translatedTable({ name: QLM.nameM3a, formula: QLM.formulaM3a, meaning: QLM.meaningM3a }),
  M4: translatedTable({ name: QLM.nameM4, formula: QLM.formulaM4, meaning: QLM.meaningM4 }),
  M5: translatedTable({ name: QLM.nameM5, formula: QLM.formulaM5, meaning: QLM.meaningM5 }),
  M6: translatedTable({ name: QLM.nameM6, formula: QLM.formulaM6, meaning: QLM.meaningM6 }),
  M7: translatedTable({ name: QLM.nameM7, formula: QLM.formulaM7, meaning: QLM.meaningM7 }),
  M8: translatedTable({ name: QLM.nameM8, formula: QLM.formulaM8, meaning: QLM.meaningM8 }),
  M9: translatedTable({ name: QLM.nameM9, formula: QLM.formulaM9, meaning: QLM.meaningM9 }),
};

/** Nhãn của một mã chỉ số (cả `REASON_SHARE` của ngưỡng §11.3). */
export function metricLabel(code: string): string {
  if (code === "REASON_SHARE") return t(QLM.reasonShare);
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
  return `${fmtNumber(value * 100, { maximumFractionDigits: 1 })} %`;
}

export const PERIOD_LABELS: Record<KbQualityPeriod, string> = translatedTable({
  week: QLM.periodWeek,
  document: QLM.periodDocument,
});

export const BREACH_KIND_LABELS: Record<KbQualityBreach["kind"], string> = translatedTable({
  breach: QLM.breachBreach,
  not_configured: QLM.breachNotConfigured,
  not_supported: QLM.breachNotSupported,
});

export const SOURCE_KIND_LABELS: Record<"TEXT" | "OCR", string> = translatedTable({
  TEXT: QLM.sourceKindText,
  OCR: QLM.sourceKindOcr,
});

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
    get label() { return t(QLM.settingOcrSlaBusinessDays); }, get hint() { return t(QLM.settingHintOcrSlaBusinessDays); },
    kind: "int", min: 1, max: 30,
  },
  expiry_notice_days: {
    get label() { return t(QLM.settingExpiryNoticeDays); }, get hint() { return t(QLM.settingHintExpiryNoticeDays); },
    kind: "int", min: 0, max: 90,
  },
  daily_job_cron: {
    get label() { return t(QLM.settingDailyJobCron); }, get hint() { return t(QLM.settingHintDailyJobCron); },
    kind: "cron",
  },
  daily_job_timezone: {
    get label() { return t(QLM.settingDailyJobTimezone); }, get hint() { return t(QLM.settingHintDailyJobTimezone); },
    kind: "timezone",
  },
  ai_quality_recipients: {
    get label() { return t(QLM.settingAiQualityRecipients); }, get hint() { return t(QLM.settingHintAiQualityRecipients); },
    kind: "recipients", max: 50,
  },
  // v2 R-32 / R-27.
  faq_review_sla_business_days: {
    get label() { return t(QLM.settingFaqReviewSlaBusinessDays); }, get hint() { return t(QLM.settingHintFaqReviewSlaBusinessDays); },
    kind: "int", min: 1, max: 30,
  },
  role_label_author: {
    get label() { return t(QLM.settingRoleLabelAuthor); }, get hint() { return t(QLM.settingHintRoleLabelAuthor); },
    kind: "label", max: 60,
  },
  role_label_lead: {
    get label() { return t(QLM.settingRoleLabelLead); }, get hint() { return t(QLM.settingHintRoleLabelLead); },
    kind: "label", max: 60,
  },
};

export function settingLabel(key: string): string {
  return SETTING_INFO[key as KbLifecycleSettingKey]?.label ?? key;
}

// ── Phòng ban (R-37, OQ-15) ─────────────────────────────────────────────────────

/** Dòng không thuộc phòng ban nào (câu / lượt chưa phân loại) — mọi Cấp 1 / Cấp 2 đều thấy (OQ-15). */
/** Bản tiếng Việt gốc — để test so; giao diện dùng `departmentLabel()`. */
// eslint-disable-next-line no-restricted-syntax -- test-only Vietnamese reference (undefined in the prod build, never rendered)
export const NO_DEPARTMENT_LABEL = QLM.noDept.defaultMessage as string;

export const departmentLabel = (slug: string | null | undefined): string => slug || t(QLM.noDept);

/** Câu nói rõ phạm vi đang xem của một tab đọc (Quản trị = mọi phòng; vai khác = phòng mình). */
export function readScopeNote(isAdmin: boolean): string {
  return isAdmin
    ? t(QLM.scopeAll)
    : t(QLM.scopeOwn);
}

/** OQ-16: phòng ban bị loại khỏi tổng mặc định của Dashboard AI (server gửi `excluded_departments`). */
export function excludedDepartmentsNote(excluded: string[] | undefined, isAdmin: boolean): string {
  if (!excluded?.length) return "";
  const list = excluded.join(", ");
  return isAdmin
    ? t(QLM.excludedAdmin, { list })
    : t(QLM.excluded, { list });
}

// ── Đánh giá — cột "Nguồn trả lời" (R-39) ───────────────────────────────────────

/** Chữ phía trên mã của ô "Nguồn trả lời" (theo mockup v2). */
export const ANSWER_SOURCE_CAPTIONS: Record<KbFeedbackSourceKind, string> = translatedTable({
  faq: QLM.answerSourceFaq,
  document: QLM.answerSourceDocument,
  none: QLM.answerSourceNone,
});

export const answerSourceCaption = (kind: string | null | undefined): string =>
  (kind ? ANSWER_SOURCE_CAPTIONS[kind as KbFeedbackSourceKind] ?? kind : ANSWER_SOURCE_CAPTIONS.none);

// ── Cấu hình — sub-tab (R-48 thứ tự, R-26/R-27/R-32) ────────────────────────────

/** Id sub-tab Cấu hình (Kill switch là sub-tab riêng của `kbChatSwitchLabels`). */
export type ConfigSectionId =
  | "categories" | "scopes" | "approval-chain" | "cancel-reasons" | "thresholds" | "sla-schedule";

export const CONFIG_SECTION_LABELS: Record<ConfigSectionId, string> = translatedTable({
  categories: QLM.sectionCategories,
  scopes: QLM.sectionScopes,
  "approval-chain": QLM.sectionApprovalChain,
  "cancel-reasons": QLM.sectionCancelReasons,
  thresholds: QLM.sectionThresholds,
  "sla-schedule": QLM.sectionSlaSchedule,
});

/** Ghi chú "chỉ đọc" cho vai không có `kb.config` (mockup `roLock`). */
/** Bản tiếng Việt gốc — để test so; giao diện dùng `configReadOnlyText()`. */
// eslint-disable-next-line no-restricted-syntax -- test-only Vietnamese reference (undefined in the prod build, never rendered)
export const CONFIG_READ_ONLY_TEXT = QLM.readOnly.defaultMessage as string;
export const configReadOnlyText = (): string => t(QLM.readOnly);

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
  {
    get level() { return t(QLM.level1); }, stageKey: "author-review", role: "kb.author", key: "role_label_author",
    get fallback() { return t(QLM.author); },
  },
  {
    get level() { return t(QLM.level2); }, stageKey: "lead-review", role: "kb.lead", key: "role_label_lead",
    get fallback() { return t(QLM.lead); },
  },
];

/** Giới hạn độ dài nhãn vai (khớp `SETTING_INFO.role_label_*.max`, server kiểm lại). */
export const ROLE_LABEL_MAX = 60;
