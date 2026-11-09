/**
 * The ground-floor lobby (Gate 6B owner bar: "the lobby has nobody in it"): a front-desk person at
 * reception and visitors who walk in on the mission's clock. Demo Mode only, illustrative: a role title,
 * no personal name, nothing here describes a real person.
 *
 *   FRONT_DESK            Lễ tân FPT Shop: a person (not a digital worker, never in a KPI) who leads no pod,
 *                         so she is NOT in DEMO_HUMANS (each of those leads a pod of 4–8, R-5).
 *   lobbyVisitsOf(m)      the visits of mission m, a pure function of its id and duration (memoised)
 *   lobbyAt(m, tMs)       who is on the floor at mission time tMs, in which phase, and whom the desk serves
 *   lobbyWaitingAt(m, sofas, tMs)  who waits on the lobby's sofas (illustrative, below)
 *
 * A visit (mission ms): enter at the door → at the desk → [papers only: walk to the Legal & Labour pod, hand
 * the papers to its lead] → walk out. Visit n arrives at FIRST + n·SLOT + jitter (seeded, no randomness), so
 * replay, scrubbing and reset show the same lobby; never two at the desk at once, at most 3 on the floor,
 * and everyone is out before the mission ends. Each visit names the digital worker whose work it starts
 * (warranty intake, an online order, a BHXH or contract file): demo/feed.ts lists it as an ambient item,
 * so every walk in the lobby traces to the feed (R-22).
 *
 * Wired in R3-2 (T-15): FRONT_DESK is in the store's `humans` in Demo Mode (engine/store.ts), Workstation.tsx draws no
 * second desk for her, and scene/life/LobbyVisitors.tsx draws the visitors from `lobbyAt`.
 */
import type { AvatarLook, DepartmentId, HumanColleague, Mission, Vec3 } from "@/domain/types";
import type { Message } from "@/i18n";
import { RECEPTION_SEAT } from "./layout";
import { hashOf } from "./rosterCast";

export const FRONT_DESK_ID = "h_front_desk";

/** Reception, ground floor, facing the entrance (+z) like every desk: the one seat of demo/layout.ts. */
export const FRONT_DESK_SEAT: { position: Vec3; rotationY: number } = RECEPTION_SEAT;

export const FRONT_DESK: HumanColleague = {
  id: FRONT_DESK_ID,
  role: { vi: "Lễ tân FPT Shop", en: "FPT Shop front desk" },
  department: "fpt_shop",
  responsibility: {
    vi: "Đón khách và cán bộ nhân viên ở sảnh: nhận máy bảo hành, trả đơn online, chỉ đường tới đúng quầy. Chuyển việc cho nhân viên số của FPT Shop và Pháp chế.",
    en: "Welcomes customers and staff in the lobby: takes warranty devices, hands over online orders, points people to the right desk. Passes the work to the FPT Shop and Legal digital workers.",
  },
  look: { skin: "#ecc19f", hair: "#22170f", outfit: "#2f3a52", accent: "#cbd5e1", build: "b" },
  workstation: FRONT_DESK_SEAT,
  baseState: "IDLE",
  seatRole: "reception",
};

/** People on the floor who lead no pod. */
export const DEMO_LOBBY_STAFF: readonly HumanColleague[] = [FRONT_DESK];

export type VisitPurpose = "warranty" | "pickup" | "papers";
export type VisitPhase = "arriving" | "at-desk" | "to-host" | "with-host" | "leaving";

export interface LobbyVisit {
  /** "lobby:<missionId>:<n>". */
  id: string;
  purpose: VisitPurpose;
  /** Customers bring devices and collect orders; staff bring papers. */
  visitor: "customer" | "staff";
  groupId: DepartmentId;
  /** The digital worker whose work the visit starts. */
  workerId: string;
  /** The person the visitor walks on to (papers: the Legal & Labour lead); null = leaves from the desk. */
  hostId: string | null;
  /** Mission ms: door, desk, desk done, at host, host done, out (no host: the three middle marks are equal). */
  tEnter: number; tAtDesk: number; tLeaveDesk: number; tAtHost: number; tLeaveHost: number; tOut: number;
  /** What the visitor says at the desk, and the front desk's answer (speech bubbles). */
  says: Message;
  reply: Message;
  look: AvatarLook;
}

/** Mission-time spans (the default playback is 4×, so 12 s here is 3 s on screen). */
export const LOBBY_TIMING = {
  firstMs: 20_000, slotMs: 80_000, jitterMs: 20_000,
  walkInMs: 12_000, deskMs: 20_000, walkOutMs: 12_000,
  toHostMs: 40_000, hostMs: 24_000, hostOutMs: 48_000,
  /** Everyone is out this long before the mission ends. */
  marginMs: 2_000,
} as const;

export const LOBBY_MAX_ON_FLOOR = 3;

const PURPOSES: readonly VisitPurpose[] = ["warranty", "pickup", "papers"];
const LEGAL_LEAD = "h_labour";

