/** Marks a person among digital workers, the same way everywhere. */
import { t } from "@/i18n";
import { Chip } from "@/ui/common";
import type { ActorRef } from "./people";
import { PEOPLE } from "./messages";

export function HumanTag() {
  return <Chip tone="neutral" className="shrink-0 whitespace-nowrap">{t(PEOPLE.humanTag)}</Chip>;
}

export function ActorName({ actor }: { actor: ActorRef }) {
  return <span className="inline-flex flex-wrap items-center gap-1"><span>{actor.name}</span>{actor.human && <HumanTag />}</span>;
}
