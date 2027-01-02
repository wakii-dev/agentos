/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState } from "react";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import type { BotBubble } from "@/lib/companyTypes";
import {
  resolveWatchdogFinding,
  triggerSelfHeal,
  type WatchFinding,
} from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.heal.title", defaultMessage: "Autonomous Self-Healing Agent Watchdog", description: "Title" },
  subtitle: { id: "shell.heal.subtitle", defaultMessage: "Kiểm tra bot bị chặn hoặc lỗi, tự động giao chạy lại task thật qua Orca hoặc xử lý cảnh báo Watchdog.", description: "Subtitle" },
  empty: { id: "shell.heal.empty", defaultMessage: "Tuyệt vời! Không có bot nào bị kẹt hoặc cảnh báo watchdog cần xử lý.", description: "Empty" },
  healBtn: { id: "shell.heal.btn", defaultMessage: "Phục hồi & Chạy lại", description: "Button" },
  healing: { id: "shell.heal.healing", defaultMessage: "Đang phục hồi…", description: "State" },
  close: { id: "shell.heal.close", defaultMessage: "Đóng", description: "Button" },
  resolve: { id: "shell.heal.resolve", defaultMessage: "Chạy lại phase", description: "Button" },
  errHeal: { id: "shell.heal.err-heal", defaultMessage: "Không thể phục hồi bot lúc này.", description: "Error healing bot" },
  errFinding: { id: "shell.heal.err-finding", defaultMessage: "Không xử lý được cảnh báo watchdog.", description: "Error resolving watchdog finding" },
  openGateChatArrow: { id: "shell.heal.open-gate-arrow", defaultMessage: "Mở chat để duyệt →", description: "Open chat to approve gate CTA" },
  gateNeedsYou: { id: "shell.heal.gate-needs-you", defaultMessage: "{n} gate Cần bạn", description: "Pending gate count needing user" },
  openGateChat: { id: "shell.heal.open-gate", defaultMessage: "Mở chat duyệt", description: "Open chat approve gate button" },
  runningPhase: { id: "shell.heal.running-phase", defaultMessage: "Đang chạy…", description: "Retrying watchdog phase state" },
  closingFinding: { id: "shell.heal.closing", defaultMessage: "Đang đóng…", description: "Dismissing watchdog finding state" },
  dismiss: { id: "shell.heal.dismiss", defaultMessage: "Bỏ qua", description: "Dismiss watchdog finding button" },
});

