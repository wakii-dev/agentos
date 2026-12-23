/**
 * Mock company generator — bubble=bot (B chốt 2026-12-22). Deterministic theo
 * seed: same seed + same step ⇒ same data (vitest chứng minh). Tick mô phỏng
 * cả hành vi XẤU để thiết kế UI thật: bot kẹt blocked lâu, bot chờ gate dai.
 */
import type { CompanyMapData, OrcaStatus } from "@/lib/companyTypes";

/** PRNG mulberry32 — deterministic, không phụ thuộc Math.random. */
function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type MockBotSpec = {
  id: string;
  name: string;
  kind: "terminal" | "chat";
  repo: string;
  /** xác suất đổi trạng thái mỗi tick theo từng trạng thái đích */
  churn: number;
  /** bị ghim vào trạng thái này suốt simulation (kẹt / gate dai) */
  pinned?: OrcaStatus;
};

// trộn repo worker + chat agent như orca thật — 1 bubble = 1 bot // naming-ignore: tên field/key của orca
const BOTS: MockBotSpec[] = [
  { id: "agentos.dev", name: "Project setup", kind: "terminal", repo: "agentos", churn: 0.45 },
  { id: "agentos.captain", name: "Captain on duty", kind: "terminal", repo: "agentos", churn: 0.3, pinned: "done" },
  { id: "vinext.captain", name: "Content overview", kind: "terminal", repo: "vinext", churn: 0.35 },
  { id: "chat.mason", name: "mason", kind: "chat", repo: "QA/test", churn: 0.4 },
  { id: "chat.weaver", name: "weaver", kind: "chat", repo: "FE", churn: 0.5 },
  { id: "chat.scout", name: "scout", kind: "chat", repo: "research", churn: 0.4, pinned: "blocked" },
  { id: "chat.designer", name: "designer", kind: "chat", repo: "design", churn: 0.3, pinned: "waiting" },
  { id: "chat.smith", name: "smith", kind: "chat", repo: "merge", churn: 0.45 },
];

const CYCLE: OrcaStatus[] = ["working", "waiting", "working", "blocked", "working", "done"];

export type MockCompany = {
  /** Data ở bước `step` — pure, cùng seed + step ⇒ cùng kết quả. */
  snapshot(step: number): CompanyMapData;
};

export function createMockCompany(seed: number): MockCompany {
  function snapshot(step: number): CompanyMapData {
    const rand = mulberry32(seed * 7919 + step * 104729);
    const bots = BOTS.map((spec, i) => {
      const status: OrcaStatus =
        spec.pinned ?? CYCLE[(step + i * 2 + Math.floor(rand() * 3)) % CYCLE.length];
      return {
        id: spec.id,
        name: spec.name,
        kind: spec.kind,
        repo: spec.repo,
        status,
        bound: true,
        // age tăng theo step mô phỏng "giữ trạng thái lâu" (như UI Wakii)
        since: Date.parse("2026-12-22T00:00:00Z") + (step % 5) * 60_000,
      };
    });
    return {
      ts: Date.parse("2026-12-22T00:00:00Z") + step * 2000,
      source: "mock",
      bots,
    };
  }
  return { snapshot };
}
