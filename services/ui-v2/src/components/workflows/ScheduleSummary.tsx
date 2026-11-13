import { CalendarClock } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { Button, Card } from "@/components/ui";
import type { ScheduleBrief } from "@/lib/types";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "work.workflows.schedule-summary.title", defaultMessage: "Lịch chạy", description: "Tiêu đề thẻ tóm tắt lịch chạy" },
  mode: { id: "work.workflows.schedule-summary.mode", defaultMessage: "Chế độ:", description: "Nhãn chế độ lịch" },
  auto: { id: "work.workflows.schedule-summary.mode-auto", defaultMessage: "Tự động", description: "Chế độ lịch: tự động" },
  manual: { id: "work.workflows.schedule-summary.mode-manual", defaultMessage: "Thủ công", description: "Chế độ lịch: thủ công" },
  cron: { id: "work.workflows.schedule-summary.cron", defaultMessage: "Lịch:", description: "Nhãn biểu thức cron" },
  timezone: { id: "work.workflows.schedule-summary.timezone", defaultMessage: "Múi giờ:", description: "Nhãn múi giờ" },
  change: { id: "work.workflows.schedule-summary.change", defaultMessage: "Thay đổi lịch chạy", description: "Nút mở trang sửa lịch chạy" },
});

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
            <h2 className="font-semibold text-ink">{t(MSG.title)}</h2>
            <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm">
              <span><span className="text-muted">{t(MSG.mode)}</span> <strong className="font-medium text-ink">{t(automatic ? MSG.auto : MSG.manual)}</strong></span>
              {automatic && schedule && (
                <>
                  <span><span className="text-muted">{t(MSG.cron)}</span> <code className="text-xs text-ink">{schedule.cron_expression}</code></span>
                  <span><span className="text-muted">{t(MSG.timezone)}</span> <strong className="font-medium text-ink">{schedule.timezone}</strong></span>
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
          {t(MSG.change)}
        </Button>
      </div>
    </Card>
  );
}
