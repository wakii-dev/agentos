import type { IntlShape } from 'react-intl';
import type { SessionRemediationFlow } from './sessions/useSessionRemediation';

// `key` is the catalog source_system slug. It used to be a closed union; with the
// P5 re-wire the system list is sourced from GET /portal-catalog (DB SoT) so the
// key is an open string. `label` is either an i18n key (for the seeded systems
// that already have curated translations) or a plain display_name from the catalog.
export type SystemKey = string;
// Entity codes are now data, not a closed union — the set per system comes from the
// catalog row's `entities` (DB SoT), so any string a portal declares is valid.
export type Entity = string;

export interface SystemMeta {
  key: SystemKey;
  label: string;
  domain: string;
  url: string;
  // The entity codes this system is split across (e.g. CQT → HNI/HCM/DAG), sourced
  // from the catalog. `needsEntity` is simply this list being non-empty.
  entities: string[];
  needsEntity: boolean;
}

// P5 FE re-wire: FALLBACK_SYSTEMS is the seeded catalog used only until
// GET /portal-catalog (api.portalCatalog) resolves, or if it returns empty — so the
// New Session sheet never renders a blank picker. The live list comes from the DB,
// including each system's `entities` set (the catalog is the SoT for it now).
export const FALLBACK_SYSTEMS: SystemMeta[] = [
  { key: 'cqt_portal', label: 'sessions.system.cqt_portal', domain: 'cqt_portal', url: 'hoadondientu.gdt.gov.vn', entities: ['HNI', 'HCM', 'DAG'], needsEntity: true },
  { key: 'bi_report', label: 'sessions.system.bi_report', domain: 'bi_report', url: 'bi.fptshop.com.vn', entities: [], needsEntity: false },
  { key: 'einvoice', label: 'sessions.system.einvoice', domain: 'einvoice', url: 'einvoice-app.frt.vn', entities: [], needsEntity: false },
];

// i18n labels exist for the seeded systems; a catalog row reuses the curated label
// when its slug matches, else shows its own display_name.
const SEEDED_LABELS: Record<string, string> = {
  cqt_portal: 'sessions.system.cqt_portal',
  bi_report: 'sessions.system.bi_report',
  einvoice: 'sessions.system.einvoice',
};

/** Label for an entity code — curated i18n key when one exists, else the raw code. */
export function entityLabel(code: string, intl: IntlShape): string {
  return intl.formatMessage({ id: `sessions.entity.${code}`, defaultMessage: code });
}

/** Map a /portal-catalog row to the page's SystemMeta shape. `entities` (and thus
 *  `needsEntity`) now comes straight from the catalog row — no slug/url inference. */
