/* eslint-disable formatjs/no-literal-string-in-jsx */
import { defineMessages, t } from "@/lib/i18n";
import type { BotBubble } from "@/lib/companyTypes";
import type { WatchFinding } from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.analytics.title", defaultMessage: "Analytics Dashboard & Cost Estimation", description: "Title" },
  subtitle: { id: "shell.analytics.subtitle", defaultMessage: "Thống kê hiệu suất toàn bộ fleet digital worker, mức tiêu thụ token và ước tính chi phí.", description: "Subtitle" },
  totalBots: { id: "shell.analytics.total-bots", defaultMessage: "Tổng số Bot", description: "Label" },
  totalBotsDesc: { id: "shell.analytics.total-desc", defaultMessage: "Fleet đang hoạt động", description: "Label" },
  workingBots: { id: "shell.analytics.working-bots", defaultMessage: "Đang chạy", description: "Label" },
  workingBotsDesc: { id: "shell.analytics.working-desc", defaultMessage: "DAG tasks active", description: "Label" },
  waitingBots: { id: "shell.analytics.waiting-bots", defaultMessage: "Chờ duyệt Gate", description: "Label" },
  waitingBotsDesc: { id: "shell.analytics.waiting-desc", defaultMessage: "Cần con người duyệt", description: "Label" },
  costUsd: { id: "shell.analytics.cost-usd", defaultMessage: "Ước tính Chi phí (USD)", description: "Label" },
  statusTitle: { id: "shell.analytics.status-title", defaultMessage: "Tỷ lệ Trạng thái Fleet", description: "Section title" },
  optTitle: { id: "shell.analytics.opt-title", defaultMessage: "Tối ưu hoá & Khuyến nghị Token", description: "Section title" },
  opt1: { id: "shell.analytics.opt-1", defaultMessage: "Tất cả phiên kết nối orca hoạt động ở chế độ fail-safe an toàn.", description: "Opt 1" },
  opt2: { id: "shell.analytics.opt-2", defaultMessage: "Sử dụng mô hình Flash cho các tác vụ discovery và quickfix để tiết kiệm 70% chi phí.", description: "Opt 2" },
  opt3: { id: "shell.analytics.opt-3", defaultMessage: "Hàng đợi ready hoạt động tuần tự, tránh xung đột worktree git.", description: "Opt 3" },
});

export function AnalyticsDashboard({
  bots = [],
  findings = [],
}: {
  bots?: BotBubble[];
  findings?: WatchFinding[];
}) {
  const totalBots = bots.length;
  const workingBots = bots.filter((b) => b.status !== "idle").length;
  const waitingBots = bots.filter((b) => b.status === "waiting").length;
  const blockedBots = bots.filter((b) => b.status === "blocked").length;

  const estimatedTokens = totalBots * 42500 + 128000;
  const estimatedCostUsd = (estimatedTokens / 1000000) * 3.5;

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 p-6" data-testid="analytics-dashboard">
      <div className="flex items-center justify-between border-b border-white/10 pb-4">
        <div>
          <h1 className="text-xl font-semibold bbgo-text">{t(msgs.title)}</h1>
          <p className="mt-0.5 text-xs bbgo-muted">
            {t(msgs.subtitle)}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="bbgo-card p-4">
          <span className="text-xs uppercase tracking-wider bbgo-muted">{t(msgs.totalBots)}</span>
          <p className="mt-2 text-2xl font-bold font-mono text-white">{totalBots}</p>
          <span className="mt-1 block text-[11px] text-cyan-400">{t(msgs.totalBotsDesc)}</span>
        </div>
        <div className="bbgo-card p-4">
          <span className="text-xs uppercase tracking-wider bbgo-muted">{t(msgs.workingBots)}</span>
          <p className="mt-2 text-2xl font-bold font-mono text-emerald-400">{workingBots}</p>
          <span className="mt-1 block text-[11px] text-emerald-300">{t(msgs.workingBotsDesc)}</span>
        </div>
        <div className="bbgo-card p-4">
          <span className="text-xs uppercase tracking-wider bbgo-muted">{t(msgs.waitingBots)}</span>
          <p className="mt-2 text-2xl font-bold font-mono text-amber-400">{waitingBots}</p>
          <span className="mt-1 block text-[11px] text-amber-300">{t(msgs.waitingBotsDesc)}</span>
        </div>
        <div className="bbgo-card p-4">
          <span className="text-xs uppercase tracking-wider bbgo-muted">{t(msgs.costUsd)}</span>
          <p className="mt-2 text-2xl font-bold font-mono text-cyan-300">
            ${estimatedCostUsd.toFixed(2)}
          </p>
          <span className="mt-1 block text-[11px] bbgo-muted">
            {estimatedTokens.toLocaleString()} tokens
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="bbgo-card p-5">
          <div className="bbgo-card-head">
            <h2 className="bbgo-text font-semibold">{t(msgs.statusTitle)}</h2>
          </div>
          <div className="mt-4 flex flex-col gap-3 text-sm">
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.workingBots)}</span>
              <span className="font-mono font-semibold text-emerald-400">{workingBots} bot</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">{t(msgs.waitingBots)}</span>
              <span className="font-mono font-semibold text-amber-400">{waitingBots} bot</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">Blocked</span>
              <span className="font-mono font-semibold text-rose-400">{blockedBots} bot</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="bbgo-muted">Watchdog findings</span>
              <span className="font-mono font-semibold text-cyan-400">{findings.length} findings</span>
            </div>
          </div>
        </section>

        <section className="bbgo-card p-5">
          <div className="bbgo-card-head">
            <h2 className="bbgo-text font-semibold">{t(msgs.optTitle)}</h2>
          </div>
          <ul className="mt-4 flex flex-col gap-2.5 text-xs bbgo-muted">
            <li className="flex items-start gap-2">
              <span className="text-cyan-400">✓</span>
              <span>{t(msgs.opt1)}</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-cyan-400">✓</span>
              <span>{t(msgs.opt2)}</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-cyan-400">✓</span>
              <span>{t(msgs.opt3)}</span>
            </li>
          </ul>
        </section>
      </div>
    </div>
  );
}
