import type { User } from "firebase/auth";
import {
  collection,
  deleteDoc,
  doc,
  getDoc,
  getDocs,
  limit,
  orderBy,
  query,
  serverTimestamp,
  setDoc,
  Timestamp,
} from "firebase/firestore";
import type { BotTask, HistoryMessage, PendingGate } from "@/lib/companyTypes";
import { db, handleFirestoreError, OperationType, testConnection } from "@/lib/firebase";
import {
  fetchCompanyTasks,
  fetchGateAudit,
  fetchGates,
  fetchTicketBoard,
  fetchTicketTimeline,
  hydrateWorkspace,
  type GateAuditRecord,
  type HarnessRoute,
  type TicketTimelinePayload,
} from "@/lib/session";

const SAFE_DOC_ID_RE = /^[a-zA-Z0-9_-]{4,64}$/;
const SAFE_BOT_ID_RE = /^[a-zA-Z0-9._-]{2,80}$/;

const VALID_ROUTES = new Set<HarnessRoute>(["fullflow", "quickfix", "discovery"]);
const VALID_TICKET_STATUS = new Set(["running", "done", "closed", "failed"]);
const VALID_TASK_STATUS = new Set([
  "ready",
  "pending",
  "waiting",
  "dispatched",
  "working",
  "completed",
  "failed",
  "blocked",
  "cancelled",
]);
const VALID_GATE_ACTIONS = new Set([
  "pending",
  "approve",
  "approved",
  "request_changes",
  "changes_requested",
  "escalate",
  "escalated",
  "reject",
]);

type CachedDocMeta = {
  createdAt?: unknown;
  hash?: string;
};

const docMetaCache = new Map<string, CachedDocMeta>();
const hydratedUids = new Set<string>();

function sanitizeDocId(raw: string, prefix = "doc"): string {
  const cleaned = String(raw || "")
    .replace(/[^a-zA-Z0-9_-]/g, "_")
    .slice(0, 64);
  if (SAFE_DOC_ID_RE.test(cleaned)) return cleaned;
  const padded = `${prefix}_${cleaned}`.replace(/[^a-zA-Z0-9_-]/g, "_").slice(0, 64);
  if (SAFE_DOC_ID_RE.test(padded)) return padded;
  return `${prefix}_item_${Math.abs(hashCode(raw)).toString(36)}`.slice(0, 64);
}

function hashCode(str: string): number {
  let h = 0;
  for (let i = 0; i < str.length; i += 1) {
    h = (h * 31 + str.charCodeAt(i)) | 0;
  }
  return h;
}

function clampStr(val: unknown, maxLen: number, fallback = ""): string {
  const s = typeof val === "string" ? val : val == null ? fallback : String(val);
  return s.length > maxLen ? s.slice(0, maxLen) : s;
}

function safeJsonArray(items: unknown[], maxBytes: number): string {
  const list = Array.isArray(items) ? [...items] : [];
  while (list.length > 0) {
    const serialized = JSON.stringify(list);
    if (serialized.length <= maxBytes) return serialized;
    list.shift();
  }
  return "[]";
}

function parseJsonArray<T>(raw: unknown): T[] {
  if (typeof raw !== "string" || !raw.trim()) return [];
  try {
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) ? (parsed as T[]) : [];
  } catch {
    return [];
  }
}

function toIntMs(v: unknown, fallback = Date.now()): number {
  if (typeof v === "number" && Number.isFinite(v)) return Math.trunc(v);
  if (typeof v === "string") {
    const ms = Date.parse(v);
    if (Number.isFinite(ms)) return Math.trunc(ms);
  }
  if (v instanceof Timestamp) return Math.trunc(v.toMillis());
  return Math.trunc(fallback);
}

export function clearWorkspaceSyncCache(): void {
  docMetaCache.clear();
  hydratedUids.clear();
}

export function isWorkspaceHydratedForUid(uid: string): boolean {
  return hydratedUids.has(uid);
}

