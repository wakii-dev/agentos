/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useState } from "react";
import type { TicketTimelinePayload } from "@/lib/session";

export function DagNodeGraphModal({
  open,
  onClose,
  timeline,
  ticketId,
}: {
  open: boolean;
  onClose: () => void;
  timeline: TicketTimelinePayload | null;
  ticketId?: string;
}) {
  const [selectedNode, setSelectedNode] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    if (open) window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const rawPhases = timeline?.phases ?? [
    { phaseId: "ph_1", phase: "b1_discover", status: "completed", botId: "bot_1" },
    { phaseId: "ph_2", phase: "b3_shape", status: "running", botId: "bot_2" },
    { phaseId: "ph_3", phase: "b5_build", status: "pending", botId: "bot_3" },
    { phaseId: "ph_4", phase: "b6_verify", status: "pending", botId: "bot_4" },
  ];

  const phases = rawPhases.map((p, i) => ({
    id: String((p as unknown as Record<string, unknown>).id ?? (p as unknown as Record<string, unknown>).phaseId ?? `ph_${i}`),
    name: String((p as unknown as Record<string, unknown>).name ?? (p as unknown as Record<string, unknown>).phase ?? `step_${i}`),
    status: String(p.status ?? "pending"),
    botId: String((p as unknown as Record<string, unknown>).botId ?? "worker"),
  }));

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
      data-testid="dag-nodegraph-modal"
    >
      <div
        className="w-[min(94vw,680px)] overflow-hidden rounded-2xl border border-white/15 bg-[#0d1424]/98 p-5 text-slate-100 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wide text-white">
              Sơ đồ DAG Node Graph — Ticket #{ticketId ?? "current"}
            </h2>
            <p className="mt-0.5 text-xs text-slate-400">
              Biểu đồ trực quan các bước harness DAG & trạng thái thực thi per-node.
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

        <div className="mt-5 flex flex-col items-center gap-4 py-4">
          <div className="flex flex-wrap items-center justify-center gap-3">
            {phases.map((ph, idx) => {
              const isSelected = selectedNode === ph.id;
              const statusColor =
                ph.status === "completed" || ph.status === "done"
                  ? "border-emerald-400 bg-emerald-500/15 text-emerald-300"
                  : ph.status === "running" || ph.status === "waiting_gate"
                  ? "border-cyan-400 bg-cyan-500/20 text-cyan-300 animate-pulse"
                  : "border-white/20 bg-white/5 text-slate-400";

              return (
                <div key={ph.id} className="flex items-center gap-3">
                  <div
                    onClick={() => setSelectedNode(ph.id)}
                    className={`cursor-pointer rounded-xl border p-3.5 text-center transition-all hover:scale-105 ${statusColor} ${
                      isSelected ? "ring-2 ring-cyan-400" : ""
                    }`}
                    style={{ minWidth: "130px" }}
                    data-testid={`dag-node-${ph.id}`}
                  >
                    <span className="block font-mono text-[10px] text-slate-400">Phase #{idx + 1}</span>
                    <span className="mt-1 block text-xs font-semibold text-white">{ph.name}</span>
                    <span className="mt-1 inline-block rounded px-1.5 py-0.5 text-[10px] uppercase font-mono bg-black/40">
                      {ph.status}
                    </span>
                  </div>
                  {idx < phases.length - 1 && (
                    <div className="flex flex-col items-center">
                      <span className="font-mono text-xs text-cyan-400">→</span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {selectedNode && (
            <div className="mt-4 w-full rounded-xl border border-white/10 bg-black/40 p-3.5 text-xs">
              <span className="font-semibold text-white">Chi tiết Node #{selectedNode}:</span>
              <p className="mt-1 text-slate-300 font-mono">
                Bot phụ trách: {phases.find((p) => p.id === selectedNode)?.botId ?? "assigned_worker"} · Trạng thái: {phases.find((p) => p.id === selectedNode)?.status}
              </p>
            </div>
          )}
        </div>

        <div className="mt-4 flex justify-end border-t border-white/10 pt-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            Đóng sơ đồ
          </button>
        </div>
      </div>
    </div>
  );
}
