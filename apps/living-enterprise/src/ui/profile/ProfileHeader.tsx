/**
 * Drawer header: avatar · full name · role · department · chips (kind, live state) · focus. A real worker
 * (`source: "platform"`) says where its identity comes from, and how many parallel runs it has; a demo role
 * (`source: "roster"`) makes no such claim (owner decision 2026-11-07).
 */
import { Crosshair, X } from "lucide-react";
import { useStore } from "@/engine/store";
import type { Worker } from "@/domain/types";
import { COMMON, fmt, t } from "@/i18n";
import { RUN_MSG } from "@/demo/instances";
import { PLATFORM_SNAPSHOT_DATE } from "@/demo/platformSnapshot";
import { DEPARTMENT_SHORT, DEPARTMENT_UNKNOWN, KIND_LABEL, KIND_TONE, STATE_LABEL, STATE_TONE } from "@/ui/labels";
import { Chip, IconButton } from "@/ui/common";
import { AvatarDisc } from "@/ui/shell/AvatarDisc";
import { selectEffectiveWorkerState } from "@/ui/shell/missionStatus";
import { plainTerms } from "./glossary";
import { PROFILE_MSG as MSG } from "./messages";

export function ProfileHeader({ worker, titleId, onClose }: { worker: Worker; titleId: string; onClose: () => void }) {
  const state = useStore((s) => selectEffectiveWorkerState(s, worker.id));
  const focusWorker = useStore((s) => s.focusWorker);
  const busy = state === "WORKING" || state === "COLLABORATING";
  return (
    <header className="flex flex-col gap-2 border-b border-line-soft px-4 py-3">
      <div className="flex items-center gap-3">
        <AvatarDisc name={worker.name} kind={worker.kind} look={worker.look} size="lg" glow={busy} />
        <div className="min-w-0 flex-1">
          <h2 id={titleId} className="m-0 break-words text-base font-semibold leading-tight tracking-tight text-ink">{worker.baseName ?? worker.name}</h2>
          <p className="m-0 mt-0.5 text-xs text-ink-2">{plainTerms(t(worker.role))} · <span className="text-muted">{t(worker.department ? DEPARTMENT_SHORT[worker.department] : DEPARTMENT_UNKNOWN)}</span></p>
          {worker.source === "platform" && <p data-testid="profile-provenance" className="m-0 mt-0.5 text-[11px] text-muted">{t(MSG.fromPlatform, { date: fmt.day(PLATFORM_SNAPSHOT_DATE) })}</p>}
          {(worker.instances ?? 1) > 1 && <p data-testid="profile-runs" className="m-0 mt-0.5 text-[11px] text-ink-2">{t(RUN_MSG.parallel, { n: worker.instances ?? 1 })}{worker.instance !== undefined && ` · ${t(MSG.runOf, { k: worker.instance })}`}</p>}
        </div>
        <IconButton label={t(MSG.focusCamera)} onClick={() => focusWorker(worker.id)} data-testid="profile-focus">
          <Crosshair aria-hidden className="h-4 w-4" />
        </IconButton>
        <IconButton label={t(COMMON.close)} onClick={onClose} data-testid="profile-close">
          <X aria-hidden className="h-4 w-4" />
        </IconButton>
      </div>
      <div className="flex flex-wrap items-center gap-1">
        <Chip tone={KIND_TONE[worker.kind]} className="whitespace-nowrap">{t(KIND_LABEL[worker.kind])}</Chip>
        <Chip tone={STATE_TONE[state]} pulse={busy} testId="profile-state" className="whitespace-nowrap">{t(STATE_LABEL[state])}</Chip>
      </div>
    </header>
  );
}
