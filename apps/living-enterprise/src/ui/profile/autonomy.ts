/**
 * Autonomy in plain language, from the platform's delegation levels. Source of truth:
 * services/runtime/skill_types/__init__.py::DelegationLevel (meaning of L0–L5) and
 * services/runtime/workers/delegation_hint.py::requires_human_approval (L3 and above, and anything
 * unknown, requires a human). Keep this fail-safe: a level we cannot read is treated as needing approval.
 */
import { defineMessages, type Message } from "@/i18n";

export const APPROVAL_REQUIRED_FROM = 3;

const LEVEL: readonly Message[] = [
  { vi: "Chỉ quan sát và tóm tắt, không thao tác", en: "Observes and summarises, takes no action" },
  { vi: "Soạn nháp, người rà soát toàn bộ", en: "Drafts; a person reviews everything" },
  { vi: "Đề xuất, người quyết định", en: "Suggests; a person decides" },
  { vi: "Tự làm việc rủi ro thấp", en: "Does low-risk work on its own" },
  { vi: "Tự vận hành quy trình trong khuôn khổ quản trị", en: "Runs workflows within governance guardrails" },
  { vi: "Tự chủ hoàn toàn trong phạm vi được quản trị", en: "Fully autonomous within a governed domain" },
];

export const AUTONOMY_MSG = defineMessages({
  unknown: { vi: "Chưa rõ mức tự chủ", en: "Autonomy level unknown" },
  levelUnknown: { vi: "Chưa rõ cấp", en: "Level unknown" },
  approvalRequired: { vi: "Cần người phê duyệt", en: "Human approval required" },
  noGate: { vi: "Không có cổng phê duyệt", en: "No approval gate" },
});

export interface Autonomy {
  /** "L0" … "L5", "L?" when the level cannot be read: the platform's code, for tests and logs. */
  code: string;
  /** The level as a reader is told it: "Cấp 2" (the platform's term, naming-map `delegation_level`), never "L2". */
  level: Message;
  label: Message;
  requiresApproval: boolean;
}

export function autonomyOf(level: number): Autonomy {
  const label = Number.isInteger(level) ? LEVEL[level] : undefined;
  if (!label) return { code: "L?", level: AUTONOMY_MSG.levelUnknown, label: AUTONOMY_MSG.unknown, requiresApproval: true };
  return { code: `L${level}`, level: { vi: `Cấp ${level}`, en: `Level ${level}` }, label, requiresApproval: level >= APPROVAL_REQUIRED_FROM };
}
