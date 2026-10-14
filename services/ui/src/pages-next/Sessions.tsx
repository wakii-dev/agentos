import { useIntl } from 'react-intl';
import { ShieldCheck, Link2 } from 'lucide-react';
import { motion } from 'framer-motion';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/composite/PageHeader';
import { Skeleton } from '@/components/ui/skeleton';
import { EmptyState } from '@/components/composite/EmptyState';
import { ErrorState } from '@/components/composite/ErrorState';
import { ConfirmDialog } from '@/components/composite/ConfirmDialog';
import { EmptyIllustration } from '@/components/foundation';
import { formatApiError } from '@/lib/api-errors';
import { stagger } from '@/lib/motion';
import { sessionKey } from './SessionsModel';
import { SessionTile } from './SessionsTile';
import { RenameSessionDialog, TransferOwnerDialog } from './SessionsDialogs';
import { NewSessionSheet } from './SessionsNewSessionSheet';
import { SessionsBrowserSheet } from './SessionsBrowserSheet';
import { RemediationPanel } from './sessions/RemediationPanel';
import { useSessionsPage } from './useSessionsPage';

export default function SessionsV2() {
  const intl = useIntl();
  // Stage 12 seam: every query, mutation, invalidation, toast and error path lives
  // in useSessionsPage (SessionsPageAdapter). This component only renders it.
  const page = useSessionsPage();

  return (
    <div className="space-y-6">
      <PageHeader
        title={intl.formatMessage({ id: 'sessions.title' })}
        subtitle={intl.formatMessage({ id: 'sessions.subtitle' })}
        action={
          <Button onClick={page.openSheet}>
            {intl.formatMessage({ id: 'sessions.new' })}
          </Button>
        }
      />

      {page.bindAgent && (
        <div
          className="rounded-lg border border-status-warn bg-status-warn-bg p-4 flex items-start gap-3"
          data-testid="sessions-bind-intent-banner"
        >
          <Link2 className="h-5 w-5 flex-shrink-0 mt-0.5 text-status-warn" strokeWidth={1.5} />
          <div className="space-y-1">
            <div className="font-semibold text-sm">
              {intl.formatMessage({ id: 'sessions.bindIntent.title' })}
            </div>
            <div className="text-xs text-muted-foreground">
              {intl.formatMessage({ id: 'sessions.bindIntent.body' }, { agent: page.bindAgent })}
            </div>
          </div>
        </div>
      )}

      {/* Package 2B: the opaque-id repair flow. Mounted whenever the URL carries
          `?remediation=<id>` — from a run-refusal CTA or straight after a revoke. */}
      {page.remediation && (
        <RemediationPanel flow={page.remediation} systems={page.systems} />
      )}

      <div className="rounded-lg border border-accent bg-accent-soft p-4 flex items-start gap-3">
        <ShieldCheck className="h-5 w-5 flex-shrink-0 mt-0.5 text-accent" strokeWidth={1.5} />
        <div className="space-y-1">
          <div className="font-semibold text-sm">
            {intl.formatMessage({ id: 'sessions.v2.safety.title' })}
          </div>
          <div className="text-xs text-muted-foreground">
            {intl.formatMessage({ id: 'sessions.safety.body' })}
          </div>
        </div>
      </div>

      {page.isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
        </div>
      ) : page.error ? (
        <ErrorState message={formatApiError(page.error, intl)} onRetry={page.refetch} />
      ) : page.visibleSessions.length === 0 ? (
        <EmptyState
          icon={<EmptyIllustration variant="list" />}
          title={intl.formatMessage({ id: 'sessions.empty' })}
        />
      ) : (
        <motion.div className="space-y-3" variants={stagger()} initial="hidden" animate="visible">
          {page.visibleSessions.map((s) => (
            <SessionTile
              key={sessionKey(s)}
              session={s}
              intl={intl}
              isAdmin={page.isAdmin}
              systems={page.systems}
              highlighted={page.isHighlighted(s)}
              isProbing={page.isProbing(s)}
              isRelogging={page.isRelogging(s)}
              onProbe={page.probeSession}
              onTransfer={page.requestTransfer}
              onRevoke={page.requestRevoke}
              onRename={page.requestRename}
              onReLogin={page.onReLogin}
            />
          ))}
        </motion.div>
      )}

      <ConfirmDialog
        open={!!page.revokeTarget}
        onOpenChange={(o) => { if (!o) page.cancelRevoke(); }}
        title={intl.formatMessage({ id: 'sessions.v2.revokeDialog.title' })}
        description={intl.formatMessage({ id: page.revokeIsExpired ? 'sessions.deleteConfirm' : 'sessions.revokeConfirm' })}
        variant="destructive"
        confirmLabel={intl.formatMessage({ id: page.revokeIsExpired ? 'sessions.delete' : 'sessions.revoke' })}
        cancelLabel={intl.formatMessage({ id: 'sessions.cancel' })}
        onConfirm={page.confirmRevoke}
      />

      <TransferOwnerDialog
        target={page.transferTarget}
        intl={intl}
        pending={page.transferPending}
        onClose={page.cancelTransfer}
        onConfirm={page.confirmTransfer}
      />

      <RenameSessionDialog
        target={page.renameTarget}
        intl={intl}
        pending={page.renamePending}
        onClose={page.cancelRename}
        onConfirm={page.confirmRename}
      />

      <NewSessionSheet
        open={page.sheetOpen}
        onClose={page.closeSheet}
        intl={intl}
        systems={page.systems}
        onStarted={page.onSessionStarted}
      />

      <SessionsBrowserSheet browserSession={page.browserSession} intl={intl}
        onClose={page.closeBrowserSheet} onCaptured={page.onCaptured} />
    </div>
  );
}
