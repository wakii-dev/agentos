/**
 * Bước "Giao việc & kích hoạt" — stepper Mô hình A (spec cowork-teach-activate-wizard):
 * 1 Tạo công việc → 2 Giao cho ai → 3 Chạy khi nào → 4 Kích hoạt. Mỗi bước lộ dần,
 * xong bước trước mới mở bước sau. Lịch có cấu trúc (freq/thứ/ngày + cuối tháng) qua
 * `scheduleSpec` helpers; giờ chọn bằng `TimeWheel`. Thuần trình bày: props vào, callback ra.
 */
import { GraduationCap, Undo2 } from "lucide-react";
import type { ReactNode } from "react";

import { Button, Card, Field } from "@/components/ui";

import type { TeachWorker } from "../ipc";
import {
  FREQ_LABELS,
  type Freq,
  type ScheduleChoice,
  WEEKDAY_LABELS,
  describeSchedule,
  scheduleChosen,
} from "./scheduleSpec";
import { TimeWheel } from "./TimeWheel";

export function TeachActivateCard({
  workers,
  workerId,
  scheduleChoice,
  busy,
  hasSteps,
  canPropose,
  proposing,
  ruleQuestionCount,
  activated,
  onPropose,
  onLoadWorkers,
  onWorker,
  onScheduleChoice,
  onActivate,
  onReset,
}: {
  workers: readonly TeachWorker[];
  workerId: string;
  scheduleChoice: ScheduleChoice;
  busy: boolean;
  /** Bản nháp đã có bước chưa (bước 1 — Tạo công việc — đã xong?). */
  hasSteps: boolean;
  /** Có đủ điều kiện để bấm "Tạo công việc" chưa (đã có phần hiểu việc). */
  canPropose: boolean;
  /** Đang gọi propose — khoá nút, đổi nhãn. */
  proposing: boolean;
  /** Số câu hỏi quy tắc chặn còn chờ — > 0 ⇒ khoá Kích hoạt (tránh 422). */
  ruleQuestionCount: number;
  /** Đã kích hoạt xong trong lượt này — hiện thẻ xác nhận cạnh nút. */
  activated: boolean;
  onPropose: () => void;
  onLoadWorkers: () => void;
  onWorker: (value: string) => void;
  onScheduleChoice: (next: ScheduleChoice) => void;
  onActivate: () => void;
  onReset: () => void;
}) {
  const proposeLabel = proposing
    ? "Đang tạo công việc…"
    : hasSteps
      ? "Tạo lại công việc"
      : "Tạo công việc";

  // Mô hình A — các bước lộ dần: xong bước trước mới mở bước sau.
  const step2Open = hasSteps; // Giao cho ai
  const step3Open = step2Open && workerId !== ""; // Chạy khi nào
  const step4Open = step3Open && scheduleChosen(scheduleChoice); // Kích hoạt

  const patch = (p: Partial<ScheduleChoice>) => onScheduleChoice({ ...scheduleChoice, ...p });

  return (
    <Card>
      <h3 className="text-sm font-semibold text-ink">Giao việc & kích hoạt</h3>
      <ol className="mt-3 flex flex-col gap-4" data-testid="teach-stepper">

        {/* Bước 1 — Tạo công việc */}
        <StepRow index={1} title="Tạo công việc" done={hasSteps} active={!hasSteps}>
          {(canPropose || hasSteps) && (
            <Button
              variant="ghost"
              data-testid="teach-propose"
              disabled={busy || proposing || !canPropose}
              onClick={onPropose}
            >
              <GraduationCap className="h-4 w-4" aria-hidden="true" />{proposeLabel}
            </Button>
          )}
          {!hasSteps && (
            <p className="text-xs text-status-warn" data-testid="teach-activate-hint" role="status">
              Cần tạo công việc trước khi kích hoạt.
            </p>
          )}
        </StepRow>

        {/* Bước 2 — Giao cho ai */}
        <StepRow index={2} title="Giao cho ai" done={step2Open && workerId !== ""} active={step2Open && workerId === ""} locked={!step2Open}>
          <Field
            label="Nhân viên số phụ trách"
            id="teach-worker"
            hint="Bắt buộc — người phụ trách quyết định quyền chạy và quyền duyệt."
          >
            <select
              id="teach-worker"
              data-testid="teach-worker"
              disabled={!step2Open}
              className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
              value={workerId}
              onFocus={() => {
                if (workers.length === 0) onLoadWorkers();
              }}
              onChange={(event) => onWorker(event.target.value)}
            >
              <option value="">— chọn nhân viên số —</option>
              {workers.map((worker) => (
                <option key={worker.worker_id} value={worker.worker_id}>
                  {worker.display_name}
                  {worker.job_role ? ` · ${worker.job_role}` : ""}
                </option>
              ))}
            </select>
          </Field>
        </StepRow>

        {/* Bước 3 — Chạy khi nào */}
        <StepRow index={3} title="Chạy khi nào" done={step3Open && scheduleChosen(scheduleChoice)} active={step3Open} locked={!step3Open}>
          <div className="flex flex-col gap-2" data-testid="teach-runmode">
            <label className="flex items-start gap-2 text-sm text-ink">
              <input
                type="radio"
                name="teach-runmode"
                data-testid="teach-runmode-manual"
                checked={scheduleChoice.mode === "manual"}
                disabled={!step3Open}
                onChange={() => patch({ mode: "manual" })}
                className="mt-1"
              />
              <span><span className="font-medium">Thủ công</span> — chỉ chạy khi anh chị bấm gọi.</span>
            </label>
            <label className="flex items-start gap-2 text-sm text-ink">
              <input
                type="radio"
                name="teach-runmode"
                data-testid="teach-runmode-auto"
                checked={scheduleChoice.mode === "auto"}
                disabled={!step3Open}
                onChange={() => patch({ mode: "auto" })}
                className="mt-1"
              />
              <span className="font-medium">Tự động theo lịch</span>
            </label>
          </div>

          {scheduleChoice.mode === "auto" && (
            <div className="mt-2 flex flex-col gap-3 rounded-xl border border-line bg-card-2 px-3 py-3" data-testid="teach-schedule-auto">
              <Field label="Tần suất" id="teach-freq">
                <select
                  id="teach-freq"
                  data-testid="teach-freq"
                  className="rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
                  value={scheduleChoice.freq}
                  onChange={(e) => patch({ freq: e.target.value as Freq })}
                >
                  {(["daily", "weekly", "monthly"] as const).map((f) => (
                    <option key={f} value={f}>{FREQ_LABELS[f]}</option>
                  ))}
                </select>
              </Field>

              {scheduleChoice.freq === "weekly" && (
                <Field label="Vào thứ" id="teach-dow">
                  <select
                    id="teach-dow"
                    data-testid="teach-dow"
                    className="rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
                    value={scheduleChoice.dayOfWeek}
                    onChange={(e) => patch({ dayOfWeek: Number(e.target.value) })}
                  >
                    {WEEKDAY_LABELS.map((lbl, i) => (
                      <option key={i} value={i}>{lbl}</option>
                    ))}
                  </select>
                </Field>
              )}

              {scheduleChoice.freq === "monthly" && (
                <Field label="Vào ngày" id="teach-dom">
                  <select
                    id="teach-dom"
                    data-testid="teach-dom"
                    className="rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
                    value={String(scheduleChoice.dayOfMonth)}
                    onChange={(e) => {
                      const v = e.target.value;
                      patch({ dayOfMonth: v === "first" || v === "last" ? v : Number(v) });
                    }}
                  >
                    <option value="first">Đầu tháng (ngày 1)</option>
                    {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => (
                      <option key={d} value={d}>Ngày {d}</option>
                    ))}
                    <option value="last">Cuối tháng</option>
                  </select>
                </Field>
              )}

              <div>
                <p className="mb-1 text-sm font-medium text-ink">Giờ chạy</p>
                <TimeWheel value={scheduleChoice.time} onChange={(t) => patch({ time: t })} />
              </div>
            </div>
          )}

          <p className="mt-2 text-xs text-muted" data-testid="teach-schedule-preview">
            {describeSchedule(scheduleChoice)}
          </p>
        </StepRow>

        {/* Bước 4 — Kích hoạt */}
        <StepRow index={4} title="Kích hoạt" done={activated} active={step4Open && !activated} locked={!step4Open}>
          {ruleQuestionCount > 0 && (
            <p className="mb-2 text-xs text-status-warn" data-testid="teach-rulequestion-gate" role="status">
              Còn {ruleQuestionCount} câu hỏi về quy tắc chưa trả lời — trả lời trong khung chat rồi tạo lại công việc.
            </p>
          )}
          <div className="flex gap-2">
            <Button
              data-testid="teach-activate"
              disabled={busy || !workerId || !hasSteps || !scheduleChosen(scheduleChoice) || ruleQuestionCount > 0}
              onClick={onActivate}
            >
              Kích hoạt công việc
            </Button>
            <Button variant="ghost" data-testid="teach-reset" onClick={onReset}>
              <Undo2 className="h-4 w-4" aria-hidden="true" />Dạy việc khác
            </Button>
          </div>
          {activated && (
            <p className="mt-2 text-xs text-status-ok" data-testid="teach-activated" role="status">
              ✓ Đã kích hoạt — xem chi tiết trên Portal.
            </p>
          )}
        </StepRow>
      </ol>
    </Card>
  );
}

/** Một dòng của stepper Mô hình A: số thứ tự + tiêu đề + trạng thái + nội dung. */
function StepRow({
  index,
  title,
  done,
  active,
  locked = false,
  children,
}: {
  index: number;
  title: string;
  done: boolean;
  active?: boolean;
  locked?: boolean;
  children: ReactNode;
}) {
  const badge = done ? "bg-status-ok-bg text-status-ok" : active ? "bg-accent/15 text-accent" : "bg-card-2 text-muted";
  return (
    <li data-testid={`teach-step-${index}`} data-step-state={done ? "done" : active ? "active" : locked ? "locked" : "idle"} className={locked ? "opacity-50" : ""}>
      <div className="flex items-center gap-2">
        <span className={`grid h-6 w-6 shrink-0 place-items-center rounded-full text-xs font-semibold ${badge}`}>
          {done ? "✓" : index}
        </span>
        <h4 className="text-sm font-semibold text-ink">{title}</h4>
      </div>
      <div className="mt-2 pl-8">{children}</div>
    </li>
  );
}
