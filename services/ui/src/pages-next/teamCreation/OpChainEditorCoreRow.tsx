import type { ReactNode } from 'react';
import { useIntl } from 'react-intl';
import { ChevronDown, ChevronUp, Trash2 } from 'lucide-react';
import type { IntakeTransform } from '@/lib/api';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  FilterPicker,
  GroupPicker,
  JoinPicker,
  ReconcilePicker,
} from './OpChainPickers';
import {
  DerivePicker,
  NormalizePicker,
  PivotPicker,
  RawParams,
  UnpivotPicker,
} from './OpChainPickers2';
import { ReportOutputPicker } from './ReportOutputPicker';
import {
  CastPicker,
  DedupePicker,
  MergePicker,
  RenamePicker,
  UnionPicker,
} from './OpChainPickers3';
import { UploadReceivePicker } from './OpChainPickersUpload';
import { ExtractFieldsPicker } from './ExtractFieldsPicker';
import type { CoreOp } from './OpChainEditorCoreTypes';

interface OpChainEditorCoreRowProps {
  index: number;
  displayIndex?: number;
  op: CoreOp;
  columns: string[];
  columnLabels?: Record<string, string>;
  columnMeta?: Record<string, { is_datetime?: boolean }>;
  isFirst: boolean;
  isLast: boolean;
  readOnly: boolean;
  onPatch: (index: number, params: Record<string, unknown>) => void;
  onRemove: (index: number) => void;
  onMove: (from: number, to: number) => void;
  onUploadHint?: (index: number) => void;
  renderOpLead?: (index: number, op: CoreOp) => ReactNode;
  renderOpExtras?: (index: number, op: CoreOp) => ReactNode;
  invalid?: boolean;
}

export function OpChainEditorCoreRow({
  index,
  displayIndex = index,
  op,
  columns,
  columnLabels,
  columnMeta,
  isFirst,
  isLast,
  readOnly,
  onPatch,
  onRemove,
  onMove,
  onUploadHint,
  renderOpLead,
  renderOpExtras,
  invalid = false,
}: OpChainEditorCoreRowProps) {
  const intl = useIntl();
  const pickerOp: IntakeTransform = {
    op: op.badge,
    params: op.params,
    description: op.description,
  };
  const patch = (params: Record<string, unknown>) => onPatch(index, params);
  const hint = onUploadHint ? () => onUploadHint(index) : undefined;
  const showPicker = op.editable && op.verb !== null;

  return (
    <li
      data-testid={`op-row-${index}`}
      data-kind={op.verb ?? 'readonly'}
      data-invalid={invalid || undefined}
      className={`rounded-md border px-3 py-2.5 text-sm space-y-2 ${
        invalid
          ? 'border-status-err-border bg-status-err-bg'
          : 'border-line-soft bg-paper-2/30'
      }`}
    >
      <div className="flex items-center gap-2">
        <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
          {displayIndex + 1}.
        </span>
        <Badge variant="outline" className="text-[10px] px-1.5 py-0">
          {op.badge}
        </Badge>
        {op.description && (
          <span className="text-xs text-muted-foreground truncate flex-1">
            {op.description}
          </span>
        )}
        {!readOnly && (
          <div className="flex items-center gap-0.5 ml-auto">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-6 w-6 p-0 text-muted-foreground hover:text-ink disabled:opacity-30"
              onClick={() => onMove(index, index - 1)}
              disabled={isFirst}
              data-testid={`op-move-up-${index}`}
              aria-label={intl.formatMessage({
                id: 'team_creation.intake.opChain.moveUp',
                defaultMessage: 'Chuyển lên',
              })}
            >
              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-6 w-6 p-0 text-muted-foreground hover:text-ink disabled:opacity-30"
              onClick={() => onMove(index, index + 1)}
              disabled={isLast}
              data-testid={`op-move-down-${index}`}
              aria-label={intl.formatMessage({
                id: 'team_creation.intake.opChain.moveDown',
                defaultMessage: 'Chuyển xuống',
              })}
            >
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-6 w-6 p-0 text-muted-foreground hover:text-status-err-text"
              onClick={() => onRemove(index)}
              data-testid={`op-remove-${index}`}
              aria-label="remove"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </div>
        )}
      </div>

      {renderOpLead?.(index, op)}

      {showPicker ? (
        <>
          {op.verb === 'join' && <JoinPicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} onUploadHint={hint} />}
          {op.verb === 'group' && <GroupPicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} onUploadHint={hint} />}
          {op.verb === 'reconcile' && <ReconcilePicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} onUploadHint={hint} />}
          {op.verb === 'filter' && <FilterPicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} onUploadHint={hint} />}
          {op.verb === 'merge' && op.uploadContext && (
            <UploadReceivePicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} uploadContext={op.uploadContext} />
          )}
          {op.verb === 'merge' && !op.uploadContext && (
            <MergePicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} onUploadHint={hint} />
          )}
          {op.verb === 'union' && <UnionPicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} onUploadHint={hint} />}
          {op.verb === 'dedupe' && <DedupePicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} onUploadHint={hint} />}
          {op.verb === 'rename' && <RenamePicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} onUploadHint={hint} />}
          {op.verb === 'cast' && <CastPicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} onUploadHint={hint} />}
          {op.verb === 'derive' && <DerivePicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} columnMeta={columnMeta} onPatch={patch} />}
          {op.verb === 'pivot' && <PivotPicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} />}
          {op.verb === 'unpivot' && <UnpivotPicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} />}
          {op.verb === 'report' && <ReportOutputPicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} agentName={op.agentName} />}
          {op.verb === 'normalize' && <NormalizePicker index={index} op={pickerOp} columns={columns} columnLabels={columnLabels} onPatch={patch} />}
          {op.verb === 'extract' && <ExtractFieldsPicker index={index} op={pickerOp} onPatch={patch} />}
          {op.verb === 'other' && <RawParams index={index} op={pickerOp} onPatch={patch} />}
        </>
      ) : (
        <p className="text-xs text-muted-foreground" data-testid={`op-summary-${index}`}>
          {op.summary}
        </p>
      )}

      {renderOpExtras?.(index, op)}
    </li>
  );
}
