import { describe, expect, it } from "vitest";
import { servesServer } from "./mcpCredentialsApi";

// spec owner-binding-credential-system — cùng bảng với test_rule_table (BE serves_server)
describe("servesServer", () => {
  it("khớp đúng máy chủ, hoặc cùng hệ thống khác rỗng", () => {
    expect(servesServer({ server_key: "jira", credential_system: null }, { server_key: "jira" })).toBe(true);
    expect(servesServer({ server_key: "jira", credential_system: "jira" },
      { server_key: "jira-write", credential_system: "jira" })).toBe(true);
  });
  it("không nới sang hệ thống khác hay hệ thống rỗng", () => {
    expect(servesServer({ server_key: "jira", credential_system: "jira" },
      { server_key: "conf", credential_system: "confluence" })).toBe(false);
    expect(servesServer({ server_key: "jira", credential_system: null },
      { server_key: "jira-write", credential_system: null })).toBe(false);
  });
});
