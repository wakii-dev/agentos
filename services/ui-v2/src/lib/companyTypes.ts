/**
 * Model dữ liệu bản đồ — BUBBLE = BOT (B chốt 2026-12-22: chỉ show bot, mỗi
 * session orca 1 bubble; repo/workspace chỉ là nhãn phụ). Trạng thái = enum
 * orca VERBATIM (docs/decisions.md — luật 3) + `idle` (chưa biết/chưa nối).
 */

export type OrcaStatus = "working" | "blocked" | "waiting" | "done";

/** Status hiển thị trên map: enum orca + `idle` (chưa nối orca / không signal). */
export type BotStatus = OrcaStatus | "idle";

/** Dot-variant phụ (src/shared/agent-status/contracts/agent-status-types.ts của orca). */ // naming-ignore: tên field/key của orca
export type OrcaStatusDot =
  | "working"
  | "monitoring"
  | "blocked"
  | "waiting"
  | "interrupted"
  | "failed"
  | "done"
  | "idle"
  | "unverifiable"
  | "unconfirmed"
  | "permission";

export type BotKind = "terminal" | "chat";

export type BotRole = "architect" | "implementer" | "reviewer" | "qa" | "devops" | "generalist";

export type BotScorecard = {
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

export type BotSession = {
  sessionId: string;
  status: string;
  updatedAt?: number;
  repo: string;
  kind?: BotKind;
  agent?: string | null;
  title?: string;
};

/** 1 bubble trên map = 1 bot (gom nhiều session orca nếu cùng định danh). */
export type BotBubble = {
  /** id định danh bot (hoặc orcaSessionId nếu chỉ có 1 session) */ // naming-ignore: tên field/key của orca
  id: string;
  /** title session (hoặc tên agent nếu không có title) */ // naming-ignore: tên field/key của orca
  name: string;
  /** verbatim từ agent.list — terminal không chat qua portal được */ // naming-ignore: tên field/key của orca
  kind: BotKind;
  /** nhãn repo/workspace phụ */
  repo: string;
  status: BotStatus;
  bound?: boolean;
  /** epoch ms cập nhật gần nhất */
  since?: number;
  /** khối lượng việc trong ngày (portal tự quan sát): đổi status + tin gửi/nhận */
  work?: { changes: number; chats: number; replies: number };
  /** (tk_a28434b2eb) bóng session bên trong quả cầu bot — group theo định danh bot */
  sessions?: BotSession[];
  /** Tóm tắt số lượng task đang chạy / chờ / hoàn thành của bot */
  taskCounts?: { active: number; queued: number; completed: number };
  /** Task đang chạy hiện tại của bot để hiển thị tóm tắt trên Map */
  activeTask?: { taskId: string; title: string; status: string } | null;
  /** Host/environment Orca (null = local) */
  environment?: string | null;
  /** AgentOS Bot System blueprint & runtime metadata */
  role?: BotRole | (string & {});
  domains?: string[];
  agentCli?: string;
  model?: string;
  effort?: string;
  systemPrompt?: string;
  defaultWorktree?: string;
  maxConcurrency?: number;
  autoSpawn?: boolean;
  draining?: boolean;
  standby?: boolean;
  registered?: boolean;
  scorecard?: BotScorecard | null;
};

/** Nguồn dữ liệu: `orca` = agent.list thật; `db` = DB backend. */ // naming-ignore: tên field/key của orca
export type MapSource = "db" | "orca";

export type CompanyMapData = {
  ts: number;
  source: MapSource;
  aiMode?: "orca" | "offline";
  degraded?: string;
  bots: BotBubble[];
};

/** Gate chờ duyệt (orchestration.gateList) — ghép bot qua dispatch_contexts. */
export type PendingGate = {
  ticketId?: string | null;
  room?: string | null;
  gateId: string;
  runId: string;
  taskId: string | null;
  question: string;
  options: string[];
  createdAt: string | null;
  botId: string | null;
  botName: string | null;
  environment?: string | null;
  coordinatorHandle?: string | null;
  kind?: string | null;
  phase?: string | null;
  priority?: "urgent" | "high" | "normal" | "low" | number | string | null;
  source?: "orca" | "harness";
  planSummary?: string | null;
  executionOutput?: string | null;
  riskNotes?: string | null;
};

/** Task orca của 1 bot (orchestration.taskList theo run + dispatch_contexts). */
export type BotTask = {
  taskId: string;
  title: string;
  spec: string;
  status: string;
  deps: string[];
  /** deps resolve về title cùng run — vị trí trong DAG của orca */
  depTitles?: string[];
  /** bot/handle đã yêu cầu task (creator) */
  requestedBy?: string | null;
  botId?: string | null;
  botName?: string | null;
  /** timeline vòng đời — mốc thô từ orca */
  createdAt?: string | null;
  dispatchedAt?: string | null;
  completedAt?: string | null;
  result: string | null;
  dispatchStatus?: string;
  lastFailure?: string | null;
  runId: string | null;
  runObjective?: string | null;
  environment?: string | null;
};

/** 1 turn trong provider transcript gốc (~/.claude/projects/...). */
export type HistoryMessage = {
  who: "me" | "worker" | "system";
  text: string;
  ts: string | null;
};
