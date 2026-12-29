/**
 * Hybrid API middleware for AgentOS UI-V2.
 * - Live Orca routes (agents, repos, settings, gates, launch, chat) talk directly
 *   to the local headless stablyai/orca daemon (`orcad`) over Unix-socket NDJSON RPC.
 * - Portal-only state (auth, orgs, rooms, tickets) stays in-memory when no Postgres
 *   backend is configured via API_PROXY_TARGET.
 */
import crypto from "node:crypto";

const COOKIE_LOGGED_OUT = "agentos_logged_out=1";
const SESSION_COOKIE = "agentos_session";

function parseCookies(header = "") {
  const out = {};
  for (const part of header.split(";")) {
    const idx = part.indexOf("=");
    if (idx === -1) continue;
    const k = part.slice(0, idx).trim();
    const v = part.slice(idx + 1).trim();
    out[k] = decodeURIComponent(v);
  }
  return out;
}

function readJsonBody(req) {
  return new Promise((resolve) => {
    const chunks = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => {
      const raw = Buffer.concat(chunks).toString("utf8").trim();
      if (!raw) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch {
        resolve({});
      }
    });
    req.on("error", () => resolve({}));
  });
}

function sendJson(res, status, data, extraHeaders = {}) {
  const body = JSON.stringify(data);
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
    ...extraHeaders,
  });
  res.end(body);
}

function createStore() {
  const now = Date.now();
  const isoNow = new Date(now).toISOString();

  const users = [
    { email: "admin@agentos.local", display_name: "Admin", role: "admin", created_at: isoNow },
    { email: "member@agentos.local", display_name: "Member", role: "member", created_at: isoNow },
  ];

  const orcaRepos = [
    { orcaRepoId: "repo-agentos", name: "agentos", path: "/workspace/agentos", url: "https://github.com/wakii-dev/agentos" },
    { orcaRepoId: "repo-vinext", name: "vinext", path: "/workspace/vinext", url: "https://github.com/wakii-dev/vinext" },
  ];

  const orgs = [
    {
      id: "org-main",
      name: "AgentOS Core",
      run_id: "run-core-001",
      created_by: "admin@agentos.local",
      autonomy_bypass_gate: false,
      members: [
        { email: "admin@agentos.local", org_role: "owner" },
        { email: "member@agentos.local", org_role: "member" },
      ],
      repos: [
        { id: "repo-agentos", name: "agentos", path: "/workspace/agentos", url: "https://github.com/wakii-dev/agentos", mr_target_branch: "main" },
      ],
    },
  ];

  const bots = [
    {
      id: "agentos.captain",
      name: "Captain on duty",
      kind: "terminal",
      repo: "agentos",
      status: "working",
      bound: true,
      since: now - 15 * 60_000,
      work: { changes: 6, chats: 14, replies: 12 },
    },
    {
      id: "agentos.dev",
      name: "Project setup",
      kind: "terminal",
      repo: "agentos",
      status: "done",
      bound: true,
      since: now - 40 * 60_000,
      work: { changes: 4, chats: 8, replies: 8 },
    },
    {
      id: "chat.weaver",
      name: "weaver",
      kind: "chat",
      repo: "FE",
      status: "working",
      bound: true,
      since: now - 8 * 60_000,
      work: { changes: 5, chats: 11, replies: 9 },
    },
    {
      id: "chat.mason",
      name: "mason",
      kind: "chat",
      repo: "QA/test",
      status: "waiting",
      bound: true,
      since: now - 22 * 60_000,
      work: { changes: 3, chats: 7, replies: 6 },
    },
    {
      id: "chat.scout",
      name: "scout",
      kind: "chat",
      repo: "research",
      status: "blocked",
      bound: true,
      since: now - 12 * 60_000,
      work: { changes: 2, chats: 5, replies: 4 },
    },
    {
      id: "chat.smith",
      name: "smith",
      kind: "chat",
      repo: "merge",
      status: "working",
      bound: true,
      since: now - 5 * 60_000,
      work: { changes: 7, chats: 9, replies: 9 },
    },
  ];

  const orgBots = {
    "org-main": [
      { id: "agentos.captain", title: "Captain on duty", added_at: isoNow },
      { id: "chat.weaver", title: "weaver", added_at: isoNow },
    ],
  };

  let gates = [
    {
      gateId: "gate-plan-01",
      runId: "run-core-001",
      taskId: "task-01",
      ticketId: "tk-101",
      room: "room-main",
      question: "Approve deployment target for UI-V2 standalone portal?",
      options: ["approve", "reject"],
      createdAt: isoNow,
      botId: "chat.mason",
      botName: "mason",
    },
  ];

  const tasks = [
    {
      taskId: "task-01",
      title: "Migrate UI-V2 workspace to Node.js 22",
      spec: "Configure Vite dev/preview server on 0.0.0.0:3000 with in-memory API fallback.",
      status: "working",
      deps: [],
      depTitles: [],
      requestedBy: "admin@agentos.local",
      createdAt: isoNow,
      dispatchedAt: isoNow,
      completedAt: null,
      result: null,
      dispatchStatus: "running",
      runId: "run-core-001",
      botId: "agentos.captain",
      orgId: "org-main",
      createdBy: "admin@agentos.local",
    },
    {
      taskId: "task-02",
      title: "Verify headless runtime availability",
      spec: "Check stablyai/orca GitHub release artifacts for linux-x64 headless execution.",
      status: "waiting",
      deps: ["task-01"],
      depTitles: ["Migrate UI-V2 workspace to Node.js 22"],
      requestedBy: "admin@agentos.local",
      createdAt: isoNow,
      dispatchedAt: null,
      completedAt: null,
      result: null,
      dispatchStatus: "queued",
      runId: "run-core-001",
      botId: "chat.scout",
      orgId: "org-main",
      createdBy: "admin@agentos.local",
    },
  ];

  const tickets = [
    {
      id: "tk-101",
      orgId: "org-main",
      route: "fullflow",
      title: "UI-V2 standalone preview setup",
      status: "open",
      created_by: "admin@agentos.local",
      created_at: isoNow,
    },
  ];

  const chatHistory = {
    "chat.weaver": [
      { who: "worker", text: "UI-V2 standalone API stub is active. Ask me to check components or layout.", ts: isoNow },
    ],
    "chat.mason": [
      { who: "worker", text: "Waiting on gate-plan-01 approval before proceeding.", ts: isoNow },
    ],
    "chat.scout": [
      { who: "worker", text: "External orca daemon socket is unavailable in standalone mode.", ts: isoNow },
    ],
  };

  const gateDecisions = [];
  const raiConfig = {
    enabled: true,
    mcpUrl: "https://rai.frt.vn/mcp",
    timeoutS: 5,
    fallbackPolicy: "continue",
    tokenConfigured: false,
    status: "not_configured",
    statusLabel: "Chưa cấu hình JWT RAI MCP (chế độ an toàn)",
    lastCheckedAt: null,
    lastDetail: null,
    touchpoints: ["b3_shape", "b5_build", "b6_verify"],
    updatedAt: null,
  };

  const settings = {
    defaultTuiAgent: "claude",
    agentDefaultSurface: "chat",
    disabledTuiAgents: [],
    agentDefaultArgs: {},
    agentDefaultEnv: {},
    agentCmdOverrides: {},
    nativeChatAutoName: true,
    nativeChatAutoContinueAfterUsageLimit: false,
    nativeChatIdleStopMinutes: 30,
    nativeChatInheritShellEnvironment: true,
    nestedWorkerMaxDepth: 2,
    orchestrationWorkerAutoReleaseEnabled: true,
    defaultTaskSource: "portal",
    branchPrefix: "agentos/",
    terminalScrollbackRows: 2000,
  };

  const settingsSchema = {
    defaultTuiAgent: "str",
    agentDefaultSurface: "str",
    disabledTuiAgents: "list",
    agentDefaultArgs: "map",
    agentDefaultEnv: "map",
    agentCmdOverrides: "map",
    nativeChatAutoName: "bool",
    nativeChatAutoContinueAfterUsageLimit: "bool",
    nativeChatIdleStopMinutes: "int",
    nativeChatInheritShellEnvironment: "bool",
    nestedWorkerMaxDepth: "int",
    orchestrationWorkerAutoReleaseEnabled: "bool",
    defaultTaskSource: "str",
    branchPrefix: "str",
    terminalScrollbackRows: "int",
  };

  const environments = [];

  return {
    users,
    orcaRepos,
    environments,
    orgs,
    bots,
    orgBots,
    getGates: () => gates,
    setGates: (next) => {
      gates = next;
    },
    tasks,
    tickets,
    chatHistory,
    gateDecisions,
    raiConfig,
    settings,
    settingsSchema,
    knownAgents: ["claude", "codex", "gemini"],
  };
}

