/**
 * Phiên đăng nhập local (Phase 1 auth, spec company-live-map R-1).
 * Mọi call /auth/* đi qua đây — page/component không fetch trực tiếp.
 * Cookie `agentos_session` là httpOnly + SameSite=Strict; FE chỉ cần
 * `credentials: "include"` (same-origin qua Vite proxy `/api` → api).
 * Bất kỳ call nào 401 coi như hết phiên → trả null, App render Login.
 */

export type Me = { email: string; role: string };

import type { BotTask, HistoryMessage, PendingGate } from "@/lib/companyTypes";

const API_BASE = "/api";

async function parseMe(res: Response): Promise<Me | null> {
  if (res.status === 401) return null;
  if (!res.ok) throw new Error(`auth/me ${res.status}`);
  const body = (await res.json()) as Me;
  return body;
}

/** Hỏi phiên hiện tại. null = chưa đăng nhập / phiên hết hạn (7 ngày tuyệt đối). */
export async function fetchMe(): Promise<Me | null> {
  const res = await fetch(`${API_BASE}/auth/me`, { credentials: "include" });
  return parseMe(res);
}

export async function login(email: string, password: string): Promise<Me> {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) throw new Error(res.status === 429 ? "rate_limited" : "bad_credentials");
  const body = (await res.json()) as { user: Me };
  return body.user;
}

export async function loginWithFirebaseIdToken(idToken: string): Promise<Me> {
  const res = await fetch(`${API_BASE}/auth/firebase`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ idToken }),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `firebase_auth ${res.status}`));
  }
  const body = (await res.json()) as { user: Me };
  return body.user;
}

export async function logout(): Promise<void> {
  await fetch(`${API_BASE}/auth/logout`, { method: "POST", credentials: "include" });
}

/** Quản trị user (admin) — rbac: users.list / users.create (backend 403 nếu member). */
export type UserRow = { email: string; display_name: string; role: string; created_at: string };

export async function listUsers(): Promise<UserRow[]> {
  const res = await fetch(`${API_BASE}/auth/users`, { credentials: "include" });
  if (!res.ok) throw new Error(res.status === 403 ? "forbidden" : `users ${res.status}`);
  const body = (await res.json()) as { users: UserRow[] };
  return body.users;
}

export async function createUser(email: string, password: string, role: string): Promise<void> {
  const res = await fetch(`${API_BASE}/auth/users`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email, password, role }),
  });
  if (!res.ok) throw new Error(res.status === 409 ? "duplicate" : res.status === 403 ? "forbidden" : `create ${res.status}`);
}

/** Organizations — dự án (nhân viên portal + repos + bots orca). */
export type OrgRow = {
  id: string;
  name: string;
  run_id: string;
  created_by: string;
  autonomy_bypass_gate?: boolean;
  members: { email: string; org_role: string }[];
  repos: { id: string; name: string; url: string; path?: string; mr_target_branch?: string }[];
};

export async function fetchOrgs(): Promise<OrgRow[]> {
  const res = await fetch(`${API_BASE}/orgs`, { credentials: "include" });
  if (!res.ok) throw new Error(`orgs ${res.status}`);
  const body = (await res.json()) as { orgs: OrgRow[] };
  return body.orgs ?? [];
}

export async function createOrg(name: string): Promise<{ id: string; runId: string }> {
  const res = await fetch(`${API_BASE}/orgs`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ name }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `org ${res.status}`);
  }
  return (await res.json()) as { id: string; runId: string };
}

export async function addOrgMember(orgId: string, email: string): Promise<void> {
  const res = await fetch(`${API_BASE}/orgs/${orgId}/members`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `member ${res.status}`);
  }
}

export async function addOrgRepo(orgId: string, repoId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/orgs/${orgId}/repos`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ repoId }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `org repo ${res.status}`);
  }
}

/** Checkout git orca biết (repo.list) — nguồn gắn repo vào org. */
export type OrcaRepo = {
  orcaRepoId: string;
  name: string;
  path: string;
  url: string;
  environment?: string | null;
  _env?: string | null;
};

export async function fetchOrcaRepos(): Promise<OrcaRepo[]> {
  const res = await fetch(`${API_BASE}/orca/repos`, { credentials: "include" });
  if (!res.ok) throw new Error(`orca repos ${res.status}`);
  const body = (await res.json()) as { repos: OrcaRepo[] };
  return body.repos ?? [];
}

export type OrcaEnvironment = {
  id: string;
  name: string;
  hostPlatform?: string | null;
  endpoint?: string | null;
  runtimeId?: string | null;
  createdAt?: number | string | null;
  updatedAt?: number | string | null;
  lastUsedAt?: number | string | null;
  online?: boolean | null;
  error?: string | null;
};

export async function fetchOrcaEnvironments(): Promise<OrcaEnvironment[]> {
  const res = await fetch(`${API_BASE}/orca/environments`, { credentials: "include" });
  if (!res.ok) throw new Error(await readApiError(res, `environments ${res.status}`));
  const body = (await res.json()) as { environments?: OrcaEnvironment[] };
  return body.environments ?? [];
}

export async function addOrcaEnvironment(input: {
  name: string;
  pairingCode: string;
}): Promise<{
  ok: boolean;
  environment: OrcaEnvironment | null;
  updatedExisting?: boolean;
  environments: OrcaEnvironment[];
}> {
  const res = await fetch(`${API_BASE}/orca/environments`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `pair ${res.status}`));
  }
  return (await res.json()) as {
    ok: boolean;
    environment: OrcaEnvironment | null;
    updatedExisting?: boolean;
    environments: OrcaEnvironment[];
  };
}

export async function removeOrcaEnvironment(selector: string): Promise<{
  ok: boolean;
  environments: OrcaEnvironment[];
}> {
  const res = await fetch(`${API_BASE}/orca/environments/${encodeURIComponent(selector)}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `unpair ${res.status}`));
  }
  return (await res.json()) as {
    ok: boolean;
    environments: OrcaEnvironment[];
  };
}

export type OrcaPairingOffer = {
  available: boolean;
  scope?: string | null;
  pairingUrl?: string | null;
  endpoint?: string | null;
  deviceId?: string | null;
  webClientUrl?: string | null;
  reason?: string | null;
  guidance?: string | null;
};

export async function createOrcaPairingOffer(input?: {
  address?: string;
  rotate?: boolean;
  mobile?: boolean;
}): Promise<OrcaPairingOffer> {
  const res = await fetch(`${API_BASE}/orca/pair`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input ?? {}),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `pair offer ${res.status}`));
  }
  return (await res.json()) as OrcaPairingOffer;
}

/** Danh sách bots/agents/terminals thật trên Orca cho trang Cài đặt > Bots. */
export type OrcaBotRow = {
  id: string;
  name: string;
  kind: "chat" | "terminal";
  agent?: string | null;
  status: string;
  repo: string;
  environment?: string | null;
  role?: string;
  draining?: boolean;
  standby?: boolean;
};

export async function fetchOrcaBots(): Promise<OrcaBotRow[]> {
  const res = await fetch(`${API_BASE}/company/live`, { credentials: "include" });
  if (!res.ok) throw new Error(await readApiError(res, `live ${res.status}`));
  const body = (await res.json()) as { bots?: OrcaBotRow[] };
  return (body.bots ?? []).map((b) => ({
    id: b.id,
    name: b.name,
    kind: b.kind === "terminal" ? "terminal" : "chat",
    agent: b.agent ?? null,
    status: b.status || "idle",
    repo: b.repo || "",
    environment: b.environment ?? null,
    role: b.role,
    draining: b.draining,
    standby: b.standby,
  }));
}