/**
 * Hydrates the active backend workspace store once per signed-in verified Firebase user
 * from owner-scoped Firestore collections (`/users/{uid}/workspaceTickets|workspaceTasks|workspaceGates|botChats`).
 */
export async function hydrateWorkspaceFromFirestore(user: User): Promise<{
  hydrated: boolean;
  restoredTickets: number;
  restoredTasks: number;
  restoredGates: number;
  restoredChats: number;
}> {
  if (!user?.uid || !user.emailVerified) {
    return { hydrated: false, restoredTickets: 0, restoredTasks: 0, restoredGates: 0, restoredChats: 0 };
  }
  if (hydratedUids.has(user.uid)) {
    return { hydrated: false, restoredTickets: 0, restoredTasks: 0, restoredGates: 0, restoredChats: 0 };
  }

  const connected = await testConnection();
  if (!connected) {
    return { hydrated: false, restoredTickets: 0, restoredTasks: 0, restoredGates: 0, restoredChats: 0 };
  }

  const uid = user.uid;
  const ticketsPath = `users/${uid}/workspaceTickets`;
  const tasksPath = `users/${uid}/workspaceTasks`;
  const gatesPath = `users/${uid}/workspaceGates`;
  const chatsPath = `users/${uid}/botChats`;

  let ticketDocs: Array<Record<string, unknown>> = [];
  let taskDocs: Array<Record<string, unknown>> = [];
  let gateDocs: Array<Record<string, unknown>> = [];
  let chatDocs: Array<Record<string, unknown>> = [];

  try {
    const [tkSnap, taskSnap, gateSnap, chatSnap] = await Promise.all([
      getDocs(query(collection(db, ticketsPath), orderBy("updatedAt", "desc"), limit(40))),
      getDocs(query(collection(db, tasksPath), orderBy("updatedAt", "desc"), limit(50))),
      getDocs(query(collection(db, gatesPath), orderBy("updatedAt", "desc"), limit(50))),
      getDocs(query(collection(db, chatsPath), orderBy("updatedAt", "desc"), limit(30))),
    ]);

    ticketDocs = tkSnap.docs.map((d) => {
      const data = d.data();
      docMetaCache.set(`${ticketsPath}/${d.id}`, { createdAt: data.createdAt });
      return data;
    });
    taskDocs = taskSnap.docs.map((d) => {
      const data = d.data();
      docMetaCache.set(`${tasksPath}/${d.id}`, { createdAt: data.createdAt });
      return data;
    });
    gateDocs = gateSnap.docs.map((d) => {
      const data = d.data();
      docMetaCache.set(`${gatesPath}/${d.id}`, { createdAt: data.createdAt });
      return data;
    });
    chatDocs = chatSnap.docs.map((d) => {
      const data = d.data();
      docMetaCache.set(`${chatsPath}/${d.id}`, { createdAt: data.createdAt });
      return data;
    });
  } catch (error) {
    handleFirestoreError(error, OperationType.LIST, ticketsPath);
  }

  const tickets = ticketDocs.map((d) => {
    const createdAtMs = toIntMs(d.createdAtMs);
    const botId = clampStr(d.botId, 80);
    const botName = clampStr(d.botName, 80);
    return {
      id: clampStr(d.id, 64),
      orgId: clampStr(d.orgId, 64, "org-main") || "org-main",
      route: VALID_ROUTES.has(d.route as HarnessRoute) ? d.route : "fullflow",
      title: clampStr(d.title, 160, "Untitled ticket"),
      spec: clampStr(d.spec, 4000),
      status: VALID_TICKET_STATUS.has(String(d.status)) ? String(d.status) : "running",
      currentPhase: clampStr(d.currentPhase, 40, "shape") || "shape",
      bot_id: botId || null,
      botName: botName || null,
      phases: parseJsonArray(d.phasesJson),
      timelineEvents: parseJsonArray(d.timelineJson),
      created_by: clampStr(d.createdBy, 254, user.email || "user@agentos.local"),
      created_at: new Date(createdAtMs).toISOString(),
    };
  });

  const tasks = taskDocs.map((d) => {
    const createdAtMs = toIntMs(d.createdAtMs);
    return {
      taskId: clampStr(d.taskId, 64),
      orgId: clampStr(d.orgId, 64, "org-main") || "org-main",
      botId: clampStr(d.botId, 80) || undefined,
      title: clampStr(d.title, 120, "Task"),
      spec: clampStr(d.spec, 4000),
      status: VALID_TASK_STATUS.has(String(d.status)) ? String(d.status) : "ready",
      result: clampStr(d.result, 8000) || null,
      createdAt: new Date(createdAtMs).toISOString(),
    };
  });

  const gates: Array<Record<string, unknown>> = [];
  const gateDecisions: Array<Record<string, unknown>> = [];

  for (const d of gateDocs) {
    const tsMs = toIntMs(d.tsMs);
    if (d.kind === "decision") {
      gateDecisions.push({
        id: clampStr(d.id, 64),
        ticketId: clampStr(d.ticketId, 64),
        gateId: clampStr(d.gateId, 128),
        phase: clampStr(d.phase, 40),
        action: clampStr(d.action, 40, "approved"),
        note: clampStr(d.note, 1000),
        decidedBy: clampStr(d.actor, 254, user.email || "user@agentos.local"),
        tsMs,
      });
    } else if (d.kind === "pending") {
      gates.push({
        ticketId: clampStr(d.ticketId, 64) || undefined,
        gateId: clampStr(d.gateId, 128),
        phase: clampStr(d.phase, 40) || undefined,
        question: clampStr(d.question, 600),
        botId: clampStr(d.botId, 80) || undefined,
        planSummary: clampStr(d.planSummary, 2000) || undefined,
        executionOutput: clampStr(d.executionOutput, 4000) || undefined,
        options: ["approve", "request_changes", "escalate"],
        createdAt: new Date(tsMs).toISOString(),
      });
    }
  }

  const botChats: Record<string, HistoryMessage[]> = {};
  for (const d of chatDocs) {
    const botId = clampStr(d.botId, 80);
    if (!botId) continue;
    const msgs = parseJsonArray<HistoryMessage>(d.messagesJson);
    if (msgs.length > 0) {
      botChats[botId] = msgs;
    }
  }

  hydratedUids.add(uid);

  if (
    tickets.length === 0 &&
    tasks.length === 0 &&
    gates.length === 0 &&
    gateDecisions.length === 0 &&
    Object.keys(botChats).length === 0
  ) {
    return { hydrated: true, restoredTickets: 0, restoredTasks: 0, restoredGates: 0, restoredChats: 0 };
  }

  const res = await hydrateWorkspace({
    tickets,
    tasks,
    gates,
    gateDecisions,
    botChats,
  });

  return {
    hydrated: true,
    restoredTickets: res.restoredTickets,
    restoredTasks: res.restoredTasks,
    restoredGates: res.restoredGates,
    restoredChats: res.restoredChats,
  };
}