function getCurrentUser(req, store) {
  const cookies = parseCookies(req.headers.cookie);
  if (cookies.agentos_logged_out === "1") return null;
  const email = cookies[SESSION_COOKIE] || "admin@agentos.local";
  const found = store.users.find((u) => u.email === email);
  return found ? { email: found.email, role: found.role } : { email: "admin@agentos.local", role: "admin" };
}

const ORCA_SETTINGS_WHITELIST = {
  defaultTuiAgent: "str",
  agentDefaultSurface: "str",
  disabledTuiAgents: "list",
  agentDefaultArgs: "map",
  agentDefaultEnv: "map",
  agentCmdOverrides: "map",
  nativeChatAutoName: "bool",
  nativeChatAutoContinueAfterUsageLimit: "bool",
  nativeChatIdleStopMinutes: "int",
  nativeChatInheritShellEnvironment: "bool",
  nestedWorkerMaxDepth: "int",
  orchestrationWorkerAutoReleaseEnabled: "bool",
  defaultTaskSource: "str",
  branchPrefix: "str",
  terminalScrollbackRows: "int",
};

const KNOWN_ORCA_AGENTS = [
  "claude",
  "claude-agent-teams",
  "codex",
  "copilot-cli",
  "dsh",
  "gemini",
  "goose",
  "pi",
];

const KNOWN_STATES = new Set(["working", "blocked", "waiting", "done"]);

function mapOrcaAgentsToBots(agents = []) {
  const groups = new Map();
  const sorted = [...agents].sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0));
  for (const a of sorted) {
    const state = String(a.state || "");
    const status = KNOWN_STATES.has(state) ? state : "idle";
    const rawRepo = String(a.repo || a.workspace || "");
    const baseName = String(
      a.title ||
        (a.kind === "terminal" && rawRepo ? `${rawRepo} (${a.agent || "terminal"})` : a.agent) ||
        a.orcaSessionId ||
        "bot"
    );
    const id = String(a.orcaSessionId || a.terminalHandle || baseName);
    const repo = a._env ? (rawRepo ? `${a._env} · ${rawRepo}` : String(a._env)) : rawRepo;
    groups.set(id, {
      id,
      name: baseName,
      kind: a.kind === "terminal" ? "terminal" : "chat",
      agent: a.agent || null,
      repo,
      environment: a._env || null,
      status,
      bound: true,
      since: a.updatedAt || Date.now(),
      sessions: a.orcaSessionId
        ? [{ sessionId: a.orcaSessionId, status, updatedAt: a.updatedAt, repo }]
        : [],
    });
  }
  return [...groups.values()];
}

