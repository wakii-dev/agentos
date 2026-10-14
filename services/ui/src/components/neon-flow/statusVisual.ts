import type { IntlShape } from 'react-intl';
import type { AgentStatus } from '@/types/agent-work';

/* Map trạng thái / archetype -> tín hiệu hình ảnh. Màu thật nằm trong
   neon-flow.css (theo data-status); ở đây chỉ chuẩn hoá + chọn class. */

const KNOWN: readonly AgentStatus[] = [
  'pending',
  'queued',
  'running',
  'succeeded',
  'failed',
  'skipped',
  'cancelled',
];

export function statusOf(raw: string): AgentStatus {
  return (KNOWN as readonly string[]).includes(raw) ? (raw as AgentStatus) : 'pending';
}

/** Class cho chấm trạng thái (phân biệt thêm bằng hình — a11y). */
export function dotClass(status: AgentStatus): string {
  return `neon-dot neon-dot--${status}`;
}

/** status -> biến màu token (chuỗi var(), không hardcode). Cho edge / minimap. */
const STATUS_COLOR: Record<AgentStatus, string> = {
  pending: 'var(--status-neutral)',
  queued: 'var(--status-info)',
  running: 'var(--accent)',
  succeeded: 'var(--status-ok)',
  failed: 'var(--status-err)',
  skipped: 'var(--status-neutral)',
  cancelled: 'var(--status-neutral)',
};

export function statusColorVar(status: AgentStatus): string {
  return STATUS_COLOR[status];
}

/** archetype (design-time) -> biến màu token. Trả về chuỗi var(), không hardcode. */
const ARCHETYPE_COLOR: Record<string, string> = {
  fetch: 'var(--status-info)',
  transform: 'var(--accent)',
  mapping: 'var(--accent)',
  reconcile: 'var(--status-warn)',
  detect: 'var(--status-warn)',
  evaluator: 'var(--status-warn)',   // scores/judges — assessment family (like detect/reconcile)
  report: 'var(--status-ok)',
  narrative: 'var(--status-ok)',     // LLM summary — output/report family
  notify: 'var(--status-warn)',
  approval: 'var(--status-err)',
};

export function archetypeColorVar(archetype: string): string {
  return ARCHETYPE_COLOR[archetype] ?? 'var(--status-neutral)';
}

/**
 * The LIFECYCLE colour a run node (and the minimap) should show — the ONE source
 * of truth for the JS paths (the Neon node itself is CSS-driven via --c +
 * --archetype-c; this keeps the minimap and the classic node identical to it):
 *   grey (not started) → accent (running) → the agent's ARCHETYPE colour
 *   (succeeded, = its teams/new colour) → red (failed).
 */
export function lifecycleColorVar(status: string, kind?: string): string {
  switch (statusOf(status)) {
    case 'succeeded':
      return archetypeColorVar(kind ?? '');
    case 'running':
      return 'var(--accent)';
    case 'failed':
      return 'var(--status-err)';
    case 'queued':
      return 'var(--status-info)';
    default: // pending / skipped / cancelled
      return 'var(--status-neutral)';
  }
}

/**
 * Canonical archetype key order for the legend. Derived from ARCHETYPE_COLOR so
 * the legend, minimap and node borders all share ONE source of truth — never a
 * second hardcoded color/order table. The legend renders only archetypes that
 * are actually present, but always in this canonical order.
 */
export const ARCHETYPE_LEGEND: readonly string[] = Object.keys(ARCHETYPE_COLOR);

/**
 * Archetype → i18n group-label key (display grouping). When an archetype has no
 * curated group key (e.g. a newly-registered one not yet localised), the label
 * helper falls back to the registry display_name, then to the raw archetype id.
 * Co-located here with the archetype colors so the legend (and the classic
 * orchestration diagram) share one labelling vocabulary without an import cycle.
 */
export const ARCHETYPE_GROUP_KEY: Record<string, string> = {
  fetch: 'team_creation.group.fetch',
  transform: 'team_creation.group.transform',
  reconcile: 'team_creation.group.reconcile',
  detect: 'team_creation.group.reconcile',
  mapping: 'team_creation.group.transform',
  report: 'team_creation.group.report',
  notify: 'team_creation.group.notify',
  approval: 'team_creation.group.approval',
};

export function archetypeGroupLabel(
  archetype: string,
  intl: IntlShape,
  displayName?: Map<string, string>,
): string {
  const key = ARCHETYPE_GROUP_KEY[archetype];
  const fallback = displayName?.get(archetype) ?? archetype;
  if (key) return intl.formatMessage({ id: key, defaultMessage: fallback });
  return fallback;
}
