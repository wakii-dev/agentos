/**
 * People and digital workers share handoffs and approvals, so an id in an event may be either. Every
 * name shown for an id resolves here, so a human colleague never surfaces as a raw id. Humans are
 * known by their role: this demo names no real person.
 */
import type { HumanColleague, Worker } from "@/domain/types";
import { t } from "@/i18n";

export function actorName(id: string, workers: readonly Worker[], humans: readonly HumanColleague[]): string {
  const worker = workers.find((w) => w.id === id);
  if (worker) return worker.name;
  const human = humans.find((h) => h.id === id);
  return human ? t(human.role) : id;
}