export function createMockApiMiddleware(orca = null, backend = null) {
  const store = createStore();

  return async function mockApiMiddleware(req, res, next) {
    const rawUrl = req.url || "/";
    if (!rawUrl.startsWith("/api/")) return next();

    const url = new URL(rawUrl, "http://localhost:3000");
    const path = url.pathname.slice("/api".length) || "/";
    const method = (req.method || "GET").toUpperCase();

    // ── Orca Bridge Status ──
    if (path === "/orca/status" && method === "GET") {
      if (!orca) return sendJson(res, 200, { connected: false, installed: false });
      const st = orca.status();
      const alive = await orca.probeAlive();
      let reposCount = 0;
      let agentsCount = 0;
      let environments = [];
      try {
        const [repos, agents, envs] = await Promise.all([
          orca.listAllRepos(),
          orca.listAllAgents(),
          orca.listEnvironments(),
        ]);
        reposCount = repos.length;
        agentsCount = agents.filter((a) => !a.kind || a.kind === "chat").length;
        environments = envs.map((e) => e.name);
      } catch {
        /* ignore */
      }
      return sendJson(res, 200, {
        connected: alive || environments.length > 0,
        ...st,
        reposCount,
        agentsCount,
        environments,
        ...(backend ? { backend: backend.status() } : {}),
      });
    }

    // ── Orca Remote Environments (Pair Host) ──
    if (path === "/orca/environments" && method === "GET") {
      if (orca) {
        try {
          const environments = await orca.listEnvironments(true);
          return sendJson(res, 200, { environments });
        } catch (err) {
          return sendJson(res, 502, { detail: err?.message || "Không thể đọc danh sách host pair" });
        }
      }
      return sendJson(res, 200, { environments: store.environments });
    }

    if (path === "/orca/environments" && method === "POST") {
      if (!backend?.status().configured) {
        const currentUser = getCurrentUser(req, store);
        if (!currentUser) return sendJson(res, 401, { detail: "unauthorized" });
        if (currentUser.role !== "admin") {
          return sendJson(res, 403, { detail: "Chỉ quản trị viên mới có quyền thêm host pair" });
        }
      }
      const body = await readJsonBody(req);
      const name = String(body.name || "").trim();
      const pairingCode = String(body.pairingCode || body.pairing_code || "").trim();
      if (!name || !pairingCode) {
        return sendJson(res, 400, { detail: "Vui lòng nhập đầy đủ Tên host và Pairing code" });
      }
      if (name.toLowerCase() === "local") {
        return sendJson(res, 400, { detail: "Tên 'local' được hệ thống giữ riêng — vui lòng chọn tên khác" });
      }
      if (orca) {
        try {
          const result = await orca.addEnvironment(name, pairingCode);
          return sendJson(res, 200, { ok: true, ...result });
        } catch (err) {
          const status = err?.code === "invalid_argument" ? 400 : 502;
          return sendJson(res, status, { detail: err?.message || "Pair host thất bại" });
        }
      }
      const existing = store.environments.find((e) => e.name === name);
      if (existing) {
        existing.updatedAt = Date.now();
        return sendJson(res, 200, {
          ok: true,
          environment: existing,
          updatedExisting: true,
          environments: store.environments,
        });
      }
      const created = {
        id: `env-${Date.now().toString(36)}`,
        name,
        hostPlatform: "linux",
        createdAt: Date.now(),
        updatedAt: Date.now(),
      };
      store.environments.push(created);
      return sendJson(res, 200, {
        ok: true,
        environment: created,
        updatedExisting: false,
        environments: store.environments,
      });
    }

    const envDeleteMatch = path.match(/^\/orca\/environments\/([^/]+)$/);
    if (envDeleteMatch && method === "DELETE") {
      if (!backend?.status().configured) {
        const currentUser = getCurrentUser(req, store);
        if (!currentUser) return sendJson(res, 401, { detail: "unauthorized" });
        if (currentUser.role !== "admin") {
          return sendJson(res, 403, { detail: "Chỉ quản trị viên mới có quyền gỡ host pair" });
        }
      }
      const selector = decodeURIComponent(envDeleteMatch[1]);
      if (orca) {
        try {
          const result = await orca.removeEnvironment(selector);
          return sendJson(res, 200, { ok: true, ...result });
        } catch (err) {
          const status = err?.code === "invalid_argument" ? 400 : 502;
          return sendJson(res, status, { detail: err?.message || "Gỡ host pair thất bại" });
        }
      }
      const removed = store.environments.find((e) => e.id === selector || e.name === selector) || null;
      store.environments = store.environments.filter((e) => e.id !== selector && e.name !== selector);
      return sendJson(res, 200, { ok: true, removed, environments: store.environments });
    }

    if (path === "/orca/pair" && (method === "GET" || method === "POST")) {
      if (!backend?.status().configured) {
        const currentUser = getCurrentUser(req, store);
        if (!currentUser) return sendJson(res, 401, { detail: "unauthorized" });
        if (currentUser.role !== "admin") {
          return sendJson(res, 403, { detail: "Chỉ quản trị viên mới có quyền tạo mã pair" });
        }
      }
      const body = method === "POST" ? await readJsonBody(req) : {};
      const rawAddress = String(
        (method === "POST" ? body.address : url.searchParams.get("address")) || ""
      ).trim();
      if (rawAddress && (rawAddress.length > 256 || /[\r\n\0]/.test(rawAddress))) {
        return sendJson(res, 400, { detail: "Địa chỉ endpoint không hợp lệ" });
      }
      const rotate =
        method === "POST" ? Boolean(body.rotate) : url.searchParams.get("rotate") === "1";
      const mobile =
        method === "POST" ? Boolean(body.mobile) : url.searchParams.get("mobile") === "1";
      if (orca) {
        try {
          const offer = await orca.getPairingOffer({
            address: rawAddress || undefined,
            rotate,
            mobile,
          });
          return sendJson(res, 200, offer);
        } catch (err) {
          const status = err?.code === "invalid_argument" ? 400 : 502;
          return sendJson(res, status, { detail: err?.message || "Không thể tạo pairing code" });
        }
      }
      return sendJson(res, 200, {
        available: true,
        pairingUrl: "orca://pair?code=mock-pairing-code",
        endpoint: rawAddress ? `ws://${rawAddress}` : "ws://127.0.0.1:6768",
        deviceId: "mock-device",
      });
    }

    // ── Auth ──
    if (path === "/auth/me" && method === "GET") {
      if (backend?.status().configured) {
        return sendJson(res, 401, { error: { code: "unauthorized", message: "chưa đăng nhập" } });
      }
      const user = getCurrentUser(req, store);
      if (!user) return sendJson(res, 401, { error: "unauthorized" });
      return sendJson(res, 200, user);
    }

    if (path === "/auth/login" && method === "POST") {
      const body = await readJsonBody(req);
      const email = String(body.email || "").trim().toLowerCase();
      const password = String(body.password || "");
      if (!email || !password) return sendJson(res, 401, { detail: "bad_credentials" });
      let user = store.users.find((u) => u.email === email);
      if (!user) {
        user = { email, display_name: email.split("@")[0] || email, role: "admin", created_at: new Date().toISOString() };
        store.users.push(user);
      }
      return sendJson(
        res,
        200,
        { ok: true, user: { email: user.email, role: user.role, display_name: user.display_name } },
        {
          "set-cookie": [
            `${SESSION_COOKIE}=${encodeURIComponent(user.email)}; Path=/; HttpOnly; SameSite=Lax`,
            `agentos_logged_out=; Path=/; Max-Age=0; SameSite=Lax`,
          ],
        },
      );
    }

    if (path === "/auth/logout" && method === "POST") {
      return sendJson(
        res,
        200,
        { ok: true },
        {
          "set-cookie": [
            `${SESSION_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax`,
            `${COOKIE_LOGGED_OUT}; Path=/; SameSite=Lax`,
          ],
        },
      );
    }

    if (path === "/auth/users" && method === "GET") {
      return sendJson(res, 200, { users: store.users });
    }

    if (path === "/auth/users" && method === "POST") {
      const body = await readJsonBody(req);
      const email = String(body.email || "").trim().toLowerCase();
      const role = body.role === "admin" ? "admin" : "member";
      if (!email) return sendJson(res, 400, { detail: "email required" });
      if (store.users.some((u) => u.email === email)) return sendJson(res, 409, { detail: "duplicate" });
      store.users.push({ email, display_name: email.split("@")[0] || email, role, created_at: new Date().toISOString() });
      return sendJson(res, 200, { ok: true, email, role });
    }

    // ── Orgs & Repos & Bots ──
    if ((path === "/repos" || path === "/orca/repos") && method === "GET") {
      if (orca) {
        try {
          const rawRepos = await orca.listAllRepos();
          if (rawRepos.length > 0) {
            if (path === "/orca/repos") {
              return sendJson(res, 200, {
                repos: rawRepos.map((r) => {
                  const base = r.displayName || r.path?.split("/").pop() || "";
                  return {
                    orcaRepoId: r.id,
                    name: r._env ? `${r._env} · ${base}` : base,
                    path: r.path || "",
                    url: r.gitRemoteIdentity?.remoteUrl || "",
                    ...(r._env ? { environment: r._env } : {}),
                  };
                }),
              });
            }
            return sendJson(res, 200, {
              repos: rawRepos.map((r) => {
                const base = r.displayName || r.path?.split("/").pop() || "";
                return {
                  id: r.id,
                  name: r._env ? `${r._env} · ${base}` : base,
                  url: r.gitRemoteIdentity?.remoteUrl || "",
                  bot: `${base || "repo"}.bot`,
                };
              }),
            });
          }
        } catch {
          /* fall through to in-memory fallback */
        }
      }
      if (path === "/repos") {
        return sendJson(res, 200, {
          repos: store.orcaRepos.map((r) => ({ id: r.orcaRepoId, name: r.name, url: r.url, bot: `${r.name}.bot` })),
        });
      }
      return sendJson(res, 200, { repos: store.orcaRepos });
    }

    if (path === "/orgs/my/tasks" && method === "GET") {
      if (orca) {
        try {
          const { tasks } = await orca.listAllTasks({ includeCompleted: true });
          if (tasks.length > 0) {
            return sendJson(res, 200, {
              tasks: tasks.map((t) => ({
                taskId: t.taskId,
                title: t.title,
                orgId: "org-main",
                createdBy: t.requestedBy || "admin@agentos.local",
                status: t.status,
                result: t.result,
              })),
            });
          }
        } catch {
          /* fall through */
        }
      }
      return sendJson(res, 200, {
        tasks: store.tasks.map((t) => ({
          taskId: t.taskId,
          title: t.title,
          orgId: t.orgId,
          createdBy: t.createdBy,
          status: t.status,
          result: t.result,
        })),
      });
    }

    if (path === "/orgs" && method === "GET") {
      return sendJson(res, 200, { orgs: store.orgs });
    }

    if (path === "/orgs" && method === "POST") {
      const body = await readJsonBody(req);
      const id = `org-${Date.now()}`;
      const runId = `run-${Date.now()}`;
      const user = getCurrentUser(req, store) || { email: "admin@agentos.local" };
      store.orgs.push({
        id,
        name: String(body.name || "New Project"),
        run_id: runId,
        created_by: user.email,
        autonomy_bypass_gate: false,
        members: [{ email: user.email, org_role: "owner" }],
        repos: [],
      });
      store.orgBots[id] = [];
      return sendJson(res, 200, { id, runId });
    }

    const orgMatch = path.match(/^\/orgs\/([^/]+)(?:\/(.*))?$/);
    if (orgMatch) {
      const orgId = decodeURIComponent(orgMatch[1]);
      const rest = orgMatch[2] || "";
      const org = store.orgs.find((o) => o.id === orgId);

      if (!rest && method === "DELETE") {
        const idx = store.orgs.findIndex((o) => o.id === orgId);
        if (idx >= 0) store.orgs.splice(idx, 1);
        return sendJson(res, 200, { ok: true });
      }
      if (!org) return sendJson(res, 404, { detail: "org not found" });

      if (rest === "members" && method === "POST") {
        const body = await readJsonBody(req);
        const email = String(body.email || "").trim().toLowerCase();
        if (email && !org.members.some((m) => m.email === email)) {
          org.members.push({ email, org_role: "member" });
        }
        return sendJson(res, 200, { ok: true });
      }

      if (rest === "autonomy" && method === "POST") {
        const body = await readJsonBody(req);
        org.autonomy_bypass_gate = Boolean(body.enabled);
        return sendJson(res, 200, { ok: true });
      }

      if (rest === "repos" && method === "POST") {
        const body = await readJsonBody(req);
        const rid = body.orcaRepoId || body.repoId;
        let found = store.orcaRepos.find((r) => r.orcaRepoId === rid);
        if (!found && orca) {
          try {
            const all = await orca.listAllRepos();
            const r = all.find((x) => x.id === rid);
            if (r) {
              const base = r.displayName || r.path?.split("/").pop() || "";
              found = {
                orcaRepoId: r.id,
                name: r._env ? `${r._env} · ${base}` : base,
                path: r.path || "",
                url: r.gitRemoteIdentity?.remoteUrl || "",
              };
            }
          } catch {
            /* ignore */
          }
        }
        if (found && !org.repos.some((r) => r.id === found.orcaRepoId)) {
          org.repos.push({ id: found.orcaRepoId, name: found.name, path: found.path, url: found.url, mr_target_branch: "main" });
        }
        return sendJson(res, 200, { ok: true });
      }

      const mrMatch = rest.match(/^repos\/([^/]+)\/mr-target$/);
      if (mrMatch && method === "POST") {
        const repoId = decodeURIComponent(mrMatch[1]);
        const body = await readJsonBody(req);
        const repo = org.repos.find((r) => r.id === repoId);
        if (repo) repo.mr_target_branch = String(body.branch || "");
        return sendJson(res, 200, { ok: true });
      }

      if (rest === "bots" && method === "GET") {
        return sendJson(res, 200, { bots: store.orgBots[orgId] || [] });
      }

      if (rest === "bots" && method === "POST") {
        const body = await readJsonBody(req);
        const list = (store.orgBots[orgId] ||= []);
        if (body.botId && !list.some((b) => b.id === body.botId)) {
          list.push({ id: String(body.botId), title: String(body.title || body.botId), added_at: new Date().toISOString() });
        }
        return sendJson(res, 200, { ok: true });
      }

      const botDelMatch = rest.match(/^bots\/([^/]+)$/);
      if (botDelMatch && method === "DELETE") {
        const botId = decodeURIComponent(botDelMatch[1]);
        store.orgBots[orgId] = (store.orgBots[orgId] || []).filter((b) => b.id !== botId);
        return sendJson(res, 200, { ok: true });
      }
    }

    // ── Company Live / Gates / Tasks ──
    if (path === "/company/live" && method === "GET") {
      if (orca) {
        try {
          const [alive, envs] = await Promise.all([orca.probeAlive(), orca.listEnvironments()]);
          if (alive || envs.length > 0) {
            const allAgents = await orca.listAllAgents();
            const chatAgents = allAgents.filter((a) => !a.kind || a.kind === "chat");
            return sendJson(res, 200, {
              ts: Date.now(),
              source: "orca",
              bots: mapOrcaAgentsToBots(chatAgents),
            });
          }
        } catch {
          /* orcad unreachable — fall through */
        }
      }
      return sendJson(res, 200, {
        source: "db",
        bots: store.bots.filter((b) => !b.kind || b.kind === "chat"),
      });
    }

    if (path === "/orca/bots" && method === "GET") {
      if (orca) {
        try {
          const allAgents = await orca.listAllAgents().catch(() => []);
          const chatAgents = allAgents.filter((a) => !a.kind || a.kind === "chat");
          const bots = mapOrcaAgentsToBots(chatAgents).map((b) => ({
            id: b.id,
            name: b.name,
            kind: b.kind,
            agent: b.agent || null,
            status: b.status,
            repo: b.repo || "",
            environment: b.environment || null,
          }));
          return sendJson(res, 200, { source: "orca", bots });
        } catch {
          /* fall through */
        }
      }
      return sendJson(res, 200, {
        source: "db",
        bots: store.bots
          .filter((b) => !b.kind || b.kind === "chat")
          .map((b) => ({
            id: b.id,
            name: b.name,
            kind: b.kind || "chat",
            agent: null,
            status: b.status || "idle",
            repo: b.repo || "",
            environment: null,
          })),
      });
    }

    if (path === "/company/gates" && method === "GET") {
      let orcaGates = [];
      if (orca) {
        try {
          orcaGates = await orca.listAllGates();
        } catch {
          /* fall through */
        }
      }
      const storeGates = store.getGates();
      const gateMap = new Map();
      for (const g of orcaGates) gateMap.set(g.gateId, g);
      for (const g of storeGates) {
        if (!gateMap.has(g.gateId)) gateMap.set(g.gateId, g);
      }
      const combined = [...gateMap.values()];
      return sendJson(res, 200, { ts: "", gates: combined, count: combined.length });
    }

    if (path === "/company/gates" && method === "POST") {
      const body = await readJsonBody(req);
      if (!body.taskId || !body.question) {
        return sendJson(res, 400, { detail: "taskId and question required" });
      }
      if (orca) {
        try {
          const gate = await orca.createGate({
            taskId: body.taskId,
            question: body.question,
            options: body.options,
            runId: body.runId,
            environment: body.environment,
          });
          const gateId = gate?.id || gate?.gateId || `gate-${Date.now()}`;
          return sendJson(res, 200, { gateId });
        } catch (err) {
          return sendJson(res, 502, { detail: `createGate failed: ${err.message}` });
        }
      }
      const gateId = `gate-${Date.now().toString(36)}`;
      store.getGates().push({
        gateId,
        runId: body.runId || "run-core-001",
        taskId: body.taskId,
        question: body.question,
        options: Array.isArray(body.options) ? body.options : ["approve", "reject"],
        createdAt: new Date().toISOString(),
        botId: null,
        botName: null,
      });
      return sendJson(res, 200, { gateId });
    }

    const gateResolveMatch = path.match(/^\/company\/gates\/([^/]+)\/resolve$/);
    if (gateResolveMatch && method === "POST") {
      const gateId = decodeURIComponent(gateResolveMatch[1]);
      const body = await readJsonBody(req);
      const resolution = String(body.resolution || "approve").trim();
      let resMode = { mode: "mock", note: "resolved" };
      if (orca) {
        try {
          const rpcRes = await orca.resolveGateRpc({ gateId, resolution });
          if (rpcRes) resMode = rpcRes;
        } catch (err) {
          return sendJson(res, 502, { detail: `resolveGate failed: ${err.message}` });
        }
      }
      store.setGates(store.getGates().filter((g) => g.gateId !== gateId));
      return sendJson(res, 200, resMode);
    }

    if (path === "/company/tasks" && method === "GET") {
      const includeCompleted = url.searchParams.get("all") !== "0";
      if (orca) {
        try {
          const { tasks, runs } = await orca.listAllTasks({ includeCompleted });
          const alive = await orca.probeAlive();
          if (alive || tasks.length > 0 || runs.length > 0) {
            return sendJson(res, 200, { ts: "", tasks, count: tasks.length, runs });
          }
        } catch {
          /* fall through */
        }
      }
      const list = includeCompleted ? store.tasks : store.tasks.filter((t) => t.status !== "completed");
      return sendJson(res, 200, { ts: "", tasks: list, count: list.length });
    }

    if (path === "/company/tasks" && method === "POST") {
      const body = await readJsonBody(req);
      const spec = String(body.spec || "").trim();
      if (!spec) return sendJson(res, 400, { detail: "spec required" });
      const title = String(body.title || spec).slice(0, 80);
      if (orca) {
        try {
          const created = await orca.createAndDispatchTask({
            spec,
            title,
            deps: Array.isArray(body.deps) ? body.deps : [],
            runId: body.runId || null,
            botId: body.botId || null,
            environment: body.environment || null,
          });
          const taskObj = {
            taskId: created.taskId,
            title: created.title,
            spec,
            status: created.status,
            deps: Array.isArray(body.deps) ? body.deps : [],
            depTitles: [],
            requestedBy: "admin@agentos.local",
            createdAt: new Date().toISOString(),
            dispatchedAt: created.dispatched ? new Date().toISOString() : null,
            completedAt: null,
            result: null,
            dispatchStatus: created.status,
            runId: created.runId,
            botId: created.botId || null,
            orgId: body.orgId || "org-main",
            environment: created.environment || null,
            createdBy: "admin@agentos.local",
          };
          store.tasks.unshift(taskObj);
          return sendJson(res, 200, { task: created });
        } catch (err) {
          return sendJson(res, 502, { detail: `createTask failed: ${err.message}` });
        }
      }
      const taskId = `task-${Date.now()}`;
      const task = {
        taskId,
        title,
        spec,
        status: "ready",
        deps: Array.isArray(body.deps) ? body.deps : [],
        depTitles: [],
        requestedBy: "admin@agentos.local",
        createdAt: new Date().toISOString(),
        dispatchedAt: body.botId ? new Date().toISOString() : null,
        completedAt: null,
        result: null,
        dispatchStatus: body.botId ? "running" : "unassigned",
        runId: body.runId || "run-core-001",
        botId: body.botId || null,
        orgId: body.orgId || "org-main",
        createdBy: "admin@agentos.local",
      };
      store.tasks.unshift(task);
      return sendJson(res, 200, { task: { taskId: task.taskId, title: task.title, status: task.status } });
    }

    // ── Bots & Chat ──
    if (path === "/bots/launch" && method === "POST") {
      const body = await readJsonBody(req);
      if (orca) {
        try {
          const params = { agent: String(body.agent || "claude") };
          for (const k of ["worktree", "model", "effort", "surface", "prompt", "environment"]) {
            if (body[k]) params[k] = body[k];
          }
          const receipt = await orca.launchAgent(params);
          return sendJson(res, 200, receipt && typeof receipt === "object" ? receipt : { ok: true });
        } catch (err) {
          return sendJson(res, 502, { detail: `orca agent.launch failed: ${err.message}` });
        }
      }
      const id = `${body.agent || "bot"}.${Date.now().toString(36)}`;
      store.bots.push({
        id,
        name: body.prompt ? String(body.prompt).slice(0, 28) : `${body.agent || "agent"} worker`,
        kind: body.surface === "terminal" ? "terminal" : "chat",
        repo: body.worktree || "agentos",
        status: "working",
        bound: true,
        since: Date.now(),
        work: { changes: 0, chats: 1, replies: 0 },
      });
      return sendJson(res, 200, { ok: true, id });
    }

    const botTasksMatch = path.match(/^\/bots\/([^/]+)\/tasks$/);
    if (botTasksMatch && method === "GET") {
      const botId = decodeURIComponent(botTasksMatch[1]);
      if (orca) {
        try {
          const { tasks } = await orca.listAllTasks({ includeCompleted: true });
          const forBot = tasks.filter((t) => t.botId === botId);
          if (forBot.length > 0) return sendJson(res, 200, { tasks: forBot });
        } catch {
          /* fall through */
        }
      }
      return sendJson(res, 200, { tasks: store.tasks.filter((t) => t.botId === botId) });
    }

    function entriesToMessages(entries) {
      if (!Array.isArray(entries)) return [];
      const out = [];
      for (const e of entries) {
        if (!e || typeof e !== "object") continue;
        if (e.kind === "message" && typeof e.text === "string" && e.text.length > 0) {
          out.push({
            who: e.role === "user" ? "me" : e.role === "assistant" ? "worker" : "system",
            text: e.text,
          });
        } else if (e.kind === "error" && typeof e.text === "string" && e.text.length > 0) {
          out.push({
            who: "worker",
            text: `Error: ${e.text}`,
          });
        } else if (e.kind === "tool" && e.name) {
          out.push({
            who: "system",
            text: `${e.name}${e.state ? ` · ${e.state}` : ""}`,
          });
        }
      }
      return out;
    }

    function lastAssistantTextFromEntries(entries) {
      if (!Array.isArray(entries)) return null;
      for (let i = entries.length - 1; i >= 0; i -= 1) {
        const e = entries[i];
        if (e && e.kind === "message" && e.role === "assistant" && typeof e.text === "string" && e.text.length > 0) {
          return e.text;
        }
      }
      return null;
    }

    const botHistMatch = path.match(/^\/bots\/([^/]+)\/chat\/history$/);
    if (botHistMatch && method === "GET") {
      const botId = decodeURIComponent(botHistMatch[1]);
      const limitParam = Number.parseInt(url.searchParams.get("limit") || "200", 10);
      const limit = Number.isFinite(limitParam) && limitParam > 0 ? limitParam : 200;
      if (orca) {
        try {
          if (botId.startsWith("term_")) {
            const termRead = await orca.readTerminal(botId);
            const tail = (termRead?.terminal?.tail || []).join("\n").trim();
            if (tail) {
              return sendJson(res, 200, {
                messages: [{ who: "worker", text: `\`\`\`\n${tail}\n\`\`\``, ts: null }],
              });
            }
          } else {
            const readRes = await orca.readAgent(botId);
            const msgs = entriesToMessages(readRes?.entries);
            if (msgs.length > 0) {
              return sendJson(res, 200, { messages: msgs.slice(-limit) });
            }
          }
        } catch {
          /* fall through to local history */
        }
      }
      return sendJson(res, 200, { messages: (store.chatHistory[botId] || []).slice(-limit) });
    }

    const chatMatch = path.match(/^\/chat\/([^/]+)$/);
    if (chatMatch) {
      const sessionId = decodeURIComponent(chatMatch[1]);
      if (orca) {
        if (method === "GET") {
          try {
            const allAgents = await orca.listAllAgents();
            const agent = allAgents.find(
              (a) => a.orcaSessionId === sessionId || a.terminalHandle === sessionId || a.workspace === sessionId,
            );
            if (agent) {
              let readRes = null;
              if (agent.orcaSessionId) {
                try {
                  readRes = await orca.readAgent(agent.orcaSessionId);
                } catch {
                  /* keep agent.list summary if agent.read is unavailable */
                }
              }
              const fullMessages = entriesToMessages(readRes?.entries);
              const fullLastAssistant = lastAssistantTextFromEntries(readRes?.entries);
              return sendJson(res, 200, {
                id: sessionId,
                kind: agent.kind,
                state: readRes?.state || agent.state,
                title: agent.title || agent.workspace || agent.agent || sessionId,
                lastAssistantMessage: fullLastAssistant || agent.lastAssistantMessage || null,
                ...(fullMessages.length > 0 ? { messages: fullMessages } : {}),
                updatedAt: agent.updatedAt || Date.now(),
              });
            }
            const allTerms = await orca.listAllTerminals();
            const term = allTerms.find((t) => t.handle === sessionId);
            if (term) {
              let screenText = String(term.preview || "").trim();
              try {
                const termRead = await orca.readTerminal(sessionId);
                const tail = (termRead?.terminal?.tail || []).join("\n").trim();
                if (tail) screenText = tail;
              } catch {
                /* keep preview */
              }
              const atShellPrompt = !term.lastOutputAt || /[$#>%]\s*$/.test(String(term.preview || "").trim());
              const recentlyActive = Boolean(
                term.lastOutputAt && Date.now() - term.lastOutputAt < 15_000 && !atShellPrompt
              );
              return sendJson(res, 200, {
                id: sessionId,
                kind: "terminal",
                state: recentlyActive ? "working" : term.connected ? "waiting" : "idle",
                title: term.title || sessionId,
                lastAssistantMessage: screenText ? `\`\`\`\n${screenText}\n\`\`\`` : null,
                updatedAt: term.lastOutputAt || Date.now(),
              });
            }
          } catch {
            /* fall through */
          }
        } else if (method === "POST") {
          const body = await readJsonBody(req);
          const text = String(body.text || "").trim();
          if (text) {
            try {
              const receipt = sessionId.startsWith("term_")
                ? await orca.sendTerminal(sessionId, text)
                : await orca.sendAgent(sessionId, text);
              return sendJson(res, 200, receipt && typeof receipt === "object" ? receipt : { ok: true });
            } catch (err) {
              return sendJson(res, 502, { detail: `orca send failed: ${err.message}` });
            }
          }
        }
      }
      const bot = store.bots.find((b) => b.id === sessionId);
      const history = (store.chatHistory[sessionId] ||= []);
      if (method === "GET") {
        const lastWorker = [...history].reverse().find((m) => m.who === "worker");
        return sendJson(res, 200, {
          id: sessionId,
          kind: bot?.kind || "chat",
          state: bot?.status || "idle",
          title: bot?.name || sessionId,
          lastAssistantMessage: lastWorker?.text || null,
          updatedAt: Date.now(),
        });
      }
      if (method === "POST") {
        const body = await readJsonBody(req);
        const text = String(body.text || "").trim();
        if (text) {
          const ts = new Date().toISOString();
          history.push({ who: "me", text, ts });
          history.push({
            who: "worker",
            text: `Received: "${text}".`,
            ts,
          });
        }
        return sendJson(res, 200, { ok: true });
      }
    }

    // ── Harness ──
    if (path === "/harness/watchdog" && method === "GET") {
      return sendJson(res, 200, { findings: [] });
    }

    if (path === "/harness/tickets" && method === "GET") {
      const orgId = url.searchParams.get("orgId");
      const list = orgId ? store.tickets.filter((t) => t.orgId === orgId) : store.tickets;
      return sendJson(res, 200, { tickets: list });
    }

    if (path === "/harness/tickets" && method === "POST") {
      const body = await readJsonBody(req);
      const ticketId = `tk-${Date.now().toString(36)}`;
      store.tickets.unshift({
        id: ticketId,
        orgId: body.orgId || "org-main",
        route: body.route || "fullflow",
        title: String(body.title || "New ticket"),
        status: "open",
        created_by: "admin@agentos.local",
        created_at: new Date().toISOString(),
      });
      return sendJson(res, 200, {
        ticketId,
        route: body.route || "fullflow",
        worktreeId: "wt-main",
        rootTaskId: null,
        phases: [{ phase: "intake", taskId: null, kind: "spec" }],
        dispatched: true,
      });
    }

    const tkActMatch = path.match(/^\/harness\/tickets\/([^/]+)\/(close|retry|approve)$/);
    if (tkActMatch && method === "POST") {
      const ticketId = decodeURIComponent(tkActMatch[1]);
      const action = tkActMatch[2];
      const tk = store.tickets.find((t) => t.id === ticketId);
      if (tk) tk.status = action === "close" ? "closed" : action === "approve" ? "approved" : "open";
      return sendJson(res, 200, { ok: true });
    }

    // ── Orca Settings ──
    if (path === "/orca-settings" && method === "GET") {
      if (orca) {
        try {
          const result = await orca.call("settings.get", {}, { timeoutMs: 5000 });
          const all = result?.settings || {};
          const filtered = {};
          for (const k of Object.keys(ORCA_SETTINGS_WHITELIST)) {
            if (k in all) filtered[k] = all[k];
          }
          return sendJson(res, 200, {
            settings: filtered,
            schema: ORCA_SETTINGS_WHITELIST,
            knownAgents: KNOWN_ORCA_AGENTS,
          });
        } catch {
          /* fall through */
        }
      }
      return sendJson(res, 200, {
        settings: store.settings,
        schema: store.settingsSchema,
        knownAgents: store.knownAgents,
      });
    }

    if (path === "/orca-settings" && method === "PATCH") {
      const body = await readJsonBody(req);
      const patch = body && typeof body.patch === "object" ? body.patch : {};
      if (orca) {
        try {
          const unknown = Object.keys(patch).filter((k) => !(k in ORCA_SETTINGS_WHITELIST));
          if (unknown.length > 0) {
            return sendJson(res, 400, { detail: `keys outside whitelist: ${unknown.join(", ")}` });
          }
          const result = await orca.call("settings.update", patch, { timeoutMs: 5000 });
          const all = result?.settings || {};
          const updated = {};
          for (const k of Object.keys(patch)) {
            updated[k] = k in all ? all[k] : patch[k];
          }
          return sendJson(res, 200, { updated });
        } catch (err) {
          return sendJson(res, 502, { detail: `orca settings.update failed: ${err.message}` });
        }
      }
      Object.assign(store.settings, patch);
      return sendJson(res, 200, { updated: patch });
    }

    // ── Single-spine Ticket Board, Timeline & Gate Decisions (fallback when backend starting) ──
    if (path === "/harness/board" && method === "GET") {
      const orgId = url.searchParams.get("orgId") || "";
      const statusFilter = url.searchParams.get("status") || "all";
      const q = (url.searchParams.get("q") || "").trim().toLowerCase();
      const rows = store.tickets
        .filter((t) => (!orgId || t.orgId === orgId))
        .filter((t) => !q || t.id.toLowerCase().includes(q) || t.title.toLowerCase().includes(q))
        .map((t) => ({
          id: t.id,
          orgId: t.orgId,
          route: t.route,
          title: t.title,
          status: t.status,
          boardStatus: t.status === "done" || t.status === "closed" ? "done" : t.status === "failed" ? "escalated" : "running",
          currentPhase: "shape",
          pendingGatesCount: 0,
          raiStatus: "none",
          escalated: false,
          createdBy: t.created_by,
          createdAt: t.created_at,
          updatedAtMs: Date.parse(t.created_at) || Date.now(),
        }))
        .filter((r) => statusFilter === "all" || r.boardStatus === statusFilter);
      return sendJson(res, 200, { orgId, tickets: rows, count: rows.length });
    }

    const tkTimelineMatch = path.match(/^\/harness\/tickets\/([^/]+)\/timeline$/);
    if (tkTimelineMatch && method === "GET") {
      const ticketId = decodeURIComponent(tkTimelineMatch[1]);
      const tk = store.tickets.find((t) => t.id === ticketId);
      if (!tk) return sendJson(res, 404, { detail: "ticket không tồn tại" });
      return sendJson(res, 200, {
        ticket: {
          id: tk.id,
          org_id: tk.orgId,
          route: tk.route,
          title: tk.title,
          status: tk.status,
          created_by: tk.created_by,
          repos: [],
        },
        phases: [
          { key: "shape", title: "Shape", kind: "bot", checkpoint: true, approved: false, status: "ready", raiTouchpoint: "b3_shape" },
          { key: "build", title: "Build", kind: "bot", checkpoint: false, approved: false, status: "pending", raiTouchpoint: "b5_build" },
          { key: "quality_gate", title: "Quality gate", kind: "bot", checkpoint: false, approved: false, status: "pending", raiTouchpoint: "b6_verify" },
        ],
        pendingGate: null,
        timeline: [
          {
            id: `created-${tk.id}`,
            kind: "ticket",
            title: `Khởi tạo ticket (${tk.route})`,
            detail: tk.title,
            actor: tk.created_by,
            status: "ok",
            tsMs: Date.parse(tk.created_at) || Date.now(),
          },
          ...store.gateDecisions
            .filter((d) => d.ticketId === tk.id)
            .map((d) => ({
              id: `gate-${d.gateId}-${d.tsMs}`,
              kind: "gate",
              title: `Gate ${d.gateId} — ${d.action}`,
              detail: d.note,
              actor: d.decidedBy,
              status: d.action === "approved" ? "ok" : d.action === "escalated" ? "err" : "warn",
              tsMs: d.tsMs,
            })),
        ],
      });
    }

    const tkDecideMatch = path.match(/^\/harness\/tickets\/([^/]+)\/gates\/decide$/);
    if (tkDecideMatch && method === "POST") {
      const ticketId = decodeURIComponent(tkDecideMatch[1]);
      const body = await readJsonBody(req);
      const action = String(body.action || "").trim();
      const note = String(body.note || "").trim();
      if ((action === "request_changes" || action === "escalate") && !note) {
        return sendJson(res, 422, { detail: "Bắt buộc nhập lý do khi yêu cầu làm lại hoặc leo thang" });
      }
      const user = getCurrentUser(req, store) || { email: "admin@agentos.local" };
      const dbAction = action === "approve" ? "approved" : action === "request_changes" ? "changes_requested" : "escalated";
      store.gateDecisions.unshift({
        ticketId,
        gateId: `${ticketId}/${body.phase || "checkpoint"}`,
        action: dbAction,
        note,
        decidedBy: user.email,
        tsMs: Date.now(),
      });
      return sendJson(res, 200, { ok: true, ticketId, action: dbAction, decidedBy: user.email });
    }

    // ── RAI MCP fail-safe config/probe (fallback when backend starting) ──
    if (path === "/rai/config" && method === "GET") {
      const orgId = url.searchParams.get("orgId") || "org-main";
      return sendJson(res, 200, { orgId, ...store.raiConfig });
    }

    if (path === "/rai/config" && method === "PATCH") {
      const body = await readJsonBody(req);
      if (typeof body.enabled === "boolean") store.raiConfig.enabled = body.enabled;
      if (typeof body.mcpUrl === "string" && body.mcpUrl.trim()) store.raiConfig.mcpUrl = body.mcpUrl.trim();
      if (typeof body.timeoutS === "number") store.raiConfig.timeoutS = Math.max(1, Math.min(30, body.timeoutS));
      if (body.fallbackPolicy === "continue" || body.fallbackPolicy === "escalate") {
        store.raiConfig.fallbackPolicy = body.fallbackPolicy;
      }
      store.raiConfig.updatedAt = Date.now();
      return sendJson(res, 200, { orgId: body.orgId || "org-main", ...store.raiConfig });
    }

    if (path === "/rai/probe" && method === "POST") {
      const body = await readJsonBody(req);
      store.raiConfig.lastCheckedAt = Date.now();
      store.raiConfig.status = store.raiConfig.enabled ? "not_configured" : "disabled";
      store.raiConfig.lastDetail = "Chờ backend FastAPI sẵn sàng để kiểm tra JWT thực tế.";
      return sendJson(res, 200, { orgId: body.orgId || "org-main", ...store.raiConfig });
    }

    return sendJson(res, 404, { detail: `unhandled mock route ${method} ${path}` });
  };
}
