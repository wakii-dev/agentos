// The ONE shared, data-agnostic op-chain edit surface. Intake and per-agent
// containers remain thin adapters; this controlled host owns only common chrome.
import { useState } from 'react';
import { FormattedMessage } from 'react-intl';
import { Loader2, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { ADD_OP_KINDS } from './opChainHelpers';
import { OpChainEditorCoreRow } from './OpChainEditorCoreRow';
import type {
  AddOpKind,
  OpChainEditorCoreProps,
} from './OpChainEditorCoreTypes';

export type {
  AddOpKind,
  CoreOp,
  OpChainEditorCoreProps,
  UploadContext,
} from './OpChainEditorCoreTypes';

export function OpChainEditorCore({
  ops,
  columns,
  columnLabels,
  columnMeta,
  onPatch,
  onAdd,
  onRemove,
  onMove,
  readOnly = false,
  confirming = false,
  error = null,
  reorderError = null,
  refIssues = [],
  addKinds,
  onUploadHint,
  headerHint,
  renderOpLead,
  renderOpExtras,
  footer,
  invalidOps,
  stepNumberOffset = 0,
}: OpChainEditorCoreProps) {
  return (
    <section
      data-testid="op-chain-editor"
      className="space-y-4"
      aria-labelledby="op-chain-heading"
    >
      <div className="flex items-center gap-2">
        <h4 id="op-chain-heading" className="text-xs font-semibold uppercase text-muted-foreground">
          <FormattedMessage
            id="team_creation.intake.opChain.title"
            defaultMessage="Công thức xử lý (chuỗi phép)"
          />
        </h4>
        {confirming && (
          <Loader2
            className="h-3.5 w-3.5 animate-spin text-muted-foreground"
            aria-hidden="true"
          />
        )}
      </div>

      {headerHint}

      {error && (
        <p className="text-sm text-status-err-text" role="alert" data-testid="op-chain-error">
          {error}
        </p>
      )}
      {reorderError && (
        <p
          className="text-sm text-status-err-text"
          role="alert"
          data-testid="op-chain-reorder-error"
        >
          {reorderError}
        </p>
      )}

      {refIssues.length > 0 && (
        <ul className="space-y-1 list-none" data-testid="op-chain-ref-issues">
          {refIssues.map((issue) => (
            <li
              key={`${issue.consumer}-${issue.refKey}`}
              className="text-xs text-status-err-text"
              data-testid={`op-chain-ref-issue-${issue.consumer}`}
            >
              <FormattedMessage
                id="team_creation.intake.opChain.forwardRef"
                defaultMessage="Bước {step} đang dùng kết quả của một bước phía sau — hãy đổi thứ tự."
                values={{ step: issue.consumer + stepNumberOffset + 1 }}
              />
            </li>
          ))}
        </ul>
      )}

      <ol className="space-y-2 list-none" data-testid="op-chain-list">
        {ops.map((op, index) => (
          <OpChainEditorCoreRow
            key={op.key}
            index={index}
            displayIndex={index + stepNumberOffset}
            op={op}
            columns={op.columns ?? columns}
            columnLabels={op.columnLabels ?? columnLabels}
            columnMeta={op.columnMeta ?? columnMeta}
            isFirst={index === 0}
            isLast={index === ops.length - 1}
            readOnly={readOnly}
            onPatch={onPatch}
            onRemove={onRemove}
            onMove={onMove}
            onUploadHint={onUploadHint}
            renderOpLead={renderOpLead}
            renderOpExtras={renderOpExtras}
            invalid={invalidOps?.has(index) ?? false}
          />
        ))}
        {ops.length === 0 && (
          <li className="text-xs text-muted-foreground" data-testid="op-chain-empty">
            <FormattedMessage
              id="team_creation.intake.opChain.empty"
              defaultMessage="Chưa có phép biến đổi nào."
            />
          </li>
        )}
      </ol>

      {!readOnly && (
        <AddOpControl onAdd={onAdd} kinds={addKinds ?? ADD_OP_KINDS} />
      )}

      {footer}
    </section>
  );
}

function AddOpControl({
  onAdd,
  kinds,
}: {
  onAdd: (kind: AddOpKind) => void;
  kinds: AddOpKind[];
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative" data-testid="op-add-control">
      <Button
        type="button"
        size="sm"
        variant="outline"
        className="h-8 text-xs"
        onClick={() => setOpen((value) => !value)}
        data-testid="op-add"
        aria-expanded={open}
      >
        <Plus className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
        <FormattedMessage
          id="team_creation.intake.opChain.addStep"
          defaultMessage="Thêm bước"
        />
      </Button>
      {open && (
        <ul
          className="absolute z-10 mt-1 w-56 rounded-md border border-line-soft bg-paper p-1 shadow-md list-none"
          data-testid="op-add-menu"
        >
          {kinds.map((kind) => (
            <li key={kind.op}>
              <button
                type="button"
                className="w-full rounded px-2 py-1.5 text-left text-xs text-ink hover:bg-paper-2"
                data-testid={`op-add-kind-${kind.op}`}
                onClick={() => {
                  onAdd(kind);
                  setOpen(false);
                }}
              >
                <FormattedMessage
                  id={kind.labelId}
                  defaultMessage={kind.defaultMessage}
                />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
