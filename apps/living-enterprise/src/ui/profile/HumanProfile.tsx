/**
 * A human colleague's profile: above all the digital workers they lead, each opening that worker's
 * profile, then their responsibility and what they did in this mission. No economy, tokens or salary: those describe digital workers, and a row of zeros here would imply a
 * measurement of a person. The role is illustrative, and the card says so.
 */
import { useShallow } from "zustand/react/shallow";
import { ChevronRight, X, Crosshair } from "lucide-react";
import { useDiscreteSnapshot } from "@/ui/mission/useDiscreteSnapshot";
import { selectMission, selectWorkerState, useStore } from "@/engine/store";
import type { HumanColleague, Worker } from "@/domain/types";
import { COMMON, defineMessages, fmt, t, useLocale } from "@/i18n";
import { Chip, DemoBadge, IconButton } from "@/ui/common";
import { DEPARTMENT_SHORT, STATE_LABEL, STATE_TONE } from "@/ui/labels";
import { AvatarDisc } from "@/ui/shell/AvatarDisc";
import { actorName } from "@/ui/shell/actors";
import { HumanTag } from "@/ui/shell/HumanTag";
import { selectEffectiveWorkerState } from "@/ui/shell/missionStatus";
import { teamOf } from "@/ui/shell/team";
import { humanActionsOf, humanPartnersOf, type HumanAction } from "./glance";
import { PROFILE_MSG } from "./messages";
import { Section } from "./Section";

const MSG = defineMessages({
  responsibility: { vi: "Trách nhiệm", en: "Responsibility" },
  department: { vi: "Phòng ban", en: "Department" },
  myTeam: { vi: "Đội nhân viên số của tôi", en: "My digital workers" },
  openWorker: { vi: "Mở hồ sơ {name}", en: "Open profile of {name}" },
  workingWith: { vi: "Đang làm cùng nhân viên số", en: "Working with digital workers" },
  nobody: { vi: "Chưa phối hợp với nhân viên số nào trong nhiệm vụ này.", en: "Not working with a digital worker in this mission yet." },
  inMission: { vi: "Trong nhiệm vụ này", en: "In this mission" },
  noActions: { vi: "Chưa có quyết định hay bàn giao nào.", en: "No decision or handover yet." },
  waiting: { vi: "Đang chờ quyết định: {title}", en: "Waiting on a decision: {title}" },
  approved: { vi: "Đã duyệt: {title}", en: "Approved: {title}" },
  rejected: { vi: "Đã từ chối: {title}", en: "Rejected: {title}" },
  handed: { vi: "Đã giao cho {to}: {label}", en: "Handed to {to}: {label}" },
  illustrative: { vi: "Vai trò và đội nhân viên số là minh hoạ, không phải một người cụ thể.", en: "The role and team are illustrative, not a specific person." },
});

function actionText(a: HumanAction, granted: readonly string[], nameOf: (id: string) => string, stepOfWaiting?: string): string {
  switch (a.kind) {
    case "waiting": return t(stepOfWaiting && granted.includes(stepOfWaiting) ? MSG.approved : MSG.waiting, { title: t(a.title) });
    case "approved": return t(MSG.approved, { title: t(a.title) });
    case "rejected": return t(MSG.rejected, { title: t(a.title) });
    case "handed": return t(MSG.handed, { to: nameOf(a.to), label: t(a.label) });
    default: {
      const never: never = a;
      throw new Error(`HumanProfile: unknown action ${JSON.stringify(never)}`);
    }
  }
}

/** One of my workers, with their state now. Its own subscription: a state flip re-renders this row alone. */
export function TeamRow({ worker }: { worker: Worker }) {
  const state = useStore((s) => selectEffectiveWorkerState(s, worker.id));
  const select = useStore((s) => s.selectWorker);
  return (
    <li>
      <button
        type="button"
        data-testid={`team-worker-${worker.id}`}
        aria-label={t(MSG.openWorker, { name: worker.name })}
        onClick={() => select(worker.id)}
        className="flex w-full items-center gap-2.5 rounded-lg border border-line-soft bg-card-2/60 px-2 py-1.5 text-left transition-colors hover:border-human/50 hover:bg-card-2"
      >
        <AvatarDisc name={worker.name} kind={worker.kind} look={worker.look} size="sm" glow={state === "WORKING" || state === "COLLABORATING"} />
        <span className="min-w-0 flex-1 break-words text-[13px] font-medium leading-tight text-ink">{worker.name}</span>
        <Chip tone={STATE_TONE[state]} pulse={state === "WORKING" || state === "COLLABORATING"} className="shrink-0 whitespace-nowrap">{t(STATE_LABEL[state])}</Chip>
        <ChevronRight aria-hidden className="h-3.5 w-3.5 shrink-0 text-muted" />
      </button>
    </li>
  );
}

