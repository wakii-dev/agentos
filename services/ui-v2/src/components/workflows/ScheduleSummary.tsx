import { CalendarClock } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { Button, Card } from "@/components/ui";
import type { ScheduleBrief } from "@/lib/types";

export function ScheduleSummary({ workflowId, schedule }: {
  workflowId: string;
  schedule: ScheduleBrief | null;
}) {
  const navigate = useNavigate();
  const automatic = schedule?.mode === "auto" && schedule.enabled;

  return (
    <Card className="mb-4">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div className="flex items-start gap-3">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent/10 text-accent">
            <CalendarClock className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 className="font-semibold text-ink">Lịch chạy</h2>
            <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm">
              <span><span className="text-muted">Chế độ:</span> <strong className="font-medium text-ink">{automatic ? "Tự động" : "Thủ công"}</strong></span>
              {automatic && schedule && (
                <>
                  <span><span className="text-muted">Lịch:</span> <code className="text-xs text-ink">{schedule.cron_expression}</code></span>
                  <span><span className="text-muted">Múi giờ:</span> <strong className="font-medium text-ink">{schedule.timezone}</strong></span>
                </>
              )}
            </div>
          </div>
        </div>
        <Button
          variant="ghost"
          className="shrink-0"
          onClick={() => navigate(`/workflows/${encodeURIComponent(workflowId)}/detail`)}
        >
          Thay đổi lịch chạy
        </Button>
      </div>
    </Card>
  );
}