async function resolveCreatedAt(path: string, ref: ReturnType<typeof doc>): Promise<{ exists: boolean; createdAt: unknown }> {
  const cached = docMetaCache.get(path);
  if (cached?.createdAt) {
    return { exists: true, createdAt: cached.createdAt };
  }
  const snap = await getDoc(ref);
  if (snap.exists()) {
    const data = snap.data();
    docMetaCache.set(path, { createdAt: data.createdAt, hash: cached?.hash });
    return { exists: true, createdAt: data.createdAt };
  }
  return { exists: false, createdAt: serverTimestamp() };
}

export async function syncBotChatToFirestore(
  user: User | null | undefined,
  botId: string,
  messages: HistoryMessage[],
): Promise<void> {
  if (!user?.uid || !user.emailVerified) return;
  if (!SAFE_BOT_ID_RE.test(botId)) return;
  const trimmed = messages.slice(-100).map((m) => ({
    who: m.who === "me" ? "me" : "worker",
    text: clampStr(m.text, 2000),
    ts: m.ts ?? null,
  }));
  const messagesJson = safeJsonArray(trimmed, 46000);
  const messageCount = Math.min(100, parseJsonArray(messagesJson).length);
  const path = `users/${user.uid}/botChats/${botId}`;
  const signature = `${messageCount}:${messagesJson}`;
  if (docMetaCache.get(path)?.hash === signature) return;

  try {
    const ref = doc(db, "users", user.uid, "botChats", botId);
    const { createdAt } = await resolveCreatedAt(path, ref);
    await setDoc(ref, {
      botId,
      uid: user.uid,
      messagesJson,
      messageCount,
      createdAt,
      updatedAt: serverTimestamp(),
    });
    docMetaCache.set(path, { createdAt, hash: signature });
  } catch (error) {
    handleFirestoreError(error, OperationType.WRITE, path);
  }
}

