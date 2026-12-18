/** What stands where the buttons of an answered card were (#3300): it takes one answer. */
import { CheckCircle2, CircleSlash } from "lucide-react";

import type { ConfirmDecision } from "./useCoworkChat";

export function ConfirmAnswered({ decision }: { decision: ConfirmDecision }) {
  const approved = decision === "approve";
  const Icon = approved ? CheckCircle2 : CircleSlash;
  return (
    <p role="status" data-testid="confirm-answered" data-decision={decision}
      className={`flex items-center gap-1.5 text-sm font-medium ${approved ? "text-status-ok" : "text-muted"}`}>
      <Icon className="h-4 w-4" aria-hidden="true" />{approved ? "Đã xác nhận" : "Đã huỷ"}
    </p>
  );
}
