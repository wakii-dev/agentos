// Copy người dùng đi qua defineMessages; các chữ còn lại là label dữ liệu/tooltip.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { dispatchTask, fetchBotTasks, fetchChatHistory, getChat, sendChat, type ChatInfo } from "@/lib/session";
import type { BotBubble, BotSession, BotTask, PendingGate } from "@/lib/companyTypes";
import { ChatMessage, MarkdownText, classify } from "@/components/company/ChatMessage";

const msgs = defineMessages({
  session: { id: "shell.session.title", defaultMessage: "Phiên làm việc", description: "Tiêu đề panel session" },
  chatHere: { id: "shell.session.chat-here", defaultMessage: "Nhắn cho worker hoặc gõ /task để xếp việc…", description: "Placeholder chat session" },
  send: { id: "shell.session.send", defaultMessage: "Gửi", description: "Nút gửi tin nhắn" },
  chatSoon: { id: "shell.session.chat-soon", defaultMessage: "Repo chưa nối orca — chat mở khi binding sẵn sàng", description: "Chú thích chat chưa nối" },
  terminal: { id: "shell.session.terminal", defaultMessage: "Worker terminal — chỉ xem. Nhắn tin qua captain trong Phase giao việc.", description: "Worker terminal chỉ xem qua portal" },
  transcript: { id: "shell.session.transcript", defaultMessage: "Transcript", description: "Nhãn transcript" },
  empty: { id: "shell.session.empty", defaultMessage: "Chưa có tin nhắn — nói chuyện với worker tại đây.", description: "Chat rỗng" },
  replying: { id: "shell.session.replying", defaultMessage: "đang trả lời", description: "Chỉ báo worker đang soạn trả lời" },
  tabChat: { id: "shell.session.tab-chat", defaultMessage: "Chat", description: "Tab chat trong panel" },
  tabTasks: { id: "shell.session.tab-tasks", defaultMessage: "Tasks", description: "Tab tasks trong panel" },
  tabInfo: { id: "shell.session.tab-info", defaultMessage: "Info", description: "Tab thông tin trong panel" },
  noTasks: { id: "shell.session.no-tasks", defaultMessage: "Chưa có task orca nào gắn với bot này", description: "Empty state tasks trong panel" },
  taskResult: { id: "shell.session.task-result", defaultMessage: "kết quả", description: "Nhãn kết quả task" },
  taskDeps: { id: "shell.session.task-deps", defaultMessage: "chờ", description: "Deps DAG của task trong panel" },
  taskRequestedBy: { id: "shell.session.task-requested-by", defaultMessage: "yêu cầu bởi", description: "Bot đã đề ra task" },
  tsCreated: { id: "shell.session.ts-created", defaultMessage: "tạo", description: "Mốc tạo task" },
  tsDispatched: { id: "shell.session.ts-dispatched", defaultMessage: "giao", description: "Mốc giao task" },
  tsDone: { id: "shell.session.ts-done", defaultMessage: "xong", description: "Mốc hoàn thành task" },
  dispatchPlaceholder: { id: "shell.session.dispatch-spec", defaultMessage: "Mô tả việc cần giao…", description: "Placeholder spec giao việc" },
  dispatchTitlePlaceholder: { id: "shell.session.dispatch-title", defaultMessage: "Tiêu đề (tuỳ chọn)", description: "Placeholder title giao việc" },
  dispatchCta: { id: "shell.session.dispatch-cta", defaultMessage: "Giao task", description: "Nút giao việc vào DAG" },
  infoKind: { id: "shell.session.info-kind", defaultMessage: "Loại", description: "Nhãn loại session" },
  infoState: { id: "shell.session.info-state", defaultMessage: "Trạng thái", description: "Nhãn trạng thái" },
  infoRepo: { id: "shell.session.info-repo", defaultMessage: "Repo/Workspace", description: "Nhãn repo" },
  infoLast: { id: "shell.session.info-last", defaultMessage: "Tin nhắn cuối", description: "Nhãn tin nhắn cuối" },
});

export type TaskMsgMeta = {
  taskId: string;
  title: string;
  status: string;
  spec?: string;
  requestedBy?: string | null;
  result?: string | null;
  lastFailure?: string | null;
};

export type Msg = {
  who: "me" | "worker" | "system";
  text: string;
  ts?: string | null;
  kind?: "text" | "gate" | "error" | "system" | "task-start" | "task-done" | "task-fail";
  task?: TaskMsgMeta;
};

const ACTIVE_TASK_STATUSES = new Set(["dispatched", "working"]);
const QUEUED_TASK_STATUSES = new Set(["ready", "pending", "blocked", "waiting"]);

