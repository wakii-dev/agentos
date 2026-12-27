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
export type OrcaRepo = { orcaRepoId: string; name: string; path: string; url: string };

export async function fetchOrcaRepos(): Promise<OrcaRepo[]> {
  const res = await fetch(`${API_BASE}/orca/repos`, { credentials: "include" });
  if (!res.ok) throw new Error(`orca repos ${res.status}`);
  const body = (await res.json()) as { repos: OrcaRepo[] };
  return body.repos ?? [];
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
  if (!res.ok) throw new Error(`live ${res.status}`);
  const body = (await res.json()) as { bots: { id: string; name: string }[] };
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
  updatedAt: number;
};

export async function sendChat(sessionId: string, text: string): Promise<void> {
  const res = await fetch(`${API_BASE}/chat/${sessionId}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new Error(`chat ${res.status}`);
}

export async function getChat(sessionId: string): Promise<ChatInfo> {
  const res = await fetch(`${API_BASE}/chat/${sessionId}`, { credentials: "include" });
  if (!res.ok) throw new Error(`chat ${res.status}`);
  return (await res.json()) as ChatInfo;
}

/** Gates chờ duyệt toàn công ty (bot_detail — đọc live từ orca). */
export type GatesInfo = { gates: PendingGate[]; count: number };

export async function fetchGates(): Promise<GatesInfo> {
  const res = await fetch(`${API_BASE}/company/gates`, { credentials: "include" });
  if (!res.ok) throw new Error(`gates ${res.status}`);
  return (await res.json()) as GatesInfo;
}

/** Duyệt gate: coordinator terminal → resolve trực tiếp; chat bot → relay qua chat. */
export async function resolveGate(gateId: string, resolution: string): Promise<{ mode: string; note?: string }> {
  const res = await fetch(`${API_BASE}/company/gates/${gateId}/resolve`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ resolution }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `resolve ${res.status}`);
  }
  return (await res.json()) as { mode: string; note?: string };
}

export async function fetchBotTasks(botId: string): Promise<BotTask[]> {
  const res = await fetch(`${API_BASE}/bots/${botId}/tasks`, { credentials: "include" });
  if (!res.ok) throw new Error(`bot tasks ${res.status}`);
  const body = (await res.json()) as { tasks: BotTask[] };
  return body.tasks ?? [];
}

export async function dispatchTask(input: {
  spec: string;
  title?: string;
  deps?: string[];
  runId?: string;
  botId?: string;
  orgId?: string;
}): Promise<{ taskId: string; title: string; status: string }> {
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
  const body = (await res.json()) as { task: { taskId: string; title: string; status: string } };
  return body.task;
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
  if (!res.ok) throw new Error(`settings ${res.status}`);
  return (await res.json()) as OrcaSettings;
}

export async function patchOrcaSettings(patch: Record<string, unknown>): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/orca-settings`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ patch }),
  });
  if (!res.ok) throw new Error(`settings ${res.status}`);
  const body = (await res.json()) as { updated: Record<string, unknown> };
  return body.updated;
}

export async function launchBot(input: {
  agent: string; worktree?: string; model?: string; effort?: string; surface?: string; prompt?: string; // naming-ignore: tên field/key của orca
}): Promise<unknown> {
  const res = await fetch(`${API_BASE}/bots/launch`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(input),
  });
  if (!res.ok) throw new Error(`launch ${res.status}`);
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

export type ChatRoom = {
  id: string; worktree: string | null; status: string;
  feature: string | null; repo: string | null;
  captainSessionId: string | null;
  lastText: string | null; lastSender: string | null; lastTs: number | null;
};
export type ChatMessage = { sender: string; role: string; kind: string; text: string; ts: number };

export async function fetchChatRooms(): Promise<ChatRoom[]> {
  const res = await fetch(`${API_BASE}/team-chat`, { credentials: "include" });
  if (!res.ok) throw new Error(`rooms ${res.status}`);
  const body = (await res.json()) as { rooms: ChatRoom[] };
  return body.rooms ?? [];
}

/** Gắn captain trực room — chọn terminal có sẵn qua danh sách live (không tạo registry mới). */
export async function fetchRoomGates(roomId: string): Promise<string[]> {
  const res = await fetch(`${API_BASE}/team-chat/${roomId}/gates`, { credentials: "include" });
  if (!res.ok) return [];
  const body = (await res.json()) as { gates: { gateId: string }[] };
  return (body.gates ?? []).map((g) => g.gateId);
}

export async function setRoomCaptain(roomId: string, sessionId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/team-chat/${roomId}/captain`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ sessionId }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `captain ${res.status}`);
  }
}

export async function fetchRoomMessages(roomId: string, limit = 80): Promise<ChatMessage[]> {
  const res = await fetch(`${API_BASE}/team-chat/${roomId}/messages?limit=${limit}`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error(`messages ${res.status}`);
  const body = (await res.json()) as { messages: ChatMessage[] };
  return body.messages ?? [];
}

export async function sendRoomMessage(roomId: string, text: string): Promise<void> {
  const res = await fetch(`${API_BASE}/team-chat/${roomId}/messages`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ text }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `send ${res.status}`);
  }
}