export async function addOrgRepoOrca(orgId: string, orcaRepoId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/orgs/${orgId}/repos`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ orcaRepoId }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `org repo ${res.status}`);
  }
}

/** Bot gắn project (org_bots) — B chốt: bot gắn liền project. */
export type OrgBot = { id: string; title: string; added_at: string };

export async function fetchOrgBots(orgId: string): Promise<OrgBot[]> {
  const res = await fetch(`${API_BASE}/orgs/${orgId}/bots`, { credentials: "include" });
  if (!res.ok) throw new Error(`org bots ${res.status}`);
  const body = (await res.json()) as { bots: OrgBot[] };
  return body.bots ?? [];
}

export async function addOrgBot(orgId: string, botId: string, title: string): Promise<void> {
  const res = await fetch(`${API_BASE}/orgs/${orgId}/bots`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ botId, title }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `org bot ${res.status}`);
  }
}

export async function removeOrgBot(orgId: string, botId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/orgs/${orgId}/bots/${botId}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `org bot ${res.status}`);
  }
}

/** Bot sống trên map (chat agents từ agent.list) — để owner chọn gắn org. */ // naming-ignore: tên field/key của orca
export type LiveBot = { id: string; name: string };

export async function fetchLiveBots(): Promise<LiveBot[]> {
  const res = await fetch(`${API_BASE}/company/live`, { credentials: "include" });
  if (!res.ok) throw new Error(await readApiError(res, `live ${res.status}`));
  const body = (await res.json()) as { bots?: { id: string; name: string }[] };
  return (body.bots ?? []).map((b) => ({ id: b.id, name: b.name }));
}

/** Task nhân viên đã yêu cầu — status live từ orca. */
export type MyTask = {
  taskId: string;
  title: string;
  orgId: string;
  createdBy: string;
  status: string;
  result: string | null;
};

export async function fetchMyTasks(): Promise<MyTask[]> {
  const res = await fetch(`${API_BASE}/orgs/my/tasks`, { credentials: "include" });
  if (!res.ok) throw new Error(`my tasks ${res.status}`);
  const body = (await res.json()) as { tasks: MyTask[] };
  return body.tasks ?? [];
}

export type ChatInfo = {
  id: string;
  kind: string;
  state: string;
  title: string;
  lastAssistantMessage: string | null;
  messages?: HistoryMessage[];
  updatedAt: number;
};

export type SendChatResult = {
  ok?: boolean;
  mode?: string;
  reply?: string;
  pending?: boolean;
  state?: string;
  targetId?: string;
  kind?: string;
};

export async function sendChat(sessionId: string, text: string): Promise<SendChatResult> {
  const res = await fetch(`${API_BASE}/chat/${sessionId}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new Error(await readApiError(res, `chat ${res.status}`));
  return (await res.json().catch(() => ({ ok: true }))) as SendChatResult;
}

export async function sendChatStream(
  sessionId: string,
  text: string,
  onDelta: (chunk: string) => void,
  opts?: {
    signal?: AbortSignal;
    onAck?: (info: { mode?: string; targetId?: string; kind?: string }) => void;
  },
): Promise<SendChatResult> {
  const res = await fetch(`${API_BASE}/chat/${encodeURIComponent(sessionId)}/stream`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ text }),
    signal: opts?.signal,
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `chat ${res.status}`));
  }
  const ct = res.headers.get("content-type") || "";
  if (!ct.includes("text/event-stream") || !res.body) {
    return (await res.json().catch(() => ({ ok: true }))) as SendChatResult;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let accumulated = "";
  let finalResult: SendChatResult = { ok: true };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";
    for (const frame of frames) {
      for (const line of frame.split("\n")) {
        if (!line.startsWith("data:")) continue;
        const raw = line.slice(5).trim();
        if (!raw) continue;
        let evt: {
          type?: string;
          text?: string;
          reply?: string;
          mode?: string;
          detail?: string;
          pending?: boolean;
          state?: string;
          targetId?: string;
          kind?: string;
        };
        try {
          evt = JSON.parse(raw) as typeof evt;
        } catch {
          continue;
        }
        if (evt.type === "ack") {
          opts?.onAck?.({ mode: evt.mode, targetId: evt.targetId, kind: evt.kind });
        } else if (evt.type === "delta" && typeof evt.text === "string" && evt.text.length > 0) {
          accumulated += evt.text;
          onDelta(evt.text);
        } else if (evt.type === "done") {
          finalResult = {
            ok: true,
            mode: evt.mode,
            reply: typeof evt.reply === "string" ? evt.reply : accumulated || undefined,
            pending: evt.pending,
            state: evt.state,
            targetId: evt.targetId,
            kind: evt.kind,
          };
        } else if (evt.type === "error") {
          throw new Error(evt.detail || "Orca stream error");
        }
      }
    }
  }

  if (!finalResult.reply && accumulated) {
    finalResult.reply = accumulated;
  }
  return finalResult;
}

export async function getChat(sessionId: string): Promise<ChatInfo> {
  const res = await fetch(`${API_BASE}/chat/${sessionId}`, { credentials: "include" });
  if (!res.ok) throw new Error(`chat ${res.status}`);
  return (await res.json()) as ChatInfo;
}

export type GeneratedTicketDraft = {
  title: string;
  route: HarnessRoute;
  spec: string;
  phases: { key: string; title: string; kind: string; checkpoint: boolean }[];
};

export async function hydrateWorkspace(payload: {
  tickets?: unknown[];
  tasks?: unknown[];
  gates?: unknown[];
  gateDecisions?: unknown[];
  botChats?: Record<string, HistoryMessage[]>;
}): Promise<{ ok: boolean; restoredTickets: number; restoredTasks: number; restoredGates: number; restoredChats: number }> {
  const res = await fetch(`${API_BASE}/workspace/hydrate`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await readApiError(res, `hydrate ${res.status}`));
  return (await res.json()) as {
    ok: boolean;
    restoredTickets: number;
    restoredTasks: number;
    restoredGates: number;
    restoredChats: number;
  };
}

export async function seedOnboardingSample(): Promise<{
  ok: boolean;
  seeded: boolean;
  ticketsCount: number;
  gatesCount: number;
}> {
  const res = await fetch(`${API_BASE}/onboarding/seed`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) throw new Error(await readApiError(res, `seed ${res.status}`));
  return (await res.json()) as {
    ok: boolean;
    seeded: boolean;
    ticketsCount: number;
    gatesCount: number;
  };
}

/** Gates chờ duyệt toàn công ty (bot_detail — đọc live từ orca). */
export type GatesInfo = { gates: PendingGate[]; count: number };

export async function fetchGates(): Promise<GatesInfo> {
  const res = await fetch(`${API_BASE}/company/gates`, { credentials: "include" });
  if (!res.ok) throw new Error(`gates ${res.status}`);
  return (await res.json()) as GatesInfo;
}

/** Duyệt gate: coordinator terminal → resolve trực tiếp; chat bot → relay qua chat. */
export async function resolveGate(
  gateId: string,
  resolution: string,
  note?: string,
): Promise<{ mode: string; note?: string }> {
  const payload: { resolution: string; note?: string } = { resolution };
  if (note && note.trim()) payload.note = note.trim();
  const res = await fetch(`${API_BASE}/company/gates/${gateId}/resolve`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `resolve ${res.status}`);
  }
  return (await res.json()) as { mode: string; note?: string };
}

