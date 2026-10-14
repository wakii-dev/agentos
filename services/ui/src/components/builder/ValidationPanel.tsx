import { useIntl } from "react-intl";
import { AlertCircle } from "lucide-react";

interface Props {
  errors: string[];
}

export function ValidationPanel({ errors }: Props) {
  const intl = useIntl();

  if (errors.length === 0) return null;

  return (
    <div className="border-t p-4">
      <div className="flex items-center gap-2 mb-2">
        <AlertCircle className="h-4 w-4 text-status-err" />
        <span className="text-xs font-semibold uppercase text-status-err">
          {intl.formatMessage({ id: "builder.validation.title", defaultMessage: "Validation" })}
        </span>
        <span className="text-xs text-muted-foreground">({errors.length})</span>
      </div>
      <ul className="space-y-1 text-xs text-status-err list-disc pl-4">
        {errors.map((err, i) => (
          <li key={i}>{err}</li>
        ))}
      </ul>
    </div>
  );
}
