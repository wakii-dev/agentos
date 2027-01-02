import { useEffect, useMemo, useState } from "react";
import type { BotBubble, BotTask } from "@/lib/companyTypes";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import {
  BOT_DOMAINS_EVENT,
  calculateBotLoad,
  clearBotDomainOverride,
  detectBotDomains,
  DOMAIN_CATALOG,
  loadBotDomainOverrides,
  toggleBotDomainOverride,
  type TechDomain,
} from "@/lib/taskAutoAssign";

const msgs = defineMessages({
  aria: { id: "shell.workload.aria", defaultMessage: "Biểu đồ tải bot và chuyên môn thủ công", description: "Aria label for bot workload panel" },
  title: { id: "shell.workload.title", defaultMessage: "Tải bot & Chuyên môn", description: "Heading for bot workload panel" },
  subtitle: { id: "shell.workload.subtitle", defaultMessage: "Xem tải thời gian thực và gắn chuyên môn thủ công để thuật toán tự phân công ưu tiên chính xác.", description: "Subtitle for bot workload panel" },
  closeAria: { id: "shell.workload.close-aria", defaultMessage: "Đóng bảng tải bot", description: "Close button aria label" },
  empty: { id: "shell.workload.empty", defaultMessage: "Chưa có AI bot nào trực tuyến.", description: "Empty state when no bots available" },
  statBots: { id: "shell.workload.stat-bots", defaultMessage: "{n} bot", description: "Total bot count pill" },
  statFree: { id: "shell.workload.stat-free", defaultMessage: "{n} rảnh", description: "Idle bot count pill" },
  statBlocked: { id: "shell.workload.stat-blocked", defaultMessage: "{n} bị chặn", description: "Blocked bot count pill" },
  tasksLine: { id: "shell.workload.tasks-line", defaultMessage: "{active} đang chạy · {queued} chờ", description: "Per-bot task breakdown line" },
  loadScore: { id: "shell.workload.load-score", defaultMessage: "Sẵn sàng {score}%", description: "Per-bot availability load score" },
  manualBadge: { id: "shell.workload.manual-badge", defaultMessage: "Thủ công", description: "Badge indicating manual specialization override" },
  autoBadge: { id: "shell.workload.auto-badge", defaultMessage: "Tự động", description: "Badge indicating heuristic specialization" },
  resetAuto: { id: "shell.workload.reset-auto", defaultMessage: "Về tự động", description: "Button to clear manual specialization overrides for a bot" },
  domainsLabel: { id: "shell.workload.domains-label", defaultMessage: "Chuyên môn:", description: "Label before domain toggle chips" },
  sortLabel: { id: "shell.workload.sort-label", defaultMessage: "Sắp xếp:", description: "Label before sort toggle" },
  sortFreeFirst: { id: "shell.workload.sort-free", defaultMessage: "Rảnh nhất trước", description: "Sort bots by availability descending" },
  sortBusyFirst: { id: "shell.workload.sort-busy", defaultMessage: "Bận nhất trước", description: "Sort bots by load descending" },
  sortName: { id: "shell.workload.sort-name", defaultMessage: "Tên A–Z", description: "Sort bots alphabetically" },
  footerHint: { id: "shell.workload.footer-hint", defaultMessage: "Thay đổi chuyên môn áp dụng ngay cho Bảng lệnh nhanh, Task Chat và gợi ý phân công.", description: "Footer explanation for override scope" },
  drainingBadge: { id: "shell.workload.draining-badge", defaultMessage: "Tạm nghỉ", description: "Badge indicating bot is draining new tasks" },
  standbyBadge: { id: "shell.workload.standby-badge", defaultMessage: "Standby", description: "Badge indicating bot has not spawned a session yet" },
});

type SortMode = "free" | "busy" | "name";

interface BotWorkloadPanelProps {
  open: boolean;
  onClose: () => void;
  bots: BotBubble[];
  companyTasks: BotTask[];
  onOverridesChange?: () => void;
}

function barColorClass(score: number, isBlocked: boolean): string {
  if (isBlocked) return "bg-rose-500";
  if (score >= 80) return "bg-emerald-400";
  if (score >= 50) return "bg-sky-400";
  return "bg-amber-400";
}

