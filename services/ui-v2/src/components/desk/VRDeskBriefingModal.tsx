/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useMemo, useState } from "react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { TicketBoardRow } from "@/lib/session";
import { buildShiftBriefingText, type DeskTodoItem } from "./vrDeskTools";

interface VRDeskBriefingModalProps {
  open: boolean;
  userName: string;
  bots: BotBubble[];
  gates: PendingGate[];
  companyTasks: BotTask[];
  tickets: TicketBoardRow[];
  todos: DeskTodoItem[];
  notes: string;
  onClose: () => void;
  onSendToCenter: (text: string) => void;
  onCopySuccess: (msg: string) => void;
}

export function VRDeskBriefingModal({
  open,
  userName,
  bots,
  gates,
  companyTasks,
  tickets,
  todos,
  notes,
  onClose,
  onSendToCenter,
  onCopySuccess,
}: VRDeskBriefingModalProps) {
  const [mode, setMode] = useState<"start" | "end">(() => (new Date().getHours() < 15 ? "start" : "end"));
  const [customDraft, setCustomDraft] = useState<string | null>(null);

  const generated = useMemo(
    () =>
      buildShiftBriefingText({
        mode,
        userName,
        bots,
        gates,
        companyTasks,
        tickets,
        todos,
        notes,
      }),
    [bots, companyTasks, gates, mode, notes, tickets, todos, userName],
  );

  if (!open) return null;

  const displayedText = customDraft ?? generated;

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(displayedText);
      onCopySuccess(mode === "start" ? "Đã sao chép tóm tắt đầu ca." : "Đã sao chép báo cáo cuối ngày.");
    } catch {
      onCopySuccess("Không thể sao chép tự động — bạn có thể bôi đen và copy.");
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#04070f]/75 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Tóm tắt đầu ca và báo cáo cuối ngày"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      data-testid="vr-briefing-modal"
    >
      <div className="flex max-h-[82vh] w-full max-w-[660px] flex-col overflow-hidden rounded-2xl border border-slate-300/15 bg-[#0b1120] shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200/10 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">Tóm tắt ca làm việc</h2>
            <p className="mt-0.5 text-[11px] text-slate-400">
              Tổng hợp trực tiếp từ dữ liệu Bot, Gate, Task, Ticket và danh sách việc của bạn.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng bảng tóm tắt"
            className="rounded-lg px-2 py-1 text-base text-slate-400 hover:bg-white/10 hover:text-white"
          >
            ×
          </button>
        </div>

        <div className="flex items-center justify-between gap-2 border-b border-slate-200/10 px-4 py-2">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => {
                setMode("start");
                setCustomDraft(null);
              }}
              className={`rounded-lg border px-3 py-1 text-[11.5px] font-medium ${
                mode === "start"
                  ? "border-sky-400/50 bg-sky-500/20 text-white"
                  : "border-transparent text-slate-400 hover:bg-white/8 hover:text-slate-200"
              }`}
              data-testid="vr-briefing-start-tab"
            >
              Đầu ca
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("end");
                setCustomDraft(null);
              }}
              className={`rounded-lg border px-3 py-1 text-[11.5px] font-medium ${
                mode === "end"
                  ? "border-sky-400/50 bg-sky-500/20 text-white"
                  : "border-transparent text-slate-400 hover:bg-white/8 hover:text-slate-200"
              }`}
              data-testid="vr-briefing-end-tab"
            >
              Cuối ngày
            </button>
          </div>
          {customDraft !== null && (
            <button
              type="button"
              onClick={() => setCustomDraft(null)}
              className="text-[11px] text-slate-400 hover:text-slate-100"
            >
              Tạo lại từ dữ liệu mới
            </button>
          )}
        </div>

        <div className="min-h-0 flex-1 overflow-hidden p-4">
          <textarea
            value={displayedText}
            onChange={(e) => setCustomDraft(e.target.value)}
            rows={14}
            className="h-full max-h-[50vh] w-full resize-none rounded-xl border border-slate-200/12 bg-[#0f172a] p-3 font-mono text-[11.5px] leading-relaxed text-slate-100 outline-none focus:border-sky-400/60"
            data-testid="vr-briefing-textarea"
          />
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-200/10 px-4 py-3">
          <button
            type="button"
            onClick={() => void handleCopy()}
            className="rounded-lg border border-slate-200/15 bg-white/[0.06] px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-white/12"
          >
            Sao chép
          </button>
          <button
            type="button"
            onClick={() => {
              onSendToCenter(displayedText);
              onClose();
            }}
            className="rounded-lg border border-sky-400/50 bg-sky-500/22 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-500/32"
          >
            Đưa vào phiên chính
          </button>
        </div>
      </div>
    </div>
  );
}
