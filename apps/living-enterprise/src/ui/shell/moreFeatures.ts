/**
 * The secondary features, as ONE list (owner 2026-11-08, 16:50: "fewer features on the main screen, finish the core
 * first"). The main screen keeps the 3-floor office, free walk, one mission with human approval and its value result,
 * and the intro; everything here is off the main surface and reachable from the header's "Thêm" menu (MoreMenu.tsx),
 * which renders this list as it is: add, drop or reorder a feature here and nowhere else.
 *
 * Each entry opens its feature through the feature's own entry point, so it works exactly as it did from its old
 * button: Ask through the command bar's "ask" face, X-Ray through `setXrayOn`, What-If through the Economy view's
 * section (filled with today's team, as picking a department there does), the day through dayControl, and the two
 * cards with no state of their own through `store.cards` (engine/storeRound3.ts). Nothing here keeps a flag.
 *
 *   toggle   a layer or card that stays until turned off (a menu item with a check)
 *   open     opens the feature once; its own controls close it
 */
import { FlaskConical, Film, HeartPulse, Lightbulb, MessageCircleQuestionMark, ScanEye, type LucideIcon } from "lucide-react";
import { defineMessages, type Message } from "@/i18n";
import { useStore, type AppState } from "@/engine/store";
import { DAY_MSG } from "@/ui/day/messages";
import { blockedReason, startDayReplay, stopDayReplay } from "@/ui/day/dayControl";
import { forecastGroups } from "@/ui/forecast/base";
import { FORECAST } from "@/ui/forecast/messages";
import { startChange } from "@/ui/forecast/model";
import { readForecastContext } from "@/ui/forecast/useForecast";
import { COMMAND } from "@/ui/mission/messages";
import { PULSE } from "@/ui/pulse/messages";
import { WATCH_MSG } from "@/ui/watch/messages";
import { XRAY_MSG } from "@/ui/xray/messages";
import { setXrayOn } from "@/ui/xray/XrayToggle";

export const MORE_MSG = defineMessages({
  button: { vi: "Thêm", en: "More" },
  menu: { vi: "Tính năng khác", en: "More features" },
  ask: { vi: "Hỏi là bay tới", en: "Ask and fly" },
  askHint: { vi: "Hỏi, camera bay tới chỗ có câu trả lời", en: "Ask; the camera flies to the answer" },
  xrayHint: { vi: "Từng khối theo số liệu · phím X", en: "Each department by its numbers · key X" },
  whatIfHint: { vi: "Đội ngũ giả định và hai tương lai", en: "An assumed team and the two futures" },
  watchHint: { vi: "Đề xuất khi một nhóm sắp trễ hạn", en: "A suggestion when a team may run late" },
  pulseHint: { vi: "Nhịp làm việc của cả công ty, góc dưới bên trái", en: "The whole company's work rhythm, bottom left" },
  officeOnly: { vi: "Chỉ có trên màn văn phòng", en: "Only on the office view" },
  presenting: { vi: "Đang trình chiếu", en: "Presenting" },
});

export type MoreFeatureId = "ask" | "xray" | "whatIf" | "day" | "watch" | "pulse";

export interface MoreContext { navigate: (to: string) => void }

export interface MoreFeature {
  id: MoreFeatureId;
  icon: LucideIcon;
  label: Message;
  kind: "toggle" | "open";
  /** The line under the label: what it does, or how to turn it off. */
  hint(s: AppState): Message;
  /** For a toggle: on now. */
  on(s: AppState): boolean;
  /** Why it cannot be used now; null when it can. */
  blocked(s: AppState): Message | null;
  run(ctx: MoreContext): void;
}

const offOffice = (s: AppState) => s.view !== "office" || s.day.playing;
const DAY_BLOCKED = { presenting: DAY_MSG.busyPresenting, commission: DAY_MSG.busyCommission, intro: DAY_MSG.busyIntro } as const;

/** Economy → "Thử nếu như" open and in view: a What-If on today's team of the first department, unless one is open. */
function openWhatIfSection(ctx: MoreContext): void {
  const s = useStore.getState();
  if (!s.whatIf) {
    const first = forecastGroups(s.mode, s.workers)[0];
    if (first) s.openWhatIf(startChange(readForecastContext(s, first)));
  }
  ctx.navigate("/economy");
}

export const MORE_FEATURES: readonly MoreFeature[] = [
  {
    id: "ask", icon: MessageCircleQuestionMark, label: MORE_MSG.ask, kind: "open",
    hint: (s) => (s.mode === "live" ? COMMAND.liveWhy : MORE_MSG.askHint),
    on: (s) => s.commandBar.open && s.commandBar.face === "ask",
    blocked: (s) => (s.presentation.active ? MORE_MSG.presenting : null),
    run: () => useStore.getState().openCommandBar("", "ask"),
  },
  {
    id: "xray", icon: ScanEye, label: XRAY_MSG.button, kind: "toggle",
    hint: (s) => (s.xray.on ? XRAY_MSG.buttonOff : MORE_MSG.xrayHint),
    on: (s) => s.xray.on,
    blocked: (s) => (!s.xray.on && offOffice(s) ? MORE_MSG.officeOnly : null),
    run: () => setXrayOn(!useStore.getState().xray.on),
  },
  {
    id: "whatIf", icon: FlaskConical, label: FORECAST.title, kind: "open",
    hint: () => MORE_MSG.whatIfHint,
    on: (s) => s.split,
    blocked: (s) => (s.presentation.active ? MORE_MSG.presenting : null),
    run: openWhatIfSection,
  },
  {
    id: "day", icon: Film, label: DAY_MSG.button, kind: "toggle",
    hint: (s) => (s.day.playing ? DAY_MSG.buttonStop : DAY_MSG.buttonLabel),
    on: (s) => s.day.playing,
    blocked: (s) => {
      const why = s.day.playing ? null : blockedReason(s);
      return why ? DAY_BLOCKED[why] : null;
    },
    run: () => (useStore.getState().day.playing ? stopDayReplay() : startDayReplay()),
  },
  {
    id: "watch", icon: Lightbulb, label: WATCH_MSG.title, kind: "toggle",
    hint: () => MORE_MSG.watchHint,
    on: (s) => s.cards.watch,
    blocked: () => null,
    run: () => { const s = useStore.getState(); s.showCard("watch", !s.cards.watch); },
  },
  {
    id: "pulse", icon: HeartPulse, label: PULSE.title, kind: "toggle",
    hint: () => MORE_MSG.pulseHint,
    on: (s) => s.cards.pulse,
    blocked: () => null,
    run: () => { const s = useStore.getState(); s.showCard("pulse", !s.cards.pulse); },
  },
];
