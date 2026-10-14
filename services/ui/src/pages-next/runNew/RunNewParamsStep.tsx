/**
 * RunNew step 0 — declared parameters (MR !394 Package 2A.3 split).
 *
 * Markup moved verbatim from the pre-split RunNew.tsx owner: enum → Select, date →
 * DatePicker, everything else → Input, each with its humanized label/hint fallback.
 * Generic (session-less) workflows keep rendering their upload fields inline here.
 */
import { useIntl } from "react-intl";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { DatePicker } from "@/components/composite/DatePicker";
import { acceptAttr, enumOptions, inputHint, inputLabel } from "./runNewInputs";
import { RunNewFileField } from "./RunNewFileField";
import { runFieldDescribedBy, runFieldErrorId, runFieldHintId } from "./runNewFieldA11y";
import type { DateRangeViolation } from "@/lib/dateRange";
import type { RunInputDef } from "./runNewTypes";

export function RunNewParamsStep({
  requiresSessions,
  visibleInputs,
  fileInputs,
  values,
  uploads,
  missingRequiredInputs,
  dateRangeViolations,
  updateValue,
  handleUpload,
  setStep,
}: {
  requiresSessions: boolean;
  visibleInputs: RunInputDef[];
  fileInputs: RunInputDef[];
  values: Record<string, unknown>;
  uploads: Record<string, string | string[]>;
  missingRequiredInputs: string[];
  dateRangeViolations: DateRangeViolation[];
  updateValue: (name: string, v: unknown) => void;
  handleUpload: (name: string, files: File[]) => void | Promise<void>;
  setStep: (step: number) => void;
}) {
  const intl = useIntl();
  return (
    <Card>
      <CardHeader><CardTitle>{intl.formatMessage({ id: "runNew.step.params" })}</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        {visibleInputs.map((inp) => {
          const missing = missingRequiredInputs.includes(inp.name);
          const dateViolation = dateRangeViolations.find(
            (violation) => violation.fromKey === inp.name || violation.toKey === inp.name,
          );
          const invalid = missing || dateViolation !== undefined;
          return (
          <div key={inp.name} className="space-y-1">
            <Label htmlFor={`inp-${inp.name}`}>
              {inputLabel(intl, inp.name)}
              {inp.required && <span className="text-destructive ml-1">*</span>}
            </Label>
            {inp.type === "enum" ? (
              <Select
                value={String(values[inp.name] ?? inp.default ?? "")}
                onValueChange={(v) => updateValue(inp.name, v)}
              >
                <SelectTrigger
                  id={`inp-${inp.name}`}
                  aria-invalid={invalid || undefined}
                  aria-describedby={runFieldDescribedBy(inp.name, invalid)}
                >
                  <SelectValue placeholder="--" />
                </SelectTrigger>
                <SelectContent>
                  {enumOptions(inp.values).map((v) => <SelectItem key={v} value={v}>{v}</SelectItem>)}
                </SelectContent>
              </Select>
            ) : inp.type === "date" ? (
              <DatePicker
                id={`inp-${inp.name}`}
                value={String(values[inp.name] ?? "")}
                onChange={(v) => updateValue(inp.name, v)}
                ariaLabel={inputLabel(intl, inp.name)}
                aria-invalid={invalid || undefined}
                aria-describedby={runFieldDescribedBy(inp.name, invalid)}
              />
            ) : (
              <Input
                id={`inp-${inp.name}`}
                type={inp.format === "uri" ? "url" : "text"}
                value={String(values[inp.name] ?? "")}
                onChange={(e) => updateValue(inp.name, e.target.value)}
                required={inp.required}
                aria-invalid={invalid || undefined}
                aria-describedby={runFieldDescribedBy(inp.name, invalid)}
              />
            )}
            <p id={runFieldHintId(inp.name)} className="text-xs text-muted-foreground">
              {inputHint(intl, inp.name, inp.description)}
            </p>
            {invalid && (
              <p id={runFieldErrorId(inp.name)} className="text-xs text-destructive">
                {dateViolation
                  ? intl.formatMessage(
                    { id: "runNew.v2.invalidDateRange" },
                    {
                      from: inputLabel(intl, dateViolation.fromKey),
                      to: inputLabel(intl, dateViolation.toKey),
                    },
                  )
                  : intl.formatMessage({ id: "runNew.v2.missingRequired" })}
              </p>
            )}
          </div>
          );
        })}
        {/* File inputs render inline in the params step for GENERIC workflows
            (e.g. an upload-source fetch agent's file[]); a session-gated (tax)
            workflow keeps its dedicated upload + mapping steps below. */}
        {!requiresSessions && fileInputs.map((inp) => (
          <RunNewFileField
            key={inp.name}
            inp={inp}
            uploads={uploads}
            invalid={missingRequiredInputs.includes(inp.name)}
            handleUpload={handleUpload}
            accept={acceptAttr(inp.accept) || ".xlsx,.xls,.csv,.pdf"}
          />
        ))}
        {visibleInputs.length === 0 && (requiresSessions || fileInputs.length === 0) && (
          <p className="text-sm text-muted-foreground">
            {intl.formatMessage({ id: "runNew.v2.noParams" })}
          </p>
        )}
        <div className="flex justify-end">
          <Button onClick={() => setStep(1)}>
            {intl.formatMessage({ id: "runNew.action.next" })}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