function toMs(ts?: string | null): number | null {
  if (!ts) return null;
  const n = Date.parse(ts);
  return Number.isNaN(n) ? null : n;
}

function formatElapsed(ts?: string | null): string | null {
  const ms = toMs(ts);
  if (ms === null) return null;
  const mins = Math.max(0, Math.floor((Date.now() - ms) / 60_000));
  if (mins < 60) return `${mins}m`;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return `${h}h${m > 0 ? `${m}m` : ""}`;
}

function pickDefaultSession(bot: BotBubble): string {
  const list = bot.sessions ?? [];
  if (list.length === 0) return bot.id;
  const working = list.find((s) => s.status === "working");
  return (working ?? list[0]).sessionId;
}

/**
 * Panel phiên — Phase 2B CHAT THẬT + Multi-Task & Multi-Session:
 * - Chọn đúng Session Worker (orcaSessionId) khi 1 Bot có nhiều session.
 * - Ghim Active Task + Queue Drawer ngay trên khung Chat.
 * - Trộn mốc Task Start / Done / Fail vào dòng Chat + lọc theo Task hiện tại.
 * - Composer 2 chế độ: Chat trực tiếp hoặc /task xếp hàng vào DAG.
 */
export function SessionPanel({
  bot,
  onClose,
  orgId,
  gates = [],
  sentGateIds,
  onResolveGate,
}: {
  bot: BotBubble;
  onClose: () => void;
  orgId?: string;
  gates?: PendingGate[];
  sentGateIds?: Set<string>;
  onResolveGate?: (gate: PendingGate, resolution: string) => Promise<void>;
}) {
  const sessions: BotSession[] = useMemo(
    () =>
      bot.sessions && bot.sessions.length > 0
        ? bot.sessions
        : [{ sessionId: bot.id, status: bot.status, repo: bot.repo, kind: bot.kind }],
    [bot.id, bot.kind, bot.repo, bot.sessions, bot.status],
  );

  const [activeSessionId, setActiveSessionId] = useState<string>(() => pickDefaultSession(bot));

  useEffect(() => {
    setActiveSessionId((prev) => {
      if (sessions.some((s) => s.sessionId === prev)) return prev;
      return pickDefaultSession(bot);
    });
  }, [bot, sessions]);

  const activeSession = sessions.find((s) => s.sessionId === activeSessionId) ?? sessions[0];

  const [chatMsgs, setMsgs] = useState<Msg[]>([]);
  const [localEvents, setLocalEvents] = useState<Msg[]>([]);
  const [draft, setDraft] = useState("");
  const [composerMode, setComposerMode] = useState<"chat" | "task">("chat");
  const [queueStrategy, setQueueStrategy] = useState<"after_active" | "ready">("after_active");
  const [sending, setSending] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [live, setLive] = useState<ChatInfo | null>(null);
  const [tab, setTab] = useState<"chat" | "tasks" | "info">("chat");
  const [tasks, setTasks] = useState<BotTask[] | null>(null);
  const [queueOpen, setQueueOpen] = useState(false);
  const [chatScope, setChatScope] = useState<"all" | "active">("all");
  const [dispatchSpec, setDispatchSpec] = useState("");
  const [dispatchTitle, setDispatchTitle] = useState("");
  const [dispatching, setDispatching] = useState(false);
  const [dispatchError, setDispatchError] = useState<string | null>(null);
  const [width, setWidth] = useState(408);
  const resizing = useRef<{ px: number; startW: number } | null>(null);
  const lastSeen = useRef<string | null>(null);
  const lastSig = useRef<string>("");
  const pendingMe = useRef<string | null>(null);
  const prevStateRef = useRef<string | null>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const bound = bot.bound !== false;
  const isTerminal = (live?.kind ?? activeSession?.kind ?? bot.kind) === "terminal";

  const refreshTasks = useCallback(() => {
    fetchBotTasks(bot.id)
      .then(setTasks)
      .catch(() => setTasks((prev) => prev ?? []));
  }, [bot.id]);

  // History: nạp transcript gốc của đúng activeSessionId
  useEffect(() => {
    let alive = true;
    lastSig.current = "";
    lastSeen.current = null;
    pendingMe.current = null;
    setMsgs([]);
    setLocalEvents([]);
    setLive(null);
    fetchChatHistory(activeSessionId, 200)
      .then((hist) => {
        if (!alive || hist.length === 0) return;
        const mapped: Msg[] = hist.map((m) => ({
          who: m.who,
          text: m.text,
          ts: m.ts,
          kind: classify(m.text),
        }));
        lastSig.current = JSON.stringify(hist.map((m) => [m.who, m.text]));
        setMsgs(mapped);
        const lastWorker = [...hist].reverse().find((m) => m.who === "worker");
        if (lastWorker) lastSeen.current = lastWorker.text;
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [activeSessionId]);

  // Tasks của Bot: luôn đồng bộ mỗi 5s khi panel mở (không chỉ lúc mở tab Tasks)
  useEffect(() => {
    setTasks(null);
    refreshTasks();
    const iv = setInterval(refreshTasks, 5000);
    return () => clearInterval(iv);
  }, [refreshTasks]);

  // Poll phản hồi chat cho activeSessionId
  useEffect(() => {
    if (!bound) return;
    let alive = true;
    const tick = async () => {
      try {
        const info = await getChat(activeSessionId);
        if (!alive) return;
        if (prevStateRef.current && prevStateRef.current !== info.state) {
          refreshTasks();
        }
        prevStateRef.current = info.state;
        setLive(info);
        if (Array.isArray(info.messages) && info.messages.length > 0) {
          const hasPending = pendingMe.current
            ? info.messages.some((m) => m.who === "me" && m.text.trim() === pendingMe.current)
            : true;
          if (hasPending) {
            pendingMe.current = null;
            const sig = JSON.stringify(info.messages.map((m) => [m.who, m.text]));
            if (sig !== lastSig.current) {
              lastSig.current = sig;
              setMsgs(
                info.messages.map((m) => ({
                  who: m.who,
                  text: m.text,
                  ts: m.ts,
                  kind: classify(m.text),
                })),
              );
            }
          }
          const lastMsg = info.messages[info.messages.length - 1];
          const lastWorker = [...info.messages].reverse().find((m) => m.who === "worker");
          if (lastWorker) lastSeen.current = lastWorker.text;
          if (info.state !== "working" && lastMsg?.who === "worker" && !pendingMe.current) {
            setWaiting(false);
          } else if (info.state === "working") {
            setWaiting(true);
          }
          return;
        }
        const msg = info.lastAssistantMessage;
        if (msg && msg !== lastSeen.current) {
          lastSeen.current = msg;
          setWaiting(false);
          setMsgs((prev) => [
            ...prev,
            { who: "worker", text: msg, ts: new Date().toISOString(), kind: classify(msg) },
          ]);
        }
      } catch {
        /* poll lỗi: giữ phiên, thử tick sau */
      }
    };
    tick();
    const iv = setInterval(tick, 2500);
    return () => {
      alive = false;
      clearInterval(iv);
    };
  }, [activeSessionId, bound, refreshTasks]);

  const allBotTasks = useMemo(() => tasks ?? [], [tasks]);
  const sessionTasks = useMemo(() => {
    if (sessions.length <= 1) return allBotTasks;
    const exact = allBotTasks.filter(
      (tItem) => !tItem.botId || tItem.botId === activeSessionId || tItem.botId === bot.id,
    );
    return exact.length > 0 ? exact : allBotTasks;
  }, [activeSessionId, allBotTasks, bot.id, sessions.length]);

  const activeTask = useMemo(
    () => sessionTasks.find((tItem) => ACTIVE_TASK_STATUSES.has(tItem.status)) ?? null,
    [sessionTasks],
  );
  const queuedTasks = useMemo(
    () => sessionTasks.filter((tItem) => QUEUED_TASK_STATUSES.has(tItem.status)),
    [sessionTasks],
  );
  const doneTasks = useMemo(
    () => sessionTasks.filter((tItem) => !ACTIVE_TASK_STATUSES.has(tItem.status) && !QUEUED_TASK_STATUSES.has(tItem.status)),
    [sessionTasks],
  );

  // Trộn chat messages + mốc Task start/done/fail thành timeline thống nhất
  const timelineMsgs = useMemo(() => {
    let baseMsgs = chatMsgs;
    if (chatScope === "active" && activeTask) {
      const startMs = toMs(activeTask.dispatchedAt ?? activeTask.createdAt);
      if (startMs !== null) {
        const filtered = chatMsgs.filter((m) => {
          const mMs = toMs(m.ts);
          return mMs === null || mMs >= startMs - 60_000;
        });
        if (filtered.length > 0) baseMsgs = filtered;
      }
    }

    const relevantTasks =
      chatScope === "active" && activeTask ? [activeTask] : sessionTasks.slice(0, 12);

    const taskMarkers: Msg[] = [];
    for (const tk of relevantTasks) {
      const startTs = tk.dispatchedAt || tk.createdAt || null;
      if (startTs && (ACTIVE_TASK_STATUSES.has(tk.status) || tk.status === "completed" || tk.status === "failed")) {
        taskMarkers.push({
          who: "system",
          text: tk.title,
          ts: startTs,
          kind: "task-start",
          task: {
            taskId: tk.taskId,
            title: tk.title,
            status: tk.status,
            spec: tk.spec,
            requestedBy: tk.requestedBy,
          },
        });
      }
      if ((tk.status === "completed" || tk.status === "failed") && tk.completedAt) {
        taskMarkers.push({
          who: "system",
          text: tk.title,
          ts: tk.completedAt,
          kind: tk.status === "failed" ? "task-fail" : "task-done",
          task: {
            taskId: tk.taskId,
            title: tk.title,
            status: tk.status,
            result: tk.result,
            lastFailure: tk.lastFailure,
          },
        });
      }
    }

    const combined = [...baseMsgs, ...taskMarkers, ...localEvents].map((item, idx) => ({
      item,
      idx,
      ms: toMs(item.ts),
    }));
    const hasTimestamps = combined.some((x) => x.ms !== null);
    if (!hasTimestamps) return combined.map((x) => x.item);

    combined.sort((a, b) => {
      if (a.ms !== null && b.ms !== null) {
        if (a.ms !== b.ms) return a.ms - b.ms;
        // Task start đặt trước tin nhắn cùng giây; task end đặt sau
        const rank = (k?: Msg["kind"]) => (k === "task-start" ? 0 : k === "task-done" || k === "task-fail" ? 2 : 1);
        const diff = rank(a.item.kind) - rank(b.item.kind);
        if (diff !== 0) return diff;
      }
      return a.idx - b.idx;
    });
    return combined.map((x) => x.item);
  }, [activeTask, chatMsgs, chatScope, localEvents, sessionTasks]);

  const pinned = useRef(true);
  useEffect(() => {
    if (!pinned.current) return;
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const el = listRef.current;
        if (el) el.scrollTop = el.scrollHeight;
      });
    });
  }, [timelineMsgs.length, tab]);

  const primaryGate = gates[0] ?? null;
  const activeElapsed = activeTask ? formatElapsed(activeTask.dispatchedAt ?? activeTask.createdAt) : null;
  const isActiveStalled = useMemo(() => {
    const ms = toMs(activeTask?.dispatchedAt ?? activeTask?.createdAt);
    return ms !== null && Date.now() - ms >= 120 * 60_000;
  }, [activeTask]);

  async function submitTaskFromChat(specText: string, titleText?: string) {
    const cleanSpec = specText.trim();
    if (!cleanSpec || dispatching) return;
    setDispatching(true);
    setDispatchError(null);
    const useDeps = Boolean(activeTask && queueStrategy === "after_active");
    const idleAlt =
      !useDeps && sessions.length > 1
        ? sessions.find((s) => s.sessionId !== activeSessionId && s.status !== "working" && s.kind !== "terminal")
        : null;
    const targetSession = idleAlt?.sessionId || activeSessionId;
    try {
      const res = await dispatchTask({
        spec: cleanSpec,
        title: titleText?.trim() || undefined,
        deps: useDeps && activeTask ? [activeTask.taskId] : undefined,
        botId: targetSession,
        orgId,
      });
      setDraft("");
      setComposerMode("chat");
      const note = res.queued
        ? `Đã xếp hàng task "${res.title}" (${useDeps ? "chờ task hiện tại" : "hàng đợi ready"}).`
        : `Đã giao task "${res.title}" tới phiên #${targetSession.slice(-6)}.`;
      setLocalEvents((prev) => [
        ...prev,
        { who: "system", text: note, ts: new Date().toISOString(), kind: "system" },
      ]);
      refreshTasks();
    } catch (err: unknown) {
      setDispatchError(err instanceof Error ? err.message : String(err));
    } finally {
      setDispatching(false);
    }
  }

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const text = draft.trim();
    if (!text || sending || !bound) return;

    if (composerMode === "task" || text.startsWith("/task ")) {
      const spec = text.startsWith("/task ") ? text.slice(6).trim() : text;
      if (!spec) return;
      await submitTaskFromChat(spec);
      return;
    }

    setSending(true);
    pendingMe.current = text;
    setMsgs((prev) => [...prev, { who: "me", text, ts: new Date().toISOString() }]);
    setDraft("");
    try {
      await sendChat(activeSessionId, text);
      setWaiting(true);
    } catch {
      pendingMe.current = null;
      setMsgs((prev) => [
        ...prev,
        { who: "worker", text: "(gửi lỗi — thử lại; nếu lặp lại xem log api)", kind: "error", ts: new Date().toISOString() },
      ]);
    } finally {
      setSending(false);
    }
  }

  return (
    <aside className="bbgo-card relative flex min-h-0 flex-1 shrink-0 flex-col p-4" style={{ width }} data-testid="session-panel">
      {/* tay cầm resize mép trái */}
      <div
        role="separator"
        aria-orientation="vertical"
        className="absolute inset-y-0 -left-1 w-2 cursor-col-resize touch-none"
        onPointerDown={(e) => {
          e.stopPropagation();
          (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
          resizing.current = { px: e.clientX, startW: width };
        }}
        onPointerMove={(e) => {
          const r = resizing.current;
          if (!r) return;
          setWidth(Math.min(680, Math.max(320, r.startW + (r.px - e.clientX))));
        }}
        onPointerUp={() => {
          resizing.current = null;
        }}
      />
      <div className="flex items-center gap-2">
        <h2 className="truncate text-base font-semibold bbgo-text">
          {bot.name} <span className="bbgo-muted">· {t(msgs.session)}</span>
        </h2>
        <button onClick={onClose} aria-label="close" className="bbgo-muted ml-auto text-lg hover:text-white">×</button>
      </div>
      <div className="mt-1 flex items-center gap-2 text-xs">
        <span className="font-mono text-hud-amber">{live?.state ?? activeSession?.status ?? bot.status}</span>
        {activeSession?.repo && <span className="truncate bbgo-muted">· {activeSession.repo}</span>}
        {sessionTasks.length > 0 && (
          <span className="ml-auto font-mono text-[11px] bbgo-muted">
            {activeTask ? "1 đang chạy" : "0 đang chạy"} · {queuedTasks.length} chờ
          </span>
        )}
      </div>

      {/* Session Worker Switcher — khi 1 Bot có nhiều phiên chạy song song */}
      {sessions.length > 1 && (
        <div className="bbgo-session-tabs mt-2 flex gap-1.5 overflow-x-auto pb-1" data-testid="session-switcher">
          {sessions.map((s) => {
            const isSel = s.sessionId === activeSessionId;
            const sessTaskCount = allBotTasks.filter(
              (tk) => tk.botId === s.sessionId && (ACTIVE_TASK_STATUSES.has(tk.status) || QUEUED_TASK_STATUSES.has(tk.status)),
            ).length;
            return (
              <button
                key={s.sessionId}
                type="button"
                onClick={() => setActiveSessionId(s.sessionId)}
                className={`bbgo-session-tab ${isSel ? "is-active" : ""}`}
                title={`${s.sessionId} · ${s.repo || bot.repo} (${s.status})`}
                data-testid={`session-tab-${s.sessionId}`}
              >
                <span className={`bbgo-session-dot-inline st-${s.status}`} aria-hidden />
                <span className="font-mono">#{s.sessionId.slice(-6)}</span>
                {s.repo && <span className="max-w-[96px] truncate opacity-75">{s.repo.split("·").pop()?.trim()}</span>}
                {sessTaskCount > 0 && <span className="bbgo-session-tab-count">{sessTaskCount}</span>}
              </button>
            );
          })}
        </div>
      )}

      {/* Tab kiểu app orca: Chat / Tasks / Info */}
      <div className="mt-2 flex items-center gap-1" role="tablist">
        {(["chat", "tasks", "info"] as const).map((k) => (
          <button
            key={k}
            role="tab"
            aria-selected={tab === k}
            data-testid={`panel-tab-${k}`}
            className={`bbgo-chip ${tab === k ? "is-active" : ""}`}
            onClick={() => setTab(k)}
          >
            {k === "chat"
              ? t(msgs.tabChat)
              : k === "tasks"
                ? `${t(msgs.tabTasks)}${sessionTasks.length > 0 ? ` (${sessionTasks.length})` : ""}`
                : t(msgs.tabInfo)}
          </button>
        ))}
      </div>

      {tab === "info" ? (
        <dl className="mt-3 flex flex-col gap-2 text-sm">
          <div className="flex justify-between gap-4">
            <dt className="bbgo-muted">{t(msgs.infoKind)}</dt>
            <dd className="bbgo-text font-mono text-xs">{live?.kind ?? activeSession?.kind ?? bot.kind}</dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="bbgo-muted">{t(msgs.infoState)}</dt>
            <dd className="bbgo-text font-mono text-xs">{live?.state ?? activeSession?.status ?? bot.status}</dd>
          </div>
          {(activeSession?.repo || bot.repo) && (
            <div className="flex justify-between gap-4">
              <dt className="bbgo-muted">{t(msgs.infoRepo)}</dt>
              <dd className="bbgo-text font-mono text-xs">{activeSession?.repo || bot.repo}</dd>
            </div>
          )}
          <div className="flex justify-between gap-4">
            <dt className="bbgo-muted">Session ID</dt>
            <dd className="bbgo-text font-mono text-xs">{activeSessionId}</dd>
          </div>
          {live?.lastAssistantMessage && (
            <div className="flex flex-col gap-1">
              <dt className="bbgo-muted">{t(msgs.infoLast)}</dt>
              <dd className="bbgo-card-row px-2 py-1.5 text-xs bbgo-text">
                <MarkdownText text={live.lastAssistantMessage} />
              </dd>
            </div>
          )}
        </dl>
      ) : tab === "tasks" ? (
        <>
          <form
            className="mt-3 flex flex-col gap-2"
            data-testid="dispatch-form"
            onSubmit={(e) => {
              e.preventDefault();
              const spec = dispatchSpec.trim();
              if (!spec || dispatching) return;
              setDispatching(true);
              setDispatchError(null);
              dispatchTask({
                spec,
                title: dispatchTitle.trim() || undefined,
                deps: activeTask && queueStrategy === "after_active" ? [activeTask.taskId] : undefined,
                botId: activeSessionId,
                orgId,
              })
                .then(() => {
                  setDispatchSpec("");
                  setDispatchTitle("");
                  refreshTasks();
                })
                .catch((err: unknown) => {
                  setDispatchError(err instanceof Error ? err.message : String(err));
                })
                .finally(() => setDispatching(false));
            }}
          >
            <textarea
              value={dispatchSpec}
              onChange={(e) => setDispatchSpec(e.target.value)}
              placeholder={t(msgs.dispatchPlaceholder)}
              rows={2}
              className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text"
              data-testid="dispatch-spec"
            />
            {activeTask && (
              <div className="flex flex-wrap items-center gap-1.5 text-[11px] bbgo-muted">
                <span>Khi đang bận:</span>
                <button
                  type="button"
                  onClick={() => setQueueStrategy("after_active")}
                  className={`bbgo-chip ${queueStrategy === "after_active" ? "is-active" : ""}`}
                >
                  Chờ xong việc hiện tại
                </button>
                <button
                  type="button"
                  onClick={() => setQueueStrategy("ready")}
                  className={`bbgo-chip ${queueStrategy === "ready" ? "is-active" : ""}`}
                >
                  Xếp hàng ready
                </button>
              </div>
            )}
            <div className="flex gap-2">
              <input
                value={dispatchTitle}
                onChange={(e) => setDispatchTitle(e.target.value)}
                placeholder={t(msgs.dispatchTitlePlaceholder)}
                className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text"
              />
              <button type="submit" disabled={dispatching || !dispatchSpec.trim()} className="bbgo-chip">
                {t(msgs.dispatchCta)}
              </button>
            </div>
            {dispatchError && (
              <p className="text-xs" role="alert" data-testid="dispatch-error" style={{ color: "#fb7185" }}>
                {dispatchError}
              </p>
            )}
          </form>

          <div className="bbgo-botd-list mt-3" data-testid="panel-tasks">
            {tasks === null && <p className="bbgo-muted text-xs">…</p>}
            {tasks?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.noTasks)}</p>}
            {activeTask && (
              <p className="text-[10px] font-bold uppercase tracking-wider text-cyan-300/90">Đang chạy</p>
            )}
            {activeTask && (
              <TaskCardItem task={activeTask} />
            )}
            {queuedTasks.length > 0 && (
              <p className="mt-1 text-[10px] font-bold uppercase tracking-wider text-amber-300/90">
                Hàng đợi ({queuedTasks.length})
              </p>
            )}
            {queuedTasks.map((task) => (
              <TaskCardItem key={task.taskId} task={task} />
            ))}
            {doneTasks.length > 0 && (
              <p className="mt-1 text-[10px] font-bold uppercase tracking-wider bbgo-muted">
                Lịch sử ({doneTasks.length})
              </p>
            )}
            {doneTasks.map((task) => (
              <TaskCardItem key={task.taskId} task={task} />
            ))}
          </div>
        </>
      ) : bound && isTerminal ? (
        <>
          <h3 className="mt-3 text-xs font-bold uppercase tracking-widest bbgo-muted">{t(msgs.transcript)}</h3>
          <p className="mt-2 text-sm bbgo-muted">{t(msgs.terminal)}</p>
          {chatMsgs.length === 0 ? (
            live?.lastAssistantMessage ? (
              <div className="bbgo-card-row mt-2 px-2 py-1.5 text-sm">
                <span className="mr-2 font-mono text-xs text-hud-amber">{bot.name}</span>
                <div className="bbgo-text"><MarkdownText text={live.lastAssistantMessage} /></div>
              </div>
            ) : (
              <p className="mt-2 text-sm bbgo-muted">{t(msgs.empty)}</p>
            )
          ) : (
            <ul
              ref={listRef}
              className="bbgo-chat-list mt-2 flex flex-col gap-2 overflow-auto text-sm"
              onScroll={(e) => {
                const el = e.currentTarget;
                pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
              }}
            >
              {timelineMsgs.map((m, i) => (
                <ChatMessage key={i} msg={m} botName={bot.name} />
              ))}
            </ul>
          )}
          <form onSubmit={onSubmit} className="mt-3">
            <button type="submit" disabled className="bbgo-chip w-full opacity-50">
              {t(msgs.terminal)}
            </button>
          </form>
        </>
      ) : bound ? (
        <>
          {/* Pinned Now-Running + Queue Context Strip */}
          {sessionTasks.length > 0 && (
            <div className="bbgo-task-strip mt-2" data-testid="chat-task-strip">
              <div className="flex items-center gap-2">
                <span className={`bbgo-task-strip-dot ${activeTask ? "is-live" : "is-idle"}`} aria-hidden />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <span className="truncate text-xs font-semibold bbgo-text">
                      {activeTask ? activeTask.title : "Không có task đang chạy"}
                    </span>
                    {activeElapsed && (
                      <span className={`font-mono text-[10px] ${isActiveStalled ? "text-rose-300" : "text-cyan-300"}`}>
                        {activeElapsed}{isActiveStalled ? " · stall" : ""}
                      </span>
                    )}
                  </div>
                </div>
                {queuedTasks.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setQueueOpen((prev) => !prev)}
                    className={`bbgo-task-queue-btn ${queueOpen ? "is-open" : ""}`}
                    data-testid="chat-queue-toggle"
                  >
                    Chờ: {queuedTasks.length} {queueOpen ? "▴" : "▾"}
                  </button>
                )}
              </div>
              {queueOpen && queuedTasks.length > 0 && (
                <div className="bbgo-task-queue-drawer mt-2 space-y-1.5" data-testid="chat-queue-drawer">
                  {queuedTasks.map((qt) => (
                    <div key={qt.taskId} className="bbgo-task-queue-row">
                      <div className="flex items-center gap-1.5">
                        <span className={`bbgo-task-pill st-${qt.status}`}>{qt.status}</span>
                        <span className="truncate text-xs font-medium bbgo-text">{qt.title}</span>
                      </div>
                      {qt.depTitles && qt.depTitles.length > 0 && (
                        <p className="mt-0.5 truncate text-[10.5px] bbgo-muted">
                          {t(msgs.taskDeps)}: {qt.depTitles.join(" → ")}
                        </p>
                      )}
                    </div>
                  ))}
                  <button
                    type="button"
                    onClick={() => {
                      setQueueOpen(false);
                      setTab("tasks");
                    }}
                    className="text-[11px] font-medium text-cyan-300 hover:underline"
                  >
                    Mở bảng Tasks đầy đủ →
                  </button>
                </div>
              )}
            </div>
          )}

          <div className="mt-2.5 flex items-center justify-between gap-2">
            <h3 className="text-xs font-bold uppercase tracking-widest bbgo-muted">{t(msgs.transcript)}</h3>
            {activeTask && (
              <div className="flex gap-1" data-testid="chat-scope-filter">
                <button
                  type="button"
                  onClick={() => setChatScope("all")}
                  className={`bbgo-chip ${chatScope === "all" ? "is-active" : ""}`}
                >
                  Tất cả
                </button>
                <button
                  type="button"
                  onClick={() => setChatScope("active")}
                  className={`bbgo-chip ${chatScope === "active" ? "is-active" : ""}`}
                >
                  Task hiện tại
                </button>
              </div>
            )}
          </div>

          {timelineMsgs.length === 0 ? (
            <p className="mt-2 text-sm bbgo-muted">{t(msgs.empty)}</p>
          ) : (
            <ul
              ref={listRef}
              className="bbgo-chat-list mt-2 flex flex-col gap-2 overflow-auto text-sm"
              onScroll={(e) => {
                const el = e.currentTarget;
                pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
              }}
            >
              {timelineMsgs.map((m, i) => (
                <ChatMessage
                  key={i}
                  msg={m}
                  botName={bot.name}
                  pendingGate={m.kind === "gate" ? primaryGate : null}
                  gateSent={primaryGate ? sentGateIds?.has(primaryGate.gateId) : false}
                  onResolveGate={
                    m.kind === "gate" && primaryGate && onResolveGate
                      ? (resolution) => {
                          void onResolveGate(primaryGate, resolution);
                        }
                      : undefined
                  }
                />
              ))}
            </ul>
          )}

          {waiting && (
            <p className="mt-2 flex items-center gap-2 text-sm bbgo-muted" data-testid="replying">
              <span className="bbgo-typing" aria-hidden><i /><i /><i /></span>
              {t(msgs.replying)}…
            </p>
          )}

          {/* Smart Composer: Chat trực tiếp hoặc /task xếp hàng vào DAG */}
          <form onSubmit={onSubmit} className="mt-3 flex flex-col gap-1.5">
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <button
                type="button"
                onClick={() => setComposerMode("chat")}
                className={`bbgo-chip ${composerMode === "chat" ? "is-active" : ""}`}
                data-testid="composer-mode-chat"
              >
                Chat phiên
              </button>
              <button
                type="button"
                onClick={() => setComposerMode("task")}
                className={`bbgo-chip ${composerMode === "task" ? "is-active" : ""}`}
                data-testid="composer-mode-task"
              >
                + Giao task
              </button>
              {composerMode === "task" && activeTask && (
                <button
                  type="button"
                  onClick={() => setQueueStrategy((s) => (s === "after_active" ? "ready" : "after_active"))}
                  className="ml-auto text-[11px] text-amber-300 hover:underline"
                  title="Chuyển cách xếp hàng khi bot đang chạy task"
                >
                  {queueStrategy === "after_active" ? "↳ Chờ task hiện tại xong" : "⚡ Xếp hàng ready"}
                </button>
              )}
            </div>
            {dispatchError && composerMode === "task" && (
              <p className="text-xs text-rose-300" role="alert">{dispatchError}</p>
            )}
            <div className="flex gap-2">
              <input
                value={draft}
                onChange={(e) => {
                  const val = e.target.value;
                  if (val.startsWith("/task ") && composerMode === "chat") {
                    setComposerMode("task");
                    setDraft(val.slice(6));
                    return;
                  }
                  setDraft(val);
                }}
                placeholder={
                  composerMode === "task"
                    ? "Nhập spec task mới để xếp hàng cho bot…"
                    : t(msgs.chatHere)
                }
                className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text"
                data-testid="chat-input"
              />
              <button
                type="submit"
                disabled={sending || dispatching || !draft.trim()}
                className="bbgo-chip"
                data-testid="chat-send-btn"
              >
                {composerMode === "task" ? t(msgs.dispatchCta) : t(msgs.send)}
              </button>
            </div>
          </form>
        </>
      ) : (
        <>
          <h3 className="mt-3 text-xs font-bold uppercase tracking-widest bbgo-muted">{t(msgs.transcript)}</h3>
          <p className="mt-2 text-sm bbgo-muted">{t(msgs.chatSoon)}</p>
        </>
      )}
    </aside>
  );
}