export type GateDiffFile = {
  path: string;
  status: "M" | "A" | "D" | "U" | string;
  insertions: number;
  deletions: number;
  binary?: boolean;
};

export type GateDiffSummary = {
  available: boolean;
  gateId: string;
  repoPath: string;
  repoName: string;
  branch: string;
  totalFiles: number;
  insertions: number;
  deletions: number;
  files: GateDiffFile[];
  patchExcerpt: string;
  truncated: boolean;
  selectedFile?: string | null;
  reason?: string;
};

export async function fetchGateDiffSummary(
  gateId: string,
  opts?: { repoPath?: string; filePath?: string },
): Promise<GateDiffSummary> {
  const params = new URLSearchParams();
  if (opts?.repoPath) params.set("repoPath", opts.repoPath);
  if (opts?.filePath) params.set("filePath", opts.filePath);
  const qs = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(`${API_BASE}/company/gates/${encodeURIComponent(gateId)}/diff-summary${qs}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `diff-summary ${res.status}`);
  }
  return (await res.json()) as GateDiffSummary;
}

export type GitCommitRepoOption = {
  name: string;
  path: string;
  kind?: "repo" | "worktree";
  botId?: string;
};

export type GitCommitItem = {
  hash: string;
  shortHash: string;
  author: string;
  authorInitials: string;
  timestamp: string;
  relativeTime: string;
  refs: string[];
  subject: string;
  filesChanged: number;
  insertions: number;
  deletions: number;
};

export type GitCommitFeed = {
  available: boolean;
  repoPath: string;
  repoName: string;
  branch: string;
  dirtyCount: number;
  repos: GitCommitRepoOption[];
  commits: GitCommitItem[];
  reason?: string;
};

export type GitCommitDiff = {
  available: boolean;
  hash: string;
  patchExcerpt: string;
  truncated: boolean;
  reason?: string;
};

export async function fetchGitCommitFeed(opts?: {
  repoPath?: string;
  limit?: number;
}): Promise<GitCommitFeed> {
  const params = new URLSearchParams();
  if (opts?.repoPath) params.set("repoPath", opts.repoPath);
  if (opts?.limit) params.set("limit", String(opts.limit));
  const qs = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(`${API_BASE}/company/git/commits${qs}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `git commits ${res.status}`);
  }
  return (await res.json()) as GitCommitFeed;
}

export async function fetchGitCommitDiff(
  hash: string,
  opts?: { repoPath?: string },
): Promise<GitCommitDiff> {
  const params = new URLSearchParams();
  if (opts?.repoPath) params.set("repoPath", opts.repoPath);
  const qs = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(`${API_BASE}/company/git/commits/${encodeURIComponent(hash)}/diff${qs}`, {
    credentials: "include",
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `commit diff ${res.status}`);
  }
  return (await res.json()) as GitCommitDiff;
}

export type GitWorkingTreeFile = {
  path: string;
  status: "M" | "A" | "D" | "R" | "U";
  staged: boolean;
  unstaged: boolean;
  conflicted?: boolean;
  insertions: number;
  deletions: number;
  binary: boolean;
};

export type GitWorkingTree = {
  available: boolean;
  repoPath: string;
  repoName: string;
  branch: string;
  detached: boolean;
  isWorktree: boolean;
  isDefaultBranch: boolean;
  hasRemoteOrigin: boolean;
  remoteOriginBranchExists: boolean;
  aheadCount?: number;
  behindCount?: number;
  hasConflicts?: boolean;
  conflictFiles?: string[];
  remoteEnvironment?: string | null;
  repos: GitCommitRepoOption[];
  totalFiles: number;
  insertions: number;
  deletions: number;
  files: GitWorkingTreeFile[];
  patchExcerpt: string;
  truncated: boolean;
  selectedFile: string | null;
  reason?: string;
};

export type GitCommitPushResult = {
  ok: boolean;
  repoPath: string;
  branch: string;
  commitHash: string;
  committed: boolean;
  pushed: boolean;
  remoteOriginBranchExists: boolean;
};

export type GitSyncResult = {
  ok: boolean;
  conflicted: boolean;
  conflictFiles: string[];
  repoPath: string;
  branch: string;
  aheadCount: number;
  behindCount: number;
  pulled: boolean;
  detail: string;
};

export type LocalCheckOption = {
  id: string;
  label: string;
  scriptName: string;
  scope: string;
  category: string;
};

export type LocalCheckDiscovery = {
  available: boolean;
  repoPath: string;
  repoName: string;
  checks: LocalCheckOption[];
  reason?: string;
};

export type LocalCheckRunResult = {
  ok: boolean;
  passed: boolean;
  exitCode: number;
  durationMs: number;
  checkId: string;
  label: string;
  scope: string;
  repoPath: string;
  output: string;
  truncated: boolean;
};

export async function fetchGitWorkingTree(opts?: {
  repoPath?: string;
  filePath?: string;
}): Promise<GitWorkingTree> {
  const params = new URLSearchParams();
  if (opts?.repoPath) params.set("repoPath", opts.repoPath);
  if (opts?.filePath) params.set("filePath", opts.filePath);
  const qs = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(`${API_BASE}/company/git/working-tree${qs}`, {
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `working-tree ${res.status}`));
  }
  return (await res.json()) as GitWorkingTree;
}

export async function commitAndPushGitChanges(input: {
  repoPath?: string;
  message: string;
  branch?: string;
  createBranch?: boolean;
  push?: boolean;
  files?: string[];
}): Promise<GitCommitPushResult> {
  const res = await fetch(`${API_BASE}/company/git/commit-push`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `commit-push ${res.status}`));
  }
  return (await res.json()) as GitCommitPushResult;
}

export async function syncGitBranch(input: {
  repoPath?: string;
  rebase?: boolean;
}): Promise<GitSyncResult> {
  const res = await fetch(`${API_BASE}/company/git/sync`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `git sync ${res.status}`));
  }
  return (await res.json()) as GitSyncResult;
}

export async function fetchLocalRepoChecks(repoPath?: string): Promise<LocalCheckDiscovery> {
  const qs = repoPath ? `?repoPath=${encodeURIComponent(repoPath)}` : "";
  const res = await fetch(`${API_BASE}/company/git/checks${qs}`, {
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `checks ${res.status}`));
  }
  return (await res.json()) as LocalCheckDiscovery;
}

export async function runLocalRepoCheck(input: {
  repoPath?: string;
  checkId: string;
}): Promise<LocalCheckRunResult> {
  const res = await fetch(`${API_BASE}/company/git/checks/run`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `run check ${res.status}`));
  }
  return (await res.json()) as LocalCheckRunResult;
}

export async function fetchBotTasks(botId: string): Promise<BotTask[]> {
  const res = await fetch(`${API_BASE}/bots/${botId}/tasks`, { credentials: "include" });
  if (!res.ok) throw new Error(`bot tasks ${res.status}`);
  const body = (await res.json()) as { tasks: BotTask[] };
  return body.tasks ?? [];
}

export async function fetchCompanyTasks(includeCompleted = true): Promise<BotTask[]> {
  const res = await fetch(`${API_BASE}/company/tasks?all=${includeCompleted ? "1" : "0"}`, { credentials: "include" });
  if (!res.ok) throw new Error(`tasks ${res.status}`);
  const body = (await res.json()) as { tasks: BotTask[] };
  return body.tasks ?? [];
}

