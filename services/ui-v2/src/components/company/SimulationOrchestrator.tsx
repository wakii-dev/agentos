/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState } from "react";
import type { BotBubble } from "@/lib/companyTypes";
import { dispatchTask } from "@/lib/session";

export function SimulationOrchestrator({
  bots = [],
  orgId,
  onClose,
  onOpenBotChat,
}: {
  bots?: BotBubble[];
  orgId?: string;
  onClose: () => void;
  onOpenBotChat?: (botId: string, opts?: { focusTaskId?: string | null }) => void;
}) {
  const chatBots = bots.filter((b) => b.kind !== "terminal");
  const [selectedBotId, setSelectedBotId] = useState<string>(chatBots[0]?.id ?? "");
  const [title, setTitle] = useState("Kiểm tra luồng DAG & đồng bộ workspace");
  const [spec, setSpec] = useState(
    "Kiểm tra trạng thái repository hiện tại, xác minh các kiểm thử cơ bản và báo cáo kết quả trong phòng chat.",
  );
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createdTask, setCreatedTask] = useState<{
    taskId: string;
    title: string;
    status: string;
    botId?: string;
  } | null>(null);

  async function handleDispatch(e: React.FormEvent) {
    e.preventDefault();
    if (!spec.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const targetBot = selectedBotId || chatBots[0]?.id || undefined;
      const task = await dispatchTask({
        title: title.trim() || undefined,
        spec: spec.trim(),
        botId: targetBot,
        orgId,
      });
      setCreatedTask({
        taskId: task.taskId,
        title: task.title,
        status: task.status,
        botId: task.botId || targetBot,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể giao task kiểm thử DAG");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
      data-testid="simulation-orchestrator-modal"
    >
      <div
        className="w-[min(94vw,580px)] overflow-hidden rounded-2xl border border-white/15 bg-[#0d1424]/98 p-5 text-slate-100 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wide text-white">
              Điều phối & Chạy thử DAG thật
            </h2>
            <p className="mt-0.5 text-xs text-slate-400">
              Giao một tác vụ kiểm tra thật tới hàng đợi Orca/DAG trên {chatBots.length} bot chat khả dụng.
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

        <form onSubmit={(e) => void handleDispatch(e)} className="mt-4 flex flex-col gap-3">
          <div>
            <label className="mb-1 block text-xs text-slate-400">Chọn Bot thực thi</label>
            <select
              value={selectedBotId}
              onChange={(e) => setSelectedBotId(e.target.value)}
              disabled={chatBots.length === 0 || submitting}
              className="bbgo-chip bbgo-select w-full"
              data-testid="sim-bot-select"
            >
              {chatBots.length === 0 ? (
                <option value="">Không có bot chat đang hoạt động</option>
              ) : (
                chatBots.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} ({b.status}) — {b.repo}
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs text-slate-400">Tiêu đề tác vụ</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              disabled={submitting}
              className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-xs text-white outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs text-slate-400">Đặc tả kiểm thử</label>
            <textarea
              rows={3}
              required
              value={spec}
              onChange={(e) => setSpec(e.target.value)}
              disabled={submitting}
              className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-xs text-white outline-none"
            />
          </div>

          {error && (
            <p className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
              {error}
            </p>
          )}

          {createdTask && (
            <div className="flex items-center justify-between gap-2 rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-3 py-2.5 text-xs text-emerald-200">
              <div className="min-w-0">
                <p className="font-semibold">Đã tạo task {createdTask.taskId} ({createdTask.status})</p>
                <p className="truncate text-[11px] opacity-85">{createdTask.title}</p>
              </div>
              {createdTask.botId && onOpenBotChat && (
                <button
                  type="button"
                  onClick={() => {
                    const target = createdTask.botId!;
                    onClose();
                    onOpenBotChat(target, { focusTaskId: createdTask.taskId });
                  }}
                  className="shrink-0 cursor-pointer rounded-md border border-emerald-400/50 bg-emerald-500/25 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500/40"
                >
                  Mở chat →
                </button>
              )}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="cursor-pointer rounded-lg border border-white/15 bg-white/10 px-4 py-2 text-xs font-semibold text-white hover:bg-white/20"
            >
              Đóng
            </button>
            <button
              type="submit"
              disabled={submitting || chatBots.length === 0}
              className="cursor-pointer rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
              data-testid="start-simulation-btn"
            >
              {submitting ? "Đang điều phối…" : "Giao task DAG thật"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