const VISITOR_SKIN = ["#f1c9a8", "#e3b48e", "#d6a681", "#c98f6c", "#eec4a2", "#deb08c"];
const VISITOR_HAIR = ["#1b1b1b", "#2a1d14", "#3b2a1a", "#4a3626", "#111111"];
/** Street clothes, lighter than the office's suits so a visitor reads as someone from outside. */
const VISITOR_OUTFIT = ["#8a9bb0", "#b08968", "#7c8f6a", "#a3768f", "#c2a46b", "#6f8fa6"];

function lookOf(seed: number): AvatarLook {
  return {
    skin: VISITOR_SKIN[seed % VISITOR_SKIN.length], hair: VISITOR_HAIR[(seed >>> 3) % VISITOR_HAIR.length],
    outfit: VISITOR_OUTFIT[(seed >>> 6) % VISITOR_OUTFIT.length], accent: "#e2e8f0", build: (seed >>> 9) % 2 === 0 ? "a" : "b",
  };
}

const m = (vi: string, en: string): Message => ({ vi, en });

function errand(purpose: VisitPurpose, seed: number): Pick<LobbyVisit, "visitor" | "groupId" | "workerId" | "hostId" | "says" | "reply"> {
  if (purpose === "warranty") {
    return { visitor: "customer", groupId: "fpt_shop", workerId: "w_fs_warranty", hostId: null,
      says: m("Chào em, máy mình bị lỗi màn hình, gửi bảo hành giúp mình.", "Hi, my phone's screen has a fault. Can I leave it for warranty?"),
      reply: m("Dạ, em ghi nhận máy và nhắn anh chị ngày nhận lại ạ.", "Of course. I'll log it and message you when it's ready.") };
  }
  if (purpose === "pickup") {
    const code = 1000 + (seed % 9000);
    return { visitor: "customer", groupId: "fpt_shop", workerId: "w_fs_online", hostId: null,
      says: m(`Mình đến nhận đơn online, mã ${code}.`, `I'm here to collect online order ${code}.`),
      reply: m("Dạ, đơn của anh chị đây ạ.", "Here's your order.") };
  }
  const bhxh = seed % 2 === 0;
  return { visitor: "staff", groupId: "legal", workerId: bhxh ? "w_reviewer" : "w_legal", hostId: LEGAL_LEAD,
    says: bhxh ? m("Em gửi hồ sơ BHXH cho bên Pháp chế ạ.", "I've brought my BHXH file for Legal.") : m("Em nộp hợp đồng lao động đã ký ạ.", "I'm handing in my signed labour contract."),
    reply: m("Dạ, quầy Pháp chế & Lao động ngay cạnh sảnh, anh chị qua đó giúp em.", "Legal & Labour Relations is right by the lobby, please go over.") };
}

/** Mix of (mission seed, visit, tag) into [0, 1). */
function unit(seed: number, n: number, tag: number): number {
  return hashOf(`${seed}:${n}:${tag}`) / 4294967296;
}

const memo = new WeakMap<Mission, readonly LobbyVisit[]>();

/** The lobby visits of a mission, in arrival order. */
export function lobbyVisitsOf(mission: Mission): readonly LobbyVisit[] {
  const hit = memo.get(mission);
  if (hit) return hit;
  const T = LOBBY_TIMING;
  const seed = hashOf(`living-enterprise/lobby/v1/${mission.id}`);
  const out: LobbyVisit[] = [];
  for (let n = 0; ; n++) {
    const tEnter = T.firstMs + n * T.slotMs + Math.floor(unit(seed, n, 1) * T.jitterMs);
    const purpose = PURPOSES[(seed + n) % PURPOSES.length];
    const e = errand(purpose, hashOf(`${seed}:${n}:errand`));
    const tAtDesk = tEnter + T.walkInMs;
    const tLeaveDesk = tAtDesk + T.deskMs;
    const tAtHost = e.hostId ? tLeaveDesk + T.toHostMs : tLeaveDesk;
    const tLeaveHost = e.hostId ? tAtHost + T.hostMs : tLeaveDesk;
    const tOut = tLeaveHost + (e.hostId ? T.hostOutMs : T.walkOutMs);
    if (tEnter >= mission.durationMs) break;
    if (tOut > mission.durationMs - T.marginMs) continue;
    out.push({ id: `lobby:${mission.id}:${n}`, purpose, ...e, tEnter, tAtDesk, tLeaveDesk, tAtHost, tLeaveHost, tOut, look: lookOf(hashOf(`${seed}:${n}:look`)) });
  }
  memo.set(mission, out);
  return out;
}

export interface VisitorFrame {
  visit: LobbyVisit;
  phase: VisitPhase;
  /** 0..1 through the phase. */
  progress: number;
}

export interface LobbyFrame {
  visitors: VisitorFrame[];
  /** The visit at the desk, or null. */
  serving: string | null;
  /** The visit walking up to the desk (the front desk looks up), or null. */
  greeting: string | null;
}

const span = (t: number, a: number, b: number) => (b > a ? Math.min(1, Math.max(0, (t - a) / (b - a))) : 1);