export async function createDecisionGate(input: {
  taskId: string;
  question: string;
  options?: string[];
  runId?: string;
  environment?: string;
}): Promise<{ gateId: string }> {
  const res = await fetch(`${API_BASE}/company/gates`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `gate ${res.status}`);
  }
  return (await res.json()) as { gateId: string };
}

export async function dispatchTask(input: {
  spec: string;
  title?: string;
  deps?: string[];
  runId?: string;
  botId?: string;
  orgId?: string;
  environment?: string;
}): Promise<{ taskId: string; title: string; status: string; runId?: string; botId?: string; dispatched?: boolean; queued?: boolean }> {
  const res = await fetch(`${API_BASE}/company/tasks`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `dispatch ${res.status}`);
  }
  const body = (await res.json()) as { task: { taskId: string; title: string; status: string; runId?: string; botId?: string; dispatched?: boolean; queued?: boolean } };
  return body.task;
}

export async function retryTask(
  taskId: string,
  botId?: string,
): Promise<{ task: BotTask; dispatched?: boolean; queued?: boolean }> {
  const res = await fetch(`${API_BASE}/company/tasks/${encodeURIComponent(taskId)}/retry`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(botId ? { botId } : {}),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `retry task ${res.status}`));
  }
  return (await res.json()) as { task: BotTask; dispatched?: boolean; queued?: boolean };
}

export async function forceDispatchTask(
  taskId: string,
  botId?: string,
): Promise<{ task: BotTask; dispatched?: boolean; queued?: boolean }> {
  const res = await fetch(`${API_BASE}/company/tasks/${encodeURIComponent(taskId)}/dispatch`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(botId ? { botId, force: true } : { force: true }),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `dispatch task ${res.status}`));
  }
  return (await res.json()) as { task: BotTask; dispatched?: boolean; queued?: boolean };
}

export async function updateTask(
  taskId: string,
  patch: { title?: string; spec?: string },
): Promise<{ task: BotTask }> {
  const res = await fetch(`${API_BASE}/company/tasks/${encodeURIComponent(taskId)}`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(patch),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `update task ${res.status}`));
  }
  return (await res.json()) as { task: BotTask };
}

export async function cancelTask(taskId: string): Promise<{ ok: boolean; task?: BotTask }> {
  const res = await fetch(`${API_BASE}/company/tasks/${encodeURIComponent(taskId)}/cancel`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `cancel task ${res.status}`));
  }
  return (await res.json()) as { ok: boolean; task?: BotTask };
}

export async function fetchChatHistory(botId: string, limit = 100): Promise<HistoryMessage[]> {
  const res = await fetch(`${API_BASE}/bots/${botId}/chat/history?limit=${limit}`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error(`chat history ${res.status}`);
  const body = (await res.json()) as { messages: HistoryMessage[] };
  return body.messages ?? [];
}

/** HARNESS — cổng duy nhất sinh task org: intake validator + canonical expander. */
export type HarnessRoute = "fullflow" | "quickfix" | "discovery";

export type TicketPhase = { phase: string; taskId: string | null; kind: string };

export type TicketCreated = {
  ticketId: string;
  route: HarnessRoute;
  branch?: string;
  repos?: string[];
  worktreeId: string;
  rootTaskId: string | null;
  phases: TicketPhase[];
  dispatched: boolean;
};

export async function createTicket(input: {
  orgId: string;
  route: HarnessRoute;
  title: string;
  spec: string;
  repos: string[];
  branch?: string;
  phases?: { key: string; title: string; kind: string; checkpoint: boolean }[];
}): Promise<TicketCreated> {
  const res = await fetch(`${API_BASE}/harness/tickets`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `ticket ${res.status}`);
  }
  return (await res.json()) as TicketCreated;
}

/** Watchdog findings — vi phạm invariant cho "Cần bạn". */
export type WatchFinding = {
  kind: string;
  severity: string;
  message: string;
  ticketId?: string;
  taskId?: string;
  botId?: string;
  orgId?: string;
  repo?: string;
};

export async function fetchWatchdog(): Promise<WatchFinding[]> {
  const res = await fetch(`${API_BASE}/harness/watchdog`, { credentials: "include" });
  if (!res.ok) throw new Error(`watchdog ${res.status}`);
  const body = (await res.json()) as { findings: WatchFinding[] };
  return body.findings ?? [];
}

export type OrcaSettings = {
  settings: Record<string, unknown>;
  schema: Record<string, string>;
  knownAgents: string[]; // naming-ignore: tên field/key của orca
};

export async function fetchOrcaSettings(): Promise<OrcaSettings> {
  const res = await fetch(`${API_BASE}/orca-settings`, { credentials: "include" });
  if (!res.ok) throw new Error(await readApiError(res, `settings ${res.status}`));
  return (await res.json()) as OrcaSettings;
}

export async function patchOrcaSettings(patch: Record<string, unknown>): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/orca-settings`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ patch }),
  });
  if (!res.ok) throw new Error(await readApiError(res, `settings ${res.status}`));
  const body = (await res.json()) as { updated: Record<string, unknown> };
  return body.updated;
}

export async function launchBot(input: {
  agent: string; worktree?: string; model?: string; effort?: string; surface?: string; prompt?: string; environment?: string; // naming-ignore: tên field/key của orca
}): Promise<unknown> {
  const res = await fetch(`${API_BASE}/bots/launch`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) throw new Error(await readApiError(res, `launch ${res.status}`));
  return res.json();
}

export async function deleteOrg(orgId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/orgs/${orgId}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `org delete ${res.status}`);
  }
}

/** Ticket harness của org (list cho drawer Việc của tôi). */
export type TicketRow = {
  id: string;
  route: string;
  title: string;
  status: string;
  created_by: string;
  created_at: string;
};

export async function fetchTickets(orgId: string): Promise<TicketRow[]> {
  const res = await fetch(`${API_BASE}/harness/tickets?orgId=${encodeURIComponent(orgId)}`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error(`tickets ${res.status}`);
  const body = (await res.json()) as { tickets: TicketRow[] };
  return body.tickets ?? [];
}

export async function closeTicket(ticketId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/harness/tickets/${ticketId}/close`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `close ${res.status}`);
  }
}

export async function retryTicket(ticketId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/harness/tickets/${ticketId}/retry`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `retry ${res.status}`);
  }
}

export async function approveCheckpoint(ticketId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/harness/tickets/${ticketId}/approve`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `approve ${res.status}`);
  }
}

// ── Ticket Board, Vertical Timeline & Gate Approvals (single-spine) ─────────

export type BoardStatus = "all" | "waiting_gate" | "escalated" | "running" | "done";

export type TicketPrState = "draft" | "open" | "merged" | "closed";
export type TicketCheckStatus = "unknown" | "pending" | "passing" | "failing";

export type TicketDeliveryInfo = {
  branch?: string | null;
  prNumber?: number | null;
  prTitle?: string | null;
  prUrl?: string | null;
  prState?: TicketPrState | null;
  buildStatus?: TicketCheckStatus;
  testStatus?: TicketCheckStatus;
  testsPassed?: number | null;
  testsTotal?: number | null;
  ciUrl?: string | null;
  summary?: string | null;
  updatedAtMs?: number;
};

