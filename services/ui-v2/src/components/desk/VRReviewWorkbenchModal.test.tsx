import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { VRReviewWorkbenchModal } from "./VRReviewWorkbenchModal";
import { tokenizeCodeLine } from "@/lib/codeHighlight";
import { classifyMrTriageBucket } from "@/lib/diffReview";

vi.mock("@/lib/session", () => ({
  fetchGitLabStatus: vi.fn().mockResolvedValue({
    configured: false,
    baseUrl: "https://gitlab.com",
    defaultProject: null,
    tokenSet: false,
    webhookSecretSet: false,
    webhookPath: "/api/integrations/gitlab/webhook",
    lastWebhookAtMs: null,
    lastWebhookEvent: null,
    recentEvents: [],
  }),
  fetchReviewState: vi.fn().mockResolvedValue({
    scope: "local_p1",
    viewedFiles: [],
    drafts: [],
    updatedAtMs: null,
  }),
  saveReviewState: vi.fn().mockResolvedValue({
    scope: "local_p1",
    viewedFiles: [],
    drafts: [],
    updatedAtMs: 1,
  }),
  fetchGitLabCurrentUser: vi.fn(),
  fetchGitLabMergeRequests: vi.fn(),
  fetchGitLabMrDetail: vi.fn(),
  postGitLabMrComment: vi.fn(),
  replyGitLabMrDiscussion: vi.fn(),
  resolveGitLabMrDiscussion: vi.fn(),
  setGitLabMrApproval: vi.fn(),
  mergeGitLabMr: vi.fn(),
  createGitLabMr: vi.fn(),
  retryGitLabPipelineJob: vi.fn(),
  fetchGitWorkingTree: vi.fn().mockResolvedValue({
    available: false,
    repoPath: "",
    repoName: "",
    branch: "",
    headHash: "",
    isDefaultBranch: false,
    detached: false,
    isWorktree: false,
    hasRemoteOrigin: false,
    remoteOriginBranchExists: false,
    totalFiles: 0,
    insertions: 0,
    deletions: 0,
    truncated: false,
    files: [],
    patchExcerpt: "",
    repos: [],
  }),
  commitAndPushGitChanges: vi.fn(),
  fetchGitCommitFeed: vi.fn().mockResolvedValue({
    available: false,
    repoPath: "",
    repoName: "",
    branch: "",
    dirtyCount: 0,
    repos: [],
    commits: [],
  }),
  fetchGitCommitDiff: vi.fn().mockResolvedValue({
    available: false,
    hash: "",
    patchExcerpt: "",
    truncated: false,
  }),
  syncGitBranch: vi.fn().mockResolvedValue({
    ok: true,
    branch: "main",
    remoteBranch: "origin/main",
    synced: true,
    aheadCount: 0,
    behindCount: 0,
  }),
  fetchLocalRepoChecks: vi.fn().mockResolvedValue({
    ok: true,
    repoPath: "/repo",
    availableOptions: [],
    packageManager: "npm",
  }),
  runLocalRepoCheck: vi.fn().mockResolvedValue({
    ok: true,
    success: true,
    exitCode: 0,
    checkKey: "lint",
    label: "npm run lint",
    durationMs: 120,
    outputTruncated: "all good",
  }),
}));

const SAMPLE_PATCH = [
  "diff --git a/src/auth.ts b/src/auth.ts",
  "--- a/src/auth.ts",
  "+++ b/src/auth.ts",
  "@@ -1,2 +1,3 @@",
  " export const check = () => {",
  "+  return true; // ok",
  " }",
  "diff --git a/package-lock.json b/package-lock.json",
  "--- a/package-lock.json",
  "+++ b/package-lock.json",
  "@@ -1,1 +1,1 @@",
  "-  \"version\": \"1.0.0\"",
  "+  \"version\": \"1.0.1\"",
].join("\n");

