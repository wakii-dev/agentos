import { useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { PendingGate } from "@/lib/companyTypes";
import type { WatchFinding } from "@/lib/session";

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
  tagPhase: { id: "shell.gates.tag-phase", defaultMessage: "Phase", description: "Tag gate cấp phase ticket" },
  tagTask: { id: "shell.gates.tag-task", defaultMessage: "Task", description: "Tag gate cấp task runtime" },
  finding: { id: "shell.gates.finding", defaultMessage: "⚠ {message}", description: "Watchdog finding hiển thị trong Cần bạn" },
});

export type GateDeliveryState = {
  mode: string;
  sentAt: number;
  resolution: string;
};

export function GatesBar({ gates, sentIds, gateDeliveries, findings, onSelectBot, onResolve, unassigned }: {
  gates: PendingGate[];
  sentIds: Set<string>;
  gateDeliveries?: Record<string, GateDeliveryState>;
  findings?: WatchFinding[];
  onSelectBot: (id: string) => void;
  onResolve: (gate: PendingGate, resolution: string) => Promise<void>;
  /** (tk_9dee3b2bac) true = bar fallback cho gate chưa gán bot (gates per-bot nằm trong SessionPanel) */
  unassigned?: boolean;
}) {
  const [error, setError] = useState<string | null>(null);
  if (gates.length === 0 && (findings?.length ?? 0) === 0) return null;
  const click = async (g: PendingGate, resolution: string) => {
    setError(null);
    try {
      await onResolve(g, resolution);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <div className="bbgo-gates-bar" data-testid="gates-bar" role="list">
      <span className="bbgo-gates-title" data-testid="gates-count">
        {t(unassigned ? msgs.unassignedTitle : msgs.title)} ({gates.length})
      </span>
      {gates.map((g) => {
        const delivery = gateDeliveries?.[g.gateId];
        const isRelayed = delivery?.mode === "relayed";
        const canRetryRelay = Boolean(isRelayed && Date.now() - delivery.sentAt > 15_000);
        const isSent = sentIds.has(g.gateId);
        return (
          <span key={g.gateId} role="listitem" className="bbgo-gates-item"
                title={g.question}>
            <span className="bbgo-gates-tag">
              {g.ticketId || g.phase ? t(msgs.tagPhase) : t(msgs.tagTask)}
            </span>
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
                  <button key={opt} className="bbgo-gates-btn" data-testid={`gate-btn-${g.gateId}`}
                          onClick={() => void click(g, opt)}>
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
          </span>
        );
      })}
      {(findings ?? []).map((f, i) => (
        <span key={`${f.kind}-${f.ticketId ?? f.repo ?? i}`} role="listitem"
              className="bbgo-gates-item bbgo-gates-finding">
          {t(msgs.finding, { message: f.message })}
        </span>
      ))}
      {error && <span className="bbgo-gates-error" role="alert">{error}</span>}
    </div>
  );
}
