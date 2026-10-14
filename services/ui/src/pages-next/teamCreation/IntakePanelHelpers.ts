import type {
  IntakeMapped,
  IntakeReadinessIssue,
  IntakeTransform,
} from '@/lib/api';

// The intake source `kind`/`access_method` maps to the user-facing source options.
export type IntakeSource = Record<string, unknown>;

export function kindToSourceId(src: IntakeSource): string {
  const kind = String(src?.kind ?? '');
  const access = String(src?.access_method ?? '');
  if (kind === 'portal') return 'recording';
  if (kind === 'file' || kind === 'folder') return 'upload';
  if (kind === 'api') {
    if (access === 'live') return 'live';
    return src.content_kind === 'document' ? 'url' : 'api';
  }
  return 'upload';
}

export function applySourceId(src: IntakeSource, id: string): IntakeSource {
  const next: IntakeSource = { ...src };
  delete next.access_method;
  if (id === 'recording') next.kind = 'portal';
  else if (id === 'upload') next.kind = 'file';
  else if (id === 'api') next.kind = 'api';
  else if (id === 'url') {
    next.kind = 'api';
    next.content_kind = 'document';
  }
  else if (id === 'live') {
    next.kind = 'api';
    next.access_method = 'live';
  }
  return next;
}

// Pull the editable op-chain out of the raw IntakeSchema (`intake.transforms[]`).
export function extractTransforms(
  intake: Record<string, unknown> | null | undefined,
): IntakeTransform[] {
  const raw = intake && intake.transforms;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((transform): transform is Record<string, unknown> => (
      !!transform && typeof transform === 'object'
    ))
    .map((transform) => ({
      op: typeof transform.op === 'string' ? transform.op : '',
      params: (
        transform.params && typeof transform.params === 'object'
          ? transform.params
          : {}
      ) as Record<string, unknown>,
      description: typeof transform.description === 'string'
        ? transform.description
        : undefined,
    }))
    .filter((transform) => transform.op);
}

export type ConfidenceLevel = 'high' | 'med' | 'low';

export function confidenceLevel(score: number): ConfidenceLevel {
  if (!Number.isFinite(score)) return 'low';
  if (score >= 0.8) return 'high';
  if (score >= 0.5) return 'med';
  return 'low';
}

export const CONFIDENCE_BADGE_CLASS: Record<ConfidenceLevel, string> = {
  high: 'bg-status-ok-bg text-status-ok-text border-status-ok-border',
  med: 'bg-status-warn-bg text-status-warn-text border-status-warn-border',
  low: 'bg-status-err-bg text-status-err-text border-status-err-border',
};

// Mirrors intake_mapper's bounded unknown penalty for legacy payloads without a rollup.
const UNKNOWN_ROLLUP_PENALTY = 0.15;
const UNKNOWN_ROLLUP_PENALTY_CAP = 0.45;

export function overallConfidence(mapped: IntakeMapped | null | undefined): number {
  if (!mapped) return 0;
  if (
    typeof mapped.overall_confidence === 'number'
    && Number.isFinite(mapped.overall_confidence)
  ) {
    return Math.max(0, Math.min(1, mapped.overall_confidence));
  }
  const all = mapped.mapped ?? [];
  const known = all.filter((entry) => !entry.unknown);
  if (known.length === 0) return 0;
  const mean = known.reduce(
    (sum, entry) => sum + (Number.isFinite(entry.confidence) ? entry.confidence : 0),
    0,
  ) / known.length;
  const unknownCount = all.length - known.length;
  const penalty = Math.min(
    UNKNOWN_ROLLUP_PENALTY * unknownCount,
    UNKNOWN_ROLLUP_PENALTY_CAP,
  );
  return Math.max(0, Math.min(1, mean - penalty));
}

const MARK_OK = '\u2705';
const MARK_WARN_VS = '\uFE0F';
const MARK_WARN_BARE = '\u26A0';
const MARK_WARN = MARK_WARN_BARE + MARK_WARN_VS;
const MARK_ERR = '\u274C';

export function issueIsBlocking(issue: IntakeReadinessIssue): boolean {
  if (typeof issue !== 'string') {
    if (issue.severity) return String(issue.severity).toLowerCase() === 'error';
    return issueIsBlocking(String(issue.message ?? ''));
  }
  const value = issue.trim();
  if (value.startsWith(MARK_ERR)) return true;
  if (value.startsWith(MARK_WARN) || value.startsWith(MARK_WARN_BARE)) return false;
  return /orphan|undeclared|unresolved/i.test(value)
    || /khai b[aá]o phi[eê]n/i.test(value)
    || /ph[aâ]n gi[aả]i/i.test(value);
}

export function issueText(issue: IntakeReadinessIssue): string {
  if (typeof issue !== 'string') {
    const message = String(issue.message ?? issue.code ?? '').trim();
    return issue.where ? `${message} (${issue.where})` : message;
  }
  return issue
    .replace(new RegExp(`^[${MARK_OK}${MARK_WARN_BARE}${MARK_ERR}\\uFE0F\\s]+`), '')
    .trim() || issue;
}
