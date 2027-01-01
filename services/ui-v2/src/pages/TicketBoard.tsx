import { useCallback, useEffect, useMemo, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { BotBubble, BotTask } from "@/lib/companyTypes";
import { BotWorkloadPanel } from "@/components/company/BotWorkloadPanel";
import { DagNodeGraphModal } from "@/components/company/DagNodeGraphModal";
import { TaskProgressBar, computePhaseProgress } from "@/components/company/TaskProgressBar";
import {
  BOT_DOMAINS_EVENT,
  detectBotDomains,
  detectDomainsFromText,
  DOMAIN_CATALOG,
  loadBotDomainOverrides,
  pickBestBotForTask,
  type TechDomain,
} from "@/lib/taskAutoAssign";
import {
  decideTicketGate,
  fetchCompanyTasks,
  fetchTicketBoard,
  fetchTicketTimeline,
  forceDispatchTask,
  retryTask,
  retryTicket,
  type BoardStatus,
  type TicketBoardRow,
  type TicketTimelinePayload,
  type WatchFinding,
} from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.board.title", defaultMessage: "Ticket Board & Duyệt Gate", description: "Tiêu đề màn Ticket Board" },
  subtitle: { id: "shell.board.subtitle", defaultMessage: "Một nguồn sự thật duy nhất từ Harness DAG và Neon", description: "Mô tả ngắn Ticket Board" },
  searchPh: { id: "shell.board.search-ph", defaultMessage: "Tìm theo mã hoặc tiêu đề ticket…", description: "Placeholder tìm kiếm ticket" },
  refresh: { id: "shell.board.refresh", defaultMessage: "Làm mới", description: "Nút làm mới dữ liệu" },
  createCta: { id: "shell.board.create-cta", defaultMessage: "Tạo ticket đầu tiên", description: "CTA tạo ticket khi danh sách trống" },
  filterAll: { id: "shell.board.filter.all", defaultMessage: "Tất cả", description: "Lọc tất cả" },
  filterRunning: { id: "shell.board.filter.running", defaultMessage: "Đang chạy", description: "Lọc đang chạy" },
  filterWaiting: { id: "shell.board.filter.waiting", defaultMessage: "Chờ duyệt Gate", description: "Lọc chờ duyệt" },
  filterEscalated: { id: "shell.board.filter.escalated", defaultMessage: "Bị chặn / Escalation", description: "Lọc leo thang" },
  filterDone: { id: "shell.board.filter.done", defaultMessage: "Hoàn tất", description: "Lọc hoàn tất" },
  routeAll: { id: "shell.board.route-all", defaultMessage: "Mọi route", description: "Lọc tất cả route" },
  botAll: { id: "shell.board.bot-all", defaultMessage: "Mọi bot", description: "Lọc tất cả bot" },
  openBotChat: { id: "shell.board.open-bot-chat", defaultMessage: "Mở chat bot →", description: "Mở khung chat của bot phụ trách ticket hoặc phase" },
  phaseRetry: { id: "shell.board.phase-retry", defaultMessage: "Thử lại phase", description: "Nút thử lại phase lỗi ngay trên Ticket Board" },
  phaseDispatch: { id: "shell.board.phase-dispatch", defaultMessage: "Chạy ngay", description: "Nút đẩy chạy ngay task của phase" },
  findingsCount: { id: "shell.board.findings-count", defaultMessage: "{n} cảnh báo", description: "Số watchdog finding gắn với ticket" },
  noOrg: { id: "shell.board.no-org", defaultMessage: "Chưa chọn dự án nào.", description: "Thông báo chưa có org" },
  emptyList: { id: "shell.board.empty", defaultMessage: "Chưa có ticket nào khớp bộ lọc.", description: "Danh sách ticket rỗng" },
  retry: { id: "shell.board.retry", defaultMessage: "Thử lại", description: "Nút thử lại khi lỗi" },
  selectHint: { id: "shell.board.select-hint", defaultMessage: "Chọn một ticket để xem timeline dọc và duyệt gate.", description: "Gợi ý chọn ticket" },
  loading: { id: "shell.board.loading", defaultMessage: "Đang tải…", description: "Trạng thái tải" },
  loadErr: { id: "shell.board.load-err", defaultMessage: "Không tải được danh sách ticket", description: "Lỗi tải danh sách" },
  timelineErr: { id: "shell.board.timeline-err", defaultMessage: "Không tải được timeline ticket", description: "Lỗi tải timeline" },
  phasesTitle: { id: "shell.board.phases", defaultMessage: "Tiến trình DAG", description: "Tiêu đề thanh phase" },
  timelineTitle: { id: "shell.board.timeline", defaultMessage: "Timeline dọc", description: "Tiêu đề timeline" },
  timelineEmpty: { id: "shell.board.timeline-empty", defaultMessage: "Chưa có sự kiện nào được ghi nhận.", description: "Timeline rỗng" },
  gateHeading: { id: "shell.board.gate.heading", defaultMessage: "Gate đang chờ con người duyệt", description: "Tiêu đề hộp duyệt gate" },
  gateNotePh: { id: "shell.board.gate.note-ph", defaultMessage: "Ghi chú hoặc lý do (bắt buộc khi yêu cầu làm lại / leo thang)…", description: "Placeholder lý do duyệt gate" },
  gateApprove: { id: "shell.board.gate.approve", defaultMessage: "Chấp thuận", description: "Nút chấp thuận gate" },
  gateChanges: { id: "shell.board.gate.changes", defaultMessage: "Yêu cầu làm lại", description: "Nút yêu cầu làm lại" },
  gateEscalate: { id: "shell.board.gate.escalate", defaultMessage: "Leo thang", description: "Nút leo thang" },
  gateNoteReq: { id: "shell.board.gate.note-required", defaultMessage: "Vui lòng nhập lý do trước khi yêu cầu làm lại hoặc leo thang.", description: "Lỗi thiếu lý do" },
  gateDone: { id: "shell.board.gate.done", defaultMessage: "Đã ghi nhận quyết định ({action}) bởi {actor}.", description: "Xác nhận đã duyệt gate" },
  raiOk: { id: "shell.board.rai.ok", defaultMessage: "RAI sẵn sàng", description: "Nhãn trạng thái RAI tốt" },
  raiFallback: { id: "shell.board.rai.fallback", defaultMessage: "RAI bỏ qua (fail-safe)", description: "Nhãn trạng thái RAI fallback" },
  raiEscalated: { id: "shell.board.rai.escalated", defaultMessage: "RAI cảnh báo leo thang", description: "Nhãn trạng thái RAI leo thang" },
  gateWaitingCount: { id: "shell.board.gate.waiting-count", defaultMessage: "{n} gate chờ", description: "Số gate chờ trên hàng ticket" },
  dagGraphBtn: { id: "shell.board.dag-graph", defaultMessage: "Sơ đồ DAG", description: "Nút mở modal sơ đồ DAG node graph" },
  simBtn: { id: "shell.board.simulation", defaultMessage: "Mô phỏng DAG", description: "Nút mở mô phỏng đa agent từ Ticket Board" },
  phaseDragHint: { id: "shell.board.phase-drag-hint", defaultMessage: "Kéo thả phase để sắp xếp lại thứ tự ưu tiên", description: "Gợi ý kéo thả sắp xếp lại thứ tự phase" },
  phaseResetOrder: { id: "shell.board.phase-reset-order", defaultMessage: "Mặc định", description: "Đặt lại thứ tự phase mặc định" },
  phaseMoveLeft: { id: "shell.board.phase-move-left", defaultMessage: "Đẩy phase sang trái", description: "Nút đẩy thứ tự phase sang trái" },
  workloadBtn: { id: "shell.board.workload-btn", defaultMessage: "Tải bot", description: "Nút mở biểu đồ tải bot và gắn chuyên môn thủ công" },
  domainAll: { id: "shell.board.domain-all", defaultMessage: "Mọi chuyên môn", description: "Lọc tất cả chuyên môn kỹ thuật" },
  smartAssignPhase: { id: "shell.board.phase-smart-assign", defaultMessage: "Gợi ý: {name} ({score}%)", description: "Nút phân công nhanh thông minh cho phase đang chờ" },
});