function phaseOf(v: LobbyVisit, tMs: number): VisitorFrame | null {
  if (tMs < v.tEnter || tMs >= v.tOut) return null;
  if (tMs < v.tAtDesk) return { visit: v, phase: "arriving", progress: span(tMs, v.tEnter, v.tAtDesk) };
  if (tMs < v.tLeaveDesk) return { visit: v, phase: "at-desk", progress: span(tMs, v.tAtDesk, v.tLeaveDesk) };
  if (tMs < v.tAtHost) return { visit: v, phase: "to-host", progress: span(tMs, v.tLeaveDesk, v.tAtHost) };
  if (tMs < v.tLeaveHost) return { visit: v, phase: "with-host", progress: span(tMs, v.tAtHost, v.tLeaveHost) };
  return { visit: v, phase: "leaving", progress: span(tMs, v.tLeaveHost, v.tOut) };
}

/** Who is in the lobby at mission time `tMs`. Pure. */
export function lobbyAt(mission: Mission, tMs: number): LobbyFrame {
  const visitors: VisitorFrame[] = [];
  let serving: string | null = null;
  let greeting: string | null = null;
  if (!Number.isFinite(tMs)) return { visitors, serving, greeting };
  for (const v of lobbyVisitsOf(mission)) {
    const f = phaseOf(v, tMs);
    if (!f) continue;
    visitors.push(f);
    if (f.phase === "at-desk") serving = v.id;
    if (f.phase === "arriving") greeting = v.id;
  }
  return { visitors, serving, greeting };
}

/**
 * Visitors waiting on the lobby's sofas (density-2 review: the lobby read as bare stone). Illustrative, like the meeting rooms'
 * colleagues (demo/meetings.ts): a seat, a look, no name, never on the roster, in the feed or in a KPI; Live has none.
 *
 *   lobbyWaitsOf(m, sofas)        every sitting of mission m on `sofas` two-seat sofas (the scene's, scene/life/LobbyVisitorsSeats.ts)
 *   lobbyWaitingAt(m, sofas, t)   the ones seated at mission time t
 *
 * Each sofa runs one cycle, a stay then a free spell (WAIT_TIMING), from before the mission starts to past its end, so the idle
 * office (t = 0) and the finished one (t = durationMs) have people waiting. Sofa k starts its cycle a golden-ratio step after
 * sofa k − 1 (plus a shift seeded by the mission), so the sofas fill and free at different moments; each stay is seeded
 * within ± jitter, and two in three parties are two people side by side (seats 2k and 2k + 1), the rest one person on
 * either cushion. The same mission always gives the same sittings: replay, scrubbing and reset show the same lobby.
 */
export interface LobbyWait { id: string; /** 2 · sofa + cushion (0 left, 1 right). */ seat: number; from: number; to: number; look: AvatarLook; alone: boolean }

export const WAIT_TIMING = { stayMs: 150_000, freeMs: 90_000, jitterMs: 20_000 } as const;
const WAIT_STAGGER = 0.6180339887;

const waitMemo = new Map<string, readonly LobbyWait[]>();

/** Every sitting of the mission on `sofas` two-seat sofas. */
export function lobbyWaitsOf(mission: Pick<Mission, "id" | "durationMs">, sofas: number): readonly LobbyWait[] {
  const key = `${mission.id}|${mission.durationMs}|${sofas}`;
  const hit = waitMemo.get(key);
  if (hit) return hit;
  const T = WAIT_TIMING;
  const cycle = T.stayMs + T.freeMs;
  const seed = hashOf(`living-enterprise/lobby-wait/v1/${mission.id}`);
  const shift = (seed % 1000) / 1000;
  const out: LobbyWait[] = [];
  for (let sofa = 0; sofa < sofas; sofa++) {
    const phase = (shift + sofa * WAIT_STAGGER) % 1;
    for (let k = 0; ; k++) {
      const from = Math.round((k - phase) * cycle);
      if (from > mission.durationMs) break;
      const n = sofa * 1000 + k;
      const to = from + T.stayMs + Math.round((unit(seed, n, 7) * 2 - 1) * T.jitterMs);
      if (to <= 0) continue;
      const alone = unit(seed, n, 8) < 1 / 3;
      const cushions = alone ? [unit(seed, n, 9) < 0.5 ? 0 : 1] : [0, 1];
      for (const c of cushions) out.push({ id: `wait:${mission.id}:${sofa}:${k}:${c}`, seat: 2 * sofa + c, from, to, alone, look: lookOf(hashOf(`${seed}:${n}:${c}:wait`)) });
    }
  }
  waitMemo.set(key, out);
  return out;
}

/** The visitors seated at mission time `tMs` (clamped to the mission: the idle and the finished office have them too). Pure. */
export function lobbyWaitingAt(mission: Pick<Mission, "id" | "durationMs">, sofas: number, tMs: number): LobbyWait[] {
  if (!Number.isFinite(tMs)) return [];
  const t = Math.min(Math.max(tMs, 0), mission.durationMs);
  return lobbyWaitsOf(mission, sofas).filter((w) => t >= w.from && t < w.to);
}
