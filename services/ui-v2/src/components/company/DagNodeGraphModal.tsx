import { useEffect, useMemo, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { updateTicketDag, type TicketTimelinePayload, type TimelinePhase } from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.dag.title", defaultMessage: "Sơ đồ DAG Node Graph — Ticket #{id}", description: "Tiêu đề modal sơ đồ DAG" },
  subtitle: { id: "shell.dag.subtitle", defaultMessage: "Kéo-thả đổi thứ tự và bật/tắt cạnh phụ thuộc giữa các bước thực thi DAG.", description: "Mô tả ngắn modal sơ đồ DAG" },
  nodeDetail: { id: "shell.dag.node-detail", defaultMessage: "Chi tiết Node {name}", description: "Tiêu đề chi tiết node DAG" },
  nodeMeta: { id: "shell.dag.node-meta", defaultMessage: "Bot: {bot} · Trạng thái: {status}", description: "Thông tin bot và trạng thái của node DAG" },
  openChat: { id: "shell.dag.open-chat", defaultMessage: "Mở chat bot →", description: "Mở chat với bot phụ trách phase" },
  close: { id: "shell.dag.close", defaultMessage: "Đóng sơ đồ", description: "Nút đóng modal sơ đồ DAG" },
  depsLabel: { id: "shell.dag.deps-label", defaultMessage: "Phụ thuộc vào (upstream deps):", description: "Nhãn chọn phụ thuộc upstream của node DAG" },
  depsNone: { id: "shell.dag.deps-none", defaultMessage: "Không phụ thuộc (bắt đầu độc lập)", description: "Thông báo node không có phụ thuộc" },
  saveBtn: { id: "shell.dag.save", defaultMessage: "Lưu sơ đồ DAG", description: "Nút lưu thứ tự và phụ thuộc DAG lên máy chủ" },
  savingBtn: { id: "shell.dag.saving", defaultMessage: "Đang lưu…", description: "Trạng thái đang lưu sơ đồ DAG" },
  savedMsg: { id: "shell.dag.saved", defaultMessage: "Đã lưu thứ tự và phụ thuộc DAG.", description: "Thông báo lưu DAG thành công" },
  cycleErr: { id: "shell.dag.cycle-err", defaultMessage: "Không thể lưu: phát hiện vòng lặp phụ thuộc (cycle).", description: "Lỗi phát hiện vòng lặp trong sơ đồ DAG" },
  dragHint: { id: "shell.dag.drag-hint", defaultMessage: "Mẹo: Kéo node để sắp xếp lại thứ tự ưu tiên.", description: "Gợi ý kéo thả node DAG" },
});

type EditableNode = {
  id: string;
  name: string;
  title?: string;
  status: string;
  botId?: string | null;
  botName?: string | null;
  taskId?: string | null;
  result?: string | null;
  deps: string[];
};

function hasCycle(nodes: EditableNode[]): boolean {
  const valid = new Set(nodes.map((n) => n.id));
  const adj = new Map(nodes.map((n) => [n.id, n.deps.filter((d) => valid.has(d) && d !== n.id)]));
  const visiting = new Set<string>();
  const visited = new Set<string>();
  const dfs = (id: string): boolean => {
    if (visiting.has(id)) return true;
    if (visited.has(id)) return false;
    visiting.add(id);
    for (const dep of adj.get(id) ?? []) {
      if (dfs(dep)) return true;
    }
    visiting.delete(id);
    visited.add(id);
    return false;
  };
  for (const id of valid) {
    if (dfs(id)) return true;
  }
  return false;
}

