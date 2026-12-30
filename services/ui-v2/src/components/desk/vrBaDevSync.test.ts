import { describe, expect, it } from "vitest";
import {
  buildRandomDocId,
  formatDecisionContextForBot,
  isValidFirestoreId,
  isValidJiraKeyInput,
  sanitizeHttpsOrEmpty,
  sanitizeJiraKey,
  sanitizeRole,
  sanitizeText,
  summarizeThreads,
  type BaDevMessage,
  type BaDevThread,
} from "./vrBaDevSync";

describe("vrBaDevSync helpers", () => {
  it("validates and normalizes Jira keys matching Firestore rules", () => {
    expect(sanitizeJiraKey("proj-123")).toBe("PROJ-123");
    expect(sanitizeJiraKey("AOS_CORE-42")).toBe("AOS_CORE-42");
    expect(sanitizeJiraKey("invalid key!")).toBe("");
    expect(isValidJiraKeyInput("")).toBe(true);
    expect(isValidJiraKeyInput("FIN-7")).toBe(true);
    expect(isValidJiraKeyInput("123-BAD")).toBe(false);
  });

  it("blocks non-https photo URLs matching Blueprint pattern", () => {
    expect(sanitizeHttpsOrEmpty("https://lh3.googleusercontent.com/a/avatar")).toBe(
      "https://lh3.googleusercontent.com/a/avatar",
    );
    expect(sanitizeHttpsOrEmpty("javascript:alert(1)")).toBe("");
    expect(sanitizeHttpsOrEmpty("http://example.com/a.png")).toBe("");
    expect(sanitizeHttpsOrEmpty("")).toBe("");
  });

  it("generates valid Firestore document IDs", () => {
    const thr = buildRandomDocId("thr");
    const msg = buildRandomDocId("qst");
    expect(isValidFirestoreId(thr)).toBe(true);
    expect(isValidFirestoreId(msg)).toBe(true);
    expect(thr).not.toBe(msg);
  });

  it("truncates text and falls back to safe role", () => {
    expect(sanitizeText("  xin   chào   bạn  ", 8)).toBe("xin chào");
    expect(sanitizeRole("ba")).toBe("ba");
    expect(sanitizeRole("admin")).toBe("dev");
  });

  it("summarizes open blockers and decisions across threads", () => {
    const threads: BaDevThread[] = [
      {
        id: "thr_1",
        title: "Checkout",
        jiraKey: "PAY-1",
        ownerId: "u1",
        memberUids: ["u1"],
        status: "waiting_info",
        openBlockerCount: 2,
        decisionCount: 1,
        lastMessagePreview: "",
      },
      {
        id: "thr_2",
        title: "Refund",
        jiraKey: "PAY-2",
        ownerId: "u1",
        memberUids: ["u1", "u2"],
        status: "open",
        openBlockerCount: 0,
        decisionCount: 3,
        lastMessagePreview: "",
      },
    ];
    expect(summarizeThreads(threads)).toEqual({
      threadCount: 2,
      openBlockers: 2,
      decisionCount: 4,
    });
  });

  it("formats resolved Q&A cards into structured AI context", () => {
    const thread: BaDevThread = {
      id: "thr_100",
      title: "Hủy đơn hàng",
      jiraKey: "ORD-99",
      ownerId: "u1",
      memberUids: ["u1", "u2"],
      status: "open",
      openBlockerCount: 0,
      decisionCount: 1,
      lastMessagePreview: "",
    };
    const msg: BaDevMessage = {
      id: "qst_100",
      threadId: "thr_100",
      senderUid: "u2",
      senderName: "Lan DEV",
      senderRole: "dev",
      kind: "question",
      body: "Đơn đã xuất kho có cho phép hủy không?",
      severity: "blocker",
      optionA: "Chặn hủy và tạo yêu cầu hoàn hàng",
      optionB: "Cho phép hủy trong 15 phút",
      resolutionStatus: "resolved",
      selectedOption: "A",
      decisionNote: "Chốt Option A để khớp SLA kho vận.",
      resolvedByUid: "u1",
      resolvedByName: "Minh BA",
    };
    const prompt = formatDecisionContextForBot(thread, msg);
    expect(prompt).toContain("[ORD-99] Hủy đơn hàng");
    expect(prompt).toContain("Option A: Chặn hủy và tạo yêu cầu hoàn hàng");
    expect(prompt).toContain("Chốt Option A để khớp SLA kho vận.");
    expect(prompt).toContain("Minh BA");
  });
});
