/**
 * Dải tab của màn "Quản trị kho văn bản" (spec kb-doc-faq-lifecycle v2 R-48, R-36, T-24).
 *
 * Thứ tự R-48: Văn bản · FAQ · Đánh giá · Dashboard AI · Từ điển · Câu chưa trả lời được ·
 * Bảng bị giữ · Nhật ký cổng · Cấu hình. Id là slug tiếng Anh kebab-case đi trên `?tab=`
 * (rules §13.1); R-36 chốt `ai-dashboard` và `config`. Id cũ của tab giữ nguyên (khoá badge
 * `/kb/worklist/counts` ở `services/api/_kb_worklist_db.py::_TAB_SIGNALS` trùng id).
 *
 * Slug cũ (trước v2) KHÔNG chết: `LEGACY_TAB_REDIRECTS` đưa chúng về tab mới (+ sub-tab Cấu
 * hình nếu có) — trang thay URL tại chỗ, liên kết cũ vẫn tới đúng nơi. Đây là DỮ LIỆU, không
 * phải chuỗi `if` theo tên tab.
 */
import type { ConfigSectionId } from "@/lib/kbQualityLabels";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  documents: { id: "kb.admin-tabs.documents", defaultMessage: "Văn bản", description: "Tên tab quản trị kho văn bản" },
  faq: { id: "kb.admin-tabs.faq", defaultMessage: "FAQ", description: "Tên tab quản trị kho văn bản" },
  feedback: { id: "kb.admin-tabs.feedback", defaultMessage: "Đánh giá", description: "Tên tab quản trị kho văn bản" },
  aiDashboard: { id: "kb.admin-tabs.ai-dashboard", defaultMessage: "Dashboard AI", description: "Tên tab quản trị kho văn bản" },
  dictionary: { id: "kb.admin-tabs.dictionary", defaultMessage: "Từ điển", description: "Tên tab quản trị kho văn bản" },
  unanswered: { id: "kb.admin-tabs.unanswered", defaultMessage: "Câu chưa trả lời được", description: "Tên tab quản trị kho văn bản" },
  quarantine: { id: "kb.admin-tabs.quarantine", defaultMessage: "Bảng bị giữ", description: "Tên tab quản trị kho văn bản" },
  gate: { id: "kb.admin-tabs.gate", defaultMessage: "Nhật ký cổng", description: "Tên tab quản trị kho văn bản" },
  config: { id: "kb.admin-tabs.config", defaultMessage: "Cấu hình", description: "Tên tab quản trị kho văn bản" },
});

export const KB_TABS = [
  { id: "documents", get label(): string { return t(MSG.documents); } },
  { id: "faq", get label(): string { return t(MSG.faq); } },
  { id: "feedback", get label(): string { return t(MSG.feedback); } },
  { id: "ai-dashboard", get label(): string { return t(MSG.aiDashboard); } },
  { id: "dictionary", get label(): string { return t(MSG.dictionary); } },
  { id: "unanswered", get label(): string { return t(MSG.unanswered); } },
  // R-27 (b) / AD-4: bảng bị cổng nạp giữ lại là một TAB, không thêm nav.
  { id: "quarantine", get label(): string { return t(MSG.quarantine); } },
  { id: "gate", get label(): string { return t(MSG.gate); } },
  { id: "config", get label(): string { return t(MSG.config); } },
] as const;

export type KbTabId = (typeof KB_TABS)[number]["id"];

export const DEFAULT_KB_TAB: KbTabId = "documents";
export const KB_CONFIG_TAB: KbTabId = "config";
/** Query param giữ sub-tab của Cấu hình (`?tab=config&section=<id>`). */
export const KB_SECTION_PARAM = "section";
/** Sub-tab Kill switch (R-41) — gắn trước sáu sub-tab của `LifecycleConfigTab`. */
export const KILL_SWITCH_SECTION = "kill-switch";

export const isKbTabId = (v: string | null): v is KbTabId => KB_TABS.some((t) => t.id === v);

interface LegacyTarget {
  tab: KbTabId;
  section?: ConfigSectionId;
}

/**
 * Slug tab trước v2 → đích mới (R-48 bỏ tab Cảnh báo / Nguồn đồng bộ và gộp các tab cấu hình
 * rời vào Cấu hình; R-36 đổi `quality` → `ai-dashboard`). Cảnh báo nay là chip "Cần xử lý" của
 * tab Văn bản; Nguồn đồng bộ không còn màn nào (§6 #13) ⇒ về Văn bản.
 */
export const LEGACY_TAB_REDIRECTS: Readonly<Record<string, LegacyTarget>> = {
  quality: { tab: "ai-dashboard" },
  warnings: { tab: "documents" },
  sources: { tab: "documents" },
  "lifecycle-config": { tab: "config" },
  categories: { tab: "config", section: "categories" },
  scopes: { tab: "config", section: "scopes" },
  "approval-stages": { tab: "config", section: "approval-chain" },
};

/** Đích của một `?tab=` cũ, hoặc `null` khi không phải slug cũ. */
export function legacyTabTarget(raw: string | null): LegacyTarget | null {
  return raw !== null && Object.hasOwn(LEGACY_TAB_REDIRECTS, raw) ? LEGACY_TAB_REDIRECTS[raw] : null;
}
