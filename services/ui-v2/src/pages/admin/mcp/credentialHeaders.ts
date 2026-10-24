/**
 * Header nhận mã truy cập cá nhân của một máy chủ `skill_owner_secret` (mcp-enabler R-6/R-11).
 *
 * Luật KHÔNG chép ở FE: server công bố đúng luật mà hub áp lúc gọi
 * (`mcp_credentials_resolve.credential_header_rules` → `GET /admin/mcp/servers`
 * `credential_header_rules`); form chỉ kiểm trước khi gửi bằng luật đó. Server vẫn là
 * cổng kiểm cuối (422 `invalid_credential_headers` / `credential_headers_required`).
 */
import type { McpCredentialHeaderRules } from "@/lib/mcpAdminApi";

/** "X-A, X-B" → ["X-A", "X-B"] (chỉ tách theo dấu phẩy — "X Bad" là MỘT tên sai; bỏ rỗng, bỏ trùng). */
export function parseHeaderNames(raw: string): string[] {
  const out: string[] = [];
  for (const part of raw.split(",")) {
    const name = part.trim();
    if (name && !out.some((n) => n.toLowerCase() === name.toLowerCase())) out.push(name);
  }
  return out;
}

/** Câu lỗi đầu tiên theo luật server công bố, hoặc `null` khi hợp lệ. */
export function headerNamesProblem(names: string[], rules: McpCredentialHeaderRules | undefined): string | null {
  if (names.length === 0) return "Khai ít nhất một header nhận mã truy cập.";
  if (!rules) return null;
  if (names.length > rules.max) return `Tối đa ${rules.max} header.`;
  const pattern = new RegExp(rules.pattern);
  const reserved = new Set(rules.reserved.map((r) => r.toLowerCase()));
  for (const name of names) {
    if (reserved.has(name.toLowerCase())) return `“${name}” là header hệ thống, không dùng được.`;
    if (!pattern.test(name)) return `“${name}” không hợp lệ: chữ, số, gạch ngang; bắt đầu bằng chữ hoặc số.`;
  }
  return null;
}
