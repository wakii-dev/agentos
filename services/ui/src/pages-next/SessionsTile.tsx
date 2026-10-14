import { useEffect, useRef, useState } from 'react';
import type { IntlShape } from 'react-intl';
import { ShieldCheck, X, Bot, UserCog, Trash2, Pencil, Workflow } from 'lucide-react';
import { motion } from 'framer-motion';
import { Button } from '@/components/ui/button';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { BrandAvatar, StatusBadge } from '@/components/foundation';
import { cn } from '@/lib/utils';
import { formatTime } from '@/lib/format';
import { sessionStatusLabel } from '@/lib/sessionStatus';
import { fadeInUp } from '@/lib/motion';
import { resolveSystem, systemLabel, type SessionRow, type SystemMeta } from './SessionsModel';

export function SessionTile({
  session,
  intl,
  isAdmin,
  systems,
  highlighted = false,
  isProbing = false,
  isRelogging = false,
  onProbe,
  onRevoke,
  onReLogin,
  onRename,
  onTransfer,
}: {
  session: SessionRow;
  intl: IntlShape;
  isAdmin: boolean;
  systems: SystemMeta[];
  highlighted?: boolean;
  /** True while the adapter's probe owner is probing THIS session. */
  isProbing?: boolean;
  /** True while this session's re-login capture is in-flight (R-06 RC2). */
  isRelogging?: boolean;
  onProbe: (s: SessionRow) => void;
  onRevoke: (s: SessionRow) => void;
  onReLogin: (s: SessionRow) => void;
  onRename: (s: SessionRow) => void;
  onTransfer: (s: SessionRow) => void;
}) {
  const sys = resolveSystem(session, systems);
  const label = systemLabel(sys, intl);
  const url = sys.url;
  // One shared status vocabulary for tile + bind dialog (TD-0014); prefers the
  // server's canonical expires_in_days (TD-0016) over browser-tz string parsing.
  const st = sessionStatusLabel(session, intl);
  const { expired, expiringSoon } = st;
  const captureName = session.capturer ?? session.holder ?? session.actor;
  const boundAgents = session.bound_agents ?? [];
  // T10/R-06: workflow chips. Show bound_workflows first; fallback to bound_agents.
  const boundWorkflows = session.bound_workflows ?? [];
  const wfCount = session.bound_workflow_count ?? boundWorkflows.length;
  const showWorkflows = boundWorkflows.length > 0;
  const visibleWf = boundWorkflows.slice(0, 3);
  const overflowWf = boundWorkflows.slice(3);

  const statusProps = { status: st.status, label: st.label };

  // OQ-4: when arrived via a relogin deep-link (?highlight=<key>), scroll this
  // tile into view and flash a ring so the user immediately spots the row to act
  // on. Mirrors the analysis-card flash pattern in TeamCreation.
  const tileRef = useRef<HTMLDivElement>(null);
  const [flash, setFlash] = useState(false);
  useEffect(() => {
    if (!highlighted) return;
    tileRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    setFlash(true);
    const t = setTimeout(() => setFlash(false), 2400);
    return () => clearTimeout(t);
  }, [highlighted]);

  // TD-0069 / package 2B: the probe is owned by the Sessions data adapter (one probe
  // owner, typed three-valued verdict). This tile only renders the affordance — it used
  // to hold the mutation AND read `r.alive`, a field the typed producer never emits, so
  // every probe silently reported "dead".
  const probing = isProbing;

  return (
    <motion.div
      ref={tileRef}
      variants={fadeInUp}
      className={cn(
        'grid grid-cols-[40px_1fr_auto] items-center gap-4 p-4 bg-paper border rounded-lg shadow-1 transition-shadow',
        expiringSoon ? 'border-status-warn' : 'border-line-soft',
        flash && 'ring-2 ring-accent shadow-2',
      )}
    >
      <BrandAvatar domain={sys.domain} size={40} />
      <div className="min-w-0 space-y-0.5">
        <div className="font-semibold text-sm">
          {session.name ?? `${label}${session.entity ? ` · ${session.entity}` : ''}`}
        </div>
        <div className="text-xs text-muted-foreground flex flex-wrap gap-x-2 gap-y-1">
          <span>{label}</span>
          {url && (
            <a
              href={`https://${url}`}
              target="_blank"
              rel="noreferrer noopener"
              className="text-accent hover:underline"
            >
              {url}
            </a>
          )}
          {session.entity && <span>· {session.entity}</span>}
          {captureName && (
            <span>
              ·{' '}
              {intl.formatMessage(
                { id: 'sessions.capturedBy' },
                { name: captureName, time: formatTime(session.captured_at ?? session.created_at) },
              )}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          {/* Workflow icon in the workflow-centric modes (has workflows, or empty);
              * Bot only when falling back to bound-agent chips (R-06). */}
          {showWorkflows || boundAgents.length === 0 ? (
            <Workflow className="h-3.5 w-3.5 text-muted-foreground" strokeWidth={1.5} />
          ) : (
            <Bot className="h-3.5 w-3.5 text-muted-foreground" strokeWidth={1.5} />
          )}
          {showWorkflows ? (
            <>
              {visibleWf.map((wf) => (
                <span
                  key={wf.workflow_id}
                  className="inline-flex items-center rounded-full bg-accent-soft px-2 py-0.5 text-xs text-accent"
                >
                  {wf.name}
                </span>
              ))}
              {overflowWf.length > 0 && (
                <Popover>
                  <PopoverTrigger asChild>
                    <button
                      className="inline-flex items-center rounded-full border border-line-soft px-2 py-0.5 text-xs text-muted-foreground hover:bg-bg focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                      aria-label={intl.formatMessage({ id: 'sessions.boundWorkflows.showMore' }, { n: overflowWf.length })}
                    >
                      +{overflowWf.length}
                    </button>
                  </PopoverTrigger>
                  <PopoverContent className="w-64 p-3" align="start">
                    <p className="text-xs font-semibold text-muted-foreground mb-2">
                      {intl.formatMessage({ id: 'sessions.boundWorkflows.usedBy' }, { count: wfCount })}
                    </p>
                    <ul className="max-h-48 overflow-auto space-y-1">
                      {overflowWf.map((wf) => (
                        <li key={wf.workflow_id} className="text-xs text-ink truncate py-0.5">{wf.name}</li>
                      ))}
                    </ul>
                  </PopoverContent>
                </Popover>
              )}
            </>
          ) : boundAgents.length > 0 ? (
            boundAgents.map((a) => (
              <span
                key={a}
                className="inline-flex items-center rounded-full bg-accent-soft px-2 py-0.5 text-xs text-accent"
              >
                {a}
              </span>
            ))
          ) : (
            <span className="text-xs text-muted-foreground">
              {intl.formatMessage({ id: 'sessions.boundWorkflows.none' })}
            </span>
          )}
        </div>
      </div>
      <div className="flex items-center gap-2">
        <StatusBadge {...statusProps} />
        <Button
          variant="ghost"
          size="icon"
          onClick={() => onRename(session)}
          className="text-muted-foreground hover:text-ink"
          aria-label={intl.formatMessage({ id: 'sessions.rename' })}
          title={intl.formatMessage({ id: 'sessions.rename' })}
        >
          <Pencil className="h-4 w-4" strokeWidth={1.5} />
        </Button>
        {isAdmin && (
          <Button
            variant="ghost"
            size="icon"
            onClick={() => onTransfer(session)}
            className="text-muted-foreground hover:text-accent"
            aria-label={intl.formatMessage({ id: 'sessions.transfer' })}
            title={intl.formatMessage({ id: 'sessions.transfer' })}
          >
            <UserCog className="h-4 w-4" strokeWidth={1.5} />
          </Button>
        )}
        {/* TD-0056: verify portal liveness on-demand (badge converges on dead). */}
        <Button
          size="sm"
          variant="ghost"
          onClick={() => onProbe(session)}
          disabled={probing}
          aria-label={intl.formatMessage({ id: 'sessions.probe' })}
          title={intl.formatMessage({ id: 'sessions.probe' })}
        >
          <ShieldCheck className="h-4 w-4" strokeWidth={1.5} />
        </Button>
        {/* R-03: re-login on ALL non-revoked sessions (primary when expired/unknown,
            ghost/secondary when healthy) — removes the gate that trapped users with
            active-in-DB but portal-dead sessions. */}
        <Button
          size="sm"
          variant={expired || st.status === 'warn' ? 'default' : 'ghost'}
          onClick={() => onReLogin(session)}
          disabled={isRelogging}
          aria-label={intl.formatMessage({ id: 'sessions.reLogin' })}
        >
          {intl.formatMessage({ id: isRelogging ? 'sessions.reLoggingInProgress' : 'sessions.reLogin' })}
        </Button>
        {expired ? (
          <Button
            variant="ghost"
            size="icon"
            onClick={() => onRevoke(session)}
            className="text-muted-foreground hover:text-status-err"
            aria-label={intl.formatMessage({ id: 'sessions.delete' })}
            title={intl.formatMessage({ id: 'sessions.delete' })}
          >
            <Trash2 className="h-4 w-4" strokeWidth={1.5} />
          </Button>
        ) : (
          <Button
            variant="ghost"
            size="icon"
            onClick={() => onRevoke(session)}
            className="text-muted-foreground hover:text-status-err"
            aria-label={intl.formatMessage({ id: 'sessions.revoke' })}
          >
            <X className="h-4 w-4" strokeWidth={1.5} />
          </Button>
        )}
      </div>
    </motion.div>
  );
}