export function catalogToSystem(row: { source_system: string; display_name: string; login_url: string; entities?: string[] }): SystemMeta {
  const slug = row.source_system;
  const url = (row.login_url || '').replace(/^https?:\/\//, '').replace(/\/$/, '');
  const entities = Array.isArray(row.entities) ? row.entities : [];
  return {
    key: slug,
    label: SEEDED_LABELS[slug] ?? row.display_name ?? slug,
    domain: slug,
    url,
    entities,
    needsEntity: entities.length > 0,
  };
}

export interface SessionRow {
  session_id?: string;
  key?: string;
  source_system: string;
  target_url?: string;
  entity?: string | null;
  status: string;
  name?: string;
  capturer?: string;
  holder?: string;
  actor?: string;
  created_at?: string;
  captured_at?: string;
  expires_at?: string;
  expires_in_days?: number | null;
  // user re-logins instead of assuming it is alive (the login-probe is the real check).
  expiry_unknown?: boolean;
  /** Server-DERIVED readiness (TD-0129): false when the run gate would refuse this
   *  session for want of a usable probe policy. Consumed by `sessionStatusLabel`.
   *  Superseded by `policy_state` (3-state, D-4); kept for back-compat. */
  policy_ready?: boolean;
  /** Typed reason behind `policy_ready === false` (e.g. `UNPROBEABLE`). */
  policy_reason?: string | null;
  /** Server-DERIVED 3-state readiness (TD-0129, D-4): `not_configured` | `ready` |
   *  `verifiable`. Preferred over `policy_ready`; consumed by `sessionStatusLabel`. */
  policy_state?: 'ready' | 'verifiable' | 'not_configured';
  bound_agents?: string[];
  /** T6/R-05: published-scope workflows bound to this session (for binding display). */
  bound_workflows?: { workflow_id: string; name: string }[];
  bound_workflow_count?: number;
}

export interface BrowserSession {
  id: string;
  token: string;
  targetUrl: string;
}

/** The id every session mutation addresses — `session_id`, else the legacy `key`.
 *  Extracted verbatim from the repeated `s.session_id ?? s.key ?? ''` expression. */
export function sessionKey(session: SessionRow): string {
  return session.session_id ?? session.key ?? '';
}

/**
 * The typed session data/adapter seam consumed by the Sessions page (Stage 12 ·
 * Package 2A.3). Every query, mutation, invalidation, toast and error path the
 * page used to own inline now lives behind this shape (`useSessionsPage`), so
 * Stage 13 (typed session probe + remediation contract) extends ONE module
 * instead of the page's JSX.
 */
export interface SessionsPageAdapter {
  /** `platform.admin` — gates the per-tile transfer-ownership action. */
  isAdmin: boolean;
  /** Source-system catalog (`['portal-catalog']`), falling back to FALLBACK_SYSTEMS. */
  systems: SystemMeta[];
  /** Raw `['sessions']` list; drives the empty state (unfiltered, as before). */
  sessions: SessionRow[];
  /** Rendered rows: revoked hidden, source order preserved. */
  visibleSessions: SessionRow[];
  isLoading: boolean;
  error: unknown;
  refetch: () => void;
  /** `?bind_agent=` deep-link — bind-intent arriving from a failed run. */
  bindAgent?: string;
  /** `?highlight=` deep-link match (session_id or legacy key). */
  isHighlighted: (session: SessionRow) => boolean;
  /**
   * Package 2B / TD-0069: probe ONE session's portal liveness through the single probe
   * owner. The tile is presentational again — it neither owns the mutation nor reads a
   * boolean verdict (the typed producer emits `status`: alive | dead | unknown).
   */
  probeSession: (session: SessionRow) => void;
  isProbing: (session: SessionRow) => boolean;
  /** True while THIS session's re-login capture is in-flight (R-06 RC2) — the tile
   *  disables its re-login button so a repeat click can't spawn a duplicate successor. */
  isRelogging: (session: SessionRow) => boolean;
  /** The `?remediation=<id>` repair flow, or `null` when the URL carries no id. */
  remediation: SessionRemediationFlow | null;
  sheetOpen: boolean;
  openSheet: () => void;
  closeSheet: () => void;
  browserSession: BrowserSession | null;
  closeBrowserSheet: () => void;
  onSessionStarted: (browserSession: BrowserSession) => void;
  onCaptured: () => void;
  onReLogin: (session: SessionRow) => Promise<void>;
  revokeTarget: SessionRow | null;
  /** Expired target → "remove" (cleanup) wording; active → "revoke". */
  revokeIsExpired: boolean;
  requestRevoke: (session: SessionRow) => void;
  cancelRevoke: () => void;
  confirmRevoke: () => void;
  transferTarget: SessionRow | null;
  transferPending: boolean;
  requestTransfer: (session: SessionRow) => void;
  cancelTransfer: () => void;
  confirmTransfer: (newOwner: string) => void;
  renameTarget: SessionRow | null;
  renamePending: boolean;
  requestRename: (session: SessionRow) => void;
  cancelRename: () => void;
  confirmRename: (name: string) => void;
}

export function resolveSystem(session: SessionRow, systems: SystemMeta[]): SystemMeta {
  const raw = (session.source_system ?? '').toLowerCase();
  const direct = systems.find((s) => s.key.toLowerCase() === raw || s.label.toLowerCase() === raw);
  if (direct) return direct;
  const haystack = `${raw} ${session.target_url ?? ''}`.toLowerCase();
  const byHint = (pred: (s: SystemMeta) => boolean) => systems.find(pred);
  if (haystack.includes('cqt') || haystack.includes('hoadondientu') || haystack.includes('gdt.gov')) {
    const m = byHint((s) => s.entities.length > 0);
    if (m) return m;
  }
  if (haystack.includes('einvoice')) {
    const m = byHint((s) => s.key.includes('einvoice') || s.url.includes('einvoice'));
    if (m) return m;
  }
  if (haystack.includes('bi') || haystack.includes('fptshop')) {
    const m = byHint((s) => s.key.includes('bi') || s.url.includes('fptshop'));
    if (m) return m;
  }
  return {
    key: session.source_system ?? 'unknown',
    label: session.source_system ?? 'Unknown',
    domain: session.source_system ?? 'unknown',
    url: session.target_url?.replace(/^https?:\/\//, '') ?? '',
    entities: [],
    needsEntity: false,
  };
}

/** A label is either an i18n key (seeded systems) or a plain catalog display_name.
 *  i18n keys all start with "sessions." — anything else renders verbatim. */
export function systemLabel(meta: SystemMeta, intl: IntlShape): string {
  return meta.label.startsWith('sessions.')
    ? intl.formatMessage({ id: meta.label, defaultMessage: meta.key })
    : meta.label;
}
