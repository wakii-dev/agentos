import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import type { BotBubble } from "@/lib/companyTypes";
import type { GitCommitDiff, GitCommitFeed } from "@/lib/session";
import { extractJiraKeysFromCommit, VRGitCommitFeedWidgetBody } from "./VRGitCommitFeedWidgetBody";

const fetchGitCommitFeedMock = vi.hoisted(() =>
  vi.fn<(opts?: { repoPath?: string; limit?: number }) => Promise<GitCommitFeed>>(),
);
const fetchGitCommitDiffMock = vi.hoisted(() =>
  vi.fn<(hash: string, opts?: { repoPath?: string }) => Promise<GitCommitDiff>>(),
);

vi.mock("@/lib/session", () => ({
  fetchGitCommitFeed: fetchGitCommitFeedMock,
  fetchGitCommitDiff: fetchGitCommitDiffMock,
}));

const sampleBots: BotBubble[] = [
  {
    id: "bot-1",
    name: "Alpha Dev",
    kind: "chat",
    repo: "payments",
    status: "working",
    sessions: [],
  },
];

describe("VRGitCommitFeedWidgetBody", () => {
  beforeEach(() => {
    fetchGitCommitFeedMock.mockReset();
    fetchGitCommitDiffMock.mockReset();
  });

  it("renders live commits, active bot count, search filter, and expands inline commit diff", async () => {
    fetchGitCommitFeedMock.mockResolvedValue({
      available: true,
      repoPath: "/repos/payments",
      repoName: "payments",
      branch: "feat/pay-101",
      dirtyCount: 2,
      repos: [
        { name: "payments", path: "/repos/payments" },
        { name: "agentos", path: "/repos/agentos" },
      ],
      commits: [
        {
          hash: "abcdef1234567890abcdef1234567890abcdef12",
          shortHash: "abcdef1",
          author: "An Nguyen",
          authorInitials: "AN",
          timestamp: "2026-12-31T01:40:00Z",
          relativeTime: "5 minutes ago",
          refs: ["HEAD -> feat/pay-101"],
          subject: "feat(pay): add retry backoff guard",
          filesChanged: 2,
          insertions: 18,
          deletions: 4,
        },
        {
          hash: "11223344556677889900aabbccddeeff11223344",
          shortHash: "1122334",
          author: "Minh Tran",
          authorInitials: "MT",
          timestamp: "2026-12-31T01:10:00Z",
          relativeTime: "35 minutes ago",
          refs: [],
          subject: "fix(ui): align gate badge spacing",
          filesChanged: 1,
          insertions: 3,
          deletions: 2,
        },
      ],
    });

    fetchGitCommitDiffMock.mockResolvedValue({
      available: true,
      hash: "abcdef1234567890abcdef1234567890abcdef12",
      patchExcerpt: [
        "diff --git a/src/retry.ts b/src/retry.ts",
        "@@ -1,2 +1,3 @@",
        "-const retries = 2;",
        "+const retries = 5;",
      ].join("\n"),
      truncated: false,
    });

    const onSelectBot = vi.fn();
    const onOpenJiraKey = vi.fn();
    render(
      <VRGitCommitFeedWidgetBody
        bots={sampleBots}
        onSelectBot={onSelectBot}
        onOpenJiraKey={onOpenJiraKey}
      />,
    );

    expect(await screen.findByTestId("git-commit-row-abcdef1")).toBeTruthy();
    expect(screen.getByTestId("git-feed-branch").textContent).toBe("feat/pay-101");
    expect(screen.getByTestId("git-feed-active-bots")).toBeTruthy();

    fireEvent.click(screen.getByTestId("git-feed-active-bots"));
    expect(onSelectBot).toHaveBeenCalledWith(sampleBots[0]);

    // Auto-matched Jira key badge from ref opens linked Task Chat without toggling commit diff
    const jiraBadge = screen.getByTestId("git-commit-jira-abcdef1-PAY-101");
    fireEvent.click(jiraBadge);
    expect(onOpenJiraKey).toHaveBeenCalledWith(
      "PAY-101",
      expect.objectContaining({ shortHash: "abcdef1" }),
    );
    expect(screen.queryByTestId("git-commit-diff-abcdef1")).toBeNull();

    // Filter commits by message
    fireEvent.change(screen.getByTestId("git-feed-search"), { target: { value: "backoff" } });
    expect(screen.getByTestId("git-commit-row-abcdef1")).toBeTruthy();
    expect(screen.queryByTestId("git-commit-row-1122334")).toBeNull();

    // Expand commit to load real inline diff
    fireEvent.click(screen.getByText("feat(pay): add retry backoff guard"));
    expect(await screen.findByTestId("git-commit-diff-abcdef1")).toBeTruthy();
    expect(await screen.findByText("+const retries = 5;")).toBeTruthy();
    expect(fetchGitCommitDiffMock).toHaveBeenCalledWith(
      "abcdef1234567890abcdef1234567890abcdef12",
      undefined,
    );
  });

  it("shows honest unavailable state when repository is inaccessible", async () => {
    fetchGitCommitFeedMock.mockResolvedValue({
      available: false,
      repoPath: "",
      repoName: "",
      branch: "",
      dirtyCount: 0,
      repos: [],
      commits: [],
      reason: "Selected directory is not a git repository.",
    });

    render(<VRGitCommitFeedWidgetBody bots={[]} />);
    expect(await screen.findByTestId("git-feed-unavailable")).toBeTruthy();
    expect(screen.getByTestId("git-feed-unavailable").textContent).toContain(
      "Selected directory is not a git repository.",
    );
  });

  it("extracts Jira keys cleanly from commit subjects and branch refs while ignoring non-Jira prefixes", () => {
    expect(
      extractJiraKeysFromCommit({
        subject: "feat(PAY-204): enforce UTF-8 & SHA-256 webhook check",
        refs: ["HEAD -> feat/pay-204", "origin/ops-12"],
      }),
    ).toEqual(["PAY-204", "OPS-12"]);
  });
});