export async function syncTicketTimelineToFirestore(
  user: User | null | undefined,
  timelinePayload: TicketTimelinePayload,
): Promise<void> {
  if (!user?.uid || !user.emailVerified) return;
  const tk = timelinePayload.ticket;
  const ticketId = sanitizeDocId(tk.id, "tk");
  const uid = user.uid;
  const ticketPath = `users/${uid}/workspaceTickets/${ticketId}`;

  const route = VALID_ROUTES.has(tk.route as HarnessRoute) ? tk.route : "fullflow";
  const status = VALID_TICKET_STATUS.has(tk.status) ? tk.status : "running";
  const activePhase =
    timelinePayload.pendingGate?.phase ||
    timelinePayload.phases.find((p) => p.status !== "completed" && p.status !== "done")?.key ||
    timelinePayload.phases[timelinePayload.phases.length - 1]?.key ||
    "shape";

  const phasesJson = safeJsonArray(timelinePayload.phases, 23000);
  const timelineJson = safeJsonArray(timelinePayload.timeline, 31000);
  const createdEvent = timelinePayload.timeline.find((e) => e.kind === "ticket");
  const createdAtMs = toIntMs(createdEvent?.tsMs, Date.now());

  const ticketDocPayload = {
    id: ticketId,
    uid,
    orgId: clampStr(tk.org_id, 64, "org-main") || "org-main",
    route,
    title: clampStr(tk.title, 160, ticketId) || ticketId,
    spec: clampStr(tk.spec ?? "", 4000),
    status,
    currentPhase: clampStr(activePhase, 40, "shape") || "shape",
    botId: clampStr(tk.bot_id ?? "", 80),
    botName: clampStr(tk.botName ?? "", 80),
    phasesJson,
    timelineJson,
    createdBy: clampStr(tk.created_by, 254, user.email || "user@agentos.local") || "user@agentos.local",
    createdAtMs,
  };

  const hash = JSON.stringify(ticketDocPayload);
  if (docMetaCache.get(ticketPath)?.hash !== hash) {
    try {
      const ref = doc(db, "users", uid, "workspaceTickets", ticketId);
      const { createdAt } = await resolveCreatedAt(ticketPath, ref);
      await setDoc(ref, {
        ...ticketDocPayload,
        createdAt,
        updatedAt: serverTimestamp(),
      });
      docMetaCache.set(ticketPath, { createdAt, hash });
    } catch (error) {
      handleFirestoreError(error, OperationType.WRITE, ticketPath);
    }
  }

  // Sync pending gate for this ticket if present; remove resolved pending gate doc if cleared.
  const pendingDocId = sanitizeDocId(`pending_${ticketId}`, "pg");
  const pendingPath = `users/${uid}/workspaceGates/${pendingDocId}`;
  if (timelinePayload.pendingGate) {
    const pg = timelinePayload.pendingGate;
    const gatePayload = {
      id: pendingDocId,
      uid,
      ticketId,
      gateId: clampStr(pg.gateId, 128, pendingDocId) || pendingDocId,
      phase: clampStr(pg.phase, 40),
      kind: "pending",
      action: "pending",
      question: clampStr(pg.title, 600),
      note: "",
      actor: clampStr(tk.created_by, 254, user.email || ""),
      botId: clampStr(tk.bot_id ?? "", 80),
      planSummary: clampStr(pg.planSummary ?? "", 2000),
      executionOutput: clampStr(pg.executionOutput ?? "", 4000),
      tsMs: toIntMs(Date.now()),
    };
    const gateHash = JSON.stringify(gatePayload);
    if (docMetaCache.get(pendingPath)?.hash !== gateHash) {
      try {
        const ref = doc(db, "users", uid, "workspaceGates", pendingDocId);
        const { createdAt } = await resolveCreatedAt(pendingPath, ref);
        await setDoc(ref, {
          ...gatePayload,
          createdAt,
          updatedAt: serverTimestamp(),
        });
        docMetaCache.set(pendingPath, { createdAt, hash: gateHash });
      } catch (error) {
        handleFirestoreError(error, OperationType.WRITE, pendingPath);
      }
    }
  } else if (docMetaCache.has(pendingPath)) {
    try {
      await deleteDoc(doc(db, "users", uid, "workspaceGates", pendingDocId));
      docMetaCache.delete(pendingPath);
    } catch {
      /* ignore if already deleted */
    }
  }
}

