import { useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { TicketTimelinePayload } from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.dag.title", defaultMessage: "Sơ đồ DAG Node Graph — Ticket #{id}", description: "Tiêu đề modal sơ đồ DAG" },
  subtitle: { id: "shell.dag.subtitle", defaultMessage: "Biểu đồ trực quan các bước harness DAG & trạng thái thực thi per-node.", description: "Mô tả ngắn modal sơ đồ DAG" },
  nodeDetail: { id: "shell.dag.node-detail", defaultMessage: "Chi tiết Node {name}", description: "Tiêu đề chi tiết node DAG" },
  nodeMeta: { id: "shell.dag.node-meta", defaultMessage: "Bot: {bot} · Trạng thái: {status}", description: "Thông tin bot và trạng thái của node DAG" },
  openChat: { id: "shell.dag.open-chat", defaultMessage: "Mở chat bot →", description: "Mở chat với bot phụ trách phase" },
  close: { id: "shell.dag.close", defaultMessage: "Đóng sơ đồ", description: "Nút đóng modal sơ đồ DAG" },
});

type PhaseNode = {
  id: string;
  name: string;
  title?: string;
  status: string;
  botId?: string | null;
  botName?: string | null;
  taskId?: string | null;
  raiTouchpoint?: string | null;
  result?: string | null;
};

export function DagNodeGraphModal({
  open,
  onClose,
  timeline,
  orderedPhases,
  ticketId,
  onOpenBotChat,
}: {
  open: boolean;
  onClose: () => void;
  timeline: TicketTimelinePayload | null;
  orderedPhases?: TicketTimelinePayload["phases"];
  ticketId?: string;
  onOpenBotChat?: (botId: string, opts?: { focusTaskId?: string }) => void;
}) {
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    if (open) window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => {
    setSelectedNodeId(null);
  }, [ticketId, open]);

  if (!open) return null;

  const sourcePhases = orderedPhases ?? timeline?.phases ?? [];
  const phases: PhaseNode[] = sourcePhases.length > 0
    ? sourcePhases.map((p, i) => ({
        id: p.key || `ph_${i}`,
        name: p.key || `step_${i}`,
        title: p.title,
        status: p.status || "pending",
        botId: p.botId ?? timeline?.ticket.bot_id ?? null,
        botName: p.botName ?? timeline?.ticket.botName ?? null,
        taskId: p.taskId ?? null,
        raiTouchpoint: p.raiTouchpoint ?? null,
        result: p.result ?? null,
      }))
    : [
        { id: "b1_discover", name: "b1_discover", status: "completed", botId: "worker_1" },
        { id: "b3_shape", name: "b3_shape", status: "running", botId: "worker_2" },
        { id: "b5_build", name: "b5_build", status: "pending", botId: "worker_3" },
        { id: "b6_verify", name: "b6_verify", status: "pending", botId: "worker_4" },
      ];

  const activeNode = phases.find((p) => p.id === selectedNodeId) ?? phases[0] ?? null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
      data-testid="dag-nodegraph-modal"
    >
      <div
        className="w-[min(94vw,720px)] overflow-hidden rounded-2xl border border-white/15 bg-[#0d1424]/98 p-5 text-slate-100 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wide text-white">
              {t(msgs.title, { id: ticketId ?? "current" })}
            </h2>
            <p className="mt-0.5 text-xs text-slate-400">
              {t(msgs.subtitle)}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t(msgs.close)}
            className="cursor-pointer rounded-md border border-white/15 bg-white/8 px-2.5 py-1 text-xs text-slate-200 hover:bg-white/15"
          >
            {"×"}
          </button>
        </div>

        <div className="mt-5 flex flex-col items-center gap-4 py-2">
          <div className="flex flex-wrap items-center justify-center gap-3">
            {phases.map((ph, idx) => {
              const isSelected = activeNode?.id === ph.id;
              const statusColor =
                ph.status === "completed" || ph.status === "done"
                  ? "border-emerald-400 bg-emerald-500/15 text-emerald-300"
                  : ph.status === "failed"
                    ? "border-rose-400 bg-rose-500/20 text-rose-300"
                    : ph.status === "running" || ph.status === "waiting_gate" || ph.status === "working"
                      ? "border-cyan-400 bg-cyan-500/20 text-cyan-300"
                      : "border-white/20 bg-white/5 text-slate-400";

              return (
                <div key={ph.id} className="flex items-center gap-3">
                  <button
                    type="button"
                    onClick={() => setSelectedNodeId(ph.id)}
                    className={`cursor-pointer rounded-xl border p-3.5 text-center transition-all hover:scale-105 ${statusColor} ${
                      isSelected ? "ring-2 ring-cyan-400" : ""
                    }`}
                    style={{ minWidth: "130px" }}
                    data-testid={`dag-node-${ph.id}`}
                  >
                    <span className="block font-mono text-[10px] text-slate-400">#{idx + 1}</span>
                    <span className="mt-1 block text-xs font-semibold text-white">{ph.name}</span>
                    <span className="mt-1 inline-block rounded bg-black/40 px-1.5 py-0.5 font-mono text-[10px] uppercase">
                      {ph.status}
                    </span>
                  </button>
                  {idx < phases.length - 1 && (
                    <span className="font-mono text-xs text-cyan-400" aria-hidden>{"→"}</span>
                  )}
                </div>
              );
            })}
          </div>

          {activeNode && (
            <div className="mt-2 flex w-full items-center justify-between gap-3 rounded-xl border border-white/10 bg-black/40 p-3.5 text-xs">
              <div className="min-w-0 flex-1">
                <span className="font-semibold text-white">
                  {t(msgs.nodeDetail, { name: activeNode.name })}
                </span>
                <p className="mt-1 font-mono text-slate-300">
                  {t(msgs.nodeMeta, {
                    bot: activeNode.botName || activeNode.botId || "worker",
                    status: activeNode.status,
                  })}
                </p>
                {activeNode.result && (
                  <p className="mt-1 truncate text-slate-400">{activeNode.result}</p>
                )}
              </div>
              {activeNode.botId && onOpenBotChat && (
                <button
                  type="button"
                  onClick={() => {
                    onClose();
                    onOpenBotChat(activeNode.botId!, activeNode.taskId ? { focusTaskId: activeNode.taskId } : undefined);
                  }}
                  className="bbgo-task-mini-btn is-accent shrink-0"
                  data-testid="dag-node-open-chat"
                >
                  {t(msgs.openChat)}
                </button>
              )}
            </div>
          )}
        </div>

        <div className="mt-4 flex justify-end border-t border-white/10 pt-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            {t(msgs.close)}
          </button>
        </div>
      </div>
    </div>
  );
}
