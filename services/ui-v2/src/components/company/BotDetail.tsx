// Copy người dùng qua defineMessages; label dữ liệu (status/task) để nguyên.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useMemo, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  drainBot,
  fetchBotScorecard,
  fetchBotTasks,
  fetchChatHistory,
  getChat,
  spawnBotSession,
  updateTask,
  upsertBotDefinition,
  type BotDefinition,
  type ChatInfo,
} from "@/lib/session";
import type { BotBubble, BotScorecard, BotTask, HistoryMessage } from "@/lib/companyTypes";
import { ChatMessage } from "@/components/company/ChatMessage";
import type { Msg } from "@/components/company/SessionPanel";
import {
  TASK_SPEC_OVERRIDES_EVENT,
  TaskProgressBar,
  appendMarkdownChecklistItem,
  computeTaskSubtaskProgress,
  extractNonChecklistSummary,
  loadTaskSpecOverrides,
  parseMarkdownChecklistItems,
  removeMarkdownChecklistItem,
  setTaskSpecOverride,
  toggleMarkdownChecklistItem,
} from "@/components/company/TaskProgressBar";

/**
 * Chi tiết bot (AgentOS Bot System): 5 tab.
 * - Tổng quan:  info session live (poll /chat)
 * - Tasks:      task orca của bot (taskList + dispatch_contexts)
 * - Lịch sử:    provider transcript gốc (read-only, full session)
 * - Blueprint:  cấu hình vai trò, chuyên môn, CLI/model, systemPrompt, Spawn/Drain
 * - Scorecard:  chỉ số hiệu suất, tỷ lệ đạt Peer Review & chu kỳ thực thi
 */