export function SelfHealingWatchdogPanel({
  bots = [],
  findings = [],
  gateCounts = {},
  onClose,
  onHealed,
  onOpenBotChat,
}: {
  bots?: BotBubble[];
  findings?: WatchFinding[];
  gateCounts?: Record<string, number>;
  onClose: () => void;
  onHealed?: () => void;
  onOpenBotChat?: (botId: string) => void;
}) {
  useLocale();
  const [healingMap, setHealingMap] = useState<Record<string, boolean>>({});
  const [resolvingKey, setResolvingKey] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ tone: "ok" | "warn" | "err"; text: string; openChatBotId?: string } | null>(null);

  const attentionBots = bots.filter(
    (b) => b.status === "blocked" || b.status === "waiting" || (gateCounts[b.id] ?? 0) > 0,
  );

  async function handleAutoHeal(bot: BotBubble) {
    setHealingMap((prev) => ({ ...prev, [bot.id]: true }));
    setFeedback(null);
    try {
      const res = await triggerSelfHeal({ botId: bot.id });
      setFeedback({
        tone: res.action === "needs_gate_chat" ? "warn" : "ok",
        text: res.message,
        openChatBotId: res.action === "needs_gate_chat" ? bot.id : undefined,
      });
      onHealed?.();
    } catch (err) {
      setFeedback({
        tone: "err",
        text: err instanceof Error ? err.message : t(msgs.errHeal),
      });
    } finally {
      setHealingMap((prev) => ({ ...prev, [bot.id]: false }));
    }
  }

  async function handleResolveFinding(f: WatchFinding, idx: number, action: "retry" | "dismiss") {
    const key = `${f.kind}:${f.ticketId ?? idx}:${action}`;
    setResolvingKey(key);
    setFeedback(null);
    try {
      const res = await resolveWatchdogFinding({
        ticketId: f.ticketId,
        taskId: f.taskId,
        botId: f.botId,
        kind: f.kind,
        message: f.message,
        repo: f.repo,
        action,
      });
      setFeedback({ tone: "ok", text: res.message });
      onHealed?.();
    } catch (err) {
      setFeedback({
        tone: "err",
        text: err instanceof Error ? err.message : t(msgs.errFinding),
      });
    } finally {
      setResolvingKey(null);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
      data-testid="self-healing-modal"
    >
      <div
        className="w-[min(95vw,760px)] overflow-hidden rounded-2xl border border-white/15 bg-[#0d1424]/98 p-5 text-slate-100 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wide text-white">
              {t(msgs.title)}
            </h2>
            <p className="mt-0.5 text-xs text-slate-400">
              {t(msgs.subtitle)}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="cursor-pointer rounded-md border border-white/15 bg-white/8 px-2.5 py-1 text-xs text-slate-200 hover:bg-white/15"
          >
            {"×"}
          </button>
        </div>

        {feedback && (
          <div
            className={`mt-3 flex items-center justify-between gap-2 rounded-lg border p-3 text-xs ${
              feedback.tone === "err"
                ? "border-rose-500/40 bg-rose-500/10 text-rose-200"
                : feedback.tone === "warn"
                  ? "border-amber-500/40 bg-amber-500/10 text-amber-200"
                  : "border-cyan-500/30 bg-cyan-500/10 text-cyan-200"
            }`}
          >
            <span>{feedback.text}</span>
            {feedback.openChatBotId && onOpenBotChat && (
              <button
                type="button"
                onClick={() => {
                  const id = feedback.openChatBotId!;
                  onClose();
                  onOpenBotChat(id);
                }}
                className="shrink-0 cursor-pointer rounded-md border border-amber-400/50 bg-amber-500/20 px-2.5 py-1 text-[11px] font-semibold text-amber-100 hover:bg-amber-500/35"
              >
                {t(msgs.openGateChatArrow)}
              </button>
            )}
          </div>
        )}

        <div className="mt-4 flex max-h-[66vh] flex-col gap-3 overflow-y-auto pr-0.5">
          {attentionBots.length === 0 && findings.length === 0 ? (
            <div className="py-10 text-center text-xs bbgo-muted">
              {t(msgs.empty)}
            </div>
          ) : (
            <>
              {attentionBots.map((bot) => {
                const pendingGates = gateCounts[bot.id] ?? 0;
                const isBusy = Boolean(healingMap[bot.id]);
                return (
                  <div
                    key={bot.id}
                    className="rounded-xl border border-white/10 bg-white/5 p-3.5"
                    data-testid={`heal-bot-${bot.id}`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`h-2 w-2 rounded-full ${
                              pendingGates > 0 || bot.status === "blocked" ? "bg-rose-400" : "bg-amber-400"
                            }`}
                          />
                          <span className="truncate text-xs font-semibold text-white">{bot.name}</span>
                          <span className="font-mono text-[10px] uppercase text-amber-300">
                            {bot.status}
                          </span>
                          {pendingGates > 0 && (
                            <span className="rounded border border-rose-400/50 bg-rose-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-rose-200">
                              {t(msgs.gateNeedsYou, { n: pendingGates })}
                            </span>
                          )}
                        </div>
                        <p className="mt-1 truncate text-xs text-slate-300">
                          {`Repo: ${bot.repo || "default"}${bot.activeTask?.title ? ` · ${bot.activeTask.title}` : ""}`}
                        </p>
                      </div>
                      <div className="flex shrink-0 flex-wrap items-center gap-2">
                        {pendingGates > 0 && onOpenBotChat ? (
                          <button
                            type="button"
                            onClick={() => {
                              onClose();
                              onOpenBotChat(bot.id);
                            }}
                            className="cursor-pointer rounded-lg border border-rose-400/50 bg-rose-500/20 px-3 py-1.5 text-xs font-semibold text-rose-100 hover:bg-rose-500/35"
                          >
                            {t(msgs.openGateChat)}
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleAutoHeal(bot)}
                            className="cursor-pointer rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                          >
                            {isBusy ? t(msgs.healing) : t(msgs.healBtn)}
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}

              {findings.map((f, i) => {
                const retryKey = `${f.kind}:${f.ticketId ?? i}:retry`;
                const dismissKey = `${f.kind}:${f.ticketId ?? i}:dismiss`;
                return (
                  <div
                    key={`${f.kind}-${f.ticketId ?? i}`}
                    className="rounded-xl border border-white/10 bg-white/5 p-3.5"
                    data-testid={`heal-finding-${i}`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <span className="font-mono text-[10px] uppercase text-amber-400">
                          {`Watchdog Finding${f.ticketId ? ` · ${f.ticketId}` : f.taskId ? ` · ${f.taskId}` : ""}`}
                        </span>
                        <p className="mt-0.5 text-xs font-semibold text-white">{f.message}</p>
                      </div>
                      <div className="flex shrink-0 flex-wrap items-center gap-2">
                        {(f.ticketId || f.taskId) && (
                          <button
                            type="button"
                            disabled={resolvingKey !== null}
                            onClick={() => void handleResolveFinding(f, i, "retry")}
                            className="cursor-pointer rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                          >
                            {t(resolvingKey === retryKey ? msgs.runningPhase : msgs.resolve)}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={resolvingKey !== null}
                          onClick={() => void handleResolveFinding(f, i, "dismiss")}
                          className="cursor-pointer rounded-lg border border-white/15 bg-white/10 px-3 py-1.5 text-xs text-white hover:bg-white/20 disabled:opacity-50"
                        >
                          {t(resolvingKey === dismissKey ? msgs.closingFinding : msgs.dismiss)}
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </>
          )}
        </div>

        <div className="mt-4 flex justify-end border-t border-white/10 pt-3">
          <button
            type="button"
            onClick={onClose}
            className="cursor-pointer rounded-lg border border-white/15 bg-white/10 px-4 py-2 text-xs font-semibold text-white hover:bg-white/20"
          >
            {t(msgs.close)}
          </button>
        </div>
      </div>
    </div>
  );
}
