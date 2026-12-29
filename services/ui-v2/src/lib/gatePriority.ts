import { defineMessages, t } from "@/lib/i18n";
import type { PendingGate } from "@/lib/companyTypes";

export type GatePriority = "urgent" | "high" | "normal";
export type GatePriorityFilter = "all" | GatePriority;

export const GATE_PRIORITY_FILTERS: readonly GatePriorityFilter[] = [
  "all",
  "urgent",
  "high",
  "normal",
];

export const GATE_PRIORITY_ORDER: Record<GatePriority, number> = {
  urgent: 0,
  high: 1,
  normal: 2,
};

export const gatePriorityMsgs = defineMessages({
  filterAll: {
    id: "shell.gates.priority-all",
    defaultMessage: "Tất cả",
    description: "Bộ lọc mọi mức độ ưu tiên của gate",
  },
  filterAriaLabel: {
    id: "shell.gates.priority-aria",
    defaultMessage: "Lọc gate theo mức độ ưu tiên",
    description: "Nhãn vùng bộ lọc ưu tiên gate",
  },
  filterEmpty: {
    id: "shell.gates.priority-empty",
    defaultMessage: "Không có gate nào ở mức ưu tiên này.",
    description: "Thông báo trống khi lọc gate theo ưu tiên",
  },
  high: {
    id: "shell.gates.priority-high",
    defaultMessage: "Cao",
    description: "Mức ưu tiên cao của gate đang chờ",
  },
  normal: {
    id: "shell.gates.priority-normal",
    defaultMessage: "Thường",
    description: "Mức ưu tiên bình thường của gate đang chờ",
  },
  urgent: {
    id: "shell.gates.priority-urgent",
    defaultMessage: "Khẩn cấp",
    description: "Mức ưu tiên khẩn cấp của gate đang chờ",
  },
});

const URGENT_RE = /\b(urgent|critical|hotfix|blocker|incident|outage|security|rollback|p0)\b|khẩn/i;
const HIGH_RE = /\b(high|deploy|release|migration|schema|production|prod|merge|p1)\b|ưu tiên cao/i;

function normalizeExplicitPriority(raw: PendingGate["priority"]): GatePriority | null {
  if (raw === null || raw === undefined) return null;
  if (typeof raw === "number") {
    if (raw <= 1) return "urgent";
    if (raw === 2) return "high";
    return "normal";
  }
  const s = String(raw).trim().toLowerCase();
  if (!s) return null;
  if (s === "urgent" || s === "critical" || s === "p0" || s === "0" || s === "1") {
    return "urgent";
  }
  if (s === "high" || s === "p1" || s === "2") {
    return "high";
  }
  if (s === "normal" || s === "medium" || s === "low" || s === "p2" || s === "p3" || s === "3" || s === "4") {
    return "normal";
  }
  return null;
}

export function getGatePriority(gate: PendingGate, nowMs: number = Date.now()): GatePriority {
  const explicit = normalizeExplicitPriority(gate.priority);
  if (explicit) return explicit;

  const text = [gate.question, gate.phase, gate.kind, gate.environment].filter(Boolean).join(" ");
  if (URGENT_RE.test(text)) return "urgent";
  if (HIGH_RE.test(text)) return "high";

  if (gate.createdAt) {
    const createdMs = Date.parse(gate.createdAt);
    if (Number.isFinite(createdMs)) {
      const ageMs = nowMs - createdMs;
      if (ageMs >= 30 * 60_000) return "urgent";
      if (ageMs >= 10 * 60_000) return "high";
    }
  }

  return "normal";
}

export function getGatePriorityLabel(priority: GatePriority): string {
  if (priority === "urgent") return t(gatePriorityMsgs.urgent);
  if (priority === "high") return t(gatePriorityMsgs.high);
  return t(gatePriorityMsgs.normal);
}

export function getGatePriorityFilterLabel(filter: GatePriorityFilter): string {
  if (filter === "all") return t(gatePriorityMsgs.filterAll);
  return getGatePriorityLabel(filter);
}

export function countGatesByPriority(
  gates: PendingGate[],
  nowMs: number = Date.now(),
): Record<GatePriority, number> {
  const counts: Record<GatePriority, number> = {
    urgent: 0,
    high: 0,
    normal: 0,
  };
  for (const g of gates) {
    counts[getGatePriority(g, nowMs)] += 1;
  }
  return counts;
}

export function filterGatesByPriority(
  gates: PendingGate[],
  filter: GatePriorityFilter,
  nowMs: number = Date.now(),
): PendingGate[] {
  const matched = filter === "all"
    ? [...gates]
    : gates.filter((g) => getGatePriority(g, nowMs) === filter);

  return matched.sort((a, b) => {
    const pa = GATE_PRIORITY_ORDER[getGatePriority(a, nowMs)];
    const pb = GATE_PRIORITY_ORDER[getGatePriority(b, nowMs)];
    if (pa !== pb) return pa - pb;
    const ta = a.createdAt ? Date.parse(a.createdAt) : Number.NaN;
    const tb = b.createdAt ? Date.parse(b.createdAt) : Number.NaN;
    if (Number.isFinite(ta) && Number.isFinite(tb)) return ta - tb;
    return 0;
  });
}
