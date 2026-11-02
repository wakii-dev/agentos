import { describe, expect, it } from "vitest";
import { stepNameIndex, usageDisplayName } from "@/lib/mcpUsageLabels";

describe("usageDisplayName — tên người đọc của lượt dùng công cụ MCP (#1734)", () => {
  it("ưu tiên tên bước trong định nghĩa quy trình", () => {
    const names = stepNameIndex([{ id: "s01_jira_get_issue", name: "Đọc ticket Jira", description: "" }]);
    expect(usageDisplayName({ usage_id: "s01_jira_get_issue", skill_id: "mcp_jira_jira_get_issue" }, names)).toBe("Đọc ticket Jira");
  });

  it("không có tên bước ⇒ mã công cụ đã làm đẹp: bỏ `mcp_`, bỏ tên máy chủ bị lặp", () => {
    const u = { usage_id: "s02", skill_id: "mcp_confluence_confluence_get_user_groups" };
    expect(usageDisplayName(u)).toBe("Confluence get user groups");
    expect(usageDisplayName({ usage_id: "s03", skill_id: "mcp_doc_library_grant_user_access" })).toBe("Doc library grant user access");
  });

  it("không có công cụ ⇒ mã bước làm đẹp; không bao giờ rỗng/ném", () => {
    expect(usageDisplayName({ usage_id: "s_fetch", skill_id: null })).toBe("S fetch");
    expect(stepNameIndex(null).size).toBe(0);
  });
});
