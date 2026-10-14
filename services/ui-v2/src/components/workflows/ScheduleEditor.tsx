import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, CheckCircle2 } from "lucide-react";
import { api } from "@/lib/api";
import { Button, Card, ErrorNote } from "@/components/ui";
import { ScheduleControls } from "@/components/wizard/ScheduleControls";
import { buildScheduleNL, scheduleFieldsFromCron, type ScheduleFreq } from "@/components/wizard/schedule";
import { cn } from "@/lib/format";
import type { ScheduleBrief } from "@/lib/types";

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
            <h2 className="font-semibold text-ink">Lịch chạy</h2>
            <p className="mt-0.5 text-sm text-muted">Chọn chạy thủ công hoặc để hệ thống tự chạy theo lịch.</p>
          </div>
        </div>
        <span className={cn(
          "w-fit rounded-full px-2.5 py-1 text-xs font-semibold",
          mode === "auto" ? "bg-status-ok-bg text-status-ok" : "bg-line-soft text-muted",
        )}>
          {mode === "auto" ? "Tự động" : "Thủ công"}
        </span>
      </div>

      <div className="p-5">
        <ScheduleControls mode={mode} setMode={setMode} freq={freq} setFreq={setFreq} time={time} setTime={setTime} />

        {schedule && (
          <div className="mt-4 grid gap-2 rounded-xl border border-line bg-card-2/50 p-3 text-sm sm:grid-cols-2">
            <div><span className="text-muted">Lịch hiện tại:</span> <span className="font-mono text-xs text-ink">{schedule.cron_expression || "Không tự động"}</span></div>
            <div><span className="text-muted">Múi giờ:</span> <span className="text-ink">{schedule.timezone}</span></div>
          </div>
        )}

        {save.isError && <div className="mt-4"><ErrorNote message="Không cập nhật được lịch chạy. Kiểm tra nội dung lịch và thử lại." /></div>}
        {save.isSuccess && (
          <p className="mt-4 flex items-center gap-2 text-sm text-status-ok" role="status">
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Đã cập nhật lịch chạy.
          </p>
        )}

        <div className="mt-4 flex justify-end">
          <Button onClick={() => save.mutate()} disabled={save.isPending}>
            {save.isPending ? "Đang lưu…" : "Lưu lịch chạy"}
          </Button>
        </div>
      </div>
    </Card>
  );
}

function scheduleMode(schedule: ScheduleBrief | null): ScheduleMode {
  return schedule?.mode === "auto" && schedule.enabled ? "auto" : "manual";
}
