/**
 * RunNew pre-run surfaces (MR !394 Package 2A.3 split): live/upload toggle, the
 * generic "no external sessions" note, the untaught-recording teach gate and the
 * session-readiness panel. Markup moved verbatim from the pre-split RunNew.tsx owner;
 * each surface resolves `intl` / `navigate` from context exactly as the page did.
 */
import { useIntl } from "react-intl";
import { useNavigate } from "react-router-dom";
import { Check, AlertTriangle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { StatusBadge } from '@/components/foundation';
import { cn } from "@/lib/utils";
import type { PendingRecording } from "./runNewTypes";
import type { SessionStatusRow } from "./runNewDerivations";

export function RunNewLiveModeToggle({
  liveMode,
  onLiveModeChange,
}: {
  liveMode: boolean;
  /** Same two writes as before: set the mode, then reset the wizard to step 0. */
  onLiveModeChange: (v: boolean) => void;
}) {
  const intl = useIntl();
  return (
    <Card>
      <CardContent className="py-4 flex items-center justify-between gap-4">
        <div>
          <p className="font-medium text-sm">{intl.formatMessage({ id: "runNew.liveMode.title" })}</p>
          <p className="text-xs text-muted-foreground">{intl.formatMessage({ id: "runNew.liveMode.desc" })}</p>
        </div>
        <Switch
          checked={liveMode}
          onCheckedChange={onLiveModeChange}
          aria-label={intl.formatMessage({ id: "runNew.liveMode.title" })}
        />
      </CardContent>
      <div className="px-6 pb-4">
        <span className={cn("text-xs font-medium", liveMode ? "text-primary" : "text-muted-foreground")}>
          {liveMode
            ? intl.formatMessage({ id: "runNew.v2.liveMode.toggleOn" })
            : intl.formatMessage({ id: "runNew.liveMode.toggleOff" })}
        </span>
      </div>
    </Card>
  );
}

export function RunNewNoSessionsNote() {
  const intl = useIntl();
  return (
    <Card>
      <CardContent className="py-4 flex items-center gap-2 text-sm text-status-ok">
        <Check size={16} strokeWidth={2} aria-hidden="true" />
        <span>{intl.formatMessage({ id: "runNew.v2.noSessions" })}</span>
      </CardContent>
    </Card>
  );
}

export function RunNewPendingRecordingBanner({
  pendingRecordings,
  teachFirstPending,
}: {
  pendingRecordings: PendingRecording[];
  teachFirstPending: () => void;
}) {
  const intl = useIntl();
  return (
    <Card data-testid="pending-recording-banner" className="border-status-warn/40 bg-status-warn-bg">
      <CardContent className="py-4 flex items-start justify-between gap-4">
        <div className="flex items-start gap-2">
          <AlertTriangle size={18} strokeWidth={2} aria-hidden="true" className="text-status-warn mt-0.5 shrink-0" />
          <div className="space-y-0.5">
            <p className="font-medium text-sm text-status-warn">
              {intl.formatMessage({ id: "runNew.v2.pendingRecording.title" })}
            </p>
            <p className="text-xs text-muted-foreground">
              {intl.formatMessage(
                { id: "runNew.v2.pendingRecording.body" },
                { n: pendingRecordings.length },
              )}
            </p>
          </div>
        </div>
        <Button size="sm" variant="outline" className="shrink-0" onClick={teachFirstPending}>
          {intl.formatMessage({ id: "runNew.v2.pendingRecording.teachNow" })}
        </Button>
      </CardContent>
    </Card>
  );
}

export function RunNewSessionPanel({
  sessionStatus,
  allSessionsReady,
}: {
  sessionStatus: SessionStatusRow[];
  allSessionsReady: boolean;
}) {
  const intl = useIntl();
  const navigate = useNavigate();
  const titleId = "run-new-session-status-title";
  const summaryId = "run-new-session-status-summary";
  return (
    <Card
      role="group"
      aria-labelledby={titleId}
      aria-invalid={!allSessionsReady || undefined}
      aria-describedby={summaryId}
    >
      <CardHeader className="pb-3">
        <CardTitle id={titleId} className="text-sm">{intl.formatMessage({ id: "runNew.sessions.title" })}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        <p id={summaryId} className="sr-only">
          {allSessionsReady
            ? intl.formatMessage({ id: "runNew.v2.sessions.allReady" })
            : intl.formatMessage({ id: "runNew.sessions.someMissing" })}
        </p>
        {sessionStatus.map((s) => (
          <div key={`${s.source_system}-${s.entity}`} className="flex items-center justify-between text-sm">
            <span>{intl.formatMessage({ id: s.label, defaultMessage: s.entity ?? s.source_system })}</span>
            {s.ready ? (
              <StatusBadge status="ok" label={intl.formatMessage({ id: "runNew.v2.sessions.ready" }, { days: s.session!.expires_in_days ?? "?" })} />
            ) : (
              <StatusBadge status="err" label={intl.formatMessage({ id: "runNew.v2.sessions.missing" })} />
            )}
          </div>
        ))}
        <div className="pt-2 border-t">
          {allSessionsReady ? (
            <div>
              <StatusBadge status="ok" label={intl.formatMessage({ id: "runNew.v2.sessions.allReady" })} />
            </div>
          ) : (
            <div className="flex items-center justify-between" role="alert">
              <StatusBadge status="err" label={intl.formatMessage({ id: "runNew.sessions.someMissing" })} />
              <Button size="sm" variant="outline" onClick={() => navigate("/sessions")}>
                {intl.formatMessage({ id: "runNew.sessions.loginCta" })}
              </Button>
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