export async function syncTaskToFirestore(
  user: User | null | undefined,
  task: BotTask & { orgId?: string },
): Promise<void> {
  if (!user?.uid || !user.emailVerified) return;
  const taskId = sanitizeDocId(task.taskId, "tsk");
  const uid = user.uid;
  const path = `users/${uid}/workspaceTasks/${taskId}`;
  const status = VALID_TASK_STATUS.has(task.status) ? task.status : "ready";
  const payload = {
    taskId,
    uid,
    orgId: clampStr(task.orgId || "org-main", 64, "org-main") || "org-main",
    botId: clampStr(task.botId ?? "", 80),
    title: clampStr(task.title, 120, taskId) || taskId,
    spec: clampStr(task.spec ?? "", 4000),
    status,
    result: clampStr(task.result ?? "", 8000),
    createdAtMs: toIntMs(task.createdAt, Date.now()),
  };
  const hash = JSON.stringify(payload);
  if (docMetaCache.get(path)?.hash === hash) return;
  try {
    const ref = doc(db, "users", uid, "workspaceTasks", taskId);
    const { createdAt } = await resolveCreatedAt(path, ref);
    await setDoc(ref, {
      ...payload,
      createdAt,
      updatedAt: serverTimestamp(),
    });
    docMetaCache.set(path, { createdAt, hash });
  } catch (error) {
    handleFirestoreError(error, OperationType.WRITE, path);
  }
}