const PHASE_ORDER_KEY = "agentos.ticket_phase_order.v1";

function loadPhaseOrders(): Record<string, string[]> {
  try {
    const raw = window.localStorage.getItem(PHASE_ORDER_KEY);
    return raw ? (JSON.parse(raw) as Record<string, string[]>) : {};
  } catch {
    return {};
  }
}

function savePhaseOrders(next: Record<string, string[]>) {
  try {
    window.localStorage.setItem(PHASE_ORDER_KEY, JSON.stringify(next));
  } catch {
    /* ignore */
  }
}

const FILTER_OPTIONS: { key: BoardStatus; label: keyof typeof msgs }[] = [
  { key: "all", label: "filterAll" },
  { key: "waiting_gate", label: "filterWaiting" },
  { key: "escalated", label: "filterEscalated" },
  { key: "running", label: "filterRunning" },
  { key: "done", label: "filterDone" },
];

function fmtTime(tsMs: number): string {
  if (!tsMs) return "—";
  try {
    return new Date(tsMs).toLocaleString("vi-VN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "—";
  }
}

function statusDotClass(status: string): string {
  if (status === "done" || status === "ok" || status === "completed") return "bg-emerald-400";
  if (status === "waiting_gate" || status === "warn" || status === "fallback") return "bg-amber-400";
  if (status === "escalated" || status === "err" || status === "failed") return "bg-rose-400";
  return "bg-cyan-400";
}

export function TicketBoard({
  orgId,
  bots = [],
  companyTasks,
  findings = [],
  initialTicketId,
  onCreateTicket,
  onOpenBotChat,
  onOpenSimulation,
}: {
  orgId?: string;
  bots?: BotBubble[];
  companyTasks?: BotTask[];
  findings?: WatchFinding[];
  initialTicketId?: string | null;
  onCreateTicket?: () => void;
  onOpenBotChat?: (botId: string, opts?: { focusTaskId?: string }) => void;
  onOpenSimulation?: () => void;
}) {
  const [statusFilter, setStatusFilter] = useState<BoardStatus>("all");
  const [routeFilter, setRouteFilter] = useState<string>("all");
  const [botFilter, setBotFilter] = useState<string>("all");
  const [domainFilter, setDomainFilter] = useState<TechDomain | "all">("all");
  const [domainOverrides, setDomainOverrides] = useState<Record<string, TechDomain[]>>(() =>
    loadBotDomainOverrides(),
  );
  const [fetchedTasks, setFetchedTasks] = useState<BotTask[]>([]);
  const [workloadOpen, setWorkloadOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<TicketBoardRow[]>([]);
  const [listLoading, setListLoading] = useState(false);
  const [listError, setListError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(initialTicketId ?? null);
  const [timeline, setTimeline] = useState<TicketTimelinePayload | null>(null);
  const [tlLoading, setTlLoading] = useState(false);
  const [tlError, setTlError] = useState<string | null>(null);

  const [note, setNote] = useState("");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [busyPhase, setBusyPhase] = useState<string | null>(null);
  const [gateMsg, setGateMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [dagOpen, setDagOpen] = useState(false);
  const [phaseOrders, setPhaseOrders] = useState<Record<string, string[]>>(() => loadPhaseOrders());
  const [draggingPhaseKey, setDraggingPhaseKey] = useState<string | null>(null);

  useEffect(() => {
    const onDomainsChanged = () => setDomainOverrides(loadBotDomainOverrides());
    window.addEventListener(BOT_DOMAINS_EVENT, onDomainsChanged);
    return () => window.removeEventListener(BOT_DOMAINS_EVENT, onDomainsChanged);
  }, []);

  const liveTasks = companyTasks ?? fetchedTasks;
  const botById = useMemo(() => new Map(bots.map((b) => [b.id, b])), [bots]);
  const filteredRows = useMemo(() => {
    if (domainFilter === "all") return rows;
    return rows.filter((r) => {
      const textDomains = detectDomainsFromText(`${r.title} ${r.route} ${r.currentPhase}`);
      if (textDomains.includes(domainFilter)) return true;
      const assignedBot = r.botId ? botById.get(r.botId) : undefined;
      return assignedBot ? detectBotDomains(assignedBot, domainOverrides).includes(domainFilter) : false;
    });
  }, [botById, domainFilter, domainOverrides, rows]);

  const orderedPhases = useMemo(() => {
    if (!timeline) return [];
    const savedOrder = phaseOrders[timeline.ticket.id];
    if (!savedOrder || savedOrder.length === 0) return timeline.phases;
    const rank = new Map(savedOrder.map((k, idx) => [k, idx]));
    return [...timeline.phases].sort((a, b) => (rank.get(a.key) ?? 999) - (rank.get(b.key) ?? 999));
  }, [phaseOrders, timeline]);

  const reorderPhases = useCallback(
    (fromKey: string, toKey: string) => {
      if (!timeline || fromKey === toKey) return;
      const keys = orderedPhases.map((p) => p.key);
      const fromIdx = keys.indexOf(fromKey);
      const toIdx = keys.indexOf(toKey);
      if (fromIdx < 0 || toIdx < 0) return;
      const nextKeys = [...keys];
      const [moved] = nextKeys.splice(fromIdx, 1);
      nextKeys.splice(toIdx, 0, moved);
      setPhaseOrders((prev) => {
        const next = { ...prev, [timeline.ticket.id]: nextKeys };
        savePhaseOrders(next);
        return next;
      });
    },
    [orderedPhases, timeline],
  );

  useEffect(() => {
    if (initialTicketId) {
      setSelectedId(initialTicketId);
    }
  }, [initialTicketId]);

  const loadBoard = useCallback(
    async (signal?: AbortSignal) => {
      if (!orgId) {
        setRows([]);
        return;
      }
      setListLoading(true);
      setListError(null);
      try {
        const boardPromise = fetchTicketBoard(orgId, {
          status: statusFilter,
          route: routeFilter,
          botId: botFilter,
          q: query,
          signal,
        });
        const tasksPromise = companyTasks ? null : fetchCompanyTasks(true).catch(() => null);
        const [data, live] = await Promise.all([boardPromise, tasksPromise]);
        if (live) setFetchedTasks(live);
        setRows(data);
        setSelectedId((prev) =>
          prev && data.some((r) => r.id === prev) ? prev : (data[0]?.id ?? null),
        );
      } catch (err) {
        if ((err as Error)?.name === "AbortError") return;
        setListError(err instanceof Error ? err.message : t(msgs.loadErr));
      } finally {
        setListLoading(false);
      }
    },
    [botFilter, companyTasks, orgId, query, routeFilter, statusFilter],
  );

  const loadTimeline = useCallback(async (ticketId: string, signal?: AbortSignal) => {
    setTlLoading(true);
    setTlError(null);
    try {
      const data = await fetchTicketTimeline(ticketId, signal);
      setTimeline(data);
    } catch (err) {
      if ((err as Error)?.name === "AbortError") return;
      setTlError(err instanceof Error ? err.message : t(msgs.timelineErr));
      setTimeline(null);
    } finally {
      setTlLoading(false);
    }
  }, []);

  // Reset cleanly on org switch to prevent cross-org stale data
  useEffect(() => {
    setRows([]);
    setSelectedId(null);
    setTimeline(null);
    setGateMsg(null);
    setNote("");
  }, [orgId]);

  useEffect(() => {
    if (!orgId) return undefined;
    const ctrl = new AbortController();
    void loadBoard(ctrl.signal);
    const iv = setInterval(() => void loadBoard(), 15_000);
    return () => {
      ctrl.abort();
      clearInterval(iv);
    };
  }, [orgId, loadBoard]);

  useEffect(() => {
    if (!selectedId) {
      setTimeline(null);
      return undefined;
    }
    const ctrl = new AbortController();
    void loadTimeline(selectedId, ctrl.signal);
    return () => ctrl.abort();
  }, [selectedId, loadTimeline]);

  const handleDecision = async (action: "approve" | "request_changes" | "escalate") => {
    if (!selectedId || !timeline?.pendingGate) return;
    if ((action === "request_changes" || action === "escalate") && !note.trim()) {
      setGateMsg({ kind: "err", text: t(msgs.gateNoteReq) });
      return;
    }
    setBusyAction(action);
    setGateMsg(null);
    try {
      const res = await decideTicketGate(selectedId, {
        phase: timeline.pendingGate.phase,
        action,
        note: note.trim() || undefined,
      });
      setNote("");
      setGateMsg({ kind: "ok", text: t(msgs.gateDone, { action: res.action, actor: res.decidedBy }) });
      await Promise.all([loadTimeline(selectedId), loadBoard()]);
    } catch (err) {
      setGateMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusyAction(null);
    }
  };

  if (!orgId) {
    return (
      <div className="bbgo-card flex h-full items-center justify-center p-8 text-sm bbgo-muted">
        {t(msgs.noOrg)}
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-3" data-testid="ticket-board">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-base font-semibold bbgo-text">{t(msgs.title)}</h1>
          <p className="text-xs bbgo-muted">{t(msgs.subtitle)}</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="bbgo-chip"
            onClick={() => setWorkloadOpen(true)}
            data-testid="board-workload-btn"
          >
            {t(msgs.workloadBtn)}
          </button>
          {onOpenSimulation && (
            <button
              type="button"
              className="bbgo-chip"
              onClick={onOpenSimulation}
              data-testid="board-simulation-btn"
            >
              {t(msgs.simBtn)}
            </button>
          )}
          <button
            className="bbgo-chip"
            onClick={() => {
              void loadBoard();
              if (selectedId) void loadTimeline(selectedId);
            }}
            data-testid="board-refresh-btn"
          >
            {t(msgs.refresh)}
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {FILTER_OPTIONS.map((opt) => (
          <button
            key={opt.key}
            onClick={() => setStatusFilter(opt.key)}
            className={`bbgo-chip ${statusFilter === opt.key ? "is-active" : ""}`}
            data-testid={`board-filter-${opt.key}`}
          >
            {t(msgs[opt.label])}
          </button>
        ))}
        <select
          value={routeFilter}
          onChange={(e) => setRouteFilter(e.target.value)}
          className="bbgo-chip bbgo-select"
          data-testid="board-route-filter"
          aria-label={t(msgs.routeAll)}
        >
          <option value="all">{t(msgs.routeAll)}</option>
          {(["fullflow", "quickfix", "discovery"] as const).map((r) => (
            <option key={r} value={r}>{r}</option>
          ))}
        </select>
        {bots.length > 0 && (
          <select
            value={botFilter}
            onChange={(e) => setBotFilter(e.target.value)}
            className="bbgo-chip bbgo-select"
            data-testid="board-bot-filter"
            aria-label={t(msgs.botAll)}
          >
            <option value="all">{t(msgs.botAll)}</option>
            {bots.map((b) => (
              <option key={b.id} value={b.id}>{b.name}</option>
            ))}
          </select>
        )}
        <select
          value={domainFilter}
          onChange={(e) => setDomainFilter(e.target.value as TechDomain | "all")}
          className="bbgo-chip bbgo-select"
          data-testid="board-domain-filter"
          aria-label={t(msgs.domainAll)}
        >
          <option value="all">{t(msgs.domainAll)}</option>
          {DOMAIN_CATALOG.map((d) => (
            <option key={d.id} value={d.id}>{d.label}</option>
          ))}
        </select>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t(msgs.searchPh)}
          className="ml-auto min-w-[200px] rounded-lg border border-white/10 bg-white/5 px-3 py-1.5 text-xs bbgo-text placeholder:text-slate-400 focus:border-cyan-400/60 focus:outline-none"
          data-testid="board-search"
        />
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 lg:grid-cols-[minmax(320px,400px)_1fr]">
        {/* Left: Ticket list */}
        <section className="bbgo-card flex min-h-0 flex-col overflow-hidden" aria-label={t(msgs.title)}>
          {listLoading && rows.length === 0 ? (
            <div className="flex flex-col gap-2 p-4" aria-busy="true">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-16 animate-pulse rounded-lg bg-white/5" />
              ))}
            </div>
          ) : listError ? (
            <div className="flex flex-col items-start gap-3 p-5 text-sm">
              <p className="text-rose-300" role="alert">{listError}</p>
              <button className="bbgo-chip" onClick={() => void loadBoard()}>{t(msgs.retry)}</button>
            </div>
          ) : filteredRows.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-3 p-8 text-center">
              <p className="text-sm bbgo-muted">{t(msgs.emptyList)}</p>
              {onCreateTicket && (
                <button className="bbgo-chip is-active" onClick={onCreateTicket}>
                  {t(msgs.createCta)}
                </button>
              )}
            </div>
          ) : (
            <ul className="min-h-0 flex-1 divide-y divide-white/5 overflow-y-auto">
              {filteredRows.map((r) => {
                const active = r.id === selectedId;
                const rowFindings = Math.max(
                  r.findingsCount ?? 0,
                  findings.filter((f) => f.ticketId === r.id).length,
                );
                return (
                  <li key={r.id}>
                    <button
                      onClick={() => {
                        setSelectedId(r.id);
                        setGateMsg(null);
                        setNote("");
                      }}
                      className={`flex w-full flex-col gap-1 px-4 py-3 text-left transition-colors ${
                        active ? "bg-cyan-500/10" : "hover:bg-white/5"
                      }`}
                      data-testid={`ticket-row-${r.id}`}
                    >
                      <div className="flex items-center gap-2">
                        <span className={`h-2 w-2 shrink-0 rounded-full ${statusDotClass(r.boardStatus)}`} />
                        <span className="font-mono text-xs bbgo-muted tabular-nums">{r.id}</span>
                        <span className="ml-auto text-[11px] bbgo-muted tabular-nums">
                          {fmtTime(r.updatedAtMs)}
                        </span>
                      </div>
                      <p className="truncate text-sm font-medium bbgo-text">{r.title}</p>
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] bbgo-muted tabular-nums">
                        <span>{r.route}</span>
                        <span aria-hidden>·</span>
                        <span>{r.currentPhase}</span>
                        {(r.botName || r.botId) && (
                          <>
                            <span aria-hidden>·</span>
                            <span className="text-cyan-200">{r.botName || r.botId}</span>
                          </>
                        )}
                        {r.pendingGatesCount > 0 && (
                          <>
                            <span aria-hidden>·</span>
                            <span className="text-amber-300" data-testid={`ticket-gate-count-${r.id}`}>
                              {t(msgs.gateWaitingCount, { n: r.pendingGatesCount })}
                            </span>
                          </>
                        )}
                        {rowFindings > 0 && (
                          <>
                            <span aria-hidden>·</span>
                            <span className="text-rose-300" data-testid={`ticket-finding-count-${r.id}`}>
                              {t(msgs.findingsCount, { n: rowFindings })}
                            </span>
                          </>
                        )}
                        {r.raiStatus === "ok" && <span className="text-emerald-300">{t(msgs.raiOk)}</span>}
                        {r.raiStatus === "fallback" && <span className="text-amber-300">{t(msgs.raiFallback)}</span>}
                        {r.raiStatus === "escalated" && <span className="text-rose-300">{t(msgs.raiEscalated)}</span>}
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Right: Vertical Timeline & Gate Approvals */}
        <section className="bbgo-card flex min-h-0 flex-col gap-4 overflow-y-auto p-5">
          {!selectedId ? (
            <div className="flex h-full items-center justify-center text-sm bbgo-muted">
              {t(msgs.selectHint)}
            </div>
          ) : tlLoading && !timeline ? (
            <div className="flex flex-col gap-3" aria-busy="true">
              <div className="h-6 w-1/2 animate-pulse rounded bg-white/5" />
              <div className="h-24 animate-pulse rounded-lg bg-white/5" />
              <div className="h-40 animate-pulse rounded-lg bg-white/5" />
            </div>
          ) : tlError ? (
            <div className="flex flex-col items-start gap-3 text-sm">
              <p className="text-rose-300" role="alert">{tlError}</p>
              <button className="bbgo-chip" onClick={() => void loadTimeline(selectedId)}>
                {t(msgs.retry)}
              </button>
            </div>
          ) : timeline ? (
            <>
              <header className="flex flex-wrap items-start justify-between gap-2 border-b border-white/10 pb-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 text-xs bbgo-muted">
                    <span className="font-mono tabular-nums">{timeline.ticket.id}</span>
                    <span>·</span>
                    <span>{timeline.ticket.route}</span>
                    <span>·</span>
                    <span>{timeline.ticket.status}</span>
                    {(timeline.ticket.botName || timeline.ticket.bot_id) && (
                      <>
                        <span>·</span>
                        <span className="text-cyan-200">{timeline.ticket.botName || timeline.ticket.bot_id}</span>
                      </>
                    )}
                    {timeline.ticket.repos.length > 0 && (
                      <>
                        <span>·</span>
                        <span>{timeline.ticket.repos.join(", ")}</span>
                      </>
                    )}
                  </div>
                  <h2 className="mt-1 text-lg font-semibold bbgo-text">{timeline.ticket.title}</h2>
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  {(() => {
                    const phaseProgress = computePhaseProgress(orderedPhases);
                    return phaseProgress ? (
                      <TaskProgressBar
                        completed={phaseProgress.completed}
                        total={phaseProgress.total}
                        percent={phaseProgress.percent}
                        hasFailure={phaseProgress.hasFailure}
                        testId="ticket-header-progress"
                      />
                    ) : null;
                  })()}
                  {timeline.ticket.bot_id && onOpenBotChat && (
                    <button
                      type="button"
                      onClick={() => onOpenBotChat(timeline.ticket.bot_id!)}
                      className="bbgo-task-mini-btn is-accent"
                      data-testid="ticket-open-bot-chat"
                    >
                      {t(msgs.openBotChat)}
                    </button>
                  )}
                  <span className="text-xs bbgo-muted">{timeline.ticket.created_by}</span>
                </div>
              </header>

              {findings.filter((f) => f.ticketId === timeline.ticket.id).map((f, idx) => (
                <div key={idx} className="rounded-lg border border-rose-400/35 bg-rose-500/10 px-3 py-2 text-xs text-rose-200" role="alert">
                  {f.message}
                </div>
              ))}

              {/* Pending Gate Approval Card */}
              {timeline.pendingGate && (
                <div
                  className="rounded-xl border border-amber-400/35 bg-amber-500/10 p-4"
                  data-testid="pending-gate-card"
                >
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-semibold text-amber-200">{t(msgs.gateHeading)}</p>
                    <span className="font-mono text-xs text-amber-200/80 tabular-nums">
                      {timeline.pendingGate.phase}
                    </span>
                  </div>
                  <p className="mt-1 text-xs bbgo-text">{timeline.pendingGate.title}</p>
                  <textarea
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder={t(msgs.gateNotePh)}
                    rows={2}
                    className="mt-3 w-full rounded-lg border border-white/15 bg-black/25 px-3 py-2 text-xs bbgo-text placeholder:text-slate-400 focus:border-amber-300/60 focus:outline-none"
                    data-testid="gate-note-input"
                  />
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <button
                      disabled={busyAction !== null}
                      onClick={() => void handleDecision("approve")}
                      className="rounded-lg border border-emerald-400/50 bg-emerald-500/20 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/30 disabled:opacity-50"
                      data-testid="gate-approve-btn"
                    >
                      {t(msgs.gateApprove)}
                    </button>
                    <button
                      disabled={busyAction !== null}
                      onClick={() => void handleDecision("request_changes")}
                      className="rounded-lg border border-amber-400/50 bg-amber-500/20 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-500/30 disabled:opacity-50"
                      data-testid="gate-changes-btn"
                    >
                      {t(msgs.gateChanges)}
                    </button>
                    <button
                      disabled={busyAction !== null}
                      onClick={() => void handleDecision("escalate")}
                      className="rounded-lg border border-rose-400/50 bg-rose-500/20 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/30 disabled:opacity-50"
                      data-testid="gate-escalate-btn"
                    >
                      {t(msgs.gateEscalate)}
                    </button>
                  </div>
                </div>
              )}

              {gateMsg && (
                <p
                  role={gateMsg.kind === "err" ? "alert" : "status"}
                  className={`text-xs ${gateMsg.kind === "err" ? "text-rose-300" : "text-emerald-300"}`}
                  data-testid="gate-feedback"
                >
                  {gateMsg.text}
                </p>
              )}

              {/* DAG Phase Progress */}
              <div>
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider bbgo-muted">
                      {t(msgs.phasesTitle)}
                    </h3>
                    <span className="text-[11px] bbgo-muted">{t(msgs.phaseDragHint)}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    {phaseOrders[timeline.ticket.id] && (
                      <button
                        type="button"
                        onClick={() => {
                          setPhaseOrders((prev) => {
                            const next = { ...prev };
                            delete next[timeline.ticket.id];
                            savePhaseOrders(next);
                            return next;
                          });
                        }}
                        className="bbgo-task-mini-btn"
                        data-testid="board-phase-reset-btn"
                      >
                        {t(msgs.phaseResetOrder)}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setDagOpen(true)}
                      className="bbgo-task-mini-btn is-accent"
                      data-testid="board-dag-graph-btn"
                    >
                      {t(msgs.dagGraphBtn)}
                    </button>
                  </div>
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
                  {orderedPhases.map((ph, idx) => {
                    const phaseBot = ph.botId || timeline.ticket.bot_id || null;
                    const phaseBotLabel = ph.botName || ph.botId || timeline.ticket.botName || timeline.ticket.bot_id;
                    const isFailed = ph.status === "failed";
                    const isQueued = Boolean(ph.taskId && ["ready", "pending", "waiting", "blocked"].includes(ph.status));
                    const isBusy = busyPhase === ph.key;
                    const isDragging = draggingPhaseKey === ph.key;
                    return (
                      <div
                        key={ph.key}
                        draggable
                        onDragStart={() => setDraggingPhaseKey(ph.key)}
                        onDragOver={(e) => {
                          e.preventDefault();
                        }}
                        onDrop={(e) => {
                          e.preventDefault();
                          if (draggingPhaseKey) reorderPhases(draggingPhaseKey, ph.key);
                          setDraggingPhaseKey(null);
                        }}
                        onDragEnd={() => setDraggingPhaseKey(null)}
                        className={`flex cursor-grab flex-col justify-between gap-2 rounded-lg border px-3 py-2 text-xs transition-colors ${
                          isDragging
                            ? "border-cyan-400/70 bg-cyan-500/15 opacity-75"
                            : "border-white/10 bg-white/[0.03]"
                        }`}
                        data-testid={`board-phase-${ph.key}`}
                      >
                        <div>
                          <div className="flex items-center gap-1.5">
                            <span className={`h-1.5 w-1.5 rounded-full ${statusDotClass(ph.status)}`} />
                            <span className="font-mono font-semibold bbgo-text">{ph.key}</span>
                            {phaseBotLabel && (
                              <span className="ml-auto truncate text-[10.5px] text-cyan-200/80">{phaseBotLabel}</span>
                            )}
                            {idx > 0 && (
                              <button
                                type="button"
                                onClick={() => reorderPhases(ph.key, orderedPhases[idx - 1].key)}
                                className="px-0.5 text-[10px] bbgo-muted hover:text-white"
                                aria-label={t(msgs.phaseMoveLeft)}
                                data-testid={`phase-move-left-${ph.key}`}
                              >
                                {"←"}
                              </button>
                            )}
                          </div>
                          <p className="mt-1 truncate text-[11px] bbgo-muted" title={ph.result || ph.title}>
                            {ph.status}
                            {ph.raiTouchpoint ? ` · ${ph.raiTouchpoint}` : ""}
                          </p>
                          {ph.result && (
                            <p className="mt-0.5 truncate text-[10.5px] text-slate-300" title={ph.result}>
                              {ph.result}
                            </p>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-1">
                          {isFailed && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void (async () => {
                                if (!selectedId) return;
                                setBusyPhase(ph.key);
                                setGateMsg(null);
                                try {
                                  if (ph.taskId) {
                                    await retryTask(ph.taskId, phaseBot || undefined);
                                  } else {
                                    await retryTicket(selectedId);
                                  }
                                  await Promise.all([loadTimeline(selectedId), loadBoard()]);
                                } catch (err) {
                                  setGateMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
                                } finally {
                                  setBusyPhase(null);
                                }
                              })()}
                              className="bbgo-task-mini-btn is-danger"
                              data-testid={`phase-retry-${ph.key}`}
                            >
                              {t(msgs.phaseRetry)}
                            </button>
                          )}
                          {isQueued && ph.taskId && (
                            <>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void (async () => {
                                  if (!selectedId || !ph.taskId) return;
                                  setBusyPhase(ph.key);
                                  setGateMsg(null);
                                  try {
                                    await forceDispatchTask(ph.taskId, phaseBot || undefined);
                                    await Promise.all([loadTimeline(selectedId), loadBoard()]);
                                  } catch (err) {
                                    setGateMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
                                  } finally {
                                    setBusyPhase(null);
                                  }
                                })()}
                                className="bbgo-task-mini-btn is-accent"
                                data-testid={`phase-dispatch-${ph.key}`}
                              >
                                {t(msgs.phaseDispatch)}
                              </button>
                              {(() => {
                                const smartRec =
                                  bots.length > 0
                                    ? pickBestBotForTask(
                                        {
                                          taskId: ph.taskId,
                                          title: `${timeline.ticket.title} ${ph.title || ph.key}`,
                                          spec: timeline.ticket.title,
                                          botId: phaseBot ?? undefined,
                                        },
                                        bots,
                                        liveTasks,
                                      )
                                    : null;
                                if (!smartRec) return null;
                                return (
                                  <button
                                    type="button"
                                    disabled={isBusy}
                                    onClick={() => void (async () => {
                                      if (!selectedId || !ph.taskId) return;
                                      setBusyPhase(ph.key);
                                      setGateMsg(null);
                                      try {
                                        await forceDispatchTask(ph.taskId, smartRec.bot.id);
                                        await Promise.all([loadTimeline(selectedId), loadBoard()]);
                                      } catch (err) {
                                        setGateMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
                                      } finally {
                                        setBusyPhase(null);
                                      }
                                    })()}
                                    className="bbgo-task-mini-btn is-accent"
                                    data-testid={`phase-smart-assign-${ph.key}`}
                                  >
                                    {`⚡ ${t(msgs.smartAssignPhase, {
                                      name: smartRec.bot.name,
                                      score: smartRec.compositeScore,
                                    })}`}
                                  </button>
                                );
                              })()}
                            </>
                          )}
                          {phaseBot && onOpenBotChat && (
                            <button
                              type="button"
                              onClick={() => onOpenBotChat(phaseBot, ph.taskId ? { focusTaskId: ph.taskId } : undefined)}
                              className="bbgo-task-mini-btn ml-auto"
                              data-testid={`phase-open-bot-${ph.key}`}
                            >
                              {t(msgs.openBotChat)}
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Vertical Timeline */}
              <div>
                <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider bbgo-muted">
                  {t(msgs.timelineTitle)}
                </h3>
                {timeline.timeline.length === 0 ? (
                  <p className="text-xs bbgo-muted">{t(msgs.timelineEmpty)}</p>
                ) : (
                  <ol className="relative flex flex-col gap-3 border-l border-white/10 pl-4">
                    {timeline.timeline.map((ev) => (
                      <li key={ev.id} className="relative">
                        <span
                          className={`absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full ring-4 ring-[#0b1220] ${statusDotClass(ev.status)}`}
                        />
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                          <span className="text-sm font-medium bbgo-text">{ev.title}</span>
                          <span className="font-mono text-[11px] bbgo-muted tabular-nums">
                            {fmtTime(ev.tsMs)}
                          </span>
                        </div>
                        {ev.detail && <p className="mt-0.5 text-xs bbgo-muted">{ev.detail}</p>}
                        {ev.actor && (
                          <p className="mt-0.5 text-[11px] text-slate-400">{ev.actor}</p>
                        )}
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            </>
          ) : null}
        </section>
      </div>

      <DagNodeGraphModal
        open={dagOpen}
        onClose={() => setDagOpen(false)}
        timeline={timeline}
        orderedPhases={orderedPhases}
        ticketId={timeline?.ticket.id}
        onOpenBotChat={onOpenBotChat}
      />

      <BotWorkloadPanel
        open={workloadOpen}
        onClose={() => setWorkloadOpen(false)}
        bots={bots}
        companyTasks={liveTasks}
      />
    </div>
  );
}