function TaskCardItem({ task }: { task: BotTask }) {
  return (
    <div className="bbgo-botd-task" data-status={task.status}>
      <div className="flex items-center gap-2">
        <span className={`bbgo-task-pill st-${task.status}`}>{task.status}</span>
        <span className="bbgo-text text-xs font-semibold">{task.title}</span>
      </div>
      {task.spec && task.spec !== task.title && (
        <p className="bbgo-muted mt-1 text-xs">
          {task.spec.length > 200 ? `${task.spec.slice(0, 200)}…` : task.spec}
        </p>
      )}
      {task.depTitles && task.depTitles.length > 0 && (
        <p className="bbgo-muted mt-1 text-xs">
          {t(msgs.taskDeps)}: {task.depTitles.join(" → ")}
        </p>
      )}
      {task.requestedBy && (
        <p className="bbgo-muted mt-1 text-xs">
          {t(msgs.taskRequestedBy)}: {task.requestedBy}
        </p>
      )}
      {(task.createdAt || task.dispatchedAt || task.completedAt) && (
        <p className="bbgo-muted mt-1 text-xs font-mono">
          {[
            task.createdAt ? `${t(msgs.tsCreated)} ${task.createdAt.slice(0, 16).replace("T", " ")}` : null,
            task.dispatchedAt ? `${t(msgs.tsDispatched)} ${task.dispatchedAt.slice(5, 16).replace("T", " ")}` : null,
            task.completedAt ? `${t(msgs.tsDone)} ${task.completedAt.slice(5, 16).replace("T", " ")}` : null,
          ].filter(Boolean).join(" · ")}
        </p>
      )}
      {(task.lastFailure || task.result) && (
        <p className="bbgo-muted mt-1 text-xs">
          {t(msgs.taskResult)}: {task.lastFailure || task.result}
        </p>
      )}
    </div>
  );
}
