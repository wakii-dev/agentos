/**
 * One upload field (MR !394 Package 2A.3 split).
 *
 * Shared by the params step (generic flow, `accept` derived from the input facet) and
 * the offline upload step (fixed `accept`) so both keep byte-identical markup instead
 * of two copies. Markup moved verbatim from the pre-split RunNew.tsx owner; the list
 * `key` now sits on this element at the call site.
 */
import { useIntl } from "react-intl";
import { Check } from "lucide-react";
import { Label } from "@/components/ui/label";
import { FileDrop } from "@/components/composite/FileDrop";
import { inputHint, inputLabel } from "./runNewInputs";
import { runFieldDescribedBy, runFieldErrorId, runFieldHintId } from "./runNewFieldA11y";
import type { RunInputDef } from "./runNewTypes";

export function RunNewFileField({
  inp,
  uploads,
  handleUpload,
  accept,
  invalid = false,
}: {
  inp: RunInputDef;
  uploads: Record<string, string | string[]>;
  handleUpload: (name: string, files: File[]) => void | Promise<void>;
  accept: string;
  invalid?: boolean;
}) {
  const intl = useIntl();
  return (
    <div className="space-y-1">
      <Label htmlFor={`file-${inp.name}`}>
        {inputLabel(intl, inp.name)}
        {inp.required && <span className="text-destructive ml-1">*</span>}
      </Label>
      <FileDrop
        id={`file-${inp.name}`}
        onFiles={(files) => handleUpload(inp.name, files)}
        multiple={inp.type === "file[]"}
        accept={accept}
        aria-invalid={invalid || undefined}
        aria-describedby={runFieldDescribedBy(inp.name, invalid)}
      />
      {uploads[inp.name] && (
        <p className="text-xs text-status-ok flex items-center gap-1">
          <Check size={12} strokeWidth={2} />
          {intl.formatMessage(
            { id: "runNew.v2.uploaded" },
            { count: Array.isArray(uploads[inp.name]) ? (uploads[inp.name] as string[]).length : 1 },
          )}
        </p>
      )}
      <p id={runFieldHintId(inp.name)} className="text-xs text-muted-foreground">
        {inputHint(intl, inp.name, inp.description)}
      </p>
      {invalid && (
        <p id={runFieldErrorId(inp.name)} className="text-xs text-destructive">
          {intl.formatMessage({ id: "runNew.v2.missingRequired" })}
        </p>
      )}
    </div>
  );
}
