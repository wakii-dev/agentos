/**
 * Tên người đọc của MỘT lượt dùng công cụ MCP trong "Kết nối hệ thống của từng bước" (#1734).
 *
 * Backend chỉ trả mã (`skill_id` = tên công cụ như `mcp_jira_jira_get_issue`, `usage_id` = mã bước),
 * nên tên lấy theo thứ tự: (1) tên bước trong định nghĩa quy trình (`StepBrief.name`, cùng chữ với
 * khối "Cách quy trình hoạt động"); (2) mã công cụ đã làm đẹp (bỏ tiền tố `mcp_`, bỏ lặp tên máy chủ:
 * `mcp_jira_jira_get_issue` → "Jira get issue"); (3) mã bước. Mã gốc không biến mất: nơi hiển thị
 * giữ chúng ở `title` và sau công tắc "Hiện mã".
 */
import { prettifyCode } from "@/lib/enumLabel";
import type { SkillUsage } from "@/lib/mcpCredentialsApi";
import type { StepBrief } from "@/lib/types";

/** `mcp_jira_jira_get_issue` → `jira_get_issue` (bỏ `mcp_` đầu và cụm tên máy chủ bị lặp). */
function stripToolPrefix(toolId: string): string {
  const parts = toolId.replace(/^mcp_/, "").split("_");
  if (parts.length > 2 && parts[0] === parts[1]) parts.shift();
  return parts.join("_");
}

/** `{mã bước: tên bước}` từ các bước của quy trình (bỏ bước không có tên). */
export function stepNameIndex(steps: readonly StepBrief[] | null | undefined): Map<string, string> {
  const out = new Map<string, string>();
  for (const s of steps ?? []) if (s.id && s.name) out.set(s.id, s.name);
  return out;
}

export function usageDisplayName(usage: Pick<SkillUsage, "usage_id" | "skill_id">, stepNames?: ReadonlyMap<string, string>): string {
  const named = stepNames?.get(usage.usage_id);
  if (named) return named;
  return prettifyCode(usage.skill_id ? stripToolPrefix(usage.skill_id) : usage.usage_id);
}
