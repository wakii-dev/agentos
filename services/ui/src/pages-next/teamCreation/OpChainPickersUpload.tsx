// UploadReceivePicker — the "Nhận file người dùng" affordance for ingest agents
// (archetype `form_upload`, identity pass-through `merge/concat` op). Bugfix
// `teams-new-form-upload-op-affordance`.
//
// WHY this exists: the BE composer (`_intake_build_parts.py::build_ingest_agent`)
// intentionally stamps a `{kind: "merge", params: {mode: "concat"}}` op onto every
// ingest agent, because a `transform` with empty `rules` is schema-invalid and
// `operations[] >= 1` is required. The upload SEMANTICS live in the agent_spec's
// `inputs[i]` where `source === "upload"` (surfaced onto the run-form FileDrop by
// `spec_workflow.derive_run_inputs`). Rendering that identity op through the
// generic MergePicker exposes technical merge/dedupe controls to authors who just
// want to say "user uploads one Excel file" — the bug. This picker instead
// surfaces the INPUT facets (name / description / accept / single-vs-multi) as
// the primary affordance, and only exposes the merge params (expected_parts /
// on_missing_part / dedupe_key / dedupe_strategy) for `file[]` (folder/multi)
// under a "nâng cao" disclosure — where they are actually meaningful.
//
// INV-2 (rules.md §3.5): this is a picker rendered THROUGH the
// ONE shared `OpChainEditorCore` — NOT a second edit surface. The container
// signals the switch via `CoreOp.uploadContext`; the container's verdict cache
// still holds `verb='merge'`, so patches emitted here re-lower through the
// SAME agentOpAdapter merge path — no fork of the lower/round-trip gate.
//
// Round-trip: on single-file (`multi=false`), no editable control is offered,
// so params stays `{mode: "concat"}` byte-identical. On multi-file
// (`multi=true`), the embedded MergePicker preserves the byte-identical
// deepEqual round-trip that MergePicker already guarantees for a concat op.
import { useState } from 'react';
import { FormattedMessage } from 'react-intl';
import { Upload, ChevronDown, ChevronRight } from 'lucide-react';
import type { UploadContext } from './OpChainEditorCore';
import type { PickerProps } from './pickerShared';
import { MergePicker } from './OpChainPickers3';

export interface UploadReceivePickerProps extends PickerProps {
  uploadContext: UploadContext;
}

export function UploadReceivePicker({
  index, op, columns, onPatch, uploadContext,
}: UploadReceivePickerProps) {
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const { name, description, accept, multi } = uploadContext;

  return (
    <div
      className="space-y-3 rounded-md border border-line-soft bg-paper-2/40 p-3"
      data-testid={`op-upload-receive-${index}`}
    >
      {/* Primary affordance header — makes it obvious this is a run-time upload step. */}
      <div className="flex items-start gap-2">
        <Upload className="h-4 w-4 mt-0.5 shrink-0 text-ink" aria-hidden="true" />
        <div className="flex-1 space-y-1">
          <p className="text-sm font-medium text-ink" data-testid={`op-upload-receive-title-${index}`}>
            <FormattedMessage
              id="team_creation.intake.uploadReceive.title"
              defaultMessage="Nhận file người dùng tải lên"
            />
          </p>
          <p className="text-xs text-muted-foreground">
            <FormattedMessage
              id="team_creation.intake.uploadReceive.hint"
              defaultMessage="Khi chạy workflow, người dùng sẽ tải file lên tại bước này qua biểu mẫu."
            />
          </p>
        </div>
      </div>

      {/* Upload intent facets from agent_spec.inputs[i] with source:"upload". */}
      <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1.5 text-xs">
        <dt className="text-muted-foreground">
          <FormattedMessage id="team_creation.intake.uploadReceive.field" defaultMessage="Tên trường tải lên" />
        </dt>
        <dd className="text-ink font-mono text-[11px]" data-testid={`op-upload-receive-name-${index}`}>
          {name}
        </dd>

        {description && (
          <>
            <dt className="text-muted-foreground">
              <FormattedMessage id="team_creation.intake.uploadReceive.description" defaultMessage="Mô tả" />
            </dt>
            <dd className="text-ink" data-testid={`op-upload-receive-description-${index}`}>
              {description}
            </dd>
          </>
        )}

        {accept && (
          <>
            <dt className="text-muted-foreground">
              <FormattedMessage id="team_creation.intake.uploadReceive.accept" defaultMessage="Định dạng chấp nhận" />
            </dt>
            <dd className="text-ink font-mono text-[11px]" data-testid={`op-upload-receive-accept-${index}`}>
              {accept}
            </dd>
          </>
        )}

        <dt className="text-muted-foreground">
          <FormattedMessage id="team_creation.intake.uploadReceive.kind" defaultMessage="Số lượng file" />
        </dt>
        <dd className="text-ink" data-testid={`op-upload-receive-kind-${index}`} data-multi={multi || undefined}>
          {multi ? (
            <FormattedMessage id="team_creation.intake.uploadReceive.multi" defaultMessage="Nhiều file / thư mục" />
          ) : (
            <FormattedMessage id="team_creation.intake.uploadReceive.single" defaultMessage="Một file duy nhất" />
          )}
        </dd>
      </dl>

      {/*
        * Advanced disclosure — only exposed for `file[]` (multi=true). For a single
        * file, expected_parts / on_missing_part / dedupe_key are semantically noise
        * (there's only ONE part) and we hide them to keep the surface friendly per
        * bugfix §2.3. For multi-file we delegate to the SAME MergePicker so its
        * round-trip byte-identical guarantee applies (preservation §3.3).
      */}
      {multi && (
        <div className="rounded border border-line-soft/60 bg-paper/40" data-testid={`op-upload-receive-advanced-${index}`}>
          <button
            type="button"
            className="flex w-full items-center gap-1.5 px-2.5 py-1.5 text-xs text-muted-foreground hover:text-ink"
            onClick={() => setAdvancedOpen((v) => !v)}
            aria-expanded={advancedOpen}
            aria-controls={`op-upload-receive-advanced-body-${index}`}
            data-testid={`op-upload-receive-advanced-toggle-${index}`}
          >
            {advancedOpen ? (
              <ChevronDown className="h-3 w-3" aria-hidden="true" />
            ) : (
              <ChevronRight className="h-3 w-3" aria-hidden="true" />
            )}
            <FormattedMessage
              id="team_creation.intake.uploadReceive.advanced"
              defaultMessage="Tùy chọn nâng cao (gộp nhiều phần / khử trùng)"
            />
          </button>
          {advancedOpen && (
            <div
              id={`op-upload-receive-advanced-body-${index}`}
              className="border-t border-line-soft/60 px-2.5 py-2"
            >
              <MergePicker index={index} op={op} columns={columns} onPatch={onPatch} />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