export async function syncGateDecisionToFirestore(
  user: User | null | undefined,
  decision: GateAuditRecord,
): Promise<void> {
  if (!user?.uid || !user.emailVerified) return;
  const uid = user.uid;
  const rawId = decision.id || `dec_${decision.ticketId}_${decision.tsMs}`;
  const gateDocId = sanitizeDocId(rawId, "dec");
  const path = `users/${uid}/workspaceGates/${gateDocId}`;

  // Decision documents are immutable in firestore.rules: skip if already recorded.
  if (docMetaCache.has(path)) return;

  try {
    const ref = doc(db, "users", uid, "workspaceGates", gateDocId);
    const snap = await getDoc(ref);
    if (snap.exists()) {
      docMetaCache.set(path, { createdAt: snap.data().createdAt, hash: "immutable" });
      return;
    }
    const action = VALID_GATE_ACTIONS.has(decision.action) ? decision.action : "approved";
    const ts = serverTimestamp();
    await setDoc(ref, {
      id: gateDocId,
      uid,
      ticketId: clampStr(decision.ticketId, 64),
      gateId: clampStr(decision.gateId, 128, gateDocId) || gateDocId,
      phase: clampStr(decision.phase ?? "", 40),
      kind: "decision",
      action,
      question: clampStr(decision.ticketTitle ?? "", 600),
      note: clampStr(decision.note ?? "", 1000),
      actor: clampStr(decision.decidedBy, 254, user.email || ""),
      botId: "",
      planSummary: "",
      executionOutput: "",
      tsMs: toIntMs(decision.tsMs, Date.now()),
      createdAt: ts,
      updatedAt: ts,
    });
    docMetaCache.set(path, { createdAt: ts, hash: "immutable" });
  } catch (error) {
    handleFirestoreError(error, OperationType.CREATE, path);
  }
}

export async function syncPendingGateToFirestore(
  user: User | null | undefined,
  gate: PendingGate,
): Promise<void> {
  if (!user?.uid || !user.emailVerified) return;
  const uid = user.uid;
  const gateDocId = sanitizeDocId(gate.gateId, "gt");
  const path = `users/${uid}/workspaceGates/${gateDocId}`;
  const payload = {
    id: gateDocId,
    uid,
    ticketId: clampStr(gate.ticketId ?? "", 64),
    gateId: clampStr(gate.gateId, 128, gateDocId) || gateDocId,
    phase: clampStr(gate.phase ?? "", 40),
    kind: "pending",
    action: "pending",
    question: clampStr(gate.question, 600),
    note: "",
    actor: clampStr(user.email ?? "", 254),
    botId: clampStr(gate.botId ?? "", 80),
    planSummary: clampStr(gate.planSummary ?? "", 2000),
    executionOutput: clampStr(gate.executionOutput ?? "", 4000),
    tsMs: toIntMs(gate.createdAt, Date.now()),
  };
  const hash = JSON.stringify(payload);
  if (docMetaCache.get(path)?.hash === hash) return;
  try {
    const ref = doc(db, "users", uid, "workspaceGates", gateDocId);
    const { createdAt } = await resolveCreatedAt(path, ref);
    await setDoc(ref, {
      ...payload,
      createdAt,
      updatedAt: serverTimestamp(),
    });
    docMetaCache.set(path, { createdAt, hash });
  } catch (error) {
    handleFirestoreError(error, OperationType.WRITE, path);
  }
}

/**
 * Snapshot sync triggered explicitly or on periodic background interval when both
 * portal session and verified Firebase user are present.
 */
export async function syncActiveWorkspaceSnapshot(user: User | null | undefined, orgId?: string): Promise<void> {
  if (!user?.uid || !user.emailVerified || !orgId) return;
  const [board, tasks, gatesRes, auditRes] = await Promise.all([
    fetchTicketBoard(orgId).catch(() => []),
    fetchCompanyTasks(true).catch(() => []),
    fetchGates().catch(() => ({ gates: [], count: 0 })),
    fetchGateAudit().catch(() => ({ decisions: [], pendingCount: 0 })),
  ]);

  for (const row of board.slice(0, 12)) {
    const tl = await fetchTicketTimeline(row.id).catch(() => null);
    if (tl) {
      await syncTicketTimelineToFirestore(user, tl).catch(() => undefined);
    }
  }
  for (const task of tasks.slice(0, 20)) {
    await syncTaskToFirestore(user, { ...task, orgId }).catch(() => undefined);
  }
  for (const gate of (gatesRes.gates ?? []).slice(0, 15)) {
    await syncPendingGateToFirestore(user, gate).catch(() => undefined);
  }
  for (const dec of (auditRes.decisions ?? []).slice(0, 20)) {
    await syncGateDecisionToFirestore(user, dec).catch(() => undefined);
  }
}