export type TicketBoardRow = {
  id: string;
  orgId: string;
  route: string;
  title: string;
  status: string;
  boardStatus: Exclude<BoardStatus, "all">;
  currentPhase: string;
  pendingGatesCount: number;
  findingsCount?: number;
  botId?: string | null;
  botName?: string | null;
  raiStatus: "none" | "ok" | "fallback" | "escalated" | "skipped";
  escalated: boolean;
  repos?: string[];
  delivery?: TicketDeliveryInfo | null;
  createdBy: string;
  createdAt: string;
  updatedAtMs: number;
};

export type PhaseRevision = {
  rev: number;
  tsMs: number;
  actor: string;
  feedback?: string;
  planSummary: string;
  executionOutput: string;
  riskNotes?: string;
  gateQuestion?: string;
};

export type TimelinePhase = {
  key: string;
  title: string;
  kind: string;
  checkpoint: boolean;
  approved: boolean;
  status: string;
  taskId?: string | null;
  botId?: string | null;
  botName?: string | null;
  raiTouchpoint?: string | null;
  result?: string | null;
  planSummary?: string | null;
  riskNotes?: string | null;
  deps?: string[];
  revisions?: PhaseRevision[];
};

export type PeerReviewCriterion = {
  name: string;
  status: "pass" | "warn" | "fail";
  score: number;
  note: string;
};

export type PeerReviewResult = {
  ok: boolean;
  ticketId: string;
  phaseKey: string;
  reviewer: string;
  status: "passed" | "needs_revision";
  score: number;
  criteria: PeerReviewCriterion[];
  summary: string;
  revision?: PhaseRevision;
};

export type TimelineEvent = {
  id: string;
  kind: "ticket" | "gate" | "rai" | "audit";
  title: string;
  detail: string;
  actor: string;
  status: "ok" | "warn" | "err" | "info";
  tsMs: number;
};

export type PendingTicketGate = {
  gateId: string;
  phase: string;
  title: string;
  kind: string;
  taskId?: string | null;
  planSummary?: string | null;
  executionOutput?: string | null;
  riskNotes?: string | null;
};

export type TicketTimelinePayload = {
  ticket: {
    id: string;
    org_id: string;
    route: string;
    title: string;
    spec?: string;
    status: string;
    bot_id?: string | null;
    botName?: string | null;
    worktree_id?: string;
    root_task_id?: string;
    created_by: string;
    repos: string[];
    delivery?: TicketDeliveryInfo | null;
  };
  phases: TimelinePhase[];
  pendingGate: PendingTicketGate | null;
  timeline: TimelineEvent[];
};

async function readApiError(res: Response, fallback: string): Promise<string> {
  if (res.status === 401 && typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("agentos:unauthorized"));
  }
  const body = (await res.json().catch(() => null)) as
    | { detail?: string; error?: { message?: string } | string }
    | null;
  if (body?.detail) return body.detail;
  if (typeof body?.error === "string") return body.error;
  if (body?.error?.message) return body.error.message;
  return fallback;
}

export async function fetchTicketBoard(
  orgId: string,
  opts: { status?: BoardStatus; q?: string; route?: string; botId?: string; signal?: AbortSignal } = {},
): Promise<TicketBoardRow[]> {
  const params = new URLSearchParams({ orgId });
  if (opts.status && opts.status !== "all") params.set("status", opts.status);
  if (opts.q?.trim()) params.set("q", opts.q.trim());
  if (opts.route && opts.route !== "all") params.set("route", opts.route);
  if (opts.botId && opts.botId !== "all") params.set("botId", opts.botId);
  const res = await fetch(`${API_BASE}/harness/board?${params.toString()}`, {
    credentials: "include",
    signal: opts.signal,
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `board ${res.status}`));
  }
  const body = (await res.json()) as { tickets: TicketBoardRow[] };
  return body.tickets ?? [];
}

export async function fetchTicketTimeline(
  ticketId: string,
  signal?: AbortSignal,
): Promise<TicketTimelinePayload> {
  const res = await fetch(`${API_BASE}/harness/tickets/${encodeURIComponent(ticketId)}/timeline`, {
    credentials: "include",
    signal,
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `timeline ${res.status}`));
  }
  return (await res.json()) as TicketTimelinePayload;
}

export async function updateTicketDelivery(
  ticketId: string,
  patch: Partial<TicketDeliveryInfo>,
): Promise<TicketDeliveryInfo> {
  const res = await fetch(`${API_BASE}/harness/tickets/${encodeURIComponent(ticketId)}/delivery`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(patch),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `delivery ${res.status}`));
  }
  const body = (await res.json()) as { delivery: TicketDeliveryInfo };
  return body.delivery;
}

export async function decideTicketGate(
  ticketId: string,
  input: { phase: string; action: "approve" | "request_changes" | "escalate"; note?: string },
): Promise<{ ok: boolean; action: string; decidedBy: string }> {
  const res = await fetch(`${API_BASE}/harness/tickets/${encodeURIComponent(ticketId)}/gates/decide`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `gate ${res.status}`));
  }
  return (await res.json()) as { ok: boolean; action: string; decidedBy: string };
}

export async function updateTicketDag(
  ticketId: string,
  phases: Array<{ key: string; deps: string[] }>,
): Promise<{ ok: boolean; ticketId: string; phases: TimelinePhase[] }> {
  const res = await fetch(`${API_BASE}/harness/tickets/${encodeURIComponent(ticketId)}/dag`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ phases }),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `dag ${res.status}`));
  }
  return (await res.json()) as { ok: boolean; ticketId: string; phases: TimelinePhase[] };
}

export async function triggerPeerReview(
  ticketId: string,
  input: { phase?: string; reviewer?: string; prompt?: string } = {},
): Promise<PeerReviewResult> {
  const res = await fetch(`${API_BASE}/harness/tickets/${encodeURIComponent(ticketId)}/peer-review`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `peer review ${res.status}`));
  }
  return (await res.json()) as PeerReviewResult;
}

// ── RAI MCP fail-safe guidance config & health (zero secrets in browser) ────

export type RaiStatus = {
  orgId: string;
  enabled: boolean;
  mcpUrl: string;
  timeoutS: number;
  fallbackPolicy: "continue" | "escalate";
  tokenConfigured: boolean;
  status: string;
  statusLabel: string;
  lastCheckedAt: number | null;
  lastDetail: string | null;
  touchpoints: string[];
  updatedAt: number | null;
};

export async function fetchRaiConfig(orgId: string): Promise<RaiStatus> {
  const res = await fetch(`${API_BASE}/rai/config?orgId=${encodeURIComponent(orgId)}`, {
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `rai config ${res.status}`));
  }
  return (await res.json()) as RaiStatus;
}

export async function patchRaiConfig(input: {
  orgId: string;
  enabled?: boolean;
  mcpUrl?: string;
  timeoutS?: number;
  fallbackPolicy?: "continue" | "escalate";
}): Promise<RaiStatus> {
  const res = await fetch(`${API_BASE}/rai/config`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `rai save ${res.status}`));
  }
  return (await res.json()) as RaiStatus;
}

export async function probeRaiConnection(orgId: string): Promise<RaiStatus> {
  const res = await fetch(`${API_BASE}/rai/probe`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ orgId }),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `rai probe ${res.status}`));
  }
  return (await res.json()) as RaiStatus;
}

// ── Analytics, Telemetry, Self-Healing Watchdog & Webhooks ──────────────────

export type AnalyticsBotBreakdown = {
  id: string;
  name: string;
  kind: string;
  status: string;
  repo: string;
  sessionsCount: number;
  activeTasks: number;
  queuedTasks: number;
  completedTasks: number;
  failedTasks: number;
  pendingGates: number;
};

