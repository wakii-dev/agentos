import { FREQ_LABELS, nextRunsPreview, type ScheduleFreq } from "@/components/wizard/schedule";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  manualTitle: { id: "teach.schedule-controls.manual-title", defaultMessage: "Chạy thủ công", description: "Lựa chọn chế độ chạy thủ công" },
  manualDesc: { id: "teach.schedule-controls.manual-desc", defaultMessage: "Bạn tự bấm chạy mỗi khi cần.", description: "Mô tả chế độ chạy thủ công" },
  autoTitle: { id: "teach.schedule-controls.auto-title", defaultMessage: "Tự động theo lịch", description: "Lựa chọn chế độ chạy theo lịch" },
  autoDesc: { id: "teach.schedule-controls.auto-desc", defaultMessage: "Hệ thống tự chạy đúng giờ đã chọn.", description: "Mô tả chế độ chạy theo lịch" },
  freq: { id: "teach.schedule-controls.freq", defaultMessage: "Tần suất", description: "Nhãn ô chọn tần suất lịch" },
  time: { id: "teach.schedule-controls.time", defaultMessage: "Giờ chạy", description: "Nhãn ô giờ chạy" },
  nextRuns: { id: "teach.schedule-controls.next-runs", defaultMessage: "2 ca làm kế tiếp (dự kiến)", description: "Tiêu đề xem trước 2 ca làm kế tiếp tính phía client" },
});

export function ScheduleControls({ mode, setMode, freq, setFreq, time, setTime }: {
  mode: "manual" | "auto";
  setMode: (value: "manual" | "auto") => void;
  freq: ScheduleFreq;
  setFreq: (value: ScheduleFreq) => void;
  time: string;
  setTime: (value: string) => void;
}) {
  const runs = mode === "auto" ? nextRunsPreview(freq, time) : [];
  return (
    <>
      <div className="grid grid-cols-2 gap-2">
        <RunModeOption checked={mode === "manual"} onSelect={() => setMode("manual")} title={t(MSG.manualTitle)} desc={t(MSG.manualDesc)} />
        <RunModeOption checked={mode === "auto"} onSelect={() => setMode("auto")} title={t(MSG.autoTitle)} desc={t(MSG.autoDesc)} />
      </div>
      {mode === "auto" && (
        <div className="mt-4 flex flex-col gap-4">
          <div className="flex flex-wrap gap-4">
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink">{t(MSG.freq)}</span>
              <select value={freq} onChange={(event) => setFreq(event.target.value as ScheduleFreq)} className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                {(Object.keys(FREQ_LABELS) as ScheduleFreq[]).map((value) => <option key={value} value={value}>{t(FREQ_LABELS[value])}</option>)}
              </select>
            </label>
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink">{t(MSG.time)}</span>
              <input type="time" value={time} onChange={(event) => setTime(event.target.value)} className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" />
            </label>
          </div>
          <div className="rounded-xl bg-card-2 px-4 py-3">
            <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.nextRuns)}</div>
            {runs.map((run, index) => <div key={index} className="flex items-center gap-2 py-0.5 text-sm text-ink"><span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />{run}</div>)}
          </div>
        </div>
      )}
    </>
  );
}

function RunModeOption({ checked, onSelect, title, desc }: {
  checked: boolean;
  onSelect: () => void;
  title: string;
  desc: string;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line px-4 py-3 transition hover:border-accent has-[:checked]:border-accent has-[:checked]:bg-status-info-bg">
      <input type="radio" name="runmode" checked={checked} onChange={onSelect} className="mt-1 h-4 w-4 accent-accent" />
      <span><span className="block text-sm font-semibold text-ink">{title}</span><span className="block text-xs text-muted">{desc}</span></span>
    </label>
  );
}
