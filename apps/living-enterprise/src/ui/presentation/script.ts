/**
 * The 3-minute guided demo for FPT Retail leadership, in the owner's five acts: five scenes with
 * voiceover-ready captions. Published company figures appear only through PublishedFacts, read from
 * src/demo/company.ts; every workforce number is DEMO and the captions say so. `enter(store)` drives the store imperatively; the overlay navigates to `route` so
 * the right panel follows. Timings are in seconds from the start of the presentation.
 */
import type { Message } from "@/i18n";
import { t } from "@/i18n";
import type { Mission } from "@/domain/types";
import { DEFAULT_SPEED, selectMission, type AppState } from "@/engine/store";
import { findBottleneck, findFailure, missionFailed } from "@/ui/collab/insights";

/** Something that happens partway through a scene, in seconds from its start. */
export interface SceneBeat {
  atSec: number;
  run(store: AppState): void;
}

/** Arrive just before a moment, so the viewer sees it happen. */
const LEAD_IN_MS = 2_000;
/** Act 3: the executive's words are typed into the command bar first, then handed to the team. */
export const COMMAND_AT_SEC = 4.5;

/** Forward only: if playback already passed the moment, a jump back would teleport people on screen. */
function seekAhead(store: AppState, t: number): void {
  const target = Math.max(0, t - LEAD_IN_MS);
  if (target > store.tMs) store.seek(target);
}

export interface PresentationScene {
  id: string;
  start: number;
  end: number;
  route: string;
  title: Message;
  caption: Message;
  /** Show FPT Retail's published figures, in their own block, with this scene. */
  published?: boolean;
  enter(store: AppState): void;
  /** The moments worth seeing: reached by seeking, at walking speed, never by a faster clock. */
  beats?: SceneBeat[];
}

/** The hero mission is the first one in the script. */
export function heroMission(store: AppState): Mission {
  const hero = store.missions[0];
  if (!hero) throw new Error("presentation: no missions to run");
  return hero;
}

/** The show closes on the hero mission's finished state. */
export function closeShow(store: AppState): void {
  const hero = heroMission(store);
  if (store.missionId !== hero.id) store.selectMission(hero.id);
  store.seek(hero.durationMs);
}

/** Scene 2 opens this worker's profile. */
export const SPOTLIGHT_WORKER_ID = "w_coordinator";