export type GateAuditRecord = {
  id?: string;
  ticketId: string;
  ticketTitle?: string;
  gateId: string;
  phase?: string;
  action: string;
  note: string;
  decidedBy: string;
  tsMs: number;
};

export type AnalyticsSummary = {
  ts: number;
  source: "orca" | "db";
  fleet: {
    totalBots: number;
    working: number;
    waiting: number;
    blocked: number;
    done: number;
    idle: number;
  };
  tasks: {
    total: number;
    active: number;
    queued: number;
    completed: number;
    failed: number;
    cancelled: number;
    successRate: number | null;
  };
  gates: {
    pending: number;
    resolvedTotal: number;
    unassigned: number;
  };
  tickets: {
    total: number;
    running: number;
    escalated: number;
    done: number;
  };
  findingsCount: number;
  reposCount: number;
  webhooksActive: number;
  botBreakdown: AnalyticsBotBreakdown[];
  gateAudit?: GateAuditRecord[];
};

export async function fetchGateAudit(signal?: AbortSignal): Promise<{ decisions: GateAuditRecord[]; pendingCount: number }> {
  const res = await fetch(`${API_BASE}/company/gate-audit`, {
    credentials: "include",
    signal,
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `gate audit ${res.status}`));
  }
  return (await res.json()) as { decisions: GateAuditRecord[]; pendingCount: number };
}

export async function fetchAnalyticsSummary(signal?: AbortSignal): Promise<AnalyticsSummary> {
  const res = await fetch(`${API_BASE}/analytics/summary`, {
    credentials: "include",
    signal,
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `analytics ${res.status}`));
  }
  return (await res.json()) as AnalyticsSummary;
}

export type TelemetrySnapshot = {
  ts: number;
  orcaConnected: boolean;
  cpuLoadPct: number;
  memRssMb: number;
  totalMemMb: number;
  uptimeSec: number;
  workingBots: number;
  waitingBots: number;
  blockedBots: number;
  totalBots: number;
  activeTasks: number;
  queuedTasks: number;
  completedTasks: number;
  pendingGates: number;
};

export async function fetchTelemetry(signal?: AbortSignal): Promise<TelemetrySnapshot> {
  const res = await fetch(`${API_BASE}/telemetry`, {
    credentials: "include",
    signal,
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `telemetry ${res.status}`));
  }
  return (await res.json()) as TelemetrySnapshot;
}

export async function triggerSelfHeal(input: {
  botId: string;
  taskId?: string;
}): Promise<{ ok: boolean; action: string; message: string; botId: string; taskId?: string; pendingGates?: number }> {
  const res = await fetch(`${API_BASE}/watchdog/heal`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `heal ${res.status}`));
  }
  return (await res.json()) as { ok: boolean; action: string; message: string; botId: string; taskId?: string; pendingGates?: number };
}

export async function resolveWatchdogFinding(input: {
  ticketId?: string;
  taskId?: string;
  botId?: string;
  kind?: string;
  message?: string;
  repo?: string;
  action?: "retry" | "dismiss";
}): Promise<{ ok: boolean; message: string; findings: WatchFinding[] }> {
  const res = await fetch(`${API_BASE}/watchdog/findings/resolve`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `resolve finding ${res.status}`));
  }
  return (await res.json()) as { ok: boolean; message: string; findings: WatchFinding[] };
}

export type WebhookEndpoint = {
  id: string;
  url: string;
  events: string[];
  active: boolean;
  lastPing: string | null;
  lastStatus: number | null;
  lastError: string | null;
  createdAt?: string;
};

export async function fetchWebhooks(signal?: AbortSignal): Promise<WebhookEndpoint[]> {
  const res = await fetch(`${API_BASE}/webhooks`, {
    credentials: "include",
    signal,
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `webhooks ${res.status}`));
  }
  const body = (await res.json()) as { webhooks: WebhookEndpoint[] };
  return body.webhooks ?? [];
}

export async function createWebhook(input: { url: string; events: string[] }): Promise<WebhookEndpoint> {
  const res = await fetch(`${API_BASE}/webhooks`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `create webhook ${res.status}`));
  }
  const body = (await res.json()) as { webhook: WebhookEndpoint };
  return body.webhook;
}

export async function updateWebhook(
  id: string,
  patch: { active?: boolean; url?: string; events?: string[] },
): Promise<WebhookEndpoint> {
  const res = await fetch(`${API_BASE}/webhooks/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(patch),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `update webhook ${res.status}`));
  }
  const body = (await res.json()) as { webhook: WebhookEndpoint };
  return body.webhook;
}

export async function deleteWebhook(id: string): Promise<void> {
  const res = await fetch(`${API_BASE}/webhooks/${encodeURIComponent(id)}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `delete webhook ${res.status}`));
  }
}

export async function testWebhook(
  id: string,
): Promise<{ ok: boolean; status: number; webhook: WebhookEndpoint }> {
  const res = await fetch(`${API_BASE}/webhooks/${encodeURIComponent(id)}/test`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `test webhook ${res.status}`));
  }
  return (await res.json()) as { ok: boolean; status: number; webhook: WebhookEndpoint };
}

export type GitLabWebhookEventItem = {
  id: string;
  event: string;
  title: string;
  project: string | null;
  matchedTicketIds: string[];
  candidateKeys: string[];
  status: string;
  tsMs: number;
};

export type GitLabStatus = {
  configured: boolean;
  baseUrl: string;
  defaultProject: string | null;
  projectSource?: "env" | "git_remote" | null;
  tokenSet: boolean;
  webhookSecretSet: boolean;
  webhookPath: string;
  lastWebhookAtMs: number | null;
  lastWebhookEvent: string | null;
  recentEvents: GitLabWebhookEventItem[];
};

export type GitLabMergeRequest = {
  iid: number;
  title: string;
  state: "draft" | "open" | "merged" | "closed";
  sourceBranch: string;
  webUrl: string | null;
  updatedAt: string | null;
};

export type GitLabPipeline = {
  id: number;
  status: "unknown" | "pending" | "passing" | "failing";
  rawStatus: string;
  ref: string;
  webUrl: string | null;
  updatedAt: string | null;
};

export type GitLabSyncResult = {
  ok: boolean;
  project: string;
  mergeRequests: GitLabMergeRequest[];
  pipelines: GitLabPipeline[];
  updatedTicketIds: string[];
};

export async function fetchGitLabStatus(signal?: AbortSignal, repoPath?: string): Promise<GitLabStatus> {
  const qs = repoPath ? `?repoPath=${encodeURIComponent(repoPath)}` : "";
  const res = await fetch(`${API_BASE}/integrations/gitlab/status${qs}`, {
    credentials: "include",
    signal,
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `gitlab status ${res.status}`));
  }
  return (await res.json()) as GitLabStatus;
}

export async function syncGitLabProject(project?: string): Promise<GitLabSyncResult> {
  const res = await fetch(`${API_BASE}/integrations/gitlab/sync`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(project ? { project } : {}),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `gitlab sync ${res.status}`));
  }
  return (await res.json()) as GitLabSyncResult;
}

export type ServerReviewState = {
  scope: string;
  viewedFiles: string[];
  drafts: unknown[];
  updatedAtMs: number | null;
};

