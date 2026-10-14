// ── Trial result output cell (Package 3A.3) ─────────────────────────────────
// Moved VERBATIM out of TeamCreation.tsx (whitespace-only re-indent) except the two
// CTA click bodies, which now call host-provided callbacks instead of reaching into
// the page's ref/setters directly; those callbacks perform the SAME operations in the
// SAME order. Friendly-first: a failed/simulated op renders a clear message plus a
// concrete CTA, and the per-criterion acceptance list is never silently green.
import { FormattedMessage, useIntl } from 'react-intl';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { TableCell } from '@/components/ui/table';
import { presentTrialError } from '@/lib/trial-errors';
import { effectiveFetchSource, isTaught, type AgentData, type TrialResult } from './draftReducer';

export interface TrialResultOutputCellProps {
  r: TrialResult;
  agents: AgentData[];
  /** Opens the failing agent's Đặc tả panel; `trigger` restores focus on close. */
  onOpenSpec: (agent: AgentData, trigger: HTMLElement) => void;
  /** Opens the shared bind-session dialog for the failing agent. */
  onBindSession: (agentId: string | undefined) => void;
}

export function TrialResultOutputCell({ r, agents, onOpenSpec, onBindSession }: TrialResultOutputCellProps) {
  const intl = useIntl();
  return (
    <TableCell className="text-xs text-muted-foreground align-top">
      {(() => {
        // Friendly-first surface: translate a failed/simulated op's raw
        // technical line into a clear message + a concrete CTA (open the
        // failing agent's Đặc tả). Engine output_summary still shown when
        // there's nothing structured to present.
        const presented = (r.status === 'error' || r.status === 'simulated')
          ? presentTrialError(r.error_meta, intl) : null;
        if (!presented) return <div>{r.output_summary}</div>;
        const agent = agents.find((a) => a.name === r.agent_name || a.id === r.agent_name);
        // A TAUGHT recording fetch is "simulated" in a sample/quick trial
        // (Mode A) BY DESIGN — no browser runs — NOT "chưa dạy". Reuse the
        // EXACT SAME signal the Đề xuất step's "đã dạy" badge keys off
        // (effectiveFetchSource === 'recording' && isTaught) so the result
        // column never contradicts that badge nor tells the user to re-teach
        // what is already taught. Gating on 'recording' is required: an
        // upload/live/api fetch also fail-closes to error_code 'fetch'
        // pre-activation but was never "taught" — it must NOT claim "Đã dạy".
        // ALSO gated on error_code === 'fetch': a Mode-B replay that RAN and
        // failed (recording_replay → selector broke) on a taught recording
        // must still offer re-teach, not claim "Đã dạy, chạy thật sau".
        // The fetch runs for real in "Chạy thật toàn luồng" / after Kích hoạt.
        const taughtFetch = presented.ctaKind === 'reteach'
          && r.error_meta?.error_code === 'fetch' && !!agent
          && effectiveFetchSource(agent) === 'recording' && isTaught(agent);
        const friendlyMsg = taughtFetch
          ? intl.formatMessage({ id: 'trialErr.fetchTaughtSimulated', defaultMessage: 'Đã dạy ✓ — khi chạy thử, bước lấy dữ liệu hiển thị mô phỏng vì cần phiên đăng nhập thật mới chạy được. Nó chạy thật sau khi Kích hoạt.' })
          : presented.friendly;
        const openable = agent && !taughtFetch && (presented.ctaKind === 'open_spec' || presented.ctaKind === 'reteach');
        // Item #1: a session-unavailable fetch is user-fixable by binding a
        // login session — REUSE the run-page BindSessionDialog, targeting the
        // failing agent (the spec agent_id from the envelope, falling back to
        // the row's agent_id).
        const bindAgentId = presented.agentId ?? r.agent_id;
        const bindable = presented.ctaKind === 'bind_session' && !!bindAgentId;
        return (
          <div data-testid={`trial-friendly-${r.agent_name}`}>
            <div>{friendlyMsg}</div>
            {openable && (
              <Button
                variant="outline" size="sm" className="mt-1.5 h-7 text-xs"
                data-testid={`trial-cta-${r.agent_name}`}
                onClick={(e) => { onOpenSpec(agent!, e.currentTarget); }}
              >
                {presented.ctaKind === 'reteach'
                  ? intl.formatMessage({ id: 'trialErr.cta.reteach', defaultMessage: 'Mở Đặc tả để sửa / dạy lại →' })
                  : intl.formatMessage({ id: 'trialErr.cta.openSpec', defaultMessage: 'Sửa ở Đặc tả →' })}
              </Button>
            )}
            {bindable && (
              <Button
                variant="outline" size="sm" className="mt-1.5 h-7 text-xs"
                data-testid={`trial-cta-bind-${r.agent_name}`}
                onClick={() => { onBindSession(bindAgentId); }}
              >
                {intl.formatMessage({ id: 'trialErr.cta.bindSession', defaultMessage: 'Gắn phiên đăng nhập →' })}
              </Button>
            )}
            {presented.detail && (
              <details className="mt-1.5">
                <summary className="cursor-pointer text-[11px] text-muted-foreground/80">
                  {intl.formatMessage({ id: 'trialErr.detail', defaultMessage: 'Chi tiết kỹ thuật' })}
                </summary>
                <div className="mt-1 text-[11px] font-mono text-muted-foreground/80 break-words whitespace-pre-wrap">{presented.detail}</div>
              </details>
            )}
          </div>
        );
      })()}
      {/* B3: per-criterion acceptance results — pass/fail/advisory, never silently green */}
      {r.acceptance && r.acceptance.length > 0 && (
        <ul data-testid={`trial-acceptance-${r.agent_name}`} className="mt-2 space-y-1">
          {r.acceptance.map((ac) => {
            const verdict = ac.passed === true ? 'pass' : ac.passed === false ? 'fail' : 'advisory';
            const cls = verdict === 'pass'
              ? 'text-status-ok-text'
              : verdict === 'fail'
              ? 'text-status-err-text'
              : 'text-status-warn-text';
            return (
              <li key={ac.id} data-testid={`trial-ac-${r.agent_name}-${ac.id}`} className="flex items-start gap-1.5">
                <Badge
                  variant={verdict === 'pass' ? 'default' : verdict === 'fail' ? 'destructive' : 'secondary'}
                  className="text-[10px] px-1.5 py-0 shrink-0"
                >
                  <FormattedMessage id={`team_creation.trial.acceptance.${verdict}`} />
                </Badge>
                <span className={`${cls}`}>
                  <span className="font-mono">{ac.id}</span>
                  {ac.detail ? ` — ${ac.detail}` : ''}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </TableCell>
  );
}
