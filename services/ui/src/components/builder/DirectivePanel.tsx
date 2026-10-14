import { useState, useCallback } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { toast } from 'sonner';
import { Send, Check, Undo2, X, AlertTriangle } from 'lucide-react';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ApiError, formatApiError, extractErrorCode } from '@/lib/api-errors';

interface DirectivePanelProps {
  sessionId: string;
  currentGraph: { nodes: unknown[]; edges: unknown[] };
  onApplied: (newGraph: { nodes: unknown[]; edges: unknown[] }) => void;
  onUndone: (graph: { nodes: unknown[]; edges: unknown[] }) => void;
}

type PanelState = 'idle' | 'loading' | 'preview' | 'approved' | 'error' | 'graph_invalid';

interface GraphInvalidError {
  directive_id: string;
  validation_errors: string[];
}

// F-08: the directive engine emits change rows as {type, before, after} — the
// `type` is a raw token (edge_add, node_remove, …) and there is NO `description`
// field, so the old `{c.description}` rendered "undefined". Map the type to a
// friendly localized label; the engine's KNOWN set is closed, unknown types fall
// back to the humanized token so a new change-kind degrades gracefully.
const CHANGE_TYPE_LABELS: Record<string, string> = {
  node_add: 'directive_panel.change.node_add',
  node_remove: 'directive_panel.change.node_remove',
  edge_add: 'directive_panel.change.edge_add',
  edge_remove: 'directive_panel.change.edge_remove',
  config_update: 'directive_panel.change.config_update',
  position_update: 'directive_panel.change.position_update',
  schedule_update: 'directive_panel.change.schedule_update',
  transform: 'directive_panel.change.transform',
};

