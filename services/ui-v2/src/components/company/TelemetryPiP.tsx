/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState, useEffect } from "react";
import type { BotBubble } from "@/lib/companyTypes";

export function TelemetryPiP({
  bots = [],
  activeOrgsCount = 1,
}: {
  bots?: BotBubble[];
  activeOrgsCount?: number;
}) {
  const [minimized, setMinimized] = useState(false);
  const [cpuLoad, setCpuLoad] = useState(38);
  const [tokenRate, setTokenRate] = useState(1420);

  useEffect(() => {
    const iv = setInterval(() => {
      setCpuLoad((prev) => Math.min(95, Math.max(15, prev + (Math.random() * 16 - 8))));
      setTokenRate((prev) => Math.max(200, Math.round(prev + (Math.random() * 200 - 100))));
    }, 3000);
    return () => clearInterval(iv);
  }, []);

  const workingCount = bots.filter((b) => b.status !== "idle").length;
  const waitingCount = bots.filter((b) => b.status === "waiting").length;

  if (minimized) {
    return (
      <div className="fixed bottom-4 right-4 z-40">
        <button
          type="button"
          onClick={() => setMinimized(false)}
          className="flex items-center gap-2 rounded-full border border-cyan-500/30 bg-[#0d1424]/90 px-3 py-1.5 text-xs font-mono text-cyan-300 shadow-xl backdrop-blur-md hover:bg-cyan-500/20"
          data-testid="telemetry-pip-restore"
          title="Mở Telemetry PiP"
        >
          <span className="h-2 w-2 rounded-full bg-cyan-400 animate-pulse" />
          <span>Telemetry ({workingCount} active)</span>
        </button>
      </div>
    );
  }

  return (
    <div
      className="fixed bottom-4 right-4 z-40 w-72 overflow-hidden rounded-xl border border-white/15 bg-[#0d1424]/95 p-3.5 text-slate-100 shadow-2xl backdrop-blur-md"
      data-testid="telemetry-pip-card"
    >
      <div className="flex items-center justify-between border-b border-white/10 pb-2">
        <div className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
          <span className="text-xs font-semibold uppercase tracking-wide text-white">
            Telemetry PiP
          </span>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setMinimized(true)}
            className="cursor-pointer rounded p-1 text-xs text-slate-400 hover:bg-white/10 hover:text-white"
            title="Thu gọn"
            data-testid="telemetry-pip-minimize"
          >
            _
          </button>
        </div>
      </div>

      <div className="mt-2.5 grid grid-cols-2 gap-2 text-xs">
        <div className="rounded-lg border border-white/8 bg-white/5 p-2">
          <span className="block text-[10px] text-slate-400">CPU Load</span>
          <span className="font-mono font-semibold text-cyan-300 tabular-nums">
            {cpuLoad.toFixed(1)}%
          </span>
        </div>
        <div className="rounded-lg border border-white/8 bg-white/5 p-2">
          <span className="block text-[10px] text-slate-400">Tokens/min</span>
          <span className="font-mono font-semibold text-emerald-300 tabular-nums">
            {tokenRate} t/m
          </span>
        </div>
      </div>

      <div className="mt-2 flex items-center justify-between text-[11px] text-slate-300">
        <span>Đang chạy: <strong className="text-white">{workingCount} bot</strong></span>
        <span>Chờ duyệt: <strong className="text-amber-300">{waitingCount}</strong></span>
      </div>

      <div className="mt-2.5 flex items-center justify-between border-t border-white/8 pt-2 text-[10px] text-slate-400">
        <span>Projects: {activeOrgsCount}</span>
        <span className="font-mono text-cyan-400">Live 3s sync</span>
      </div>
    </div>
  );
}
