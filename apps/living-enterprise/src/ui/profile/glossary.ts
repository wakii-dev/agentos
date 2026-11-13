/**
 * Plain words for what the platform calls things. Skill types are the platform's registry ids
 * (services/runtime/skill_types); workflow names are real and stay as they are in the data, so
 * untranslated terms in them are glossed here at display time.
 */
import { getLocale, type Message } from "@/i18n";

const SKILL_TYPE: Record<string, Message> = {
  narrative: { vi: "Viết diễn giải", en: "Writes narratives" },
  mapping: { vi: "Ánh xạ dữ liệu", en: "Maps data" },
  evaluator: { vi: "Đánh giá kết quả", en: "Evaluates results" },
  fetch: { vi: "Lấy dữ liệu", en: "Fetches data" },
  transform: { vi: "Chuyển đổi dữ liệu", en: "Transforms data" },
  reconcile: { vi: "Đối soát số liệu", en: "Reconciles figures" },
  detect: { vi: "Phát hiện bất thường", en: "Detects anomalies" },
  report: { vi: "Lập báo cáo", en: "Builds reports" },
  action: { vi: "Thực hiện thao tác", en: "Takes actions" },
  notify: { vi: "Gửi thông báo", en: "Sends notifications" },
  form_upload: { vi: "Nhận biểu mẫu tải lên", en: "Takes uploaded forms" },
  sentinel: { vi: "Giám sát liên tục", en: "Monitors continuously" },
  approval: { vi: "Trình phê duyệt", en: "Requests approval" },
  extractor: { vi: "Trích xuất thông tin", en: "Extracts information" },
  db_insert: { vi: "Ghi cơ sở dữ liệu", en: "Writes to the database" },
  dataset_source: { vi: "Đọc nguồn dữ liệu", en: "Reads a data source" },
  dataset_sink: { vi: "Ghi kho dữ liệu", en: "Writes a dataset" },
};

/** An id this table does not know stays visible as it is: unknown is not the same as nothing. */
export function skillTypeLabel(id: string): Message {
  return SKILL_TYPE[id] ?? { vi: id, en: id };
}

export const KNOWN_SKILL_TYPES: readonly string[] = Object.keys(SKILL_TYPE);

const TERMS: readonly { term: RegExp; vi: string }[] = [
  { term: /\bticket AMS\b/gi, vi: "yêu cầu hỗ trợ" },
  { term: /\bticket\b/gi, vi: "yêu cầu" },
  { term: /\bassignee\b/gi, vi: "người phụ trách" },
  { term: /\brequester\b/gi, vi: "người yêu cầu" },
  { term: /\bmonitor\b/gi, vi: "theo dõi" },
  { term: /\bteam\b/gi, vi: "nhóm" },
];

/** Vietnamese for the English terms inside real workflow names and roles. English keeps them as they are. */
export function plainTerms(text: string): string {
  if (getLocale() !== "vi") return text;
  return TERMS.reduce((out, { term, vi }) => out.replace(term, vi), text);
}