const msgs = defineMessages({
  detail: { id: "shell.botd.detail", defaultMessage: "Chi tiết bot", description: "Tiêu đề modal chi tiết bot" },
  tabOverview: { id: "shell.botd.tab-overview", defaultMessage: "Tổng quan", description: "Tab tổng quan" },
  tabTasks: { id: "shell.botd.tab-tasks", defaultMessage: "Tasks", description: "Tab tasks" },
  tabHistory: { id: "shell.botd.tab-history", defaultMessage: "Lịch sử chat", description: "Tab lịch sử chat" },
  tabBlueprint: { id: "shell.botd.tab-blueprint", defaultMessage: "Blueprint", description: "Tab cấu hình blueprint bot" },
  tabScorecard: { id: "shell.botd.tab-scorecard", defaultMessage: "Scorecard", description: "Tab chỉ số hiệu suất bot" },
  kind: { id: "shell.botd.kind", defaultMessage: "Loại", description: "Nhãn loại session" },
  repo: { id: "shell.botd.repo", defaultMessage: "Repo/Workspace", description: "Nhãn repo" },
  state: { id: "shell.botd.state", defaultMessage: "Trạng thái", description: "Nhãn trạng thái" },
  lastMsg: { id: "shell.botd.last-msg", defaultMessage: "Tin nhắn cuối", description: "Nhãn tin nhắn cuối" },
  noTasks: { id: "shell.botd.no-tasks", defaultMessage: "Chưa có task orca nào gắn với bot này", description: "Empty state tasks" },
  noHistory: { id: "shell.botd.no-history", defaultMessage: "Chưa đọc được lịch sử (session mới hoặc provider chưa hỗ trợ)", description: "Empty state history" },
  taskResult: { id: "shell.botd.task-result", defaultMessage: "kết quả", description: "Nhãn kết quả task" },
  chatNote: { id: "shell.botd.chat-note", defaultMessage: "Chat trực tiếp trong panel phiên (click bubble).", description: "Ghi chú chat" },
  terminal: { id: "shell.botd.terminal", defaultMessage: "Worker terminal — chỉ xem (orca giới hạn nhắn theo ID).", description: "Ghi chú terminal" },
  openChat: { id: "shell.botd.open-chat", defaultMessage: "Mở Chat →", description: "Nút mở chat với bot từ modal chi tiết" },
  retryTask: { id: "shell.botd.retry", defaultMessage: "Thử lại", description: "Nút thử lại task lỗi trong BotDetail" },
  subtaskAdd: { id: "shell.botd.subtask-add", defaultMessage: "+ Subtask", description: "Nút thêm subtask trong chi tiết bot" },
  subtaskPh: { id: "shell.botd.subtask-ph", defaultMessage: "Tên subtask mới…", description: "Placeholder nhập subtask mới" },
  subtaskSave: { id: "shell.botd.subtask-save", defaultMessage: "Thêm", description: "Nút lưu subtask" },
  subtaskDeleteAria: { id: "shell.botd.subtask-del", defaultMessage: "Xoá subtask", description: "Aria label xoá subtask" },
  bpRole: { id: "shell.botd.bp-role", defaultMessage: "Vai trò", description: "Nhãn vai trò trong tab Blueprint" },
  bpDomains: { id: "shell.botd.bp-domains", defaultMessage: "Chuyên môn", description: "Nhãn chuyên môn trong tab Blueprint" },
  bpCli: { id: "shell.botd.bp-cli", defaultMessage: "CLI / Model", description: "Nhãn CLI và model trong tab Blueprint" },
  bpConcurrency: { id: "shell.botd.bp-concurrency", defaultMessage: "Song song tối đa", description: "Nhãn giới hạn tác vụ đồng thời" },
  bpAutoSpawn: { id: "shell.botd.bp-autospawn", defaultMessage: "Tự động spawn phiên khi nhận task", description: "Nhãn bật tự khởi chạy phiên" },
  bpPrompt: { id: "shell.botd.bp-prompt", defaultMessage: "System Prompt", description: "Nhãn system prompt trong tab Blueprint" },
  bpSave: { id: "shell.botd.bp-save", defaultMessage: "Lưu Blueprint", description: "Nút lưu blueprint trong chi tiết bot" },
  bpSaved: { id: "shell.botd.bp-saved", defaultMessage: "Đã cập nhật blueprint.", description: "Thông báo lưu blueprint thành công" },
  bpSpawn: { id: "shell.botd.bp-spawn", defaultMessage: "Spawn phiên", description: "Nút khởi chạy phiên trong chi tiết bot" },
  bpDrain: { id: "shell.botd.bp-drain", defaultMessage: "Drain (Tạm nghỉ)", description: "Nút tạm ngưng nhận task" },
  bpResume: { id: "shell.botd.bp-resume", defaultMessage: "Resume (Nhận việc)", description: "Nút khôi phục nhận task" },
  bpActionErr: { id: "shell.botd.bp-err", defaultMessage: "Không thực hiện được thao tác blueprint.", description: "Thông báo lỗi khi thao tác blueprint" },
  scCompleted: { id: "shell.botd.sc-completed", defaultMessage: "Hoàn thành", description: "Nhãn số task hoàn thành" },
  scFailed: { id: "shell.botd.sc-failed", defaultMessage: "Thất bại", description: "Nhãn số task thất bại" },
  scActive: { id: "shell.botd.sc-active", defaultMessage: "Đang chạy / Chờ", description: "Nhãn số task đang chạy và chờ" },
  scBlocked: { id: "shell.botd.sc-blocked", defaultMessage: "Đang bị chặn", description: "Nhãn số task bị chặn" },
  scPassRate: { id: "shell.botd.sc-passrate", defaultMessage: "Tỷ lệ đạt Peer Review", description: "Nhãn tỷ lệ đạt thẩm định" },
  scCycle: { id: "shell.botd.sc-cycle", defaultMessage: "Chu kỳ trung bình", description: "Nhãn thời gian trung bình hoàn thành task" },
});

type Tab = "overview" | "tasks" | "history" | "blueprint" | "scorecard";
const QUEUED_STATUSES = new Set(["ready", "pending", "blocked", "waiting"]);
const ROLES: BotDefinition["role"][] = ["architect", "implementer", "reviewer", "qa", "devops", "generalist"];
const DOMAINS = ["frontend", "backend", "database", "devops", "qa", "security", "fullstack"];

