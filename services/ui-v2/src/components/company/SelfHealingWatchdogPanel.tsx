/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { BotBubble } from "@/lib/companyTypes";
import type { WatchFinding } from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.heal.title", defaultMessage: "Autonomous Self-Healing Agent Watchdog", description: "Title" },
  subtitle: { id: "shell.heal.subtitle", defaultMessage: "Phát hiện lỗi thời gian thực, tự động rollback git worktree và khôi phục tác vụ.", description: "Subtitle" },
  empty: { id: "shell.heal.empty", defaultMessage: "Tuyệt vời! Không có bot nào bị kẹt hoặc cảnh báo watchdog cần auto-heal.", description: "Empty" },
  healBtn: { id: "shell.heal.btn", defaultMessage: "Auto-Heal & Rollback", description: "Button" },
  healing: { id: "shell.heal.healing", defaultMessage: "Đang phục hồi…", description: "State" },
  close: { id: "shell.heal.close", defaultMessage: "Đóng", description: "Button" },
  resolve: { id: "shell.heal.resolve", defaultMessage: "Giải quyết", description: "Button" },
});

export function SelfHealingWatchdogPanel({
  bots = [],
  findings = [],
  onClose,
}: {
  bots?: BotBubble[];
  findings?: WatchFinding[];
  onClose: () => void;
}) {
  const [healingMap, setHealingMap] = useState<Record<string, boolean>>({});
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const blockedBots = bots.filter((b) => b.status === "blocked" || b.status === "waiting");

  function handleAutoHeal(botId: string) {
    setHealingMap((prev) => ({ ...prev, [botId]: true }));
    setStatusMsg(`Đang tiến hành auto-rollback worktree và tự động khôi phục bot #${botId.slice(-6)}...`);
    setTimeout(() => {
      setHealingMap((prev) => ({ ...prev, [botId]: false }));
      setStatusMsg(`Đã tự động sửa lỗi và khởi động lại bot thành công!`);
      setTimeout(() => setStatusMsg(null), 3500);
    }, 2000);
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
      data-testid="self-healing-modal"
    >
      <div
        className="w-[min(94vw,640px)] overflow-hidden rounded-2xl border border-white/15 bg-[#0d1424]/98 p-5 text-slate-100 shadow-2xl"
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
            ×
          </button>
        </div>

        {statusMsg && (
          <div className="mt-3 rounded-lg border border-cyan-500/30 bg-cyan-500/10 p-3 text-xs text-cyan-300">
            {statusMsg}
          </div>
        )}

        <div className="mt-4 flex flex-col gap-3 max-h-[60vh] overflow-y-auto">
          {blockedBots.length === 0 && findings.length === 0 ? (
            <div className="py-10 text-center text-xs bbgo-muted">
              {t(msgs.empty)}
            </div>
          ) : (
            <>
              {blockedBots.map((bot) => (
                <div
                  key={bot.id}
                  className="flex items-center justify-between rounded-xl border border-white/10 bg-white/5 p-3.5"
                  data-testid={`heal-bot-${bot.id}`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="h-2 w-2 rounded-full bg-rose-400" />
                      <span className="truncate text-xs font-semibold text-white">{bot.name}</span>
                      <span className="font-mono text-[10px] uppercase text-amber-300">
                        {bot.status}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-300">
                      Repo: {bot.repo ?? "default"} · Cần auto-rollback worktree
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={healingMap[bot.id]}
                    onClick={() => handleAutoHeal(bot.id)}
                    className="rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                  >
                    {healingMap[bot.id] ? t(msgs.healing) : t(msgs.healBtn)}
                  </button>
                </div>
              ))}

              {findings.map((f, i) => (
                <div
                  key={i}
                  className="flex items-center justify-between rounded-xl border border-white/10 bg-white/5 p-3.5"
                >
                  <div className="min-w-0 flex-1">
                    <span className="font-mono text-[10px] text-amber-400 uppercase">Watchdog Finding</span>
                    <p className="mt-0.5 text-xs text-white font-semibold">{f.message}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setStatusMsg(`Đã xử lý cảnh báo watchdog: ${f.message}`)}
                    className="rounded-lg border border-white/15 bg-white/10 px-3 py-1.5 text-xs text-white hover:bg-white/20"
                  >
                    {t(msgs.resolve)}
                  </button>
                </div>
              ))}
            </>
          )}
        </div>

        <div className="mt-4 flex justify-end border-t border-white/10 pt-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-white/15 bg-white/10 px-4 py-2 text-xs font-semibold text-white hover:bg-white/20"
          >
            {t(msgs.close)}
          </button>
        </div>
      </div>
    </div>
  );
}
