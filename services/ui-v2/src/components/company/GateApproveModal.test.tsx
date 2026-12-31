import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import type { PendingGate } from "@/lib/companyTypes";
import type { GateDiffSummary } from "@/lib/session";
import { GateApproveModal } from "./GateApproveModal";

const fetchGateDiffSummaryMock = vi.hoisted(() =>
  vi.fn<(gateId: string, opts?: { repoPath?: string; filePath?: string }) => Promise<GateDiffSummary>>(),
);

vi.mock("@/lib/session", () => ({
  fetchGateDiffSummary: fetchGateDiffSummaryMock,
}));

const sampleGate: PendingGate = {
  gateId: "gate-diff-1",
  runId: "run-9",
  taskId: "task-9",
  ticketId: "PAY-101",
  question: "Duyệt thay đổi logic retry webhook?",
  options: ["approve", "reject"],
  createdAt: null,
  botId: "bot-alpha",
  botName: "Alpha Dev",
};

describe("GateApproveModal", () => {
  beforeEach(() => {
    fetchGateDiffSummaryMock.mockReset();
  });

  it("renders detailed diff open by default, supports unified/split toggle, file search, per-file fetch, and submits edited note", async () => {
    const overview: GateDiffSummary = {
      available: true,
      gateId: "gate-diff-1",
      repoPath: "/repos/payments",
      repoName: "payments",
      branch: "feat/pay-101",
      totalFiles: 2,
      insertions: 12,
      deletions: 3,
      files: [
        { path: "src/retry.ts", status: "M", insertions: 9, deletions: 3 },
        { path: "src/retry.test.ts", status: "A", insertions: 3, deletions: 0 },
      ],
      patchExcerpt: [
        "diff --git a/src/retry.ts b/src/retry.ts",
        "@@ -1,2 +1,3 @@",
        "-const max = 2;",
        "+const max = 5;",
        "+const backoff = 100;",
        "diff --git a/src/retry.test.ts b/src/retry.test.ts",
        "@@ -0,0 +1,2 @@",
        "+expect(max).toBe(5);",
      ].join("\n"),
      truncated: true,
    };

    fetchGateDiffSummaryMock.mockImplementation(async (_gateId, opts) => {
      if (opts?.filePath === "src/retry.test.ts") {
        return {
          ...overview,
          selectedFile: "src/retry.test.ts",
          patchExcerpt: [
            "diff --git a/src/retry.test.ts b/src/retry.test.ts",
            "@@ -0,0 +1,2 @@",
            "+expect(max).toBe(5);",
            "+expect(backoff).toBe(100);",
          ].join("\n"),
          truncated: false,
        };
      }
      return overview;
    });

    const onConfirm = vi.fn(async () => {});
    const onCancel = vi.fn();

    render(
      <GateApproveModal
        gate={sampleGate}
        resolution="approve"
        initialNote="[BA Lan]: Đồng ý"
        baDecisionSummary="Chốt tăng max retry lên 5"
        repoPath="/repos/payments"
        onCancel={onCancel}
        onConfirm={onConfirm}
      />,
    );

    expect(screen.getByTestId("gate-approve-ba-summary").textContent).toContain("Chốt tăng max retry lên 5");
    expect(await screen.findByTestId("gate-approve-diff-stats")).toBeTruthy();
    expect(screen.getByTestId("gate-approve-diff-panel").textContent).toContain("feat/pay-101");
    expect(screen.getByTestId("gate-approve-diff-panel").textContent).toContain("payments");
    expect(screen.getByTestId("gate-approve-diff-stats").textContent).toContain("+12");
    expect(screen.getByTestId("gate-approve-diff-stats").textContent).toContain("-3");

    // Patch is shown immediately in Unified mode with parsed content
    expect(screen.getByTestId("gate-approve-diff-patch").textContent).toContain("const max = 5;");

    // Toggle to Split (side-by-side) view
    fireEvent.click(screen.getByTestId("gate-approve-mode-split"));
    expect(screen.getByTestId("gate-approve-mode-split").getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByTestId("gate-approve-diff-patch").textContent).toContain("const max = 2;");
    expect(screen.getByTestId("gate-approve-diff-patch").textContent).toContain("const max = 5;");

    // Filter files and click specific file to fetch its detailed diff
    fireEvent.change(screen.getByTestId("gate-approve-file-search"), { target: { value: "test" } });
    fireEvent.click(screen.getByTestId("gate-approve-file-0"));
    expect(await screen.findByText("expect(backoff).toBe(100);")).toBeTruthy();
    expect(fetchGateDiffSummaryMock).toHaveBeenCalledWith("gate-diff-1", {
      repoPath: "/repos/payments",
      filePath: "src/retry.test.ts",
    });

    // Collapse & re-expand detailed diff pane
    fireEvent.click(screen.getByTestId("gate-approve-toggle-patch"));
    expect(screen.queryByTestId("gate-approve-diff-patch")).toBeNull();
    fireEvent.click(screen.getByTestId("gate-approve-toggle-patch"));
    expect(screen.getByTestId("gate-approve-diff-patch")).toBeTruthy();

    fireEvent.change(screen.getByTestId("gate-approve-note-input"), {
      target: { value: "OK sau khi xem diff" },
    });
    fireEvent.click(screen.getByTestId("gate-approve-confirm"));

    await vi.waitFor(() => {
      expect(onConfirm).toHaveBeenCalledWith(sampleGate, "approve", "OK sau khi xem diff");
    });
  });

  it("shows honest clean and unavailable fallback states", async () => {
    fetchGateDiffSummaryMock.mockResolvedValueOnce({
      available: true,
      gateId: "gate-diff-1",
      repoPath: "/repos/payments",
      repoName: "payments",
      branch: "main",
      totalFiles: 0,
      insertions: 0,
      deletions: 0,
      files: [],
      patchExcerpt: "",
      truncated: false,
    });

    const { rerender } = render(
      <GateApproveModal
        gate={sampleGate}
        resolution="approve"
        onCancel={vi.fn()}
        onConfirm={vi.fn(async () => {})}
      />,
    );

    expect(await screen.findByTestId("gate-approve-diff-clean")).toBeTruthy();

    fetchGateDiffSummaryMock.mockResolvedValueOnce({
      available: false,
      gateId: "gate-diff-2",
      repoPath: "",
      repoName: "",
      branch: "",
      reason: "Remote environment diff is not accessible locally",
      totalFiles: 0,
      insertions: 0,
      deletions: 0,
      files: [],
      patchExcerpt: "",
      truncated: false,
    });

    rerender(
      <GateApproveModal
        gate={{ ...sampleGate, gateId: "gate-diff-2" }}
        resolution="reject"
        onCancel={vi.fn()}
        onConfirm={vi.fn(async () => {})}
      />,
    );

    expect(await screen.findByTestId("gate-approve-diff-unavailable")).toBeTruthy();
    expect(screen.getByTestId("gate-approve-diff-unavailable").textContent).toContain(
      "Remote environment diff is not accessible locally",
    );
  });

  it("quotes clicked Unified and Split diff lines directly into the confirmation note", async () => {
    fetchGateDiffSummaryMock.mockResolvedValue({
      available: true,
      gateId: "gate-diff-1",
      repoPath: "/repos/payments",
      repoName: "payments",
      branch: "feat/pay-101",
      totalFiles: 1,
      insertions: 2,
      deletions: 1,
      files: [{ path: "src/retry.ts", status: "M", insertions: 2, deletions: 1 }],
      patchExcerpt: [
        "diff --git a/src/retry.ts b/src/retry.ts",
        "@@ -10,1 +10,2 @@",
        "-const max = 2;",
        "+const max = 5;",
        "+const backoff = 100;",
      ].join("\n"),
      truncated: false,
    });

    const onConfirm = vi.fn(async () => {});
    render(
      <GateApproveModal
        gate={sampleGate}
        resolution="approve"
        onCancel={vi.fn()}
        onConfirm={onConfirm}
      />,
    );

    const unifiedLine = await screen.findByTestId("gate-diff-quote-src/retry.ts-2");
    fireEvent.click(unifiedLine);

    const noteInput = screen.getByTestId("gate-approve-note-input") as HTMLTextAreaElement;
    expect(noteInput.value).toBe("[src/retry.ts:L10] `const max = 5;`");
    expect(screen.getByTestId("gate-approve-quoted-badge").textContent).toContain("src/retry.ts:L10");

    // Switch to Split view and click second added line on right pane
    fireEvent.click(screen.getByTestId("gate-approve-mode-split"));
    const splitRightCell = screen.getByTestId("gate-diff-quote-src/retry.ts-2-right");
    fireEvent.click(splitRightCell);

    expect(noteInput.value).toBe(
      "[src/retry.ts:L10] `const max = 5;`\n[src/retry.ts:L11] `const backoff = 100;`",
    );

    fireEvent.click(screen.getByTestId("gate-approve-confirm"));
    await vi.waitFor(() => {
      expect(onConfirm).toHaveBeenCalledWith(
        sampleGate,
        "approve",
        "[src/retry.ts:L10] `const max = 5;`\n[src/retry.ts:L11] `const backoff = 100;`",
      );
    });
  });
});
