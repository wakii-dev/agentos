/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useState } from "react";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import type { BotBubble } from "@/lib/companyTypes";
import { fetchTelemetry, type TelemetrySnapshot } from "@/lib/session";

const msgs = defineMessages({
  closeTitle: { id: "shell.telemetry.close", defaultMessage: "Đóng Telemetry", description: "Close telemetry PiP tooltip" },
  running: { id: "shell.telemetry.running", defaultMessage: "Đang chạy:", description: "Telemetry running bots label" },
  runningUnit: { id: "shell.telemetry.running-unit", defaultMessage: "{n} bot", description: "Telemetry running bots count" },
  waiting: { id: "shell.telemetry.waiting", defaultMessage: "Chờ / Gate:", description: "Telemetry waiting gates label" },
  activeTasks: { id: "shell.telemetry.active", defaultMessage: "Task active:", description: "Telemetry active tasks label" },
  queued: { id: "shell.telemetry.queued", defaultMessage: "Hàng đợi:", description: "Telemetry queued tasks label" },
  projects: { id: "shell.telemetry.projects", defaultMessage: "Dự án: {n}", description: "Telemetry active projects count" },
});

export function TelemetryPiP({
  bots = [],
  activeOrgsCount = 1,
  open = false,
  onClose,
}: {
  bots?: BotBubble[];
  activeOrgsCount?: number;
  open?: boolean;
  onClose?: () => void;
}) {
  useLocale();
  const [telemetry, setTelemetry] = useState<TelemetrySnapshot | null>(null);

  useEffect(() => {
    if (!open) return undefined;
    let alive = true;
    const ac = new AbortController();
    const load = () => {
      fetchTelemetry(ac.signal)
        .then((snap) => {
          if (alive) setTelemetry(snap);
        })
        .catch(() => undefined);
    };
    load();
    const iv = window.setInterval(load, 4000);
    return () => {
      alive = false;
      ac.abort();
      window.clearInterval(iv);
    };
  }, [open]);

  if (!open) return null;

  const workingCount = telemetry?.workingBots ?? bots.filter((b) => b.status === "working").length;
  const waitingCount = telemetry?.waitingBots ?? bots.filter((b) => b.status === "waiting").length;
  const pendingGates = telemetry?.pendingGates ?? 0;

  return (
    <div
      className="fixed top-14 right-4 z-30 w-72 overflow-hidden rounded-xl border border-white/15 bg-[#0d1424]/95 p-3.5 text-slate-100 shadow-2xl backdrop-blur-md"
      data-testid="telemetry-pip-card"
    >
      <div className="flex items-center justify-between border-b border-white/10 pb-2">
        <div className="flex items-center gap-2">
          <span
            className={`h-2 w-2 rounded-full ${telemetry?.orcaConnected ? "bg-emerald-400 animate-pulse" : "bg-cyan-400"}`}
          />
          <span className="text-xs font-semibold uppercase tracking-wide text-white">
            {"Telemetry Live"}
          </span>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="cursor-pointer rounded px-1.5 py-0.5 text-xs text-slate-400 hover:bg-white/10 hover:text-white"
            title={t(msgs.closeTitle)}
            data-testid="telemetry-pip-close"
          >
            {"×"}
          </button>
        )}
      </div>

      <div className="mt-2.5 grid grid-cols-2 gap-2 text-xs">
        <div className="rounded-lg border border-white/8 bg-white/5 p-2">
          <span className="block text-[10px] text-slate-400">{"CPU Host Load"}</span>
          <span className="font-mono font-semibold text-cyan-300 tabular-nums">
            {telemetry ? `${telemetry.cpuLoadPct.toFixed(1)}%` : "—"}
          </span>
        </div>
        <div className="rounded-lg border border-white/8 bg-white/5 p-2">
          <span className="block text-[10px] text-slate-400">{"Node RSS Memory"}</span>
          <span className="font-mono font-semibold text-emerald-300 tabular-nums">
            {telemetry ? `${telemetry.memRssMb} MB` : "—"}
          </span>
        </div>
      </div>

      <div className="mt-2 grid grid-cols-2 gap-2 text-[11px] text-slate-300">
        <span>
          {t(msgs.running)}{" "}
          <strong className="text-white tabular-nums">{t(msgs.runningUnit, { n: workingCount })}</strong>
        </span>
        <span>
          {t(msgs.waiting)}{" "}
          <strong className="text-amber-300 tabular-nums">{pendingGates || waitingCount}</strong>
        </span>
        <span>
          {t(msgs.activeTasks)}{" "}
          <strong className="text-cyan-300 tabular-nums">{telemetry?.activeTasks ?? 0}</strong>
        </span>
        <span>
          {t(msgs.queued)}{" "}
          <strong className="text-slate-200 tabular-nums">{telemetry?.queuedTasks ?? 0}</strong>
        </span>
      </div>

      <div className="mt-2.5 flex items-center justify-between border-t border-white/8 pt-2 text-[10px] text-slate-400">
        <span>{t(msgs.projects, { n: activeOrgsCount })}</span>
        <span className="font-mono text-cyan-400">
          {telemetry?.orcaConnected ? "Orca + Host 4s" : "Host 4s sync"}
        </span>
      </div>
    </div>
  );
}
