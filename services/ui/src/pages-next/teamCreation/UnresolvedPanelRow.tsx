import { useId } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import type { Unresolved } from '@/lib/api';
import { OpChainEditorCore, type CoreOp } from './OpChainEditorCore';
import { transformAt } from './UnresolvedPanelModel';
import { UnresolvedSheetChoice } from './UnresolvedSheetChoice';

interface UnresolvedPanelRowProps {
  unresolved: Unresolved;
  intake: Record<string, unknown> | null;
  columns: string[];
  busy: boolean;
  onResolveSource: (unresolved: Unresolved, fromRef: string) => void;
  onResolveUnion: (
    unresolved: Unresolved,
    params: Record<string, unknown>,
  ) => void;
  onResolveJoin: (
    unresolved: Unresolved,
    leftRef: string,
    rightRef: string,
  ) => void;
  onResolveSheets?: (
    unresolved: Unresolved,
    sheets: string[],
    patterns: Record<string, string>,
  ) => void;
}

export function UnresolvedPanelRow({
  unresolved,
  intake,
  columns,
  busy,
  onResolveSource,
  onResolveUnion,
  onResolveJoin,
  onResolveSheets,
}: UnresolvedPanelRowProps) {
  const intl = useIntl();
  const selectId = useId();
  const rightSelectId = useId();
  const transform = transformAt(intake, unresolved.transform_index);
  const currentLeft = typeof transform.left_ref === 'string'
    ? transform.left_ref
    : '';
  const currentRight = typeof transform.right_ref === 'string'
    ? transform.right_ref
    : '';

  return (
    <li
      data-testid={unresolved.kind === 'sheet_choice'
        ? `unresolved-entry-${unresolved.step_id}`
        : `unresolved-entry-${unresolved.transform_index}`}
      data-kind={unresolved.kind}
      className="rounded-md border border-line-soft bg-paper px-3 py-2.5 space-y-2"
    >
      <div className="flex items-center gap-2">
        <span className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
          {unresolved.step_id}
        </span>
        <span className="text-sm text-ink">{unresolved.label}</span>
      </div>

      {unresolved.kind === 'source_choice' && (
        <div className="flex flex-col gap-1">
          <label htmlFor={selectId} className="text-[10px] uppercase tracking-wide text-muted-foreground">
            <FormattedMessage
              id="team_creation.intake.unresolved.sourceChoice.label"
              defaultMessage="Nguồn dữ liệu"
            />
          </label>
          <select
            id={selectId}
            data-testid={`unresolved-source-select-${unresolved.transform_index}`}
            aria-label={intl.formatMessage(
              {
                id: 'team_creation.intake.unresolved.sourceChoice.aria',
                defaultMessage: 'Chọn nguồn dữ liệu cho bước {step}',
              },
              { step: unresolved.step_id },
            )}
            className="h-8 max-w-xs rounded-md border border-line-soft bg-paper px-2 pr-6 text-sm text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
            value={typeof transform.from_ref === 'string' ? transform.from_ref : ''}
            disabled={busy}
            onChange={(event) => {
              if (event.target.value) {
                onResolveSource(unresolved, event.target.value);
              }
            }}
          >
            <option value="" disabled>
              {intl.formatMessage({
                id: 'team_creation.intake.unresolved.sourceChoice.placeholder',
                defaultMessage: '— Chọn nguồn —',
              })}
            </option>
            {unresolved.options.map((option) => (
              <option key={option} value={option}>{option}</option>
            ))}
          </select>
        </div>
      )}

      {unresolved.kind === 'op_param' && (
        <div data-testid={`unresolved-union-editor-${unresolved.transform_index}`}>
          <OpChainEditorCore
            ops={[{
              key: `unresolved-union-${unresolved.transform_index}`,
              verb: 'union',
              params: (
                transform.params && typeof transform.params === 'object'
                  ? transform.params
                  : {}
              ) as Record<string, unknown>,
              badge: typeof transform.op === 'string' && transform.op
                ? transform.op
                : 'merge',
              editable: true,
              description: typeof transform.description === 'string'
                ? transform.description
                : undefined,
              columns,
            } satisfies CoreOp]}
            columns={columns}
            readOnly
            confirming={busy}
            onPatch={(_index, params) => onResolveUnion(unresolved, params)}
            onAdd={() => {}}
            onRemove={() => {}}
            onMove={() => {}}
          />
        </div>
      )}

      {unresolved.kind === 'join_inputs' && (
        <div className="flex flex-wrap gap-3" data-testid={`unresolved-join-${unresolved.transform_index}`}>
          <div className="flex flex-col gap-1">
            <label htmlFor={selectId} className="text-[10px] uppercase tracking-wide text-muted-foreground">
              <FormattedMessage
                id="team_creation.intake.unresolved.joinInputs.left"
                defaultMessage="Bảng trái"
              />
            </label>
            <select
              id={selectId}
              data-testid={`unresolved-join-left-${unresolved.transform_index}`}
              aria-label={intl.formatMessage(
                {
                  id: 'team_creation.intake.unresolved.joinInputs.leftAria',
                  defaultMessage: 'Chọn bảng trái cho bước {step}',
                },
                { step: unresolved.step_id },
              )}
              className="h-8 max-w-xs rounded-md border border-line-soft bg-paper px-2 pr-6 text-sm text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
              value={currentLeft}
              disabled={busy}
              onChange={(event) => {
                if (event.target.value) {
                  onResolveJoin(unresolved, event.target.value, currentRight);
                }
              }}
            >
              <option value="" disabled>
                {intl.formatMessage({
                  id: 'team_creation.intake.unresolved.joinInputs.placeholder',
                  defaultMessage: '— Chọn bảng —',
                })}
              </option>
              {unresolved.options.map((option) => (
                <option key={option} value={option}>{option}</option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor={rightSelectId} className="text-[10px] uppercase tracking-wide text-muted-foreground">
              <FormattedMessage
                id="team_creation.intake.unresolved.joinInputs.right"
                defaultMessage="Bảng phải"
              />
            </label>
            <select
              id={rightSelectId}
              data-testid={`unresolved-join-right-${unresolved.transform_index}`}
              aria-label={intl.formatMessage(
                {
                  id: 'team_creation.intake.unresolved.joinInputs.rightAria',
                  defaultMessage: 'Chọn bảng phải cho bước {step}',
                },
                { step: unresolved.step_id },
              )}
              className="h-8 max-w-xs rounded-md border border-line-soft bg-paper px-2 pr-6 text-sm text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
              value={currentRight}
              disabled={busy}
              onChange={(event) => {
                if (event.target.value) {
                  onResolveJoin(unresolved, currentLeft, event.target.value);
                }
              }}
            >
              <option value="" disabled>
                {intl.formatMessage({
                  id: 'team_creation.intake.unresolved.joinInputs.placeholder',
                  defaultMessage: '— Chọn bảng —',
                })}
              </option>
              {unresolved.options.map((option) => (
                <option key={option} value={option}>{option}</option>
              ))}
            </select>
          </div>
        </div>
      )}

      {unresolved.kind === 'sheet_choice' && onResolveSheets && (
        <UnresolvedSheetChoice
          unresolved={unresolved}
          intake={intake}
          busy={busy}
          onResolveSheets={onResolveSheets}
        />
      )}

      {unresolved.kind !== 'source_choice'
        && unresolved.kind !== 'op_param'
        && unresolved.kind !== 'join_inputs'
        && !(unresolved.kind === 'sheet_choice' && onResolveSheets) && (
          <p className="text-xs text-status-warn-text" data-testid={`unresolved-unknown-${unresolved.transform_index}`}>
            <FormattedMessage
              id="team_creation.intake.unresolved.unknownKind"
              defaultMessage="Mục này cần được xử lý trước khi kích hoạt."
            />
          </p>
        )}
    </li>
  );
}
