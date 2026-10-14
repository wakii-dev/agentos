// OpChainEditor — thin, stable callsite for the intake op-chain editor.
//
// The op-chain edit SURFACE now lives in the ONE shared, data-agnostic
// `OpChainEditorCore` (rules.md §3.5); all intake-specific state +
// API wiring (the /intake/confirm lock, sample-columns detection, per-op dry-run, the
// archetypes org-label query, mapped-ref re-index) lives in `IntakeOpChainContainer`.
//
// This module preserves the historical import path
// (`@/pages-next/teamCreation/OpChainEditor`) + the SAME public props so `IntakePanel`
// and the test contract keep importing `{ OpChainEditor, reindexMappedAfterRemoval }`
// unchanged. Stage A1 reuses `OpChainEditorCore` (via an `AgentOpChainContainer`) to edit
// per-agent `agent_spec.operations[]` — never a forked per-step editor.
import { IntakeOpChainContainer, type OpChainEditorProps } from './IntakeOpChainContainer';

export type { OpChainEditorProps };
export {
  appendMappedForInsertedOp,
  reindexMappedAfterRemoval,
  reindexMappedAfterMove,
} from './IntakeOpChainContainer';

export function OpChainEditor(props: OpChainEditorProps) {
  return <IntakeOpChainContainer {...props} />;
}
