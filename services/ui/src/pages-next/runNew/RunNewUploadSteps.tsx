/**
 * RunNew offline (upload) steps — file upload + column mapping (MR !394 Package 2A.3
 * split). These two steps only exist for a session-requiring workflow running in
 * upload mode, which is why they are indexes 1 and 2 of the four-step wizard. Markup
 * moved verbatim from the pre-split RunNew.tsx owner; the mutation object is now
 * passed in as `previewPending` + `startPreview` instead of being read inline.
 */
import { useIntl } from "react-intl";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { MappingMatcher } from "@/components/composite/MappingMatcher";
import { RunNewFileField } from "./RunNewFileField";
import type { PreviewData, PreviewFileInfo, RunInputDef } from "./runNewTypes";

export function RunNewUploadStep({
  fileInputs,
  uploads,
  missingUploads,
  handleUpload,
  startPreview,
  setStep,
}: {
  fileInputs: RunInputDef[];
  uploads: Record<string, string | string[]>;
  missingUploads: string[];
  handleUpload: (name: string, files: File[]) => void | Promise<void>;
  startPreview: () => void;
  setStep: (step: number) => void;
}) {
  const intl = useIntl();
  return (
    <Card>
      <CardHeader><CardTitle>{intl.formatMessage({ id: "runNew.step.files" })}</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        {fileInputs.map((inp) => (
          <RunNewFileField
            key={inp.name}
            inp={inp}
            uploads={uploads}
            invalid={missingUploads.includes(inp.name)}
            handleUpload={handleUpload}
            accept=".xlsx,.xls,.csv,.pdf"
          />
        ))}
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => setStep(0)}>
            {intl.formatMessage({ id: "runNew.action.back" })}
          </Button>
          <Button onClick={() => { startPreview(); setStep(2); }} disabled={missingUploads.length > 0}>
            {intl.formatMessage({ id: "runNew.action.next" })}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

export function RunNewMappingStep({
  preview,
  previewPending,
  startPreview,
  matchColumn,
  setStep,
}: {
  preview: PreviewData | null;
  previewPending: boolean;
  startPreview: () => void;
  matchColumn: (sourceId: string, targetId: string) => void;
  setStep: (step: number) => void;
}) {
  const intl = useIntl();
  return (
    <Card>
      <CardHeader><CardTitle>{intl.formatMessage({ id: "runNew.step.mapping" })}</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        {previewPending && (
          <p className="text-sm">{intl.formatMessage({ id: "runNew.v2.analyzing" })}</p>
        )}
        {preview && (
          <MappingMatcher
            sources={(preview.detected?.cqt_files || []).flatMap((f: PreviewFileInfo) => (f.columns || []).map((c: string) => ({ id: c, label: c })))}
            targets={(preview.targets?.cqt || []).map((t: string) => ({ id: t, label: t }))}
            onMatch={matchColumn}
          />
        )}
        {!preview && !previewPending && (
          <p className="text-sm text-muted-foreground">
            {intl.formatMessage({ id: "runNew.v2.analyzeHint" })}
          </p>
        )}
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => setStep(1)}>
            {intl.formatMessage({ id: "runNew.action.back" })}
          </Button>
          <Button variant="outline" onClick={() => startPreview()} disabled={previewPending}>
            {intl.formatMessage({ id: "runNew.v2.reanalyze" })}
          </Button>
          <Button onClick={() => setStep(3)}>
            {intl.formatMessage({ id: "runNew.action.next" })}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