export function BotWorkloadPanel({
  open,
  onClose,
  bots,
  companyTasks,
  onOverridesChange,
}: BotWorkloadPanelProps) {
  useLocale();
  const [overrides, setOverrides] = useState<Record<string, TechDomain[]>>(() => loadBotDomainOverrides());
  const [sortMode, setSortMode] = useState<SortMode>("free");

  useEffect(() => {
    const sync = () => setOverrides(loadBotDomainOverrides());
    window.addEventListener(BOT_DOMAINS_EVENT, sync);
    return () => window.removeEventListener(BOT_DOMAINS_EVENT, sync);
  }, []);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onClose, open]);

  const rows = useMemo(() => {
    const list = bots.map((bot) => {
      const load = calculateBotLoad(bot, companyTasks);
      const isManual = Boolean(overrides[bot.id]?.length);
      const activeDomains = detectBotDomains(bot, overrides);
      return { bot, load, isManual, activeDomains };
    });
    if (sortMode === "free") {
      list.sort((a, b) => b.load.loadScore - a.load.loadScore || a.bot.name.localeCompare(b.bot.name));
    } else if (sortMode === "busy") {
      list.sort((a, b) => b.load.totalPending - a.load.totalPending || a.load.loadScore - b.load.loadScore);
    } else {
      list.sort((a, b) => a.bot.name.localeCompare(b.bot.name));
    }
    return list;
  }, [bots, companyTasks, overrides, sortMode]);

  const freeCount = rows.filter((r) => !r.load.isBlocked && r.load.totalPending === 0).length;
  const blockedCount = rows.filter((r) => r.load.isBlocked).length;

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onClick={onClose}
      data-testid="bot-workload-modal"
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label={t(msgs.aria)}
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[82vh] w-full max-w-[680px] flex-col overflow-hidden rounded-2xl border border-slate-200/15 bg-[#091122] shadow-2xl"
      >
        <header className="flex items-start justify-between gap-3 border-b border-slate-200/10 bg-white/[0.02] px-4 py-3">
          <div className="min-w-0">
            <h2 className="text-sm font-semibold text-slate-100">{t(msgs.title)}</h2>
            <p className="mt-0.5 text-[11px] text-slate-400">{t(msgs.subtitle)}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t(msgs.closeAria)}
            data-testid="bot-workload-close"
            className="rounded-lg px-2 py-1 text-sm text-slate-400 hover:bg-white/10 hover:text-white"
          >
            {"×"}
          </button>
        </header>

        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/10 px-4 py-2 text-[11px]">
          <div className="flex items-center gap-2 font-mono tabular-nums">
            <span className="rounded-md bg-white/[0.06] px-2 py-0.5 text-slate-200">
              {t(msgs.statBots, { n: rows.length })}
            </span>
            <span className="rounded-md bg-emerald-500/15 px-2 py-0.5 text-emerald-200">
              {t(msgs.statFree, { n: freeCount })}
            </span>
            {blockedCount > 0 && (
              <span className="rounded-md bg-rose-500/15 px-2 py-0.5 text-rose-200">
                {t(msgs.statBlocked, { n: blockedCount })}
              </span>
            )}
          </div>
          <div className="flex items-center gap-1">
            <span className="text-slate-400">{t(msgs.sortLabel)}</span>
            {(["free", "busy", "name"] as const).map((id) => (
              <button
                key={id}
                type="button"
                onClick={() => setSortMode(id)}
                data-testid={`bot-workload-sort-${id}`}
                className={`rounded-md border px-2 py-0.5 text-[10.5px] ${
                  sortMode === id
                    ? "border-cyan-400/50 bg-cyan-500/20 text-white"
                    : "border-white/10 text-slate-400 hover:text-slate-200"
                }`}
              >
                {t(id === "free" ? msgs.sortFreeFirst : id === "busy" ? msgs.sortBusyFirst : msgs.sortName)}
              </button>
            ))}
          </div>
        </div>

        <div className="flex min-h-0 flex-1 flex-col gap-2.5 overflow-y-auto p-4">
          {rows.length === 0 ? (
            <p className="py-10 text-center text-xs text-slate-400">{t(msgs.empty)}</p>
          ) : (
            rows.map(({ bot, load, isManual, activeDomains }) => (
              <div
                key={bot.id}
                className="flex flex-col gap-2 rounded-xl border border-white/10 bg-white/[0.03] p-3"
                data-testid={`bot-workload-row-${bot.id}`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <span
                      className={`h-2 w-2 shrink-0 rounded-full ${
                        load.isBlocked ? "bg-rose-400" : load.totalPending === 0 ? "bg-emerald-400" : "bg-sky-400"
                      }`}
                    />
                    <span className="truncate text-xs font-semibold text-slate-100">{bot.name}</span>
                    {bot.role && (
                      <span className="bbgo-chip shrink-0 px-1.5 py-0.5 text-[9.5px] uppercase">
                        {bot.role}
                      </span>
                    )}
                    {bot.draining && (
                      <span className="bbgo-chip bbgo-chip-degraded shrink-0 px-1.5 py-0.5 text-[9.5px]">
                        {t(msgs.drainingBadge)}
                      </span>
                    )}
                    {bot.standby && !bot.draining && (
                      <span className="bbgo-chip bbgo-chip-mock shrink-0 px-1.5 py-0.5 text-[9.5px]">
                        {t(msgs.standbyBadge)}
                      </span>
                    )}
                    {bot.repo && (
                      <span className="truncate font-mono text-[10px] text-slate-400">{bot.repo}</span>
                    )}
                    <span
                      className={`shrink-0 rounded px-1.5 py-0.5 text-[9.5px] font-medium ${
                        isManual
                          ? "bg-amber-500/20 text-amber-200"
                          : "bg-white/[0.06] text-slate-400"
                      }`}
                    >
                      {t(isManual ? msgs.manualBadge : msgs.autoBadge)}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 font-mono text-[10.5px] tabular-nums">
                    <span className="text-slate-300">
                      {t(msgs.tasksLine, { active: load.activeCount, queued: load.queuedCount })}
                    </span>
                    <span className={load.isBlocked ? "text-rose-300" : "text-emerald-300"}>
                      {t(msgs.loadScore, { score: load.loadScore })}
                    </span>
                  </div>
                </div>

                {/* Availability Bar */}
                <div className="flex items-center gap-2">
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/10">
                    <div
                      className={`h-full rounded-full transition-all duration-300 ${barColorClass(load.loadScore, load.isBlocked)}`}
                      style={{ width: `${Math.max(4, Math.min(100, load.loadScore))}%` }}
                    />
                  </div>
                  <span className="w-28 shrink-0 truncate text-right text-[10px] text-slate-400">
                    {load.loadLabel}
                  </span>
                </div>

                {/* Domain Specialization Chips */}
                <div className="flex flex-wrap items-center gap-1">
                  <span className="mr-1 text-[10px] text-slate-400">{t(msgs.domainsLabel)}</span>
                  {DOMAIN_CATALOG.map((meta) => {
                    const active = activeDomains.includes(meta.id);
                    return (
                      <button
                        key={meta.id}
                        type="button"
                        onClick={() => {
                          const next = toggleBotDomainOverride(bot, meta.id);
                          setOverrides(next);
                          onOverridesChange?.();
                        }}
                        data-testid={`bot-domain-toggle-${bot.id}-${meta.id}`}
                        className={`rounded-md border px-2 py-0.5 text-[10px] font-medium transition-colors ${
                          active
                            ? "border-cyan-400/50 bg-cyan-500/20 text-cyan-100"
                            : "border-white/10 bg-transparent text-slate-500 hover:border-white/20 hover:text-slate-200"
                        }`}
                      >
                        {meta.label}
                      </button>
                    );
                  })}
                  {isManual && (
                    <button
                      type="button"
                      onClick={() => {
                        const next = clearBotDomainOverride(bot.id);
                        setOverrides(next);
                        onOverridesChange?.();
                      }}
                      data-testid={`bot-domain-reset-${bot.id}`}
                      className="ml-auto rounded-md border border-white/12 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-white/10"
                    >
                      {t(msgs.resetAuto)}
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>

        <footer className="border-t border-slate-200/10 bg-white/[0.02] px-4 py-2 text-[10.5px] text-slate-400">
          {t(msgs.footerHint)}
        </footer>
      </section>
    </div>
  );
}
