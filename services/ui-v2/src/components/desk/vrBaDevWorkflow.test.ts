import { describe, expect, it } from "vitest";
import type { BaDevMessage, BaDevThread } from "./vrBaDevSync";
import {
  BA_DEV_WORKFLOW_PHASES,
  buildJiraDecisionMarkdown,
  deriveThreadWorkflowPhase,
} from "./vrBaDevWorkflow";

function makeThread(overrides: Partial<BaDevThread> = {}): BaDevThread {
  return {
    id: "thr_1",
    title: "Hủy đơn hàng",
    jiraKey: "ORD-12",
    ownerId: "u1",
    memberUids: ["u1"],
    status: "open",
    openBlockerCount: 0,
    decisionCount: 0,
    lastMessagePreview: "",
    ...overrides,
  };
}

describe("vrBaDevWorkflow", () => {
  it("defines 5 ordered phases ending at Gate 2", () => {
    expect(BA_DEV_WORKFLOW_PHASES).toHaveLength(5);
    expect(BA_DEV_WORKFLOW_PHASES[0].id).toBe("intake");
    expect(BA_DEV_WORKFLOW_PHASES[2].id).toBe("gate1_qa");
    expect(BA_DEV_WORKFLOW_PHASES[4].id).toBe("gate2_done");
  });

  it("derives the live workflow phase from thread state and counters", () => {
    expect(deriveThreadWorkflowPhase(makeThread(), 0)).toBe("intake");
    expect(deriveThreadWorkflowPhase(makeThread({ memberUids: ["u1", "u2"] }), 0)).toBe("shape");
    expect(deriveThreadWorkflowPhase(makeThread(), 2)).toBe("shape");
    expect(deriveThreadWorkflowPhase(makeThread({ openBlockerCount: 1 }), 3)).toBe("gate1_qa");
    expect(deriveThreadWorkflowPhase(makeThread({ status: "waiting_info" }), 3)).toBe("gate1_qa");
    expect(deriveThreadWorkflowPhase(makeThread({ decisionCount: 1 }), 3)).toBe("build");
    expect(deriveThreadWorkflowPhase(makeThread({ status: "resolved", decisionCount: 2 }), 5)).toBe("gate2_done");
  });

  it("builds Jira-ready Markdown export with decisions and open Q&A", () => {
    const thread = makeThread({ openBlockerCount: 1, decisionCount: 1, status: "waiting_info" });
    const messages: BaDevMessage[] = [
      {
        id: "qst_1",
        threadId: "thr_1",
        senderUid: "u2",
        senderName: "Lan DEV",
        senderRole: "dev",
        kind: "question",
        body: "Đơn đã giao có cho hủy?",
        severity: "blocker",
        optionA: "Chặn hủy",
        optionB: "Cho hủy",
        resolutionStatus: "resolved",
        selectedOption: "A",
        decisionNote: "Chặn hủy khi đã xuất kho.",
        resolvedByUid: "u1",
        resolvedByName: "Minh BA",
      },
      {
        id: "qst_2",
        threadId: "thr_1",
        senderUid: "u2",
        senderName: "Lan DEV",
        senderRole: "dev",
        kind: "question",
        body: "Hiển thị banner cảnh báo màu gì?",
        severity: "blocker",
        optionA: "",
        optionB: "",
        resolutionStatus: "open",
        selectedOption: "",
        decisionNote: "",
        resolvedByUid: "",
        resolvedByName: "",
      },
    ];
    const md = buildJiraDecisionMarkdown(thread, messages);
    expect(md).toContain("## [ORD-12] Hủy đơn hàng");
    expect(md).toContain("Decision Log (Đã khóa)");
    expect(md).toContain("Option A (Chặn hủy)");
    expect(md).toContain("Q&A đang chờ phản hồi");
    expect(md).toContain("**[BLOCKER]**");
  });
});
