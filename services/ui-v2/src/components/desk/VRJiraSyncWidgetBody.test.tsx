import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VRJiraSyncWidgetBody } from "./VRJiraSyncWidgetBody";

describe("VRJiraSyncWidgetBody", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows honest not_configured state without any API key input box", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          enabled: true,
          autoSyncMin: 5,
          autoUpsertTickets: true,
          jql: "assignee = currentUser()",
          toolName: "jira_search_issues",
          maxResults: 20,
          mcpUrl: "https://rai.frt.vn/mcp",
          tokenConfigured: false,
          lastSyncAt: null,
          lastStatus: "not_configured",
          lastDetail: "Chưa cấu hình biến môi trường AGENTOS_RAI_MCP_JWT trên máy chủ.",
          issues: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(<VRJiraSyncWidgetBody onSendIssueToCenter={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByTestId("jira-sync-status-badge").textContent).toBe("Chưa JWT");
    });
    expect(screen.getByText(/AGENTOS_RAI_MCP_JWT/)).toBeTruthy();
    expect(document.querySelector("input[type='password']")).toBeNull();
  });

  it("syncs Jira issues via POST /rai/jira/sync and dispatches selected issue to AI", async () => {
    const onSend = vi.fn();
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            enabled: true,
            autoSyncMin: 5,
            autoUpsertTickets: true,
            jql: "project = OPS",
            toolName: "jira_search_issues",
            maxResults: 20,
            mcpUrl: "https://rai.frt.vn/mcp",
            tokenConfigured: true,
            lastSyncAt: null,
            lastStatus: "idle",
            lastDetail: "",
            issues: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            enabled: true,
            autoSyncMin: 5,
            autoUpsertTickets: true,
            jql: "project = OPS",
            toolName: "jira_search_issues",
            maxResults: 20,
            mcpUrl: "https://rai.frt.vn/mcp",
            tokenConfigured: true,
            lastSyncAt: "2026-12-30T01:00:00Z",
            lastStatus: "ok",
            lastDetail: "Đã đồng bộ 1 task Jira từ RAI MCP.",
            issues: [
              {
                key: "OPS-7",
                summary: "Audit nightly backups",
                status: "To Do",
                priority: "High",
                assignee: "Bob",
                updatedAt: "2026-12-30T00:55:00Z",
                url: "https://jira.example.com/browse/OPS-7",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    render(<VRJiraSyncWidgetBody onSendIssueToCenter={onSend} />);
    await waitFor(() => {
      expect(screen.getByTestId("jira-sync-now-btn")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("jira-sync-now-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("jira-issue-OPS-7")).toBeTruthy();
    });
    expect(fetchSpy).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByTestId("jira-dispatch-OPS-7"));
    expect(onSend).toHaveBeenCalledWith(
      expect.stringContaining("OPS-7"),
      expect.objectContaining({ key: "OPS-7" }),
    );
  });
});
