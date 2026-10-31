import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, CheckCircle2 } from "lucide-react";
import { api } from "@/lib/api";
import { Button, Card, ErrorNote } from "@/components/ui";
import { ScheduleControls } from "@/components/wizard/ScheduleControls";
import { buildScheduleNL, scheduleFieldsFromCron, type ScheduleFreq } from "@/components/wizard/schedule";
import { cn } from "@/lib/format";
import type { ScheduleBrief } from "@/lib/types";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "work.workflows.schedule-editor.title", defaultMessage: "Lịch chạy", description: "Tiêu đề thẻ sửa lịch chạy quy trình" },
  desc: { id: "work.workflows.schedule-editor.desc", defaultMessage: "Chọn chạy thủ công hoặc để hệ thống tự chạy theo lịch.", description: "Mô tả thẻ sửa lịch chạy" },
  auto: { id: "work.workflows.schedule-editor.mode-auto", defaultMessage: "Tự động", description: "Huy hiệu chế độ lịch: tự động" },
  manual: { id: "work.workflows.schedule-editor.mode-manual", defaultMessage: "Thủ công", description: "Huy hiệu chế độ lịch: thủ công" },
  current: { id: "work.workflows.schedule-editor.current", defaultMessage: "Lịch hiện tại:", description: "Nhãn biểu thức cron hiện tại" },
  notAuto: { id: "work.workflows.schedule-editor.not-auto", defaultMessage: "Không tự động", description: "Khi chưa có biểu thức cron" },
  timezone: { id: "work.workflows.schedule-editor.timezone", defaultMessage: "Múi giờ:", description: "Nhãn múi giờ của lịch" },
  saveError: { id: "work.workflows.schedule-editor.save-error", defaultMessage: "Không cập nhật được lịch chạy. Kiểm tra nội dung lịch và thử lại.", description: "Lỗi khi lưu lịch chạy" },
  saved: { id: "work.workflows.schedule-editor.saved", defaultMessage: "Đã cập nhật lịch chạy.", description: "Thông báo đã lưu lịch chạy" },
  saving: { id: "work.workflows.schedule-editor.saving", defaultMessage: "Đang lưu…", description: "Nút đang lưu lịch" },
  save: { id: "work.workflows.schedule-editor.save", defaultMessage: "Lưu lịch chạy", description: "Nút lưu lịch chạy" },
});

type ScheduleMode = "manual" | "auto";

export function ScheduleEditor({ workflowId, schedule }: {
  workflowId: string;
  schedule: ScheduleBrief | null;
}) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<ScheduleMode>(scheduleMode(schedule));
  const initial = scheduleFieldsFromCron(schedule?.cron_expression);
  const [freq, setFreq] = useState<ScheduleFreq>(initial.freq);
  const [time, setTime] = useState(initial.time);

  useEffect(() => {
    setMode(scheduleMode(schedule));
    const fields = scheduleFieldsFromCron(schedule?.cron_expression);
    setFreq(fields.freq);
    setTime(fields.time);
  }, [schedule]);

  const save = useMutation({
    mutationFn: () => api.updateSchedule(workflowId, {
      schedule_mode: mode,
      ...(mode === "auto" ? { schedule: buildScheduleNL(freq, time) } : {}),
    }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["workflow", workflowId] }),
  });

  return (
    <Card className="mb-4 overflow-hidden p-0">
      <div className="flex flex-col gap-3 border-b border-line bg-card-2/60 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-xl bg-accent/10 text-accent">
            <CalendarClock className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 className="font-semibold text-ink">{t(MSG.title)}</h2>
            <p className="mt-0.5 text-sm text-muted">{t(MSG.desc)}</p>
          </div>
        </div>
        <span className={cn(
          "w-fit rounded-full px-2.5 py-1 text-xs font-semibold",
          mode === "auto" ? "bg-status-ok-bg text-status-ok" : "bg-line-soft text-muted",
        )}>
          {t(mode === "auto" ? MSG.auto : MSG.manual)}
        </span>
      </div>

      <div className="p-5">
        <ScheduleControls mode={mode} setMode={setMode} freq={freq} setFreq={setFreq} time={time} setTime={setTime} />

        {schedule && (
          <div className="mt-4 grid gap-2 rounded-xl border border-line bg-card-2/50 p-3 text-sm sm:grid-cols-2">
            <div><span className="text-muted">{t(MSG.current)}</span> <span className="font-mono text-xs text-ink">{schedule.cron_expression || t(MSG.notAuto)}</span></div>
            <div><span className="text-muted">{t(MSG.timezone)}</span> <span className="text-ink">{schedule.timezone}</span></div>
          </div>
        )}

        {save.isError && <div className="mt-4"><ErrorNote message={t(MSG.saveError)} /></div>}
        {save.isSuccess && (
          <p className="mt-4 flex items-center gap-2 text-sm text-status-ok" role="status">
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> {t(MSG.saved)}
          </p>
        )}

        <div className="mt-4 flex justify-end">
          <Button onClick={() => save.mutate()} disabled={save.isPending}>
            {save.isPending ? t(MSG.saving) : t(MSG.save)}
          </Button>
        </div>
      </div>
    </Card>
  );
}

function scheduleMode(schedule: ScheduleBrief | null): ScheduleMode {
  return schedule?.mode === "auto" && schedule.enabled ? "auto" : "manual";
}