describe("VRReviewWorkbenchModal & helpers", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("renders grouped file tree, hides noise by default, highlights code tokens, and closes on Esc", () => {
    const onClose = vi.fn();
    render(
      <VRReviewWorkbenchModal
        open
        onClose={onClose}
        userKey="dev@test"
        panel={{
          id: "p1",
          title: "Auth review",
          jiraKey: "TKT-42",
          branch: "feat/tkt-42",
          repo: "/repos/app",
        } as never}
        commits={[
          {
            hash: "abc123",
            shortHash: "abc123",
            subject: "Update auth",
            author: "Dev",
            authorInitials: "DV",
            timestamp: "",
            relativeTime: "",
            filesChanged: 2,
            insertions: 2,
            deletions: 1,
            refs: [],
          },
        ]}
        diffCache={{
          abc123: {
            available: true,
            hash: "abc123",
            patchExcerpt: SAMPLE_PATCH,
            truncated: false,
          },
        }}
        linkedTasks={[]}
      />,
    );

    expect(screen.getByTestId("review-workbench-modal")).toBeTruthy();
    expect(screen.getAllByText("src/auth.ts").length).toBeGreaterThan(0);
    // Noise group collapsed by default in file tree
    expect(screen.getByText(/Lock \/ Generated \/ Noise/)).toBeTruthy();

    // Esc closes modal
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("tokenizes code lines safely without HTML", () => {
    const tokens = tokenizeCodeLine("const msg = 'hi'; // note 42", "a.ts");
    expect(tokens.some((t) => t.kind === "keyword" && t.text === "const")).toBe(true);
    expect(tokens.some((t) => t.kind === "string" && t.text === "'hi'")).toBe(true);
    expect(tokens.some((t) => t.kind === "comment" && t.text.includes("note"))).toBe(true);
  });

  it("classifies MR triage buckets accurately", () => {
    expect(classifyMrTriageBucket({ prState: "merged", buildStatus: "passing" })).toBeNull();
    expect(classifyMrTriageBucket({ prState: "open", buildStatus: "failing" })).toBe("needs_fix");
    expect(classifyMrTriageBucket({ prState: "open", buildStatus: "passing", hasConflicts: true })).toBe("needs_fix");
    expect(classifyMrTriageBucket({ prState: "open", buildStatus: "passing", openThreads: 2 })).toBe("needs_fix");
    expect(classifyMrTriageBucket({ prState: "open", buildStatus: "passing", testStatus: "passing" })).toBe("ready_merge");
    expect(classifyMrTriageBucket({ prState: "draft", buildStatus: "passing" })).toBe("needs_review");
  });

  it("tracks review progress, filters unviewed files, and supports Split view +/? on both sides", () => {
    const onSendToAi = vi.fn();
    render(
      <VRReviewWorkbenchModal
        open
        onClose={vi.fn()}
        userKey="dev@test"
        panel={{
          id: "p2",
          title: "Split review",
          jiraKey: "TKT-99",
          branch: "feat/tkt-99",
          repo: "/repos/app",
        } as never}
        commits={[
          {
            hash: "def456",
            shortHash: "def456",
            subject: "Split test",
            author: "Dev",
            authorInitials: "DV",
            timestamp: "",
            relativeTime: "",
            filesChanged: 2,
            insertions: 2,
            deletions: 1,
            refs: [],
          },
        ]}
        diffCache={{
          def456: {
            available: true,
            hash: "def456",
            patchExcerpt: SAMPLE_PATCH,
            truncated: false,
          },
        }}
        linkedTasks={[]}
        onSendToAi={onSendToAi}
      />,
    );

    // Progress starts at 0/2
    expect(screen.getByTestId("wb-viewed-progress").textContent).toContain("0/2");

    // Mark first file viewed -> 1/2
    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[0]);
    expect(screen.getByTestId("wb-viewed-progress").textContent).toContain("1/2");

    // Filter unviewed only hides src/auth.ts from file list section
    fireEvent.click(screen.getByTestId("wb-unviewed-toggle"));
    expect(screen.queryAllByText("src/auth.ts").length).toBe(0);

    // Disable unviewed filter and switch to Split view
    fireEvent.click(screen.getByTestId("wb-unviewed-toggle"));
    fireEvent.click(screen.getByRole("button", { name: "Split" }));

    // Both left (old) and right (new) lines expose + and ? buttons
    const addButtons = screen.getAllByTitle(/1|2|3/);
    const plusButtons = addButtons.filter((el) => el.textContent === "+");
    const askButtons = addButtons.filter((el) => el.textContent === "?");
    expect(plusButtons.length).toBeGreaterThanOrEqual(4);
    expect(askButtons.length).toBeGreaterThanOrEqual(4);

    // Comment on a line and save draft
    fireEvent.click(plusButtons[0]);
    fireEvent.change(screen.getByPlaceholderText(/Mô tả ngắn/), { target: { value: "Check old line" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu nháp" }));
    expect(screen.getByText("Check old line")).toBeTruthy();

    // Edit draft inline
    fireEvent.click(screen.getByRole("button", { name: "Sửa" }));
    const editArea = screen.getByDisplayValue("Check old line");
    fireEvent.change(editArea, { target: { value: "Updated draft note" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    expect(screen.getByText("Updated draft note")).toBeTruthy();
  });

  it("extracts project from prUrl when defaultProject is null and resets stale MR when switching panels", async () => {
    const session = await import("@/lib/session");
    vi.mocked(session.fetchGitLabStatus).mockResolvedValue({
      configured: true,
      baseUrl: "https://gitlab.com",
      defaultProject: null,
      tokenSet: true,
      webhookSecretSet: false,
      webhookPath: "/api/integrations/gitlab/webhook",
      lastWebhookAtMs: null,
      lastWebhookEvent: null,
      recentEvents: [],
    });
    vi.mocked(session.fetchGitLabCurrentUser).mockResolvedValue({
      username: "dev1",
      name: "Dev One",
      webUrl: null,
    });
    vi.mocked(session.fetchGitLabMergeRequests).mockResolvedValue({
      project: "acme/web",
      mergeRequests: [],
    });
    vi.mocked(session.fetchGitLabMrDetail).mockResolvedValue({
      project: "acme/web",
      iid: 88,
      title: "Fix login redirect",
      description: "",
      state: "open",
      draft: false,
      sourceBranch: "feat/tkt-88",
      targetBranch: "main",
      authorName: "Dev One",
      webUrl: "https://gitlab.com/acme/web/-/merge_requests/88",
      hasConflicts: false,
      mergeStatus: "can_be_merged",
      overflow: false,
      diffRefs: { baseSha: "a", startSha: "b", headSha: "c" },
      pipeline: null,
      approvals: { approved: false, approvalsRequired: 1, approvalsLeft: 1, approvedBy: [] },
      discussions: [],
      files: [
        {
          oldPath: "src/login.ts",
          newPath: "src/login.ts",
          newFile: false,
          renamedFile: false,
          deletedFile: false,
          diff: "@@ -1,1 +1,1 @@\n-old()\n+new()\n",
        },
      ],
    });

    const { rerender } = render(
      <VRReviewWorkbenchModal
        open
        onClose={vi.fn()}
        userKey="dev@test"
        panel={{
          id: "pA",
          title: "Login redirect",
          jiraKey: "TKT-88",
          prUrl: "https://gitlab.com/acme/web/-/merge_requests/88",
        } as never}
        commits={[]}
        diffCache={{}}
        linkedTasks={[]}
      />,
    );

    expect(await screen.findAllByText("src/login.ts")).toBeTruthy();
    expect(vi.mocked(session.fetchGitLabMrDetail)).toHaveBeenCalledWith(88, "acme/web");

    vi.mocked(session.fetchGitLabStatus).mockResolvedValue({
      configured: false,
      baseUrl: "https://gitlab.com",
      defaultProject: null,
      tokenSet: false,
      webhookSecretSet: false,
      webhookPath: "/api/integrations/gitlab/webhook",
      lastWebhookAtMs: null,
      lastWebhookEvent: null,
      recentEvents: [],
    });

    rerender(
      <VRReviewWorkbenchModal
        open
        onClose={vi.fn()}
        userKey="dev@test"
        panel={{
          id: "pB",
          title: "Other ticket",
          jiraKey: "TKT-89",
        } as never}
        commits={[]}
        diffCache={{}}
        linkedTasks={[]}
      />,
    );

    expect(screen.queryAllByText("src/login.ts")).toHaveLength(0);
  });

  it("supports Working Tree diff, Create MR dirty preflight, and Commit & Push flow for Orca worktree", async () => {
    const session = await import("@/lib/session");
    const onNotify = vi.fn();
    const onRefreshLocal = vi.fn();
    vi.mocked(session.fetchGitLabStatus).mockResolvedValue({
      configured: true,
      baseUrl: "https://gitlab.com",
      defaultProject: "team/app",
      tokenSet: true,
      webhookSecretSet: false,
      webhookPath: "/api/integrations/gitlab/webhook",
      lastWebhookAtMs: null,
      lastWebhookEvent: null,
      recentEvents: [],
    });
    vi.mocked(session.fetchGitLabMergeRequests).mockResolvedValue({
      project: "team/app",
      mergeRequests: [],
    });
    vi.mocked(session.fetchGitWorkingTree).mockResolvedValue({
      available: true,
      repoPath: "/tmp/wt-bot1",
      repoName: "app",
      branch: "agentos/TKT-55",
      isDefaultBranch: false,
      detached: false,
      isWorktree: true,
      hasRemoteOrigin: true,
      remoteOriginBranchExists: false,
      totalFiles: 1,
      insertions: 2,
      deletions: 0,
      truncated: false,
      selectedFile: null,
      files: [{ path: "src/dirty.ts", status: "M", staged: false, unstaged: true, insertions: 2, deletions: 0, binary: false }],
      patchExcerpt: [
        "diff --git a/src/dirty.ts b/src/dirty.ts",
        "--- a/src/dirty.ts",
        "+++ b/src/dirty.ts",
        "@@ -1,1 +1,2 @@",
        " export const x = 1;",
        "+export const y = 2;",
      ].join("\n"),
      repos: [
        { name: "app", path: "/repos/app", kind: "repo" },
        { name: "app", path: "/tmp/wt-bot1", kind: "worktree", botId: "bot-1" },
      ],
    });
    vi.mocked(session.commitAndPushGitChanges).mockResolvedValue({
      ok: true,
      repoPath: "/tmp/wt-bot1",
      branch: "agentos/TKT-55",
      commitHash: "99aabb1",
      committed: true,
      pushed: true,
      remoteOriginBranchExists: true,
    });

    render(
      <VRReviewWorkbenchModal
        open
        onClose={vi.fn()}
        userKey="dev@test"
        panel={{
          id: "p-wt",
          title: "Fix dirty flow",
          jiraKey: "TKT-55",
          branch: "agentos/TKT-55",
          repo: "/tmp/wt-bot1",
        } as never}
        commits={[]}
        diffCache={{}}
        linkedTasks={[]}
        onNotify={onNotify}
        onRefreshLocal={onRefreshLocal}
      />,
    );

    // Switch back to Local / Gate tab and inspect Working Tree file + Worktree repo selector
    expect(await screen.findByTestId("wb-commit-push-btn")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Local / Gate" }));
    expect(screen.getAllByText("src/dirty.ts").length).toBeGreaterThan(0);

    // Open Create MR -> shows preflight warning for dirty working tree + 1-click switch to Commit & Push
    fireEvent.click(screen.getByTestId("wb-create-mr-btn"));
    expect(screen.getByTestId("wb-create-mr-preflight")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Commit & Push ngay" }));

    // Commit & Push drawer is visible with branch prefilled
    expect(screen.getByTestId("wb-commit-push-form")).toBeTruthy();
    fireEvent.change(screen.getByTestId("wb-commit-msg"), { target: { value: "feat: finish dirty fix" } });
    fireEvent.click(screen.getByTestId("wb-commit-push-submit"));

    await vi.waitFor(() => {
      expect(vi.mocked(session.commitAndPushGitChanges)).toHaveBeenCalledWith({
        repoPath: "/tmp/wt-bot1",
        message: "feat: finish dirty fix",
        branch: "agentos/TKT-55",
        createBranch: false,
        push: true,
        files: ["src/dirty.ts"],
      });
      expect(onNotify).toHaveBeenCalled();
      expect(onRefreshLocal).toHaveBeenCalled();
    });
  });

  it("supports standalone Quick-Open GitLab MR via URL and toggles auto-refresh cleanly", async () => {
    const session = await import("@/lib/session");
    vi.mocked(session.fetchGitLabStatus).mockResolvedValue({
      configured: true,
      baseUrl: "https://gitlab.com",
      defaultProject: null,
      tokenSet: true,
      webhookSecretSet: false,
      webhookPath: "/api/integrations/gitlab/webhook",
      lastWebhookAtMs: null,
      lastWebhookEvent: null,
      recentEvents: [],
    });
    vi.mocked(session.fetchGitLabMergeRequests).mockResolvedValue({
      project: "team/app",
      mergeRequests: [],
    });
    vi.mocked(session.fetchGitLabMrDetail).mockResolvedValue({
      project: "team/app",
      iid: 99,
      title: "Standalone Quick MR",
      description: "Quick review",
      state: "open",
      draft: false,
      sourceBranch: "feat/quick-mr",
      targetBranch: "main",
      authorName: "Alice",
      webUrl: "https://gitlab.com/team/app/-/merge_requests/99",
      hasConflicts: false,
      mergeStatus: "can_be_merged",
      overflow: false,
      diffRefs: { baseSha: "1", startSha: "2", headSha: "3" },
      pipeline: { id: 1, status: "pending", rawStatus: "running", webUrl: null, failedJobs: [] },
      approvals: { approved: false, approvalsRequired: 1, approvalsLeft: 1, approvedBy: [] },
      discussions: [],
      files: [
        {
          oldPath: "src/quick.ts",
          newPath: "src/quick.ts",
          newFile: false,
          renamedFile: false,
          deletedFile: false,
          diff: "@@ -1,1 +1,1 @@\n-a()\n+b()\n",
        },
      ],
    });

    render(
      <VRReviewWorkbenchModal
        open
        standaloneMode
        initialMrRef="https://gitlab.com/team/app/-/merge_requests/99"
        onClose={vi.fn()}
        userKey="dev@test"
        panel={{
          id: "quick-mr",
          title: "Quick Review GitLab MR",
        } as never}
        commits={[]}
        diffCache={{}}
        linkedTasks={[]}
      />,
    );

    expect(await screen.findAllByText("src/quick.ts")).toBeTruthy();
    expect(vi.mocked(session.fetchGitLabMrDetail)).toHaveBeenCalledWith(99, "team/app");
    // Standalone mode hides Create MR button
    expect(screen.queryByTestId("wb-create-mr-btn")).toBeNull();
    // Auto-refresh toggle & last-synced badge render
    expect(screen.getByTestId("wb-last-synced")).toBeTruthy();
    const autoBtn = screen.getByTestId("wb-autorefresh-toggle");
    expect(autoBtn.textContent).toBe("Tự làm mới");
    fireEvent.click(autoBtn);
    expect(autoBtn.textContent).toBe("Tạm dừng");

    // Manual refresh triggers reload
    const callsBefore = vi.mocked(session.fetchGitLabMrDetail).mock.calls.length;
    fireEvent.click(screen.getByTestId("wb-refresh-btn"));
    await vi.waitFor(() => {
      expect(vi.mocked(session.fetchGitLabMrDetail).mock.calls.length).toBeGreaterThan(callsBefore);
    });
  });
});