export function HumanProfile({ human, titleId, onClose }: { human: HumanColleague; titleId: string; onClose: () => void }) {
  useLocale();
  const state = useStore((s) => selectWorkerState(s, human.id));
  const focusWorker = useStore((s) => s.focusWorker);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const mission = useStore(selectMission);
  // Discrete slices only: pending approval and actions change when an event is crossed.
  const snapshot = useDiscreteSnapshot();
  const granted = useStore((s) => s.approvalsGranted);
  const pendingStep = snapshot.pendingApprovalStepId ?? undefined;
  const actions = humanActionsOf(mission, snapshot, human.id);
  const partners = useStore(useShallow((s) => humanPartnersOf(selectMission(s), s.snapshot, human.id)));
  const name = t(human.role);
  const team = teamOf(human.id, workers);
  // My own team is already listed above: this section is for anyone else they are working with.
  const names = partners.flatMap((id) => {
    const worker = workers.find((w) => w.id === id);
    return worker && worker.supervisorId !== human.id ? [worker] : [];
  });

  return (
    <>
      <header className="flex flex-col gap-2 border-b border-line-soft px-4 py-3">
        <div className="flex items-center gap-3">
          <AvatarDisc name={name} kind="human" size="lg" glow={false} />
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="m-0 break-words text-base font-semibold leading-tight tracking-tight text-ink">{name}</h2>
            <p className="m-0 mt-0.5 text-xs text-muted">{t(DEPARTMENT_SHORT[human.department])}</p>
          </div>
          <IconButton label={t(PROFILE_MSG.focusCamera)} onClick={() => focusWorker(human.id)} data-testid="profile-focus">
            <Crosshair aria-hidden className="h-4 w-4" />
          </IconButton>
          <IconButton label={t(COMMON.close)} onClick={onClose} data-testid="profile-close">
            <X aria-hidden className="h-4 w-4" />
          </IconButton>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <HumanTag />
          <Chip tone={STATE_TONE[state]} testId="profile-state" className="whitespace-nowrap">{t(STATE_LABEL[state])}</Chip>
        </div>
      </header>
      <div data-testid="human-profile" className="scroll-thin flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-4">
        {team.length > 0 && (
          <section data-testid="human-team" className="flex flex-col gap-2">
            <h3 className="m-0 flex items-baseline justify-between gap-2 text-sm font-semibold text-human">
              {t(MSG.myTeam)}
              <span className="text-xs font-medium tabular-nums">{team.length}</span>
            </h3>
            <ul className="m-0 flex list-none flex-col gap-1 p-0">
              {team.map((w) => <TeamRow key={w.id} worker={w} />)}
            </ul>
          </section>
        )}
        <Section title={t(MSG.responsibility)}>
          <p data-testid="human-responsibility" className="m-0 text-sm leading-relaxed text-ink-2 [text-wrap:pretty]">{t(human.responsibility)}</p>
        </Section>
        {(names.length > 0 || team.length === 0) && <Section title={t(MSG.workingWith)} testId="human-partners">
          {names.length === 0 ? (
            <p className="m-0 text-sm text-muted">{t(MSG.nobody)}</p>
          ) : (
            <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
              {names.map((w) => (
                <li key={w.id} className="flex items-center gap-2 text-sm text-ink">
                  <AvatarDisc name={w.name} kind={w.kind} look={w.look} size="xs" glow={false} />
                  <span className="min-w-0 break-words">{w.name}</span>
                </li>
              ))}
            </ul>
          )}
        </Section>}
        <Section title={t(MSG.inMission)} testId="human-actions">
          {actions.length === 0 ? (
            <p className="m-0 text-sm text-muted">{t(MSG.noActions)}</p>
          ) : (
            <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
              {actions.map((a, i) => (
                <li key={`${a.t}-${i}`} className="flex items-baseline gap-2 text-sm leading-snug text-ink">
                  <span className="shrink-0 font-mono text-[10px] tabular-nums text-muted">{fmt.clock(mission.startedAt, a.t)}</span>
                  <span className="min-w-0 [text-wrap:pretty]">{actionText(a, granted, (id) => actorName(id, workers, humans), pendingStep)}</span>
                </li>
              ))}
            </ul>
          )}
        </Section>
        <div className="flex items-start gap-2 text-xs leading-relaxed text-muted" data-testid="human-illustrative">
          <DemoBadge />
          <span className="[text-wrap:pretty]">{t(MSG.illustrative)}</span>
        </div>
      </div>
    </>
  );
}
