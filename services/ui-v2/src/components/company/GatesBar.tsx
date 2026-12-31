import { useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { PendingGate } from "@/lib/companyTypes";
import type { WatchFinding } from "@/lib/session";
import {
  GATE_PRIORITY_FILTERS,
  countGatesByPriority,
  filterGatesByPriority,
  gatePriorityMsgs,
  getGatePriority,
  getGatePriorityFilterLabel,
  getGatePriorityLabel,
  type GatePriorityFilter,
} from "@/lib/gatePriority";

/**
 * Hàng "CẦN BẠN" — tất cả gate chờ duyệt của mọi bot gom 1 chỗ (B chốt
 * 2026-12-22: duyệt là việc owner làm nhiều nhất, không phải đi từng bot).
 * Mỗi option của gate = 1 nút duyệt tại chỗ (orchestration.gateResolve qua
 * api; coordinator chat bot → relay bằng agent.send). Kèm watchdog findings // naming-ignore: tên field/key của orca
 * (vi phạm invariant harness). Ẩn hẳn khi cả hai rỗng.
 */
const msgs = defineMessages({
  title: { id: "shell.gates.title", defaultMessage: "Cần bạn", description: "Hàng gate chờ duyệt" },
  unassignedTitle: { id: "shell.gates.unassigned", defaultMessage: "Cần bạn — gate chưa gán bot", description: "Fallback bar cho gate chưa gán bot (tk_9dee3b2bac)" },
  noBot: { id: "shell.gates.no-bot", defaultMessage: "bot không xác định", description: "Gate không ghép được bot" },
  optionsLabel: { id: "shell.gates.options", defaultMessage: "{n} lựa chọn", description: "Số options của gate" },
  approve: { id: "shell.gates.approve", defaultMessage: "Duyệt", description: "Nút duyệt gate không options" },
  sent: { id: "shell.gates.sent", defaultMessage: "✓ đã gửi duyệt", description: "Gate đã gửi lệnh duyệt" },
  relayedPending: { id: "shell.gates.relayed-pending", defaultMessage: "⏳ đã chuyển coordinator — chờ đóng", description: "Gate đã relay qua chat cho coordinator, đang chờ đóng" },
  retryRelay: { id: "shell.gates.retry-relay", defaultMessage: "Gửi lại", description: "Nút gửi lại gate relay khi quá lâu chưa đóng" },
  notePh: { id: "shell.gates.note-ph", defaultMessage: "Ghi chú lý do (tuỳ chọn)…", description: "Placeholder ghi chú tuỳ chọn khi từ chối gate" },
  noteSend: { id: "shell.gates.note-send", defaultMessage: "Gửi", description: "Nút gửi quyết định gate kèm ghi chú" },
  noteSkip: { id: "shell.gates.note-skip", defaultMessage: "Bỏ qua ghi chú", description: "Nút gửi quyết định gate không cần ghi chú" },
  noteCancel: { id: "shell.gates.note-cancel", defaultMessage: "Huỷ", description: "Nút huỷ nhập ghi chú" },
  tagPhase: { id: "shell.gates.tag-phase", defaultMessage: "Phase", description: "Tag gate cấp phase ticket" },
  tagTask: { id: "shell.gates.tag-task", defaultMessage: "Task", description: "Tag gate cấp task runtime" },
  openTicket: { id: "shell.gates.open-ticket", defaultMessage: "Mở ticket {id}", description: "Mở ticket liên quan trên Ticket Board" },
  forwardBa: { id: "shell.gates.forward-ba", defaultMessage: "Hỏi BA", description: "Nút chuyển gate sang phòng chat BA để cùng thảo luận" },
  finding: { id: "shell.gates.finding", defaultMessage: "⚠ {message}", description: "Watchdog finding hiển thị trong Cần bạn" },
});

function needsOptionalNote(opt: string): boolean {
  return /reject|change|escalat|deny|block/i.test(opt);
}

export type GateDeliveryState = {
  mode: string;
  sentAt: number;
  resolution: string;
};

export function GatesBar({ gates, sentIds, gateDeliveries, findings, onSelectBot, onSelectTicket, onResolve, onForwardToBa, unassigned }: {
  gates: PendingGate[];
  sentIds: Set<string>;
  gateDeliveries?: Record<string, GateDeliveryState>;
  findings?: WatchFinding[];
  onSelectBot: (id: string) => void;
  onSelectTicket?: (ticketId: string) => void;
  onResolve: (gate: PendingGate, resolution: string, note?: string) => Promise<void>;
  onForwardToBa?: (gate: PendingGate) => void;
  /** (tk_9dee3b2bac) true = bar fallback cho gate chưa gán bot (gates per-bot nằm trong SessionPanel) */
  unassigned?: boolean;
}) {
  const [error, setError] = useState<string | null>(null);
  const [pendingNote, setPendingNote] = useState<{ gate: PendingGate; resolution: string } | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [priorityFilter, setPriorityFilter] = useState<GatePriorityFilter>("all");
  const [nowMs, setNowMs] = useState(() => Date.now());
  const hasWaitingRelay = gates.some((g) => {
    const d = gateDeliveries?.[g.gateId];
    return sentIds.has(g.gateId) && d?.mode === "relayed" && nowMs - d.sentAt <= 15_000;
  });

  useEffect(() => {
    if (!hasWaitingRelay) return undefined;
    const iv = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(iv);
  }, [hasWaitingRelay]);

  if (gates.length === 0 && (findings?.length ?? 0) === 0) return null;

  const priorityCounts = countGatesByPriority(gates, nowMs);
  const visibleGates = filterGatesByPriority(gates, priorityFilter, nowMs);

  const click = async (g: PendingGate, resolution: string, note?: string) => {
    setError(null);
    setPendingNote(null);
    setNoteDraft("");
    try {
      await onResolve(g, resolution, note);
      setNowMs(Date.now());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <div className="bbgo-gates-bar" data-testid="gates-bar" role="list">
      <span className="bbgo-gates-title" data-testid="gates-count">
        {t(unassigned ? msgs.unassignedTitle : msgs.title)} ({gates.length})
      </span>
      {gates.length > 0 && (
        <div
          className="bbgo-priority-filter"
          role="group"
          aria-label={t(gatePriorityMsgs.filterAriaLabel)}
          data-testid="gates-bar-priority-filter"
        >
          {GATE_PRIORITY_FILTERS.map((level) => {
            const count = level === "all" ? gates.length : priorityCounts[level];
            const isActive = priorityFilter === level;
            return (
              <button
                key={level}
                type="button"
                aria-pressed={isActive}
                onClick={() => setPriorityFilter(level)}
                className={`bbgo-priority-btn is-${level} ${isActive ? "is-active" : ""}`}
                data-testid={`gates-bar-filter-${level}`}
              >
                <span>{getGatePriorityFilterLabel(level)}</span>
                <span className="font-mono tabular-nums opacity-80">{count}</span>
              </button>
            );
          })}
        </div>
      )}
      {gates.length > 0 && visibleGates.length === 0 && (
        <span className="text-xs bbgo-muted" data-testid="gates-bar-priority-empty">
          {t(gatePriorityMsgs.filterEmpty)}
        </span>
      )}
      {visibleGates.map((g) => {
        const delivery = gateDeliveries?.[g.gateId];
        const isRelayed = delivery?.mode === "relayed";
        const canRetryRelay = Boolean(isRelayed && nowMs - delivery.sentAt > 15_000);
        const isSent = sentIds.has(g.gateId);
        const priority = getGatePriority(g, nowMs);
        return (
          <span key={g.gateId} role="listitem" className="bbgo-gates-item"
                title={g.question}>
            <span className={`bbgo-priority-meta is-${priority}`} data-testid={`gates-bar-priority-${g.gateId}`}>
              {getGatePriorityLabel(priority)}
            </span>
            <span className="bbgo-gates-tag">
              {g.ticketId || g.phase ? t(msgs.tagPhase) : t(msgs.tagTask)}
            </span>
            {g.ticketId && onSelectTicket && (
              <button
                type="button"
                className="bbgo-task-mini-btn font-mono tabular-nums"
                onClick={() => onSelectTicket(g.ticketId!)}
                title={t(msgs.openTicket, { id: g.ticketId })}
                data-testid={`gate-ticket-${g.gateId}`}
              >
                {g.ticketId}
              </button>
            )}
            <button className="bbgo-gates-bot" onClick={() => { if (g.botId) onSelectBot(g.botId); }}>
              {g.botName ?? t(msgs.noBot)}
            </button>
            <span className="bbgo-gates-question">
              {g.question.length > 80 ? `${g.question.slice(0, 80)}…` : g.question}
            </span>
            {isSent ? (
              <>
                <span className={`bbgo-gates-opt ${isRelayed ? "is-relayed" : ""}`}>
                  {isRelayed ? t(msgs.relayedPending) : t(msgs.sent)}
                </span>
                {canRetryRelay && delivery && (
                  <button className="bbgo-gates-btn" onClick={() => void click(g, delivery.resolution)}>
                    {t(msgs.retryRelay)}
                  </button>
                )}
              </>
            ) : g.options.length > 0 ? (
              <>
                {g.options.slice(0, 4).map((opt) => (
                  <button
                    key={opt}
                    className="bbgo-gates-btn"
                    data-testid={`gate-btn-${g.gateId}`}
                    onClick={() => {
                      if (needsOptionalNote(opt)) {
                        setPendingNote({ gate: g, resolution: opt });
                        setNoteDraft("");
                      } else {
                        void click(g, opt);
                      }
                    }}
                  >
                    {opt}
                  </button>
                ))}
              </>
            ) : (
              <button className="bbgo-gates-btn" data-testid={`gate-btn-${g.gateId}`}
                      onClick={() => void click(g, "approve")}>
                {t(msgs.approve)}
              </button>
            )}
            {onForwardToBa && (
              <button
                type="button"
                className="bbgo-task-mini-btn whitespace-nowrap shrink-0"
                data-testid={`gate-forward-ba-${g.gateId}`}
                onClick={() => onForwardToBa(g)}
              >
                {t(msgs.forwardBa)}
              </button>
            )}
          </span>
        );
      })}
      {pendingNote && (
        <form
          className="bbgo-gates-note-row flex w-full flex-wrap items-center gap-2 pt-1"
          data-testid="gates-note-form"
          onSubmit={(e) => {
            e.preventDefault();
            void click(pendingNote.gate, pendingNote.resolution, noteDraft.trim() || undefined);
          }}
        >
          <span className="text-[11px] font-semibold text-rose-200">
            {pendingNote.gate.botName ?? pendingNote.gate.gateId} · {pendingNote.resolution}:
          </span>
          <input
            value={noteDraft}
            onChange={(e) => setNoteDraft(e.target.value)}
            placeholder={t(msgs.notePh)}
            className="min-w-[180px] flex-1 rounded-full border border-rose-300/40 bg-black/35 px-3 py-1 text-xs bbgo-text outline-none focus:border-rose-300"
            autoFocus
          />
          <button type="submit" className="bbgo-gates-btn">
            {t(msgs.noteSend)}
          </button>
          <button
            type="button"
            onClick={() => void click(pendingNote.gate, pendingNote.resolution)}
            className="bbgo-task-mini-btn"
          >
            {t(msgs.noteSkip)}
          </button>
          <button
            type="button"
            onClick={() => {
              setPendingNote(null);
              setNoteDraft("");
            }}
            className="bbgo-task-mini-btn"
          >
            {t(msgs.noteCancel)}
          </button>
        </form>
      )}
      {(findings ?? []).map((f, i) => (
        <span key={`${f.kind}-${f.ticketId ?? f.repo ?? i}`} role="listitem"
              className="bbgo-gates-item bbgo-gates-finding">
          {f.ticketId && onSelectTicket ? (
            <button
              type="button"
              className="bbgo-task-mini-btn mr-1.5 font-mono tabular-nums"
              onClick={() => onSelectTicket(f.ticketId!)}
              title={t(msgs.openTicket, { id: f.ticketId })}
              data-testid={`finding-ticket-${f.ticketId}`}
            >
              {f.ticketId}
            </button>
          ) : null}
          {t(msgs.finding, { message: f.message })}
        </span>
      ))}
      {error && <span className="bbgo-gates-error" role="alert">{error}</span>}
    </div>
  );
}
