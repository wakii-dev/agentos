import { FREQ_LABELS, nextRunsPreview, type ScheduleFreq } from "@/components/wizard/schedule";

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
        <RunModeOption checked={mode === "manual"} onSelect={() => setMode("manual")} title="Chạy thủ công" desc="Bạn tự bấm chạy mỗi khi cần." />
        <RunModeOption checked={mode === "auto"} onSelect={() => setMode("auto")} title="Tự động theo lịch" desc="Hệ thống tự chạy đúng giờ đã chọn." />
      </div>
      {mode === "auto" && (
        <div className="mt-4 flex flex-col gap-4">
          <div className="flex flex-wrap gap-4">
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink">Tần suất</span>
              <select value={freq} onChange={(event) => setFreq(event.target.value as ScheduleFreq)} className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                {(Object.keys(FREQ_LABELS) as ScheduleFreq[]).map((value) => <option key={value} value={value}>{FREQ_LABELS[value]}</option>)}
              </select>
            </label>
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="font-medium text-ink">Giờ chạy</span>
              <input type="time" value={time} onChange={(event) => setTime(event.target.value)} className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" />
            </label>
          </div>
          <div className="rounded-xl bg-card-2 px-4 py-3">
            <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">2 lần chạy kế tiếp (dự kiến)</div>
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
