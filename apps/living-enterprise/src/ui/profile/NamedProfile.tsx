/**
 * The card of a named person (demo/namedPeople.ts): name, title, department and the one line the owner gave, then the digital workers
 * of the department they head, grouped under the team leads who stay their supervisors. No state, no mission section and no figure of
 * their own: only what is true of them. The digital workers are illustrative, and the card says so; the person is not.
 */
import { X } from "lucide-react";
import type { HumanColleague } from "@/domain/types";
import { useStore } from "@/engine/store";
import { COMMON, defineMessages, t, useLocale } from "@/i18n";
import { DemoBadge, IconButton } from "@/ui/common";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { AvatarDisc } from "@/ui/shell/AvatarDisc";
import { HumanTag } from "@/ui/shell/HumanTag";
import { teamOf } from "@/ui/shell/team";
import { TeamRow } from "./HumanProfile";
import { Section } from "./Section";

export const NAMED_MSG = defineMessages({
  responsibility: { vi: "Trách nhiệm", en: "Responsibility" },
  department: { vi: "Nhân viên số trong phòng", en: "Digital workers in the department" },
  illustrative: { vi: "Các nhân viên số và trưởng nhóm trong phòng là minh hoạ.", en: "The department's digital workers and team leads are illustrative." },
});

export function NamedProfile({ human, titleId, onClose }: { human: HumanColleague; titleId: string; onClose: () => void }) {
  useLocale();
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const name = t(human.name ?? human.role);
  const leads = humans.filter((h) => h.department === human.department).map((lead) => ({ lead, team: teamOf(lead.id, workers) })).filter((g) => g.team.length > 0);
  const total = leads.reduce((n, g) => n + g.team.length, 0);
  return (
    <>
      <header className="flex flex-col gap-2 border-b border-line-soft px-4 py-3">
        <div className="flex items-center gap-3">
          <AvatarDisc name={name} kind="human" size="lg" glow={false} />
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="m-0 break-words text-base font-semibold leading-tight tracking-tight text-ink">{name}</h2>
            <p data-testid="named-role" className="m-0 mt-0.5 text-xs text-ink-2">{t(human.role)} · <span className="text-muted">{t(DEPARTMENT_SHORT[human.department])}</span></p>
          </div>
          <IconButton label={t(COMMON.close)} onClick={onClose} data-testid="profile-close">
            <X aria-hidden className="h-4 w-4" />
          </IconButton>
        </div>
        <div className="flex flex-wrap items-center gap-1"><HumanTag /></div>
      </header>
      <div data-testid="human-profile" className="scroll-thin flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-4">
        <Section title={t(NAMED_MSG.responsibility)}>
          <p data-testid="human-responsibility" className="m-0 text-sm leading-relaxed text-ink-2 [text-wrap:pretty]">{t(human.responsibility)}</p>
        </Section>
        {total > 0 && (
          <section data-testid="named-department" className="flex flex-col gap-3">
            <h3 className="m-0 flex items-baseline justify-between gap-2 text-sm font-semibold text-human">
              {t(NAMED_MSG.department)}
              <span className="text-xs font-medium tabular-nums">{total}</span>
            </h3>
            {leads.map(({ lead, team }) => (
              <div key={lead.id} className="flex flex-col gap-1">
                <h4 className="m-0 text-xs font-medium text-muted">{t(lead.role)}</h4>
                <ul className="m-0 flex list-none flex-col gap-1 p-0">
                  {team.map((w) => <TeamRow key={w.id} worker={w} />)}
                </ul>
              </div>
            ))}
          </section>
        )}
        <div className="flex items-start gap-2 text-xs leading-relaxed text-muted" data-testid="named-illustrative">
          <DemoBadge />
          <span className="[text-wrap:pretty]">{t(NAMED_MSG.illustrative)}</span>
        </div>
      </div>
    </>
  );
}