export function DagNodeGraphModal({
  open,
  onClose,
  timeline,
  orderedPhases,
  ticketId,
  onOpenBotChat,
  onDagSaved,
}: {
  open: boolean;
  onClose: () => void;
  timeline: TicketTimelinePayload | null;
  orderedPhases?: TicketTimelinePayload["phases"];
  ticketId?: string;
  onOpenBotChat?: (botId: string, opts?: { focusTaskId?: string }) => void;
  onDagSaved?: (phases: TimelinePhase[]) => void;
}) {
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [draftNodes, setDraftNodes] = useState<EditableNode[]>([]);
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    if (open) window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (!open) return;
    const sourcePhases = orderedPhases ?? timeline?.phases ?? [];
    const initialized: EditableNode[] = sourcePhases.length > 0
      ? sourcePhases.map((p, i) => ({
          id: p.key || `ph_${i}`,
          name: p.key || `step_${i}`,
          title: p.title,
          status: p.status || "pending",
          botId: p.botId ?? timeline?.ticket.bot_id ?? null,
          botName: p.botName ?? timeline?.ticket.botName ?? null,
          taskId: p.taskId ?? null,
          result: p.result ?? null,
          deps: Array.isArray(p.deps) ? [...p.deps] : [],
        }))
      : [
          { id: "b1_discover", name: "b1_discover", status: "completed", botId: "worker_1", deps: [] },
          { id: "b3_shape", name: "b3_shape", status: "running", botId: "worker_2", deps: ["b1_discover"] },
          { id: "b5_build", name: "b5_build", status: "pending", botId: "worker_3", deps: ["b3_shape"] },
          { id: "b6_verify", name: "b6_verify", status: "pending", botId: "worker_4", deps: ["b5_build"] },
        ];
    setDraftNodes(initialized);
    setSelectedNodeId(initialized[0]?.id ?? null);
    setDirty(false);
    setFeedback(null);
  }, [open, orderedPhases, ticketId, timeline]);

  const cycleDetected = useMemo(() => hasCycle(draftNodes), [draftNodes]);

  if (!open) return null;

  const activeNode = draftNodes.find((p) => p.id === selectedNodeId) ?? draftNodes[0] ?? null;
  const canPersist = Boolean(ticketId && timeline && timeline.phases.length > 0);

  const handleDropReorder = (fromId: string, toId: string) => {
    if (fromId === toId) return;
    setDraftNodes((prev) => {
      const next = [...prev];
      const fromIdx = next.findIndex((n) => n.id === fromId);
      const toIdx = next.findIndex((n) => n.id === toId);
      if (fromIdx < 0 || toIdx < 0) return prev;
      const [moved] = next.splice(fromIdx, 1);
      next.splice(toIdx, 0, moved);
      return next;
    });
    setDirty(true);
    setFeedback(null);
  };

  const toggleDep = (nodeId: string, depId: string) => {
    setDraftNodes((prev) =>
      prev.map((n) => {
        if (n.id !== nodeId || depId === nodeId) return n;
        const exists = n.deps.includes(depId);
        return { ...n, deps: exists ? n.deps.filter((d) => d !== depId) : [...n.deps, depId] };
      }),
    );
    setDirty(true);
    setFeedback(null);
  };

  const handleSave = async () => {
    if (!ticketId || saving) return;
    if (cycleDetected) {
      setFeedback({ kind: "err", text: t(msgs.cycleErr) });
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      const res = await updateTicketDag(
        ticketId,
        draftNodes.map((n) => ({ key: n.id, deps: n.deps })),
      );
      setDirty(false);
      setFeedback({ kind: "ok", text: t(msgs.savedMsg) });
      onDagSaved?.(res.phases);
    } catch (err) {
      setFeedback({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
      data-testid="dag-nodegraph-modal"
    >
      <div
        className="w-[min(95vw,780px)] overflow-hidden rounded-2xl border border-white/15 bg-[#0d1424]/98 p-5 text-slate-100 shadow-2xl"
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

        <p className="mt-3 text-[11px] text-slate-400">{t(msgs.dragHint)}</p>

        {feedback && (
          <div
            className={`mt-2.5 rounded-lg border px-3 py-2 text-xs ${
              feedback.kind === "err"
                ? "border-rose-500/40 bg-rose-500/10 text-rose-200"
                : "border-emerald-500/35 bg-emerald-500/10 text-emerald-200"
            }`}
            data-testid="dag-editor-feedback"
          >
            {feedback.text}
          </div>
        )}

        {cycleDetected && (
          <div
            className="mt-2.5 rounded-lg border border-rose-500/45 bg-rose-500/12 px-3 py-2 text-xs text-rose-200"
            data-testid="dag-cycle-warning"
          >
            {t(msgs.cycleErr)}
          </div>
        )}

        <div className="mt-4 flex flex-col items-center gap-4 py-1">
          <div className="flex flex-wrap items-center justify-center gap-3">
            {draftNodes.map((ph, idx) => {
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
                <div key={ph.id} className="flex items-center gap-2.5">
                  <button
                    type="button"
                    draggable
                    onDragStart={() => setDraggingId(ph.id)}
                    onDragEnd={() => setDraggingId(null)}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={() => {
                      if (draggingId) handleDropReorder(draggingId, ph.id);
                      setDraggingId(null);
                    }}
                    onClick={() => setSelectedNodeId(ph.id)}
                    className={`cursor-grab rounded-xl border p-3 text-center transition-all hover:scale-[1.03] active:cursor-grabbing ${statusColor} ${
                      isSelected ? "ring-2 ring-cyan-400" : ""
                    } ${draggingId === ph.id ? "opacity-60" : ""}`}
                    style={{ minWidth: "136px" }}
                    data-testid={`dag-node-${ph.id}`}
                  >
                    <span className="block font-mono text-[10px] text-slate-400">{`#${idx + 1} ⋮⋮`}</span>
                    <span className="mt-1 block text-xs font-semibold text-white">{ph.name}</span>
                    <span className="mt-1 inline-block rounded bg-black/40 px-1.5 py-0.5 font-mono text-[10px] uppercase">
                      {ph.status}
                    </span>
                    {ph.deps.length > 0 && (
                      <span className="mt-1 block font-mono text-[9.5px] text-cyan-200/80">
                        {`← ${ph.deps.join(", ")}`}
                      </span>
                    )}
                  </button>
                  {idx < draftNodes.length - 1 && (
                    <span className="font-mono text-xs text-cyan-400" aria-hidden>{"→"}</span>
                  )}
                </div>
              );
            })}
          </div>

          {activeNode && (
            <div className="mt-1 flex w-full flex-col gap-3 rounded-xl border border-white/10 bg-black/40 p-3.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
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

              <div className="border-t border-white/10 pt-2.5">
                <span className="block text-[11px] font-medium text-slate-300">{t(msgs.depsLabel)}</span>
                <div className="mt-2 flex flex-wrap gap-2">
                  {draftNodes
                    .filter((n) => n.id !== activeNode.id)
                    .map((candidate) => {
                      const checked = activeNode.deps.includes(candidate.id);
                      return (
                        <label
                          key={candidate.id}
                          className={`flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] transition-colors ${
                            checked
                              ? "border-cyan-400/50 bg-cyan-500/15 text-cyan-100"
                              : "border-white/10 bg-white/[0.04] text-slate-300 hover:border-white/25"
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleDep(activeNode.id, candidate.id)}
                            className="h-3.5 w-3.5 accent-cyan-400"
                            data-testid={`dag-dep-${activeNode.id}-${candidate.id}`}
                          />
                          <span className="font-mono">{candidate.name}</span>
                        </label>
                      );
                    })}
                </div>
                {activeNode.deps.length === 0 && (
                  <p className="mt-1.5 text-[11px] text-slate-500">{t(msgs.depsNone)}</p>
                )}
              </div>
            </div>
          )}
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-white/10 pt-3">
          {canPersist && (
            <button
              type="button"
              disabled={!dirty || cycleDetected || saving}
              onClick={() => void handleSave()}
              className="cursor-pointer rounded-lg border border-emerald-400/45 bg-emerald-500/18 px-4 py-2 text-xs font-semibold text-emerald-100 hover:bg-emerald-500/28 disabled:opacity-45"
              data-testid="dag-save-btn"
            >
              {saving ? t(msgs.savingBtn) : t(msgs.saveBtn)}
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            className="cursor-pointer rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            {t(msgs.close)}
          </button>
        </div>
      </div>
    </div>
  );
}
