import { describe, expect, it } from "vitest";
import {
  extractFailedJobExcerpt,
  extractTicketKeys,
  isBlockedMetadataOrLoopbackHost,
  isValidDiscussionId,
  isValidGitLabProjectRef,
  isValidJobId,
  isValidMrIid,
  mergeDeliveryPatch,
  normalizeGitLabWebhookEvent,
  parseGitLabRemoteUrl,
  resolveEffectiveGitLabBaseUrl,
  resolveProjectFromRepos,
  sanitizeHttpUrl,
  sanitizeReviewScopeKey,
  sanitizeReviewStateEntry,
  verifyGitLabWebhookToken,
} from "../../gitlabIntegration.mjs";
import {
  classifyDiffFile,
  formatAskOnLinePrompt,
  formatCiFailurePrompt,
  formatOpenThreadsPrompt,
  parseGitLabMrIidFromUrl,
  parseGitLabMrRefFromUrl,
} from "./diffReview";

describe("gitlabIntegration helpers", () => {
  it("verifies webhook tokens in constant time and fails closed", () => {
    expect(verifyGitLabWebhookToken("abc", "")).toEqual({ ok: false, reason: "not_configured" });
    expect(verifyGitLabWebhookToken("", "secret")).toEqual({ ok: false, reason: "missing" });
    expect(verifyGitLabWebhookToken("wrong", "secret")).toEqual({ ok: false, reason: "invalid" });
    expect(verifyGitLabWebhookToken("secret", "secret")).toEqual({ ok: true });
  });

  it("sanitizes http/https URLs and blocks credentials or non-http schemes", () => {
    expect(sanitizeHttpUrl("https://gitlab.com/acme/repo/-/merge_requests/12")).toBe(
      "https://gitlab.com/acme/repo/-/merge_requests/12",
    );
    expect(sanitizeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(sanitizeHttpUrl("https://user:pass@gitlab.com/repo")).toBeNull();
    expect(sanitizeHttpUrl("")).toBeNull();
  });

  it("blocks metadata and loopback hosts", () => {
    expect(isBlockedMetadataOrLoopbackHost("localhost")).toBe(true);
    expect(isBlockedMetadataOrLoopbackHost("127.0.0.1")).toBe(true);
    expect(isBlockedMetadataOrLoopbackHost("169.254.169.254")).toBe(true);
    expect(isBlockedMetadataOrLoopbackHost("metadata.google.internal")).toBe(true);
    expect(isBlockedMetadataOrLoopbackHost("gitlab.com")).toBe(false);
  });

  it("validates project refs, MR IIDs, job IDs, and discussion IDs", () => {
    expect(isValidGitLabProjectRef("acme/agentos")).toBe(true);
    expect(isValidGitLabProjectRef("../etc/passwd")).toBe(false);
    expect(isValidMrIid(42)).toBe(true);
    expect(isValidMrIid(0)).toBe(false);
    expect(isValidMrIid(-1)).toBe(false);
    expect(isValidJobId(123456)).toBe(true);
    expect(isValidJobId("abc")).toBe(false);
    expect(isValidDiscussionId("abcd1234_ef")).toBe(true);
    expect(isValidDiscussionId("../x")).toBe(false);
  });

  it("parses SSH and HTTPS git remote URLs and resolves matching repo project", () => {
    expect(parseGitLabRemoteUrl("git@gitlab.com:acme/platform/agentos.git")).toEqual({
      baseUrl: "https://gitlab.com",
      host: "gitlab.com",
      project: "acme/platform/agentos",
    });
    expect(parseGitLabRemoteUrl("https://user:token@git.corp.io/team/api.git")).toEqual({
      baseUrl: "https://git.corp.io",
      host: "git.corp.io",
      project: "team/api",
    });
    expect(parseGitLabRemoteUrl("ssh://git@gitlab.com:2222/acme/web.git")).toEqual({
      baseUrl: "https://gitlab.com",
      host: "gitlab.com",
      project: "acme/web",
    });
    expect(parseGitLabRemoteUrl("https://localhost/acme/repo.git")).toBeNull();
    expect(parseGitLabRemoteUrl("git@gitlab.com:../etc/passwd.git")).toBeNull();

    const repos = [
      { id: "r1", displayName: "api", path: "/repos/api", gitRemoteIdentity: { remoteUrl: "git@gitlab.com:acme/api.git" } },
      { id: "r2", displayName: "ui", path: "/repos/ui", gitRemoteIdentity: { remoteUrl: "https://gitlab.com/acme/ui.git" } },
    ];
    expect(resolveProjectFromRepos(repos, "/repos/ui", "gitlab.com")?.project).toBe("acme/ui");
    expect(resolveProjectFromRepos(repos, "api", "gitlab.com")?.project).toBe("acme/api");
  });

  it("enforces allowedHosts for multi-host baseUrl and sanitizes review state", () => {
    const cfg = { baseUrl: "https://gitlab.com", allowedHosts: ["gitlab.com", "git.corp.io"] };
    expect(resolveEffectiveGitLabBaseUrl(cfg, "https://git.corp.io")).toBe("https://git.corp.io");
    expect(resolveEffectiveGitLabBaseUrl(cfg, "https://evil.example.com")).toBe("https://gitlab.com");
    expect(resolveEffectiveGitLabBaseUrl(cfg, "https://127.0.0.1")).toBe("https://gitlab.com");

    expect(sanitizeReviewScopeKey("gl_acme/repo_12")).toBe("gl_acme/repo_12");
    expect(sanitizeReviewScopeKey("../bad scope")).toBeNull();
    const cleaned = sanitizeReviewStateEntry({
      viewedFiles: ["src/a.ts", "src/a.ts", ""],
      drafts: [{ id: "d1", body: "Fix null", kind: "invalid", side: "old", lineNo: 12 }],
    });
    expect(cleaned.viewedFiles).toEqual(["src/a.ts"]);
    expect((cleaned.drafts[0] as { kind: string; side: string }).kind).toBe("fix");
    expect((cleaned.drafts[0] as { kind: string; side: string }).side).toBe("old");
  });

  it("strips ANSI codes and keeps the tail of failed job logs", () => {
    const raw = "\u001b[32mline1\u001b[0m\nsection_start:123:build\n\u001b[31mERROR: test failed\u001b[0m\nsection_end:123:build\n";
    const out = extractFailedJobExcerpt(raw, 10);
    expect(out).toContain("ERROR: test failed");
    expect(out).not.toContain("\u001b[");
    expect(out).not.toContain("section_start:");
  });

  it("extracts matching ticket IDs and Jira-style keys", () => {
    const res = extractTicketKeys(["TKT-12", "BUG-99"], "feat/tkt-12-review-ui", "Fix OPS-7");
    expect(res.matchedTicketIds).toEqual(["TKT-12"]);
    expect(res.candidateKeys).toContain("OPS-7");
  });

  it("normalizes merge_request, pipeline, and job webhooks and ignores unsupported events", () => {
    const mr = normalizeGitLabWebhookEvent("Merge Request Hook", {
      object_kind: "merge_request",
      project: { path_with_namespace: "acme/agentos" },
      object_attributes: {
        iid: 18,
        state: "opened",
        draft: true,
        source_branch: "feat/TKT-12",
        title: "Draft: TKT-12 review workbench",
        url: "https://gitlab.com/acme/agentos/-/merge_requests/18",
      },
    });
    expect(mr?.event).toBe("merge_request");
    expect(mr?.patch.prNumber).toBe(18);
    expect(mr?.patch.prState).toBe("draft");

    const pipe = normalizeGitLabWebhookEvent("Pipeline Hook", {
      object_kind: "pipeline",
      object_attributes: { id: 77, status: "failed", ref: "feat/TKT-12" },
      project: { web_url: "https://gitlab.com/acme/agentos" },
      builds: [
        { stage: "build", name: "compile", status: "success" },
        { stage: "test", name: "vitest", status: "failed" },
      ],
    });
    expect(pipe?.patch.buildStatus).toBe("passing");
    expect(pipe?.patch.testStatus).toBe("failing");

    expect(normalizeGitLabWebhookEvent("Tag Push Hook", { object_kind: "tag_push" })).toBeNull();
  });

  it("merges delivery patches safely while preserving previous values", () => {
    const merged = mergeDeliveryPatch(
      { prNumber: 5, prState: "open", buildStatus: "passing" },
      { testStatus: "failing", ciUrl: "javascript:bad()" },
      1000,
    );
    expect(merged.prNumber).toBe(5);
    expect(merged.prState).toBe("open");
    expect(merged.buildStatus).toBe("passing");
    expect(merged.testStatus).toBe("failing");
    expect(merged.ciUrl).toBeNull();
    expect(merged.updatedAtMs).toBe(1000);
  });
});

describe("diffReview workbench helpers", () => {
  it("classifies files into core, test, and noise priorities", () => {
    expect(classifyDiffFile("src/components/App.tsx")).toBe("core");
    expect(classifyDiffFile("src/lib/diffReview.test.ts")).toBe("test");
    expect(classifyDiffFile("package-lock.json")).toBe("noise");
    expect(classifyDiffFile("dist/bundle.min.js")).toBe("noise");
  });

  it("formats open threads, CI failure, and ask-on-line prompts", () => {
    const thPrompt = formatOpenThreadsPrompt(
      [{ filePath: "src/a.ts", lineNo: 10, authorName: "An", body: "Check null case" }],
      { jiraKey: "TKT-12", mrIid: 18 },
    );
    expect(thPrompt).toContain("MR !18");
    expect(thPrompt).toContain("src/a.ts:10");

    const ciPrompt = formatCiFailurePrompt({
      mrIid: 18,
      jobName: "vitest",
      stage: "test",
      logExcerpt: "AssertionError: expected true",
    });
    expect(ciPrompt).toContain("vitest");
    expect(ciPrompt).toContain("AssertionError");

    const askPrompt = formatAskOnLinePrompt({
      filePath: "src/a.ts",
      lineNo: 5,
      codeLine: "const x = foo?.bar;",
      question: "Could foo be undefined here?",
    });
    expect(askPrompt).toContain("src/a.ts:5");
    expect(askPrompt).toContain("Could foo be undefined here?");
  });

  it("parses GitLab MR project and IID accurately from MR URLs", () => {
    expect(parseGitLabMrRefFromUrl("https://gitlab.com/acme/repo/-/merge_requests/42")).toEqual({
      project: "acme/repo",
      iid: 42,
    });
    expect(parseGitLabMrRefFromUrl("https://git.corp.io/team/sub/repo/-/merge_requests/7/diffs#note_1")).toEqual({
      project: "team/sub/repo",
      iid: 7,
    });
    expect(parseGitLabMrRefFromUrl("https://gitlab.com/../secret/-/merge_requests/7")).toBeNull();
    expect(parseGitLabMrIidFromUrl("https://gitlab.com/acme/repo/-/merge_requests/42")).toBe(42);
    expect(parseGitLabMrIidFromUrl("https://git.corp.io/team/sub/repo/-/merge_requests/7/diffs#note_1")).toBe(7);
    expect(parseGitLabMrIidFromUrl("https://github.com/acme/repo/pull/12")).toBeNull();
    expect(parseGitLabMrIidFromUrl("")).toBeNull();
    expect(parseGitLabMrIidFromUrl(null)).toBeNull();
  });
});