export const SCENES: PresentationScene[] = [
  {
    id: "reveal", start: 0, end: 30, route: "/office", published: true,
    title: { vi: "Trụ sở sống", en: "The Living Headquarters" },
    caption: { vi: "Đây là mạng lưới của FPT Retail, theo số liệu công bố. Tên và quy trình của nhân viên số lấy từ nền tảng; mọi số liệu vận hành trong bài trình bày là mô phỏng, không phải kết quả thực tế.", en: "This is FPT Retail's network, from published figures. Digital workers' names and workflows come from the platform; every operating number in this presentation is simulated, not an actual result." },
    enter(store) {
      store.selectWorker(null);
      store.focusDepartment(null);
      store.setPanelOpen(false);
      store.setView("office");
      store.setIntro("pending");
    },
  },
  {
    id: "team", start: 30, end: 60, route: "/colleagues",
    title: { vi: "Gặp đồng nghiệp số", en: "Meet Your Digital Colleagues" },
    caption: { vi: "Một người phụ trách cả đội nhân viên số, cùng trong một văn phòng: người giao định hướng, nhân viên số làm việc lặp lại, người ra quyết định. Tên và quy trình của nhân viên số lấy từ nền tảng; vai trò của người và cách chia đội là minh hoạ, số liệu vận hành là mô phỏng.", en: "One person leads a whole team of digital workers, in one office: people give direction, digital workers do the repetitive work, people decide. Digital workers' names and workflows come from the platform; people's roles and the team split are illustrative, and operating numbers are simulated." },
    enter(store) {
      store.setIntro("done");
      store.setPanelOpen(true);
      store.setView("colleagues");
      store.focusWorker(SPOTLIGHT_WORKER_ID);
    },
  },
  {
    id: "mission", start: 60, end: 105, route: "/mission",
    title: { vi: "Giao nhiệm vụ cho đội ngũ", en: "Give the Workforce a Mission" },
    caption: { vi: "Trong kịch bản mô phỏng này, một người phụ trách giao nhiệm vụ cho cả đội ngay trên văn phòng. Điều phối viên AI tách việc, gọi đúng đồng nghiệp, camera đi theo luồng công việc, và ở bước rủi ro thì dừng lại để người quyết định. Không có quy trình thật nào được chạy.", en: "In this simulated scenario, one person gives the whole team a mission right on the office floor. The AI Coordinator splits the work, calls the right colleagues, the camera follows the workflow, and on risky steps it stops for a person to decide. No real workflow is run." },
    enter(store) {
      const hero = heroMission(store);
      store.setIntro("done");
      store.setView("mission");
      store.selectWorker(null);
      store.setSpeed(DEFAULT_SPEED);
      store.selectMission(hero.id);
      // The command moment: the bar opens over the office and the executive's words are typed out. The
      // detail panel stays beside the stage (the route opens it), so the plan is read as it forms.
      store.setPanelOpen(true);
      store.openCommandBar(t(hero.prompt));
    },
    beats: [
      // The executive hands it to the team: the coordinator mobilises, the camera follows the workflow.
      { atSec: COMMAND_AT_SEC, run(store) { const hero = heroMission(store); store.giveMission(hero.id, t(hero.prompt)); store.setPanelOpen(true); } },
      // The moment the coordinator stops for a person to decide…
      { atSec: 18, run(store) { const gate = selectMission(store).events.find((e) => e.type === "approval.requested"); if (gate) seekAhead(store, gate.t); } },
      // …and the moment that person decides.
      { atSec: 32, run(store) { const decided = selectMission(store).events.find((e) => e.type === "approval.decided"); if (decided) seekAhead(store, decided.t); } },
    ],
  },
  {
    id: "value", start: 105, end: 140, route: "/economy",
    title: { vi: "Xem giá trị kinh doanh hình thành", en: "Watch Business Value Materialize" },
    caption: { vi: "Thời gian tiết kiệm, token, chi phí AI và giá trị quy đổi hình thành theo từng bước, và mỗi con số đều truy được về sự kiện tạo ra nó. Đây là số mô phỏng, không phải kết quả kinh doanh của FPT Retail.", en: "Time saved, tokens, AI cost and converted value build up step by step, and every figure traces back to the events behind it. These numbers are simulated, not FPT Retail's business results." },
    enter(store) {
      const hero = heroMission(store);
      store.setIntro("done");
      store.setPanelOpen(true);
      if (store.missionId !== hero.id) store.selectMission(hero.id);
      store.seek(hero.durationMs);
      store.setView("economy");
      store.setCameraPreset("executive-overview");
    },
  },
  {
    id: "time-travel", start: 140, end: 180, route: "/time-travel",
    title: { vi: "Tua lại doanh nghiệp", en: "Rewind the Enterprise" },
    caption: { vi: "Và có thể tua lại mọi lần thực thi, kể cả lần thất bại: tắc nghẽn ở đâu, vì sao thất bại, ai đã làm gì, ai đã duyệt. Cả văn phòng đi theo thanh thời gian.", en: "And every execution can be rewound, even a failed one: where the bottleneck was, why it failed, who did what, who approved it. The whole office follows the timeline." },
    enter(store) {
      store.setIntro("done");
      store.setPanelOpen(true);
      store.setView("time-travel");
      // The execution that truly failed, when the script has one: rewinding is about learning from it.
      const failed = store.missions.find(missionFailed);
      if (failed && store.missionId !== failed.id) store.selectMission(failed.id);
      // Open on where it got stuck; the beat below moves on to why it failed.
      const stuck = findBottleneck(failed ?? selectMission(store));
      store.seek(stuck ? stuck.startT : 0);
      store.setSpeed(DEFAULT_SPEED);
      store.resume();
      store.setCameraPreset("isometric");
    },
    beats: [
      { atSec: 18, run(store) { const failure = findFailure(selectMission(store)); if (failure) seekAhead(store, failure.at); } },
    ],
  },
];

export const TOTAL_SECONDS = SCENES[SCENES.length - 1].end;

/** The act the command bar belongs to; in the other acts the stage shows no command surface. */
export const COMMAND_SCENE = SCENES.findIndex((s) => s.id === "mission");

export function sceneDuration(i: number): number {
  const s = SCENES[i];
  return s ? s.end - s.start : 0;
}
