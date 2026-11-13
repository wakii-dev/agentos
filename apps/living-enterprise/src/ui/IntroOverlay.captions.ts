/**
 * Which caption the intro shows, and its words, from the tour's plan and the store: the mission's own
 * title, the approver's role title (people are shown by role, never by name), and the result only once
 * the store's snapshot has finished, with the value the economy computes from it (all-or-nothing:
 * `missionEconomy`), else how many steps were done. Nothing is shown that the store does not hold.
 */
import { missionEconomy } from "@/domain/economics";
import { selectMission, type AppState } from "@/engine/store";
import { fmt, t } from "@/i18n";
import type { TourCaption, TourPlan } from "@/scene/intro/tour";
import { findPerson, isHuman } from "@/scene/people";
import { INTRO_MSG } from "./IntroOverlay.messages";

export function captionAt(plan: TourPlan | null, sec: number): TourCaption | null {
  return plan?.captions.find((c) => sec >= c.from && sec < c.to) ?? null;
}

/** A caption's words split round its one figure (the value created), which the bar sets large; `figure` is null when it has none. */
export interface CaptionLine { text: string; before: string; figure: string | null; after: string }

export function captionLine(c: TourCaption, plan: TourPlan, s: AppState): CaptionLine | null {
  const words = (text: string | null, figure: string | null = null): CaptionLine | null => {
    if (text === null) return null;
    const at = figure ? text.indexOf(figure) : -1;
    return at < 0 || !figure ? { text, before: text, figure: null, after: "" } : { text, before: text.slice(0, at), figure, after: text.slice(at + figure.length) };
  };
  const onMission = s.mode === "demo" && plan.missionId !== null && s.missionId === plan.missionId;
  switch (c.id) {
    case "entry": return words(t(INTRO_MSG.entry));
    case "glide": return words(t(INTRO_MSG.glide));
    case "arrival": return words(onMission ? t(INTRO_MSG.arrival, { title: t(selectMission(s).title) }) : null);
    case "approval": {
      if (!onMission) return null;
      const approver = findPerson(s, c.people[1]);
      return words(approver && isHuman(approver) ? t(INTRO_MSG.approval, { role: t(approver.role) }) : t(INTRO_MSG.approvalAnyone));
    }
    case "result": {
      if (!onMission || s.snapshot.status !== "finished") return null;
      const m = selectMission(s);
      const e = missionEconomy(m, s.snapshot);
      if (e.valueUsd <= 0) return words(t(INTRO_MSG.resultSteps, { done: e.completedSteps, total: e.totalSteps }));
      const value = fmt.usd(e.valueUsd, 0);
      return words(t(INTRO_MSG.resultValue, { value }), value);
    }
  }
}
