import type { ReactNode } from 'react';
import type { OpKindOption } from './opChainHelpers';

export interface UploadContext {
  name: string;
  description?: string;
  accept?: string;
  multi: boolean;
}

export type AddOpKind = OpKindOption;

/** Neutral row model shared by the intake and per-agent containers. */
export interface CoreOp {
  key: string;
  verb: string | null;
  params: Record<string, unknown>;
  description?: string;
  badge: string;
  editable: boolean;
  summary?: string;
  columns?: string[];
  columnLabels?: Record<string, string>;
  /** spec derive-date-format R-6: per-column "is a real date" flags; falls back to the
   *  editor-level `columnMeta` when absent. */
  columnMeta?: Record<string, { is_datetime?: boolean }>;
  uploadContext?: UploadContext;
  /** Friendly persona name used by report validation messages. */
  agentName?: string;
}

export interface OpChainEditorCoreProps {
  ops: CoreOp[];
  columns: string[];
  columnLabels?: Record<string, string>;
  /** spec derive-date-format R-6: editor-level per-column "is a real date" flags (union
   *  across sampled sources). A CoreOp may override with its own `columnMeta`. */
  columnMeta?: Record<string, { is_datetime?: boolean }>;
  onPatch: (index: number, params: Record<string, unknown>) => void;
  onAdd: (kind: AddOpKind) => void;
  onRemove: (index: number) => void;
  onMove: (from: number, to: number) => void;
  readOnly?: boolean;
  confirming?: boolean;
  error?: string | null;
  reorderError?: string | null;
  refIssues?: { consumer: number; refKey: string }[];
  addKinds?: AddOpKind[];
  onUploadHint?: (index: number) => void;
  headerHint?: ReactNode;
  renderOpLead?: (index: number, op: CoreOp) => ReactNode;
  renderOpExtras?: (index: number, op: CoreOp) => ReactNode;
  footer?: ReactNode;
  invalidOps?: Set<number>;
  stepNumberOffset?: number;
}
