import { useEffect } from 'react';
import { useIntl } from 'react-intl';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription } from '@/components/ui/sheet';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { agentKindIcon } from '@/lib/agentKindIcon';
import { formatDuration, formatAbsolute } from '@/lib/format';
import type { AgentWorkNode } from '@/types/agent-work';

interface Props {
  open: boolean;
  onClose: () => void;
  agent: AgentWorkNode | null;
  onRerun?: (agent: AgentWorkNode) => void;
}



/**
 * Slide-in panel showing agent execution detail. Uses the Radix-based Sheet
 * primitive so a11y (focus trap + Esc) is handled by shadcn-style infra.
 */
export function AgentDetailPanel({ open, onClose, agent, onRerun }: Props) {
  const intl = useIntl();

  // Defensive: Esc handler fallback in case Sheet didn't wire it.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!agent) return null;

  const status = agent.status ?? 'pending';
  const statusLabel = intl.formatMessage({ id: `agent.status.${status}`, defaultMessage: status });
  const canRerun = status === 'failed' || status === 'succeeded';

  return (
    <Sheet open={open} onOpenChange={(v) => { if (!v) onClose(); }}>
      <SheetContent
        side="right"
        className="w-full sm:max-w-[480px] flex flex-col bg-paper"
        data-testid="agent-detail-panel"
        aria-labelledby="agent-panel-title"
      >
        <SheetHeader>
          <div className="flex items-center gap-2">
            <span className="text-muted-foreground">{agentKindIcon(agent.kind, 'h-5 w-5')}</span>
            <div className="min-w-0 flex-1">
              <SheetTitle id="agent-panel-title">{agent.display_name || agent.agent_id}</SheetTitle>
              <SheetDescription>{agent.capability_label_vi || agent.capability}</SheetDescription>
            </div>
            <Badge variant="outline">{statusLabel}</Badge>
          </div>
        </SheetHeader>

        <Tabs defaultValue="overview" className="flex-1 overflow-hidden flex flex-col">
          <TabsList>
            <TabsTrigger value="overview">
              {intl.formatMessage({ id: 'agent.detail.overview', defaultMessage: 'Tổng quan' })}
            </TabsTrigger>
            <TabsTrigger value="input">
              {intl.formatMessage({ id: 'agent.detail.input', defaultMessage: 'Input' })}
            </TabsTrigger>
            <TabsTrigger value="output">
              {intl.formatMessage({ id: 'agent.detail.output', defaultMessage: 'Output' })}
            </TabsTrigger>
            <TabsTrigger value="log">
              {intl.formatMessage({ id: 'agent.detail.log', defaultMessage: 'Log' })}
            </TabsTrigger>
          </TabsList>

          <div className="flex-1 overflow-y-auto py-3 space-y-3">
            <TabsContent value="overview" className="space-y-2 text-sm">
              <Row label={intl.formatMessage({ id: 'agent.detail.label.agent', defaultMessage: 'Agent' })}>{agent.display_name}</Row>
              <Row label="ID">{agent.agent_id}</Row>
              <Row label="Task">{agent.task_id}</Row>
              {agent.role && (
                <Row label={intl.formatMessage({ id: 'agent.detail.label.role', defaultMessage: 'Vai trò' })}>
                  {intl.formatMessage({ id: 'agent.role.' + agent.role, defaultMessage: agent.role })}
                </Row>
              )}
              {agent.domain && (
                <Row label={intl.formatMessage({ id: 'agent.detail.label.domain', defaultMessage: 'Miền' })}>
                  {agent.domain}
                </Row>
              )}
              <Row label={intl.formatMessage({ id: 'agent.detail.label.started', defaultMessage: 'Bắt đầu' })}>{formatAbsolute(agent.started_at)}</Row>
              <Row label={intl.formatMessage({ id: 'agent.detail.label.finished', defaultMessage: 'Kết thúc' })}>{formatAbsolute(agent.finished_at)}</Row>
              <Row label={intl.formatMessage({ id: 'agent.detail.label.duration', defaultMessage: 'Thời lượng' })}>{formatDuration(agent.duration_ms ?? undefined)}</Row>
              <Row label={intl.formatMessage({ id: 'agent.detail.label.rerunCount', defaultMessage: 'Lần chạy lại' })}>{agent.rerun_count ?? 0}</Row>
              {agent.summary && <Row label={intl.formatMessage({ id: 'agent.detail.label.summary', defaultMessage: 'Tóm tắt' })}>{agent.summary}</Row>}
              {agent.error && (
                <div className="rounded-md bg-status-err-bg p-3 text-sm text-status-err">
                  {agent.error}
                </div>
              )}
            </TabsContent>

            <TabsContent value="input" className="text-sm">
              {agent.input_ref ? (
                <RefBlock label="Input" rf={agent.input_ref} />
              ) : (
                <p className="text-muted-foreground">{intl.formatMessage({ id: 'agent.detail.noInput', defaultMessage: 'Chưa có dữ liệu đầu vào.' })}</p>
              )}
            </TabsContent>

            <TabsContent value="output" className="text-sm">
              {agent.output_ref ? (
                <RefBlock label="Output" rf={agent.output_ref} />
              ) : (
                <p className="text-muted-foreground">{intl.formatMessage({ id: 'agent.detail.noOutput', defaultMessage: 'Chưa có kết quả.' })}</p>
              )}
            </TabsContent>

            <TabsContent value="log" className="text-sm">
              {agent.log && agent.log.length > 0 ? (
                <ol className="space-y-1">
                  {agent.log.map((entry, i) => (
                    <li
                      key={`${entry.op_id}-${i}`}
                      className="rounded-md border border-line bg-paper-2 px-3 py-1.5 text-xs flex items-center gap-2"
                    >
                      <span className="text-muted-foreground tabular-nums">{i + 1}.</span>
                      <span className="font-mono">{entry.kind}</span>
                      <span className="text-muted-foreground">·</span>
                      <span className="break-all">{entry.op_id}</span>
                      {entry.result && (
                        <span className="ml-auto text-muted-foreground shrink-0">→ {entry.result}</span>
                      )}
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-muted-foreground">
                  {intl.formatMessage({
                    id: 'agent.detail.logPending',
                    defaultMessage: '(Đang chuẩn bị)',
                  })}
                </p>
              )}
            </TabsContent>
          </div>
        </Tabs>

        <div className="border-t border-line pt-3 flex items-center justify-end gap-2">
          <Button variant="outline" size="sm" onClick={onClose}>
            {intl.formatMessage({ id: 'common.close', defaultMessage: 'Đóng' })}
          </Button>
          <Button
            size="sm"
            disabled={!canRerun || !onRerun}
            onClick={() => onRerun?.(agent)}
            data-testid="rerun-agent-btn"
          >
            {intl.formatMessage({
              id: 'agent.action.rerun',
              defaultMessage: 'Chạy lại agent này',
            })}
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[120px_1fr] gap-2 items-start">
      <span className="text-muted-foreground text-xs uppercase tracking-wide pt-0.5">{label}</span>
      <span className="text-ink break-words">{children || '—'}</span>
    </div>
  );
}

function RefBlock({ label, rf }: { label: string; rf: NonNullable<AgentWorkNode['input_ref']> }) {
  // A "payload" ref carries the actual data as a (compact, capped) JSON string —
  // pretty-print it so the Input/Output tabs read as DATA, not a raw blob. Other ref
  // types (session/artifact/evidence) carry a short id/URI → show as-is. The ref may
  // be truncated server-side (…), which makes it invalid JSON → fall back to raw.
  let pretty: string | null = null;
  if (rf.type === 'payload' && rf.ref) {
    try {
      pretty = JSON.stringify(JSON.parse(rf.ref), null, 2);
    } catch {
      pretty = null;
    }
  }
  return (
    <div className="rounded-md border border-line bg-paper-2 p-3 space-y-1 text-xs">
      <p className="text-muted-foreground uppercase tracking-wide text-[11px]">{label}</p>
      {pretty !== null ? (
        <pre className="font-mono whitespace-pre-wrap break-all max-h-[360px] overflow-auto text-[11px] leading-snug">{pretty}</pre>
      ) : (
        <>
          <p><span className="text-muted-foreground">Loại:</span> {rf.type}</p>
          <p className="font-mono break-all"><span className="text-muted-foreground">Ref:</span> {rf.ref}</p>
        </>
      )}
      {rf.filename && (
        <p className="font-mono break-all"><span className="text-muted-foreground">File:</span> {rf.filename}</p>
      )}
    </div>
  );
}
