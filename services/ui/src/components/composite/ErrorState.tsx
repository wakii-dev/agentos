import { useIntl } from "react-intl";
import { AlertCircle } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface Props {
  title?: string;
  message?: string;
  onRetry?: () => void;
  className?: string;
}

export function ErrorState({ title, message, onRetry, className }: Props) {
  const intl = useIntl();
  const resolvedTitle = title ?? intl.formatMessage({ id: "common.error.title" });
  return (
    <div className={cn("flex flex-col items-center justify-center py-12 text-center", className)} role="alert">
      <AlertCircle className="mb-3 h-10 w-10 text-status-err" aria-hidden />
      <h3 className="text-lg font-medium text-destructive">{resolvedTitle}</h3>
      {message && <p className="mt-1 text-sm text-muted-foreground max-w-sm">{message}</p>}
      {onRetry && (
        <Button variant="outline" size="sm" className="mt-4" onClick={onRetry}>
          {intl.formatMessage({ id: "common.retry" })}
        </Button>
      )}
    </div>
  );
}
