import { describe, expect, it } from "vitest";
import { buildJiraDispatchPrompt } from "./vrJiraSync";

describe("vrJiraSync", () => {
  it("formats a clean dispatch prompt from a synced Jira issue", () => {
    const prompt = buildJiraDispatchPrompt({
      key: "ENG-42",
      summary: "Fix SSO token refresh loop",
      status: "In Progress",
      priority: "High",
      assignee: "Alice",
      updatedAt: "2026-12-30T00:00:00Z",
      url: "https://jira.example.com/browse/ENG-42",
    });

    expect(prompt).toContain("ENG-42");
    expect(prompt).toContain("Fix SSO token refresh loop");
    expect(prompt).toContain("High");
    expect(prompt).toContain("Alice");
    expect(prompt).toContain("https://jira.example.com/browse/ENG-42");
  });
});
