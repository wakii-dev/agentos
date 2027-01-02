import { useEffect, useMemo, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { PhaseRevision } from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.diff.title", defaultMessage: "Lịch sử phiên bản & So sánh — {phase}", description: "Tiêu đề modal so sánh các phiên bản phase DAG" },
  revA: { id: "shell.diff.rev-a", defaultMessage: "Phiên bản cũ (A)", description: "Nhãn chọn phiên bản cũ" },
  revB: { id: "shell.diff.rev-b", defaultMessage: "Phiên bản mới (B)", description: "Nhãn chọn phiên bản mới" },
  planHeading: { id: "shell.diff.plan", defaultMessage: "Kế hoạch thực thi", description: "Tiêu đề phần kế hoạch trong diff" },
  outputHeading: { id: "shell.diff.output", defaultMessage: "Đầu ra dự kiến", description: "Tiêu đề phần đầu ra trong diff" },
  risksHeading: { id: "shell.diff.risks", defaultMessage: "Rủi ro & kiểm tra", description: "Tiêu đề phần rủi ro trong diff" },
  feedbackLabel: { id: "shell.diff.feedback", defaultMessage: "Ghi chú yêu cầu sửa:", description: "Nhãn ghi chú reviewer cho phiên bản" },
  close: { id: "shell.diff.close", defaultMessage: "Đóng", description: "Nút đóng modal so sánh phiên bản" },
  noChanges: { id: "shell.diff.no-changes", defaultMessage: "Không có khác biệt giữa hai phiên bản.", description: "Thông báo khi 2 phiên bản giống nhau" },
  revOption: { id: "shell.diff.rev-option", defaultMessage: "Rev #{rev} · {time} · {actor}", description: "Nhãn mỗi mục phiên bản trong danh sách chọn" },
});

function diffLines(leftText: string, rightText: string) {
  const left = leftText ? leftText.split("\n") : [];
  const right = rightText ? rightText.split("\n") : [];
  const maxLen = Math.max(left.length, right.length);
  const rows: Array<{ left: string; right: string; changed: boolean }> = [];
  for (let i = 0; i < maxLen; i += 1) {
    const l = left[i] ?? "";
    const r = right[i] ?? "";
    rows.push({ left: l, right: r, changed: l !== r });
  }
  return rows;
}

export function PhaseDiffModal({
  open,
  phaseKey,
  revisions,
  onClose,
}: {
  open: boolean;
  phaseKey: string;
  revisions: PhaseRevision[];
  onClose: () => void;
}) {
  const [idxA, setIdxA] = useState(0);
  const [idxB, setIdxB] = useState(Math.max(0, revisions.length - 1));

  useEffect(() => {
    setIdxA(revisions.length > 1 ? revisions.length - 2 : 0);
    setIdxB(Math.max(0, revisions.length - 1));
  }, [phaseKey, revisions.length, open]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    if (open) window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const revA = revisions[idxA] ?? revisions[0];
  const revB = revisions[idxB] ?? revisions[revisions.length - 1];

  const planRows = useMemo(() => diffLines(revA?.planSummary ?? "", revB?.planSummary ?? ""), [revA, revB]);
  const outputRows = useMemo(() => diffLines(revA?.executionOutput ?? "", revB?.executionOutput ?? ""), [revA, revB]);
  const riskRows = useMemo(() => diffLines(revA?.riskNotes ?? "", revB?.riskNotes ?? ""), [revA, revB]);

  if (!open || !revA || !revB) return null;

  const renderSection = (label: string, rows: Array<{ left: string; right: string; changed: boolean }>) => {
    const hasDiff = rows.some((r) => r.changed);
    return (
      <div className="rounded-xl border border-white/10 bg-[#060a14]/85 p-3">
        <div className="mb-2 flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold text-cyan-200">{label}</h3>
          {!hasDiff && <span className="text-[10.5px] text-slate-500">{t(msgs.noChanges)}</span>}
        </div>
        <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
          <div className="overflow-x-auto rounded-lg border border-white/[0.07] bg-black/35 p-2 font-mono text-[11px]">
            {rows.map((r, i) => (
              <div
                key={`l-${i}`}
                className={`min-h-[1.25rem] whitespace-pre-wrap px-1.5 py-0.5 ${
                  r.changed ? "bg-rose-500/15 text-rose-200" : "text-slate-300"
                }`}
              >
                {r.left || " "}
              </div>
            ))}
          </div>
          <div className="overflow-x-auto rounded-lg border border-white/[0.07] bg-black/35 p-2 font-mono text-[11px]">
            {rows.map((r, i) => (
              <div
                key={`r-${i}`}
                className={`min-h-[1.25rem] whitespace-pre-wrap px-1.5 py-0.5 ${
                  r.changed ? "bg-emerald-500/15 text-emerald-200" : "text-slate-300"
                }`}
              >
                {r.right || " "}
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm"
      onClick={onClose}
      data-testid="phase-diff-modal"
    >
      <div
        className="flex max-h-[88vh] w-[min(96vw,960px)] flex-col overflow-hidden rounded-2xl border border-white/15 bg-[#0d1424]/98 p-5 text-slate-100 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-white">
            {t(msgs.title, { phase: phaseKey })}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={t(msgs.close)}
            className="cursor-pointer rounded-md border border-white/15 bg-white/8 px-2.5 py-1 text-xs text-slate-200 hover:bg-white/15"
          >
            {"×"}
          </button>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-[11px] text-slate-300">
            <span>{t(msgs.revA)}</span>
            <select
              value={idxA}
              onChange={(e) => setIdxA(Number(e.target.value))}
              className="rounded-lg border border-white/15 bg-[#060a14] px-2.5 py-1.5 text-xs text-slate-100"
              data-testid="phase-diff-select-a"
            >
              {revisions.map((r, i) => (
                <option key={r.rev} value={i}>
                  {t(msgs.revOption, {
                    rev: r.rev,
                    time: new Date(r.tsMs).toLocaleTimeString(),
                    actor: r.actor,
                  })}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-[11px] text-slate-300">
            <span>{t(msgs.revB)}</span>
            <select
              value={idxB}
              onChange={(e) => setIdxB(Number(e.target.value))}
              className="rounded-lg border border-white/15 bg-[#060a14] px-2.5 py-1.5 text-xs text-slate-100"
              data-testid="phase-diff-select-b"
            >
              {revisions.map((r, i) => (
                <option key={r.rev} value={i}>
                  {t(msgs.revOption, {
                    rev: r.rev,
                    time: new Date(r.tsMs).toLocaleTimeString(),
                    actor: r.actor,
                  })}
                </option>
              ))}
            </select>
          </label>
        </div>

        {revB.feedback && (
          <div className="mt-2.5 rounded-lg border border-amber-400/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-100">
            <strong>{t(msgs.feedbackLabel)} </strong>
            {revB.feedback}
          </div>
        )}

        <div className="mt-3 flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
          {renderSection(t(msgs.planHeading), planRows)}
          {renderSection(t(msgs.outputHeading), outputRows)}
          {renderSection(t(msgs.risksHeading), riskRows)}
        </div>

        <div className="mt-3 flex justify-end border-t border-white/10 pt-3">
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
