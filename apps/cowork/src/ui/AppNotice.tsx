/**
 * One line at the top of the app that the person can put away. `error` is for what
 * stopped something they asked for; `quiet` for what they can ignore. The code a
 * support request needs sits under "Chi tiết", never in the sentence.
 */
import { X } from "lucide-react";

export function AppNotice({ message, detail, tone = "error", testId, onClose }: {
  message: string;
  detail?: string | null;
  tone?: "error" | "quiet";
  testId?: string;
  onClose: () => void;
}) {
  return (
    <div data-testid={testId} role={tone === "error" ? "alert" : "status"}
      className={`flex items-start justify-between gap-3 rounded-xl px-4 py-1 text-sm ${
        tone === "error" ? "bg-status-err-bg text-status-err" : "bg-card-2 text-muted"}`}>
      <div className="flex min-h-8 min-w-0 flex-wrap items-center gap-x-3 break-words [overflow-wrap:anywhere]">
        <span>{message}</span>
        {detail && (
          <details className="text-xs">
            <summary className="cursor-pointer select-none rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">Chi tiết</summary>
            {detail}
          </details>
        )}
      </div>
      <button type="button" aria-label="Đóng thông báo" onClick={onClose}
        className="-mr-2 grid h-8 w-8 shrink-0 cursor-pointer place-items-center rounded-lg hover:bg-ink/5 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
        <X className="h-4 w-4" aria-hidden="true" />
      </button>
    </div>
  );
}
