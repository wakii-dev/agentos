import { beforeEach, describe, expect, it } from "vitest";
import {
  createDiffReviewComment,
  diffCommentsStorageKey,
  formatDiffReviewPrompt,
  loadDiffComments,
  sanitizeSafeHttpUrl,
  saveDiffComments,
} from "./diffReview";

describe("diffReview helpers", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("sanitizes only http and https URLs", () => {
    expect(sanitizeSafeHttpUrl("https://github.com/org/repo/pull/42")).toBe(
      "https://github.com/org/repo/pull/42",
    );
    expect(sanitizeSafeHttpUrl(" http://localhost:3000/ci/12 ")).toBe(
      "http://localhost:3000/ci/12",
    );
    expect(sanitizeSafeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(sanitizeSafeHttpUrl("data:text/html,<script>alert(1)</script>")).toBeNull();
    expect(sanitizeSafeHttpUrl("not a url")).toBeNull();
    expect(sanitizeSafeHttpUrl("   ")).toBeNull();
  });

  it("isolates persisted diff comments by normalized userKey", () => {
    const c1 = createDiffReviewComment({
      panelId: "jira_T-1",
      sourceRef: "abc1234",
      filePath: "src/app.ts",
      side: "new",
      lineNo: 18,
      codeLine: "const x = anyVal;",
      kind: "fix",
      body: "Add explicit type annotation.",
      now: 1000,
    });
    expect(c1).not.toBeNull();
    saveDiffComments("Alice@Example.com", [c1!]);

    expect(diffCommentsStorageKey("Alice@Example.com")).toBe(
      diffCommentsStorageKey("alice@example.com"),
    );
    expect(loadDiffComments("alice@example.com")).toHaveLength(1);
    expect(loadDiffComments("bob@example.com")).toEqual([]);
  });

  it("ignores empty comment bodies and truncates overly long content", () => {
    expect(
      createDiffReviewComment({
        panelId: "p1",
        sourceRef: "head",
        filePath: "a.ts",
        side: "new",
        lineNo: 1,
        codeLine: "x",
        kind: "question",
        body: "   \n  ",
      }),
    ).toBeNull();

    const longComment = createDiffReviewComment({
      panelId: "p1",
      sourceRef: "head",
      filePath: "a.ts",
      side: "old",
      lineNo: 10,
      codeLine: "a".repeat(600),
      kind: "suggestion",
      body: "b".repeat(1500),
    });
    expect(longComment?.codeLine.length).toBe(400);
    expect(longComment?.body.length).toBe(1000);
  });

  it("formats only draft comments grouped by file and sorted by line number", () => {
    const cOld = createDiffReviewComment({
      panelId: "p1",
      sourceRef: "head",
      filePath: "src/b.ts",
      side: "new",
      lineNo: 50,
      codeLine: "return null;",
      kind: "fix",
      body: "Handle missing org gracefully.",
      now: 1,
    })!;
    const cFirst = createDiffReviewComment({
      panelId: "p1",
      sourceRef: "head",
      filePath: "src/b.ts",
      side: "new",
      lineNo: 12,
      codeLine: "fetch(url)",
      kind: "question",
      body: "Should we pass AbortSignal?",
      now: 2,
    })!;
    const cSent = {
      ...createDiffReviewComment({
        panelId: "p1",
        sourceRef: "head",
        filePath: "src/c.ts",
        side: "new",
        lineNo: 3,
        codeLine: "console.log(1)",
        kind: "suggestion",
        body: "Already sent",
        now: 3,
      })!,
      status: "sent" as const,
    };

    const prompt = formatDiffReviewPrompt([cOld, cFirst, cSent], {
      jiraKey: "PAY-42",
      branch: "feat/pay-retry",
    });

    expect(prompt).toContain("[PAY-42] · branch feat/pay-retry");
    expect(prompt).toContain("xử lý 2 nhận xét review diff sau:");
    expect(prompt).toContain("File: `src/b.ts`");
    expect(prompt).not.toContain("src/c.ts");
    expect(prompt.indexOf("dòng 12")).toBeLessThan(prompt.indexOf("dòng 50"));
    expect(prompt).toContain("[Hỏi lại] dòng 12 (mới): Should we pass AbortSignal?");
    expect(prompt).toContain("[Cần sửa] dòng 50 (mới): Handle missing org gracefully.");

    expect(formatDiffReviewPrompt([cSent])).toBe("");
  });
});