export function BotDetail({ bot, botId, onClose, onOpenChat }: {
  botId: string;
  bot: BotBubble | null;
  onClose: () => void;
  onOpenChat?: (botId: string) => void;
}) {
  const [tab, setTab] = useState<Tab>("overview");
  const [live, setLive] = useState<ChatInfo | null>(null);
  const [tasks, setTasks] = useState<BotTask[] | null>(null);
  const [history, setHistory] = useState<HistoryMessage[] | null>(null);
  const [specOverrides, setSpecOverrides] = useState<Record<string, string>>(() => loadTaskSpecOverrides());
  const [addingTaskId, setAddingTaskId] = useState<string | null>(null);
  const [subtaskDraft, setSubtaskDraft] = useState("");

  // Blueprint + Scorecard state
  const [blueprint, setBlueprint] = useState<BotDefinition | null>(null);
  const [scorecard, setScorecard] = useState<BotScorecard | null>(() => bot?.scorecard ?? null);
  const [bpRole, setBpRole] = useState<BotDefinition["role"]>(() =>
    bot?.role && ROLES.includes(bot.role as BotDefinition["role"]) ? (bot.role as BotDefinition["role"]) : "generalist",
  );
  const [bpDomains, setBpDomains] = useState<string[]>(bot?.domains ?? ["fullstack"]);
  const [bpCli, setBpCli] = useState<string>(bot?.agentCli ?? "claude");
  const [bpModel, setBpModel] = useState<string>(bot?.model ?? "");
  const [bpEffort, setBpEffort] = useState<string>(bot?.effort ?? "");
  const [bpConcurrency, setBpConcurrency] = useState<number>(bot?.maxConcurrency ?? 2);
  const [bpAutoSpawn, setBpAutoSpawn] = useState<boolean>(bot?.autoSpawn ?? true);
  const [bpPrompt, setBpPrompt] = useState<string>(bot?.systemPrompt ?? "");
  const [bpDraining, setBpDraining] = useState<boolean>(Boolean(bot?.draining));
  const [bpNote, setBpNote] = useState<string>("");
  const [bpBusy, setBpBusy] = useState<boolean>(false);

  const loadScorecardAndBlueprint = useCallback(() => {
    if (typeof fetchBotScorecard !== "function") return;
    fetchBotScorecard(botId)
      .then((res) => {
        setScorecard(res.scorecard);
        if (res.blueprint) {
          setBlueprint(res.blueprint);
          setBpRole(res.blueprint.role);
          setBpDomains(res.blueprint.domains.length > 0 ? res.blueprint.domains : ["fullstack"]);
          setBpCli(res.blueprint.agentCli || "claude");
          setBpModel(res.blueprint.model || "");
          setBpEffort(res.blueprint.effort || "");
          setBpConcurrency(res.blueprint.maxConcurrency || 2);
          setBpAutoSpawn(Boolean(res.blueprint.autoSpawn));
          setBpPrompt(res.blueprint.systemPrompt || "");
          setBpDraining(Boolean(res.blueprint.draining));
        }
      })
      .catch(() => undefined);
  }, [botId]);

  useEffect(() => {
    const tick = () => {
      getChat(botId).then(setLive).catch(() => undefined);
    };
    tick();
    const iv = setInterval(tick, 3000);
    return () => clearInterval(iv);
  }, [botId]);

  useEffect(() => {
    if (tab === "tasks" && tasks === null) {
      fetchBotTasks(botId).then(setTasks).catch(() => setTasks([]));
    }
    if (tab === "history" && history === null) {
      fetchChatHistory(botId).then(setHistory).catch(() => setHistory([]));
    }
    if (tab === "blueprint" || tab === "scorecard") {
      loadScorecardAndBlueprint();
    }
  }, [tab, tasks, history, botId, loadScorecardAndBlueprint]);

  useEffect(() => {
    const onSync = (ev: Event) => {
      const detail = (ev as CustomEvent<Record<string, string> | undefined>).detail;
      setSpecOverrides(detail ?? loadTaskSpecOverrides());
    };
    window.addEventListener(TASK_SPEC_OVERRIDES_EVENT, onSync);
    return () => window.removeEventListener(TASK_SPEC_OVERRIDES_EVENT, onSync);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const effectiveTasks = useMemo(
    () =>
      tasks
        ? tasks.map((tk) => (specOverrides[tk.taskId] !== undefined ? { ...tk, spec: specOverrides[tk.taskId] } : tk))
        : null,
    [specOverrides, tasks],
  );

  const applyTaskChecklistSpec = useCallback((task: BotTask, nextSpec: string) => {
    setSpecOverrides(setTaskSpecOverride(task.taskId, nextSpec));
    setTasks((prev) =>
      prev ? prev.map((tk) => (tk.taskId === task.taskId ? { ...tk, spec: nextSpec } : tk)) : prev,
    );
    if (QUEUED_STATUSES.has(task.status)) {
      void updateTask(task.taskId, { spec: nextSpec }).catch(() => undefined);
    }
  }, []);

  const name = live?.title ?? blueprint?.name ?? bot?.name ?? botId;
  const kind = live?.kind ?? bot?.kind ?? "chat";

  async function handleSaveBlueprint(e: React.FormEvent) {
    e.preventDefault();
    if (typeof upsertBotDefinition !== "function") return;
    setBpBusy(true);
    setBpNote("");
    try {
      const saved = await upsertBotDefinition({
        id: blueprint?.id || botId,
        name,
        role: bpRole,
        domains: bpDomains.length > 0 ? bpDomains : ["fullstack"],
        agentCli: bpCli || "claude",
        model: bpModel.trim(),
        effort: bpEffort.trim(),
        kind: kind === "terminal" ? "terminal" : "chat",
        maxConcurrency: Math.max(1, Math.min(8, Number(bpConcurrency) || 2)),
        autoSpawn: bpAutoSpawn,
        systemPrompt: bpPrompt,
        draining: bpDraining,
      });
      setBlueprint(saved);
      setBpNote(t(msgs.bpSaved));
    } catch (err) {
      setBpNote(err instanceof Error && err.message ? err.message : t(msgs.bpActionErr));
    } finally {
      setBpBusy(false);
    }
  }

  async function handleSpawn() {
    if (typeof spawnBotSession !== "function") return;
    setBpBusy(true);
    setBpNote("");
    try {
      const res = await spawnBotSession(blueprint?.id || botId);
      setBpNote(`${res.mode}: ${res.sessionId || res.botId}`);
      loadScorecardAndBlueprint();
    } catch (err) {
      setBpNote(err instanceof Error && err.message ? err.message : t(msgs.bpActionErr));
    } finally {
      setBpBusy(false);
    }
  }

  async function handleToggleDrain() {
    if (typeof drainBot !== "function") return;
    setBpBusy(true);
    setBpNote("");
    try {
      const res = await drainBot(blueprint?.id || botId, !bpDraining);
      setBpDraining(res.draining);
      setBlueprint(res.bot);
    } catch (err) {
      setBpNote(err instanceof Error && err.message ? err.message : t(msgs.bpActionErr));
    } finally {
      setBpBusy(false);
    }
  }

  const tabs: { key: Tab; label: string }[] = [
    { key: "overview", label: t(msgs.tabOverview) },
    { key: "tasks", label: t(msgs.tabTasks) },
    { key: "history", label: t(msgs.tabHistory) },
    { key: "blueprint", label: t(msgs.tabBlueprint) },
    { key: "scorecard", label: t(msgs.tabScorecard) },
  ];

  const inp = "rounded-lg border border-white/10 bg-white/5 px-2.5 py-1.5 text-xs bbgo-text w-full";
  const effectiveScorecard: BotScorecard = scorecard ?? bot?.scorecard ?? {
    completed: 0,
    failed: 0,
    active: bot?.taskCounts?.active ?? 0,
    queued: bot?.taskCounts?.queued ?? 0,
    blockedCount: bot?.status === "blocked" ? 1 : 0,
    reviewsTotal: 0,
    reviewsPassed: 0,
    passRate: null,
    avgCycleSec: null,
  };

  return (
    <div className="bbgo-modal-backdrop" onClick={onClose}
         onPointerDown={(e) => e.stopPropagation()}>
      <div className="bbgo-modal bbgo-modal-wide" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2">
          <h2 className="text-base font-semibold bbgo-text">{name}</h2>
          <span className="bbgo-muted text-xs">· {t(msgs.detail)}</span>
          {onOpenChat && (
            <button
              type="button"
              onClick={() => {
                onClose();
                onOpenChat(botId);
              }}
              className="bbgo-task-mini-btn is-accent ml-2"
              data-testid="bot-detail-open-chat"
            >
              {t(msgs.openChat)}
            </button>
          )}
          <button onClick={onClose} aria-label="close" className="bbgo-muted ml-auto text-lg hover:text-white">×</button>
        </div>
        <div className="mt-2 flex flex-wrap gap-1" role="tablist">
          {tabs.map((x) => (
            <button key={x.key} role="tab" aria-selected={tab === x.key}
                    data-testid={`botd-tab-${x.key}`}
                    className={`bbgo-chip ${tab === x.key ? "is-active" : ""}`}
                    onClick={() => setTab(x.key)}>
              {x.label}
            </button>
          ))}
        </div>

        <div className="bbgo-modal-body mt-3">
        {tab === "overview" && (
          <dl className="flex flex-col gap-2 text-sm">
            <div className="flex justify-between gap-4">
              <dt className="bbgo-muted">{t(msgs.kind)}</dt>
              <dd className="bbgo-text font-mono text-xs">{kind}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="bbgo-muted">{t(msgs.state)}</dt>
              <dd className="bbgo-text font-mono text-xs">{live?.state ?? bot?.status ?? "…"}</dd>
            </div>
            {bot?.role && (
              <div className="flex justify-between gap-4">
                <dt className="bbgo-muted">{t(msgs.bpRole)}</dt>
                <dd className="bbgo-text font-mono text-xs uppercase">{bot.role}</dd>
              </div>
            )}
            {(bot?.repo ?? "") !== "" && (
              <div className="flex justify-between gap-4">
                <dt className="bbgo-muted">{t(msgs.repo)}</dt>
                <dd className="bbgo-text font-mono text-xs">{bot?.repo}</dd>
              </div>
            )}
            {live?.lastAssistantMessage && (
              <div className="flex flex-col gap-1">
                <dt className="bbgo-muted">{t(msgs.lastMsg)}</dt>
                <dd className="bbgo-card-row px-2 py-1.5 text-xs bbgo-text">{live.lastAssistantMessage}</dd>
              </div>
            )}
          </dl>
        )}

        {tab === "tasks" && (
          <div className="bbgo-botd-list" data-testid="bot-tasks">
            {effectiveTasks === null && <p className="bbgo-muted text-xs">…</p>}
            {effectiveTasks?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.noTasks)}</p>}
            {effectiveTasks?.map((task) => {
              const checklist = parseMarkdownChecklistItems(task.spec);
              const summarySpec = extractNonChecklistSummary(task.spec);
              const progress = computeTaskSubtaskProgress(task, effectiveTasks);
              const isAddingHere = addingTaskId === task.taskId;
              return (
                <div key={task.taskId} className="bbgo-botd-task" data-status={task.status}>
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 flex-1 items-center gap-2">
                      <span className={`bbgo-task-pill st-${task.status}`}>{task.status}</span>
                      <span className="bbgo-text truncate text-xs font-semibold">{task.title}</span>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {progress && (
                        <TaskProgressBar
                          completed={progress.completed}
                          total={progress.total}
                          percent={progress.percent}
                          hasFailure={progress.hasFailure}
                          compact
                          testId={`botd-task-progress-${task.taskId}`}
                        />
                      )}
                      {task.status === "failed" && (
                        <button
                          type="button"
                          onClick={() => {
                            import("@/lib/session").then(({ retryTask }) => {
                              retryTask(task.taskId, botId)
                                .then(() => fetchBotTasks(botId).then(setTasks))
                                .catch(() => undefined);
                            });
                          }}
                          className="bbgo-task-mini-btn is-accent"
                          data-testid={`bot-detail-retry-${task.taskId}`}
                        >
                          {t(msgs.retryTask)}
                        </button>
                      )}
                    </div>
                  </div>
                  {summarySpec && summarySpec !== task.title && (
                    <p className="bbgo-muted mt-1 text-xs">
                      {summarySpec.length > 200 ? `${summarySpec.slice(0, 200)}…` : summarySpec}
                    </p>
                  )}
                  {checklist.length > 0 && (
                    <div className="mt-1.5 space-y-1 rounded-md border border-white/10 bg-black/20 p-1.5" data-testid={`botd-task-subtasks-${task.taskId}`}>
                      {checklist.map((item) => (
                        <div
                          key={item.index}
                          className="flex items-center justify-between gap-1.5 rounded px-1 py-0.5 text-[11px] hover:bg-white/[0.05]"
                        >
                          <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-1.5">
                            <input
                              type="checkbox"
                              checked={item.checked}
                              onChange={() =>
                                applyTaskChecklistSpec(task, toggleMarkdownChecklistItem(task.spec || "", item.index))
                              }
                              data-testid={`botd-task-subtask-check-${task.taskId}-${item.index}`}
                              className="h-3.5 w-3.5 shrink-0 cursor-pointer"
                            />
                            <span className={item.checked ? "bbgo-muted line-through" : "bbgo-text"}>
                              {item.text}
                            </span>
                          </label>
                          <button
                            type="button"
                            aria-label={t(msgs.subtaskDeleteAria)}
                            onClick={() =>
                              applyTaskChecklistSpec(task, removeMarkdownChecklistItem(task.spec || "", item.index))
                            }
                            className="bbgo-muted shrink-0 rounded px-1 text-[11px] hover:text-white"
                          >
                            {"×"}
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                  {isAddingHere ? (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const clean = subtaskDraft.trim();
                        if (!clean) return;
                        applyTaskChecklistSpec(task, appendMarkdownChecklistItem(task.spec || "", clean));
                        setSubtaskDraft("");
                        setAddingTaskId(null);
                      }}
                      className="mt-1.5 flex items-center gap-1"
                    >
                      <input
                        value={subtaskDraft}
                        onChange={(e) => setSubtaskDraft(e.target.value)}
                        placeholder={t(msgs.subtaskPh)}
                        className="min-w-0 flex-1 rounded border border-white/15 bg-black/30 px-2 py-0.5 text-[11px] bbgo-text outline-none"
                      />
                      <button
                        type="submit"
                        disabled={!subtaskDraft.trim()}
                        className="bbgo-task-mini-btn is-accent"
                      >
                        {t(msgs.subtaskSave)}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setAddingTaskId(null);
                          setSubtaskDraft("");
                        }}
                        className="bbgo-task-mini-btn"
                      >
                        {"×"}
                      </button>
                    </form>
                  ) : (
                    <div className="mt-1.5 flex justify-end">
                      <button
                        type="button"
                        onClick={() => {
                          setAddingTaskId(task.taskId);
                          setSubtaskDraft("");
                        }}
                        className="bbgo-task-mini-btn"
                      >
                        {t(msgs.subtaskAdd)}
                      </button>
                    </div>
                  )}
                  {task.result && (
                    <p className="bbgo-muted mt-1 text-xs">{t(msgs.taskResult)}: {task.result}</p>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {tab === "history" && (
          <div className="bbgo-botd-list" data-testid="bot-history">
            {history === null && <p className="bbgo-muted text-xs">…</p>}
            {history?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.noHistory)}</p>}
            {history?.map((m, i) => (
              <ChatMessage key={`${m.ts ?? ""}-${i}`}
                           msg={{ who: m.who, text: m.text, kind: "text" } satisfies Msg}
                           botName={name} />
            ))}
          </div>
        )}

        {tab === "blueprint" && (
          <form onSubmit={handleSaveBlueprint} className="flex flex-col gap-2.5 text-xs" data-testid="bot-blueprint-panel">
            {bpNote && <p className="text-hud-amber">{bpNote}</p>}
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <label className="flex flex-col gap-1">
                <span className="bbgo-muted">{t(msgs.bpRole)}</span>
                <select className={`${inp} bbgo-select`} value={bpRole} onChange={(e) => setBpRole(e.target.value as BotDefinition["role"])}>
                  {ROLES.map((r) => (
                    <option key={r} value={r}>{r}</option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1">
                <span className="bbgo-muted">{t(msgs.bpConcurrency)}</span>
                <input
                  type="number"
                  min={1}
                  max={8}
                  className={inp}
                  value={bpConcurrency}
                  onChange={(e) => setBpConcurrency(Number(e.target.value) || 1)}
                />
              </label>
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <label className="flex flex-col gap-1">
                <span className="bbgo-muted">{t(msgs.bpCli)}</span>
                <input className={inp} value={bpCli} onChange={(e) => setBpCli(e.target.value)} />
              </label>
              <label className="flex flex-col gap-1">
                <span className="bbgo-muted">Model</span>
                <input className={inp} value={bpModel} onChange={(e) => setBpModel(e.target.value)} />
              </label>
              <label className="flex flex-col gap-1">
                <span className="bbgo-muted">Effort</span>
                <input className={inp} value={bpEffort} onChange={(e) => setBpEffort(e.target.value)} />
              </label>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="bbgo-muted mr-1">{t(msgs.bpDomains)}:</span>
              {DOMAINS.map((dom) => {
                const active = bpDomains.includes(dom);
                return (
                  <button
                    key={dom}
                    type="button"
                    onClick={() =>
                      setBpDomains((prev) => (active ? prev.filter((x) => x !== dom) : [...prev, dom]))
                    }
                    className={`bbgo-chip text-[10.5px] ${active ? "is-active" : ""}`}
                  >
                    {dom}
                  </button>
                );
              })}
            </div>
            <label className="flex flex-col gap-1">
              <span className="bbgo-muted">{t(msgs.bpPrompt)}</span>
              <textarea
                rows={3}
                className={inp}
                value={bpPrompt}
                onChange={(e) => setBpPrompt(e.target.value)}
              />
            </label>
            <label className="flex items-center gap-2 bbgo-text">
              <input
                type="checkbox"
                checked={bpAutoSpawn}
                onChange={(e) => setBpAutoSpawn(e.target.checked)}
              />
              <span>{t(msgs.bpAutoSpawn)}</span>
            </label>
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button
                type="submit"
                disabled={bpBusy}
                className="bbgo-chip is-active text-xs"
                data-testid="botd-bp-save"
              >
                {t(msgs.bpSave)}
              </button>
              <button
                type="button"
                disabled={bpBusy}
                onClick={() => void handleSpawn()}
                className="bbgo-chip text-xs"
                data-testid="botd-bp-spawn"
              >
                {t(msgs.bpSpawn)}
              </button>
              <button
                type="button"
                disabled={bpBusy}
                onClick={() => void handleToggleDrain()}
                className={`bbgo-chip text-xs ${bpDraining ? "bbgo-chip-degraded" : ""}`}
                data-testid="botd-bp-drain"
              >
                {bpDraining ? t(msgs.bpResume) : t(msgs.bpDrain)}
              </button>
            </div>
          </form>
        )}

        {tab === "scorecard" && (
          <div className="grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-3" data-testid="bot-scorecard-panel">
            <div className="rounded-xl border border-white/10 bg-white/5 p-3">
              <div className="bbgo-muted">{t(msgs.scCompleted)}</div>
              <div className="mt-1 font-mono text-lg font-bold bbgo-text tabular-nums">{effectiveScorecard.completed}</div>
            </div>
            <div className="rounded-xl border border-white/10 bg-white/5 p-3">
              <div className="bbgo-muted">{t(msgs.scFailed)}</div>
              <div className="mt-1 font-mono text-lg font-bold bbgo-text tabular-nums">{effectiveScorecard.failed}</div>
            </div>
            <div className="rounded-xl border border-white/10 bg-white/5 p-3">
              <div className="bbgo-muted">{t(msgs.scActive)}</div>
              <div className="mt-1 font-mono text-lg font-bold bbgo-text tabular-nums">
                {effectiveScorecard.active} / {effectiveScorecard.queued}
              </div>
            </div>
            <div className="rounded-xl border border-white/10 bg-white/5 p-3">
              <div className="bbgo-muted">{t(msgs.scBlocked)}</div>
              <div className="mt-1 font-mono text-lg font-bold bbgo-text tabular-nums">{effectiveScorecard.blockedCount}</div>
            </div>
            <div className="rounded-xl border border-white/10 bg-white/5 p-3">
              <div className="bbgo-muted">{t(msgs.scPassRate)}</div>
              <div className="mt-1 font-mono text-lg font-bold bbgo-text tabular-nums">
                {effectiveScorecard.passRate !== null ? `${effectiveScorecard.passRate}%` : "—"}
              </div>
              {effectiveScorecard.reviewsTotal > 0 && (
                <div className="bbgo-muted text-[10px]">
                  {effectiveScorecard.reviewsPassed}/{effectiveScorecard.reviewsTotal}
                </div>
              )}
            </div>
            <div className="rounded-xl border border-white/10 bg-white/5 p-3">
              <div className="bbgo-muted">{t(msgs.scCycle)}</div>
              <div className="mt-1 font-mono text-lg font-bold bbgo-text tabular-nums">
                {effectiveScorecard.avgCycleSec !== null ? `${effectiveScorecard.avgCycleSec}s` : "—"}
              </div>
            </div>
          </div>
        )}

        <p className="mt-3 text-xs bbgo-muted">
          {kind === "terminal" ? t(msgs.terminal) : t(msgs.chatNote)}
        </p>
        </div>
      </div>
    </div>
  );
}