export async function fetchReviewState(
  scope: string,
  signal?: AbortSignal,
): Promise<ServerReviewState> {
  const res = await fetch(`${API_BASE}/integrations/gitlab/review-state?scope=${encodeURIComponent(scope)}`, {
    credentials: "include",
    signal,
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `review state ${res.status}`));
  }
  return (await res.json()) as ServerReviewState;
}

export async function saveReviewState(
  scope: string,
  payload: { viewedFiles: string[]; drafts: unknown[] },
): Promise<ServerReviewState> {
  const res = await fetch(`${API_BASE}/integrations/gitlab/review-state`, {
    method: "PUT",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ scope, ...payload }),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `review state save ${res.status}`));
  }
  return (await res.json()) as ServerReviewState;
}

export type GitLabCurrentUser = {
  username: string;
  name: string;
  webUrl: string | null;
};

export type GitLabMrListItem = {
  iid: number;
  title: string;
  state: "draft" | "open" | "merged" | "closed";
  draft: boolean;
  sourceBranch: string;
  targetBranch: string;
  authorName: string;
  hasConflicts: boolean;
  webUrl: string | null;
  updatedAt: string | null;
};

export type GitLabMrDiscussionNote = {
  id: number;
  body: string;
  authorName: string;
  authorUsername: string;
  createdAt: string | null;
  resolvable: boolean;
  resolved: boolean;
  position: {
    oldPath: string;
    newPath: string;
    oldLine: number | null;
    newLine: number | null;
  } | null;
};

export type GitLabMrDiscussion = {
  id: string;
  resolvable: boolean;
  resolved: boolean;
  position: {
    oldPath: string;
    newPath: string;
    oldLine: number | null;
    newLine: number | null;
  } | null;
  notes: GitLabMrDiscussionNote[];
};

export type GitLabFailedJob = {
  id: number;
  name: string;
  stage: string;
  status: string;
  webUrl: string | null;
  logExcerpt: string;
};

export type GitLabMrFileChange = {
  oldPath: string;
  newPath: string;
  newFile: boolean;
  deletedFile: boolean;
  renamedFile: boolean;
  diff: string;
};

export type GitLabMrDetail = {
  project: string;
  iid: number;
  title: string;
  description: string;
  state: "draft" | "open" | "merged" | "closed";
  draft: boolean;
  sourceBranch: string;
  targetBranch: string;
  authorName: string;
  webUrl: string | null;
  hasConflicts: boolean;
  mergeStatus: string;
  overflow: boolean;
  diffRefs: { baseSha: string; startSha: string; headSha: string } | null;
  approvals: {
    approved: boolean;
    approvalsRequired: number;
    approvalsLeft: number;
    approvedBy: string[];
  } | null;
  pipeline: {
    id: number;
    status: "unknown" | "pending" | "passing" | "failing";
    rawStatus: string;
    webUrl: string | null;
    failedJobs: GitLabFailedJob[];
  } | null;
  files: GitLabMrFileChange[];
  discussions: GitLabMrDiscussion[];
};

export async function fetchGitLabCurrentUser(signal?: AbortSignal): Promise<GitLabCurrentUser> {
  const res = await fetch(`${API_BASE}/integrations/gitlab/user`, {
    credentials: "include",
    signal,
  });
  if (!res.ok) throw new Error(await readApiError(res, `gitlab user ${res.status}`));
  return (await res.json()) as GitLabCurrentUser;
}

export async function fetchGitLabMergeRequests(opts?: {
  project?: string;
  repoPath?: string;
  state?: "opened" | "closed" | "merged" | "all";
  search?: string;
  signal?: AbortSignal;
}): Promise<{ project: string; mergeRequests: GitLabMrListItem[] }> {
  const params = new URLSearchParams();
  if (opts?.project) params.set("project", opts.project);
  if (opts?.repoPath) params.set("repoPath", opts.repoPath);
  if (opts?.state) params.set("state", opts.state);
  if (opts?.search) params.set("search", opts.search);
  const res = await fetch(`${API_BASE}/integrations/gitlab/mrs?${params.toString()}`, {
    credentials: "include",
    signal: opts?.signal,
  });
  if (!res.ok) throw new Error(await readApiError(res, `gitlab mrs ${res.status}`));
  return (await res.json()) as { project: string; mergeRequests: GitLabMrListItem[] };
}

export async function fetchGitLabMrDetail(
  iid: number,
  project?: string,
  signal?: AbortSignal,
): Promise<GitLabMrDetail> {
  const params = new URLSearchParams();
  if (project) params.set("project", project);
  const qs = params.toString();
  const res = await fetch(`${API_BASE}/integrations/gitlab/mrs/${iid}${qs ? `?${qs}` : ""}`, {
    credentials: "include",
    signal,
  });
  if (!res.ok) throw new Error(await readApiError(res, `gitlab mr ${iid} ${res.status}`));
  return (await res.json()) as GitLabMrDetail;
}

export async function postGitLabMrComment(
  iid: number,
  input: {
    project?: string;
    body: string;
    filePath?: string;
    oldPath?: string;
    side?: "old" | "new";
    lineNo?: number | null;
    diffRefs?: { baseSha: string; startSha: string; headSha: string } | null;
  },
): Promise<{ ok: boolean; fallbackNote: boolean; discussion: GitLabMrDiscussion | null }> {
  const res = await fetch(`${API_BASE}/integrations/gitlab/mrs/${iid}/comments`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) throw new Error(await readApiError(res, `gitlab comment ${res.status}`));
  return (await res.json()) as { ok: boolean; fallbackNote: boolean; discussion: GitLabMrDiscussion | null };
}

export async function replyGitLabMrDiscussion(
  iid: number,
  discussionId: string,
  body: string,
  project?: string,
): Promise<{ ok: boolean }> {
  const res = await fetch(
    `${API_BASE}/integrations/gitlab/mrs/${iid}/discussions/${encodeURIComponent(discussionId)}/reply`,
    {
      method: "POST",
      headers: { "content-type": "application/json" },
      credentials: "include",
      body: JSON.stringify({ body, project }),
    },
  );
  if (!res.ok) throw new Error(await readApiError(res, `gitlab reply ${res.status}`));
  return (await res.json()) as { ok: boolean };
}

export async function resolveGitLabMrDiscussion(
  iid: number,
  discussionId: string,
  resolved: boolean,
  project?: string,
): Promise<{ ok: boolean; resolved: boolean }> {
  const res = await fetch(
    `${API_BASE}/integrations/gitlab/mrs/${iid}/discussions/${encodeURIComponent(discussionId)}/resolve`,
    {
      method: "POST",
      headers: { "content-type": "application/json" },
      credentials: "include",
      body: JSON.stringify({ resolved, project }),
    },
  );
  if (!res.ok) throw new Error(await readApiError(res, `gitlab resolve ${res.status}`));
  return (await res.json()) as { ok: boolean; resolved: boolean };
}

export async function setGitLabMrApproval(
  iid: number,
  approved: boolean,
  project?: string,
): Promise<{ ok: boolean; approved: boolean }> {
  const res = await fetch(`${API_BASE}/integrations/gitlab/mrs/${iid}/approve`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ approved, project }),
  });
  if (!res.ok) throw new Error(await readApiError(res, `gitlab approve ${res.status}`));
  return (await res.json()) as { ok: boolean; approved: boolean };
}

export type JiraSyncOutcome = {
  attempted: boolean;
  ok: boolean;
  statusLabel: string;
  detail: string;
};