export function DirectivePanel({ sessionId, currentGraph: _currentGraph, onApplied, onUndone }: DirectivePanelProps) {
  const intl = useIntl();
  const [text, setText] = useState('');
  const [state, setState] = useState<PanelState>('idle');
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [preview, setPreview] = useState<{ directive_id: string; interpretation: string; changes: Array<{ type: string; description?: string; before?: unknown; after?: unknown }>; preview_graph: { nodes: unknown[]; edges: unknown[] }; clarification_needed?: string | null } | null>(null);
  const [graphInvalid, setGraphInvalid] = useState<GraphInvalidError | null>(null);

  // A directive against a session the backend no longer has returns 404
  // "session not found" — surface a clear, actionable message instead of a
  // generic failure, so the user knows to reload/restart rather than retry.
  const toastError = useCallback((e: unknown, fallbackId: string) => {
    if (e instanceof ApiError && e.status === 404) {
      toast.error(intl.formatMessage({
        id: 'directive_panel.error.session_gone',
        defaultMessage: 'Phiên làm việc không còn tồn tại. Hãy tải lại trang hoặc chọn lại đội từ danh sách.',
      }));
      return;
    }
    toast.error(formatApiError(e, intl, fallbackId));
  }, [intl]);

  const handleSend = useCallback(async () => {
    if (!text.trim()) return;
    setState('loading');
    setGraphInvalid(null);
    try {
      const res = await api.teamDirective(sessionId, { directive: text });
      if (res.clarification_needed) {
        // LLM rejected or needs clarification — show as preview without approve
        setPreview({ directive_id: res.directive_id, interpretation: res.clarification_needed, changes: [], preview_graph: res.preview_graph, clarification_needed: res.clarification_needed });
        setSuggestions(res.suggestions || []);
        setState('preview');
      } else {
        setPreview({ directive_id: res.directive_id, interpretation: res.interpretation, changes: res.changes, preview_graph: res.preview_graph });
        setSuggestions(res.suggestions || []);
        setState('preview');
      }
    } catch (e) {
      setState('error');
      toastError(e, 'directive_panel.error.directive_failed');
    }
  }, [sessionId, text, toastError]);

  const handleApprove = useCallback(async () => {
    if (!preview) return;
    setState('loading');
    try {
      const res = await api.teamDirectiveApprove(sessionId, preview.directive_id);
      setState('approved');
      onApplied(res.graph);
      setText('');
      setPreview(null);
      setGraphInvalid(null);
      setState('idle');
    } catch (e) {
      // R-01/T-02: 422 GRAPH_INVALID → render inline (no toast), suggest discard
      if (e instanceof ApiError && e.status === 422 && extractErrorCode(e.body) === 'GRAPH_INVALID') {
        const body = e.body as { detail?: { validation_errors?: string[]; directive_id?: string } } | undefined;
        const detail = body?.detail;
        setGraphInvalid({
          directive_id: detail?.directive_id || preview.directive_id,
          validation_errors: detail?.validation_errors || [],
        });
        setPreview(null);
        setState('graph_invalid');
        return;
      }
      setState('error');
      toastError(e, 'directive_panel.error.approve_failed');
    }
  }, [sessionId, preview, onApplied, toastError]);

  const handleUndo = useCallback(async () => {
    setState('loading');
    try {
      const res = await api.teamDirectiveUndo(sessionId);
      onUndone(res.graph);
      setState('idle');
    } catch (e) {
      setState('error');
      toastError(e, 'directive_panel.error.undo_failed');
    }
  }, [sessionId, onUndone, toastError]);

  const handleDiscard = useCallback(() => {
    setPreview(null);
    setGraphInvalid(null);
    setText('');
    setState('idle');
  }, []);

  // F-08: friendly label for a change row's raw type token.
  const changeTypeLabel = useCallback((type: string): string => {
    const id = CHANGE_TYPE_LABELS[type];
    if (id) return intl.formatMessage({ id });
    return type.replace(/[._-]+/g, ' ').replace(/^./, (c) => c.toUpperCase());
  }, [intl]);

  // F-08: the engine never returns a `description`; build one from before/after.
  // Edge rows carry {source,target}; node/config rows carry an id. Best-effort —
  // returns '' when nothing useful can be extracted (the label already conveys
  // the action), so we never print "undefined".
  const changeDescription = useCallback((c: { type: string; description?: string; before?: unknown; after?: unknown }): string => {
    if (c.description) return c.description;
    const edge = (c.after ?? c.before) as { source?: string; target?: string } | undefined;
    if (edge && (edge.source || edge.target) && (c.type === 'edge_add' || c.type === 'edge_remove')) {
      return `${edge.source ?? '?'} → ${edge.target ?? '?'}`;
    }
    const node = (c.after ?? c.before) as { id?: string; label?: string; agent_id?: string } | undefined;
    return node?.label || node?.id || node?.agent_id || '';
  }, []);

  return (
    <section role="region" aria-label={intl.formatMessage({ id: 'directive_panel.placeholder' })} className="space-y-3 rounded-lg border border-line-soft p-4">
      {/* Suggestion chips */}
      {suggestions.length > 0 && (
        <div className="flex flex-wrap gap-2" aria-label={intl.formatMessage({ id: 'directive_panel.suggestions' })}>
          {suggestions.map((s) => (
            <button key={s} type="button" className="rounded-full border px-3 py-1 text-xs hover:bg-secondary transition-colors" onClick={() => setText(s)}>
              {s}
            </button>
          ))}
        </div>
      )}

      {/* Input */}
      <div className="flex gap-2">
        <textarea
          data-testid="directive-input"
          className="flex-1 min-h-[60px] rounded-md border border-input bg-background px-3 py-2 text-sm resize-none focus:outline-none focus:ring-2 focus:ring-ring"
          placeholder={intl.formatMessage({ id: 'directive_panel.placeholder' })}
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={state === 'loading' || state === 'preview'}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); } }}
        />
        <Button data-testid="directive-submit" size="icon" onClick={handleSend} disabled={!text.trim() || state === 'loading' || state === 'preview'} aria-label={intl.formatMessage({ id: 'directive_panel.send' })}>
          <Send className="h-4 w-4" />
        </Button>
      </div>

      {/* Preview */}
      {state === 'preview' && preview && (
        <div data-testid="directive-preview" className="space-y-2 rounded-md border p-3 bg-muted/30">
          {preview.clarification_needed ? (
            <>
              <p className="text-xs font-medium text-status-warn-text"><FormattedMessage id="directive_panel.clarification" defaultMessage="Cần làm rõ" /></p>
              <p className="text-sm">{preview.clarification_needed}</p>
              <div className="flex gap-2 pt-2">
                <Button data-testid="directive-discard" size="sm" variant="ghost" onClick={handleDiscard}><X className="h-3 w-3 mr-1" /><FormattedMessage id="directive_panel.discard" /></Button>
              </div>
            </>
          ) : (
            <>
              <p className="text-xs font-medium text-muted-foreground"><FormattedMessage id="directive_panel.interpretation" /></p>
              <p className="text-sm">{preview.interpretation}</p>
              {preview.changes.length > 0 ? (
                <ul className="list-disc pl-4 text-sm space-y-1" role="list" aria-label={intl.formatMessage({ id: 'directive_panel.preview' })}>
                  {preview.changes.map((c, i) => {
                    const desc = changeDescription(c);
                    return (
                      <li key={i}><Badge variant="outline" className="mr-1 text-[11px]">{changeTypeLabel(c.type)}</Badge>{desc}</li>
                    );
                  })}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground"><FormattedMessage id="directive_panel.noChanges" /></p>
              )}
              <div className="flex gap-2 pt-2">
                <Button data-testid="directive-approve" size="sm" onClick={handleApprove}><Check className="h-3 w-3 mr-1" /><FormattedMessage id="directive_panel.approve" /></Button>
                <Button data-testid="directive-undo" size="sm" variant="secondary" onClick={handleUndo}><Undo2 className="h-3 w-3 mr-1" /><FormattedMessage id="directive_panel.undo" /></Button>
                <Button data-testid="directive-discard" size="sm" variant="ghost" onClick={handleDiscard}><X className="h-3 w-3 mr-1" /><FormattedMessage id="directive_panel.discard" /></Button>
              </div>
            </>
          )}
        </div>
      )}

      {/* R-01/T-02: Graph invalid (422) — inline error, no toast, suggest discard */}
      {state === 'graph_invalid' && graphInvalid && (
        <div data-testid="directive-graph-invalid" role="alert" className="space-y-2 rounded-md border border-status-err-bg bg-status-err-bg/30 p-3">
          <div className="flex items-center gap-2 text-status-err-text">
            <AlertTriangle className="h-4 w-4" />
            <p className="text-sm font-semibold">
              <FormattedMessage id="team_creation.directive.graph_invalid_title" defaultMessage="Lệnh tạo trạng thái không hợp lệ" />
            </p>
          </div>
          <p className="text-sm text-status-err-text">
            <FormattedMessage id="team_creation.directive.graph_invalid_body" />
          </p>
          {graphInvalid.validation_errors.length > 0 && (
            <ul className="list-disc pl-5 text-xs text-muted-foreground space-y-0.5">
              {graphInvalid.validation_errors.map((err, i) => <li key={i}>{err}</li>)}
            </ul>
          )}
          <div className="flex gap-2 pt-1">
            <Button data-testid="directive-graph-invalid-discard" size="sm" variant="secondary" onClick={handleDiscard}>
              <X className="h-3 w-3 mr-1" /><FormattedMessage id="directive_panel.discard" />
            </Button>
          </div>
        </div>
      )}

      {state === 'loading' && (
        <div className="text-sm text-muted-foreground animate-pulse" aria-live="polite">
          <FormattedMessage id="directive_panel.loading" defaultMessage="Đang xử lý…" />
        </div>
      )}
    </section>
  );
}