export type GitLabInboxEvent = {
  id: string;
  event: string;
  title: string;
  detail?: string;
  project?: string | null;
  mrIid?: number | null;
  branch?: string | null;
  webUrl?: string | null;
  matchedTicketIds?: string[];
  status?: string;
  tsMs: number;
};

export async function fetchGitLabNotifications(): Promise<GitLabInboxEvent[]> {
  const res = await fetch(`${API_BASE}/integrations/gitlab/notifications`, { credentials: "include" });
  if (!res.ok) throw new Error(await readApiError(res, `gitlab notifications ${res.status}`));
  const body = (await res.json()) as { notifications?: GitLabInboxEvent[] };
  return body.notifications ?? [];
}

export async function syncTicketJiraStatus(
  ticketId: string,
  opts?: { status?: "In Progress" | "In Review" | "Done"; note?: string },
): Promise<{ ok: boolean; jiraSync: JiraSyncOutcome }> {
  const res = await fetch(`${API_BASE}/rai/jira/tickets/${encodeURIComponent(ticketId)}/sync-status`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(opts ?? {}),
  });
  if (!res.ok) throw new Error(await readApiError(res, `jira sync status ${res.status}`));
  return (await res.json()) as { ok: boolean; jiraSync: JiraSyncOutcome };
}

export async function mergeGitLabMr(
  iid: number,
  options: { project?: string; squash?: boolean; removeSourceBranch?: boolean; ticketId?: string; sourceBranch?: string },
): Promise<{ ok: boolean; state: string; webUrl: string | null; jiraSync?: JiraSyncOutcome }> {
  const res = await fetch(`${API_BASE}/integrations/gitlab/mrs/${iid}/merge`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(options),
  });
  if (!res.ok) throw new Error(await readApiError(res, `gitlab merge ${res.status}`));
  return (await res.json()) as { ok: boolean; state: string; webUrl: string | null; jiraSync?: JiraSyncOutcome };
}

export async function createGitLabMr(input: {
  project?: string;
  sourceBranch: string;
  targetBranch?: string;
  title: string;
  description?: string;
  draft?: boolean;
  ticketId?: string;
}): Promise<{
  ok: boolean;
  iid: number;
  title: string;
  state: string;
  sourceBranch: string;
  webUrl: string | null;
  jiraSync?: JiraSyncOutcome;
}> {
  const res = await fetch(`${API_BASE}/integrations/gitlab/mrs`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) throw new Error(await readApiError(res, `gitlab create mr ${res.status}`));
  return (await res.json()) as {
    ok: boolean;
    iid: number;
    title: string;
    state: string;
    sourceBranch: string;
    webUrl: string | null;
    jiraSync?: JiraSyncOutcome;
  };
}

export async function retryGitLabPipelineJob(
  jobId: number,
  project?: string,
): Promise<{ ok: boolean; id: number; status: string; webUrl: string | null }> {
  const res = await fetch(`${API_BASE}/integrations/gitlab/jobs/${jobId}/retry`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ project }),
  });
  if (!res.ok) throw new Error(await readApiError(res, `gitlab retry job ${res.status}`));
  return (await res.json()) as { ok: boolean; id: number; status: string; webUrl: string | null };
}


export type BotDefinition = {
  id: string;
  name: string;
  role: "architect" | "implementer" | "reviewer" | "qa" | "devops" | "generalist";
  domains: string[];
  agentCli: string;
  model: string;
  effort: string;
  systemPrompt: string;
  defaultWorktree: string;
  environment: string | null;
  kind: "chat" | "terminal";
  maxConcurrency: number;
  autoSpawn: boolean;
  draining: boolean;
  enabled: boolean;
  createdAt?: string;
  updatedAt?: string;
  online?: boolean;
  liveStatus?: string;
  sessions?: Array<{ sessionId: string; status: string; updatedAt?: number; repo: string }>;
  scorecard?: {
    completed: number;
    failed: number;
    active: number;
    queued: number;
    blockedCount: number;
    reviewsTotal: number;
    reviewsPassed: number;
    passRate: number | null;
    avgCycleSec: number | null;
  };
};

export type BotRoleTemplate = {
  id: string;
  name: string;
  role: BotDefinition["role"];
  domains: string[];
  agentCli: string;
  model: string;
  effort: string;
  kind: "chat" | "terminal";
  maxConcurrency: number;
  autoSpawn: boolean;
  systemPrompt: string;
};

export async function fetchBotRegistry(): Promise<{
  bots: BotDefinition[];
  templates: BotRoleTemplate[];
}> {
  const res = await fetch(`${API_BASE}/bots/registry`, { credentials: "include" });
  if (!res.ok) {
    throw new Error(await readApiError(res, `bot registry ${res.status}`));
  }
  const body = (await res.json()) as { bots?: BotDefinition[]; templates?: BotRoleTemplate[] };
  return {
    bots: body.bots ?? [],
    templates: body.templates ?? [],
  };
}

export async function seedBotTemplates(roles?: string[]): Promise<{
  ok: boolean;
  created: BotDefinition[];
  total: number;
}> {
  const res = await fetch(`${API_BASE}/bots/registry/seed-templates`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(roles ? { roles } : {}),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `seed bots ${res.status}`));
  }
  return (await res.json()) as { ok: boolean; created: BotDefinition[]; total: number };
}

export async function upsertBotDefinition(
  input: Partial<BotDefinition> & { name: string },
): Promise<BotDefinition> {
  const res = await fetch(`${API_BASE}/bots/registry`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `save bot ${res.status}`));
  }
  const body = (await res.json()) as { bot: BotDefinition };
  return body.bot;
}

export async function patchBotDefinition(
  botId: string,
  patch: Partial<BotDefinition>,
): Promise<BotDefinition> {
  const res = await fetch(`${API_BASE}/bots/registry/${encodeURIComponent(botId)}`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(patch),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `update bot ${res.status}`));
  }
  const body = (await res.json()) as { bot: BotDefinition };
  return body.bot;
}

export async function deleteBotDefinition(botId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/bots/registry/${encodeURIComponent(botId)}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `delete bot ${res.status}`));
  }
}

export async function spawnBotSession(
  botId: string,
  opts?: { worktree?: string; environment?: string | null; prompt?: string; name?: string },
): Promise<{ ok: boolean; mode: "orca" | "local"; botId: string; sessionId?: string }> {
  const res = await fetch(`${API_BASE}/bots/${encodeURIComponent(botId)}/spawn`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(opts ?? {}),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `spawn bot ${res.status}`));
  }
  return (await res.json()) as { ok: boolean; mode: "orca" | "local"; botId: string; sessionId?: string };
}

export async function drainBot(
  botId: string,
  draining?: boolean,
): Promise<{ ok: boolean; draining: boolean; bot: BotDefinition }> {
  const res = await fetch(`${API_BASE}/bots/${encodeURIComponent(botId)}/drain`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(draining !== undefined ? { draining } : {}),
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `drain bot ${res.status}`));
  }
  return (await res.json()) as { ok: boolean; draining: boolean; bot: BotDefinition };
}

export async function fetchBotScorecard(botId: string): Promise<{
  botId: string;
  scorecard: NonNullable<BotDefinition["scorecard"]>;
  blueprint: BotDefinition | null;
}> {
  const res = await fetch(`${API_BASE}/bots/${encodeURIComponent(botId)}/scorecard`, {
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(await readApiError(res, `scorecard ${res.status}`));
  }
  return (await res.json()) as {
    botId: string;
    scorecard: NonNullable<BotDefinition["scorecard"]>;
    blueprint: BotDefinition | null;
  };
}


