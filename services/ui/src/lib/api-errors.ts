/**
 * Centralized API error helpers (R-05 / T-04).
 *
 * Goal: never surface raw API JSON to end-users. Parse FastAPI's
 * `{detail: ...}` shape, map known error codes to i18n keys, fall back
 * gracefully.
 *
 * Use:
 *   import { ApiError, formatApiError } from '@/lib/api-errors';
 *   try { ... } catch (e) { toast.error(formatApiError(e, intl)); }
 */
import type { IntlShape } from 'react-intl';
import { emitSpan } from '@/lib/telemetry';

export type ErrorCategory =
  | 'validation'
  | 'workflow_contract'
  | 'permission'
  | 'configuration'
  | 'dependency'
  | 'conflict'
  | 'system'
  | 'legacy';

export interface ErrorLocation {
  scope: string;
  phase?: string;
  resource_id?: string;
  agent_id?: string;
  operation_id?: string;
  field?: string;
  json_pointer?: string;
}

export interface ErrorContext {
  phase_label?: string;
  agent_name?: string;
  step_name?: string;
  step_task?: string;
}

export interface ErrorResolution { detail: string }

export interface ValidationIssue {
  code: string;
  detail: string;
  pointer?: string;
  location?: ErrorLocation;
  context?: ErrorContext;
  resolution?: ErrorResolution;
}

export interface AppErrorShape {
  status: number;
  code: string;
  category: ErrorCategory;
  title?: string;
  detail?: string;
  location?: ErrorLocation;
  context?: ErrorContext;
  resolution?: ErrorResolution;
  retryable: boolean;
  traceId?: string;
  errors?: ValidationIssue[];
  source: 'canonical' | 'legacy' | 'network';
}

export interface ErrorPresentation {
  title: string;
  description: string;
  locationText?: string;
  stepTaskText?: string;
  resolution?: string;
  severity: 'info' | 'warning' | 'error';
  fieldErrors: Array<{ field: string; message: string; code?: string }>;
  retryable: boolean;
  traceId?: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

const STABLE_ERROR_CODE = /^[A-Z][A-Z0-9_]+$/;

const CANONICAL_CATEGORIES: ReadonlySet<ErrorCategory> = new Set([
  'validation', 'workflow_contract', 'permission', 'configuration',
  'dependency', 'conflict', 'system',
]);

function optionalString(record: Record<string, unknown>, key: string): string | undefined {
  return typeof record[key] === 'string' ? record[key] : undefined;
}

function parseLocation(value: unknown): ErrorLocation | undefined {
  if (!isRecord(value) || typeof value.scope !== 'string') return undefined;
  return {
    scope: value.scope,
    phase: optionalString(value, 'phase'),
    resource_id: optionalString(value, 'resource_id'),
    agent_id: optionalString(value, 'agent_id'),
    operation_id: optionalString(value, 'operation_id'),
    field: optionalString(value, 'field'),
    json_pointer: optionalString(value, 'json_pointer'),
  };
}

function parseContext(value: unknown): ErrorContext | undefined {
  if (!isRecord(value)) return undefined;
  return {
    phase_label: optionalString(value, 'phase_label'),
    agent_name: optionalString(value, 'agent_name'),
    step_name: optionalString(value, 'step_name'),
    step_task: optionalString(value, 'step_task'),
  };
}

function parseValidationIssues(value: unknown): ValidationIssue[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    if (!isRecord(item) || typeof item.code !== 'string' || typeof item.detail !== 'string') return [];
    return [{
      code: item.code,
      detail: item.detail,
      pointer: optionalString(item, 'pointer'),
      location: parseLocation(item.location),
      context: parseContext(item.context),
      resolution: isRecord(item.resolution) && typeof item.resolution.detail === 'string'
        ? { detail: item.resolution.detail }
        : undefined,
    }];
  });
}

/**
 * Structured API error. Thrown by `call()` in `api.ts` when fetch returns !ok.
 * Extends Error so existing handlers reading `e.message` still work — but
 * `status` and `body` give downstream code structured access.
 */
export class ApiError extends Error {
  status: number;
  statusText: string;
  body: unknown;
  raw: string;
  code: string;
  category: ErrorCategory;
  title?: string;
  detail?: string;
  location?: ErrorLocation;
  context?: ErrorContext;
  resolution?: ErrorResolution;
  retryable: boolean;
  traceId?: string;
  errors?: ValidationIssue[];
  source: 'canonical' | 'legacy' | 'network';

  constructor(status: number, statusText: string, raw: string) {
    let parsed: unknown = raw;
    try { parsed = JSON.parse(raw); } catch { /* keep raw */ }
    const normalized = normalizeApiErrorBody(status, parsed);
    super(normalized.title || statusText || 'API request failed');
    this.name = 'ApiError';
    this.status = status;
    this.statusText = statusText;
    this.body = parsed;
    this.raw = raw;
    this.code = normalized.code;
    this.category = normalized.category;
    this.title = normalized.title;
    this.detail = normalized.detail;
    this.location = normalized.location;
    this.context = normalized.context;
    this.resolution = normalized.resolution;
    this.retryable = normalized.retryable;
    this.traceId = normalized.traceId;
    this.errors = normalized.errors;
    this.source = normalized.source;
  }
}

function categoryForStatus(status: number): ErrorCategory {
  if (status === 401 || status === 403) return 'permission';
  if (status === 409) return 'conflict';
  if (status === 422 || status === 400) return 'validation';
  if (status === 502 || status === 503 || status === 504) return 'dependency';
  if (status >= 500) return 'system';
  return 'legacy';
}

export function normalizeApiErrorBody(status: number, body: unknown): AppErrorShape {
  const outer = isRecord(body) ? body : null;
  const canonical = outer
    && typeof outer.code === 'string'
    && STABLE_ERROR_CODE.test(outer.code)
    && typeof outer.category === 'string'
    && CANONICAL_CATEGORIES.has(outer.category as ErrorCategory)
    && typeof outer.type === 'string' && outer.type.startsWith('/problems/')
    && typeof outer.title === 'string'
    && outer.status === status
    && typeof outer.detail === 'string'
    && typeof outer.instance === 'string' && outer.instance.startsWith('/problem-instances/')
    && typeof outer.retryable === 'boolean'
    && typeof outer.trace_id === 'string'
    ? outer
    : null;
  if (canonical) {
    return {
      status,
      code: canonical.code as string,
      category: canonical.category as ErrorCategory,
      title: typeof canonical.title === 'string' ? canonical.title : undefined,
      detail: typeof canonical.detail === 'string' ? canonical.detail : undefined,
      location: parseLocation(canonical.location),
      context: parseContext(canonical.context),
      resolution: isRecord(canonical.resolution) && typeof canonical.resolution.detail === 'string'
        ? { detail: canonical.resolution.detail }
        : undefined,
      retryable: canonical.retryable === true,
      traceId: typeof canonical.trace_id === 'string' ? canonical.trace_id : undefined,
      errors: parseValidationIssues(canonical.errors),
      source: 'canonical',
    };
  }

  const detail = outer?.detail;
  const root = isRecord(detail) ? detail : outer;
  const candidate = root && (
    typeof root.error === 'string' ? root.error : typeof root.code === 'string' ? root.code : null
  );
  const code = candidate && (candidate in ERROR_CODE_TO_I18N || candidate === 'LLM_UNAVAILABLE')
    ? candidate
    : 'UNKNOWN_API_ERROR';
  return {
    status,
    code,
    category: categoryForStatus(status),
    retryable: status >= 500,
    errors: [],
    source: 'legacy',
  };
}

export function toAppError(error: unknown): AppErrorShape {
  if (error instanceof ApiError) return error;
  return {
    status: 0,
    code: 'NETWORK_ERROR',
    category: 'dependency',
    retryable: true,
    errors: [],
    source: 'network',
  };
}

/**
 * Extract the most user-meaningful error code from a FastAPI-style body.
 * Supports:
 *   - {detail: {error: "CODE", ...}}
 *   - {detail: "string"}
 *   - {error: "CODE"}
 *   - plain string
 */
export function extractErrorCode(body: unknown): string | null {
  if (!body) return null;
  if (typeof body === 'string') return STABLE_ERROR_CODE.test(body) ? body : null;
  if (typeof body !== 'object') return null;
  const obj = body as Record<string, unknown>;
  const detail = obj.detail;
  if (detail && typeof detail === 'object') {
    const err = (detail as Record<string, unknown>).error;
    if (typeof err === 'string' && STABLE_ERROR_CODE.test(err)) return err;
  }
  if (typeof detail === 'string') return STABLE_ERROR_CODE.test(detail) ? detail : null;
  if (typeof obj.error === 'string' && STABLE_ERROR_CODE.test(obj.error)) return obj.error;
  return null;
}

/**
 * Extract field-level errors from a VALIDATION_ERROR response.
 * Returns map like {schedule: "required"} or null if not a field-validation error.
 */
export function extractFieldErrors(body: unknown): Record<string, string> | null {
  if (!body || typeof body !== 'object') return null;
  const detail = (body as Record<string, unknown>).detail;
  if (!detail || typeof detail !== 'object') return null;
  const fields = (detail as Record<string, unknown>).fields;
  if (!fields || typeof fields !== 'object') return null;
  return fields as Record<string, string>;
}

/**
 * Extract the structured validator errors from a 422 INVALID_SPEC response.
 * Backend shape: {error:"INVALID_SPEC", errors:[{path?, message, code?}, ...]}
 * (it may also arrive nested under {detail: {...}}). Returns null when the body
 * is not an INVALID_SPEC payload so callers can fall back to a generic message.
 */
export function extractSpecErrors(
  body: unknown,
): Array<{ path?: string; message: string; code?: string }> | null {
  if (!body || typeof body !== 'object') return null;
  const obj = body as Record<string, unknown>;
  // Unwrap FastAPI {detail: ...} if present.
  const root = (obj.detail && typeof obj.detail === 'object' ? obj.detail : obj) as Record<string, unknown>;
  if (root.error !== 'INVALID_SPEC') return null;
  const raw = root.errors;
  if (!Array.isArray(raw)) return [];
  return raw.map((e) => {
    if (typeof e === 'string') return { message: e };
    const item = e as Record<string, unknown>;
    return {
      path: typeof item.path === 'string' ? item.path : undefined,
      message: typeof item.message === 'string' ? item.message : JSON.stringify(item),
      code: typeof item.code === 'string' ? item.code : undefined,
    };
  });
}

/**
 * Typed 422 GRAPH_INVALID body (FastAPI wraps under {detail}). Used by the
 * interactive orchestration editor to surface validation_errors inline + revert
 * local state. Returns null when the body is not a GRAPH_INVALID payload.
 */
export interface GraphInvalidBody { error: 'GRAPH_INVALID'; validation_errors: string[] }

export function extractGraphInvalid(body: unknown): GraphInvalidBody | null {
  if (!body || typeof body !== 'object') return null;
  const obj = body as Record<string, unknown>;
  const root = (obj.detail && typeof obj.detail === 'object' ? obj.detail : obj) as Record<string, unknown>;
  if (root.error !== 'GRAPH_INVALID') return null;
  const errs = root.validation_errors;
  return { error: 'GRAPH_INVALID', validation_errors: Array.isArray(errs) ? errs.map(String) : [] };
}

/**
 * Map known backend error codes to i18n message keys.
 * Unknown codes fall through to the generic fallback.
 */
const ERROR_CODE_TO_I18N: Record<string, string> = {
  GRAPH_INVALID: 'errors.api.graph_invalid',
  VALIDATION_ERROR: 'errors.api.validation_error',
  INVALID_SCHEDULE: 'errors.api.invalid_schedule',
  INVALID_CRON_EXPRESSION: 'errors.api.invalid_cron_expression',
  // Team creation upload validation
  UNSUPPORTED_FILE_FORMAT: 'errors.api.unsupported_file_format',
  FILE_TOO_LARGE: 'errors.api.file_too_large',
  EMPTY_DOCUMENT: 'errors.api.empty_document',
  LLM_UNAVAILABLE: 'errors.api.llm_unavailable',
  // Workflow contract / activation
  WORKFLOW_CONTRACT_INVALID: 'errors.api.workflow_contract_invalid',
  TRIAL_STALE: 'errors.api.trial_stale',
  // Generic dependency / system fallbacks (canonical 5xx carry code at top-level)
  DEPENDENCY_UNAVAILABLE: 'errors.api.dependency_unavailable',
  INTERNAL_ERROR: 'errors.api.internal_error',
  // Runtime operations: run start/cancel/session/schedule
  SESSION_EXPIRED: 'errors.api.session_expired',
  SESSION_REQUIRED: 'errors.api.session_required',
  // MR394 package 2B: the frozen session-liveness + remediation matrix. Every code the
  // typed UI can receive has localized copy, so no surface falls back to a server detail
  // string (or worse, a raw body) for these paths.
  SESSION_NOT_READY: 'errors.api.session_not_ready',
  SESSION_NOT_FOUND: 'errors.api.session_not_found',
  SESSION_REVOKE_FAILED: 'errors.api.session_revoke_failed',
  SOURCE_SYSTEM_MISMATCH: 'errors.api.source_system_mismatch',
  REMEDIATION_NOT_FOUND: 'errors.api.remediation_not_found',
  REMEDIATION_FORBIDDEN: 'errors.api.remediation_forbidden',
  REMEDIATION_EXPIRED: 'errors.api.remediation_expired',
  REMEDIATION_ALREADY_APPLIED: 'errors.api.remediation_already_applied',
  REMEDIATION_STALE: 'errors.api.remediation_stale',
  REMEDIATION_CONTEXT_MISSING: 'errors.api.remediation_context_missing',
  REMEDIATION_APPLY_FAILED: 'errors.api.remediation_apply_failed',
  RUN_NOT_RUNNABLE: 'errors.api.run_not_runnable',
  INVALID_DATE_RANGE: 'errors.api.invalid_date_range',
  CANCEL_INVALID_STATE: 'errors.api.cancel_invalid_state',
  INVALID_TIMEZONE: 'errors.api.invalid_timezone',
  SCHEDULE_CONFLICT: 'errors.api.schedule_conflict',
  // Authoring/catalog
  AGENT_NOT_FOUND: 'errors.api.agent_not_found',
  AGENT_NAME_INVALID: 'errors.api.agent_name_invalid',
  AGENT_ARCHETYPE_UNKNOWN: 'errors.api.agent_archetype_unknown',
  AGENT_CONFIG_INVALID: 'errors.api.agent_config_invalid',
  AGENT_DUPLICATE: 'errors.api.agent_duplicate',
  DRAFT_NOT_FOUND: 'errors.api.draft_not_found',
  DRAFT_ALREADY_PUBLISHED: 'errors.api.draft_already_published',
  DRAFT_DSL_INVALID: 'errors.api.draft_dsl_invalid',
  PROPOSAL_NOT_FOUND: 'errors.api.proposal_not_found',
  PROPOSAL_INVALID: 'errors.api.proposal_invalid',
  PROPOSAL_NOT_PENDING: 'errors.api.proposal_not_pending',
  PROPOSAL_NOT_OWNER: 'errors.api.proposal_not_owner',
  WORKFLOW_NOT_FOUND: 'errors.api.workflow_not_found',
  WORKFLOW_DUPLICATE: 'errors.api.workflow_duplicate',
  // Administration and integrations
  KEYCLOAK_UNAVAILABLE: 'errors.api.keycloak_unavailable',
  USER_NOT_FOUND: 'errors.api.user_not_found',
  USER_EXISTS: 'errors.api.user_exists',
  INVALID_EMAIL: 'errors.api.invalid_email',
  INVALID_USERNAME: 'errors.api.invalid_username',
  INVALID_ROLE: 'errors.api.invalid_role',
  INVALID_CHAIN: 'errors.api.invalid_chain',
  SELF_LOCKOUT: 'errors.api.self_lockout',
  SELF_DISABLE: 'errors.api.self_disable',
  TENANT_EXISTS: 'errors.api.tenant_exists',
  TENANT_NOT_FOUND: 'errors.api.tenant_not_found',
  DOMAIN_EXISTS: 'errors.api.domain_exists',
  DOMAIN_NOT_FOUND: 'errors.api.domain_not_found',
  PERMISSION_NOT_FOUND: 'errors.api.permission_not_found',
  UNKNOWN_FLAG: 'errors.api.unknown_flag',
  UNKNOWN_ANALYZER_MODE: 'errors.api.unknown_analyzer_mode',
  POLICY_INVALID: 'errors.api.policy_invalid',
  // R-2 fail-loud: an activate/run gate rejected a stepless (bare-graph)
  // workflow whose agent specs were never generated — tell the user to recreate
  // the team rather than dumping the raw 422 body.
  NOT_RUNNABLE: 'errors.api.not_runnable',
  NEEDS_SPEC: 'errors.api.needs_spec',
  NO_GRAPH: 'errors.api.no_graph',
  SAMPLE_GEN_FAILED: 'errors.api.sample_gen_failed',
  TRIAL_FAILED: 'errors.api.trial_failed',
  ACTIVATE_FAILED: 'errors.api.activate_failed',
  DIRECTIVE_FAILED: 'errors.api.directive_failed',
};

const ERROR_RESOLUTION_TO_I18N: Record<string, string> = {
  INVALID_SCHEDULE: 'errors.resolution.invalid_schedule',
  INVALID_CRON_EXPRESSION: 'errors.resolution.invalid_cron_expression',
  TRIAL_STALE: 'errors.resolution.trial_stale',
};

const CATEGORY_TO_I18N: Record<ErrorCategory, string> = {
  validation: 'errors.category.validation',
  workflow_contract: 'errors.category.workflow_contract',
  permission: 'errors.category.permission',
  configuration: 'errors.category.configuration',
  dependency: 'errors.category.dependency',
  conflict: 'errors.category.conflict',
  system: 'errors.category.system',
  legacy: 'errors.api.generic',
};

export function presentApiError(error: unknown, intl: IntlShape): ErrorPresentation {
  const appError = toAppError(error);
  const mappedKey = ERROR_CODE_TO_I18N[appError.code];
  const description = appError.source === 'canonical' && appError.detail
    ? appError.detail
    : mappedKey
      ? intl.formatMessage({ id: mappedKey })
      : appError.detail || intl.formatMessage({ id: CATEGORY_TO_I18N[appError.category] });
  const resolutionKey = ERROR_RESOLUTION_TO_I18N[appError.code];
  const labels = [appError.context?.phase_label, appError.context?.agent_name, appError.context?.step_name]
    .filter((value): value is string => !!value);
  const fields = extractFieldErrors(error instanceof ApiError ? error.body : undefined);
  const issueFields = (appError.errors ?? []).map((issue) => ({
    field: issue.location?.field || issue.pointer || issue.code,
    message: issue.detail,
    code: issue.code,
  }));
  return {
    title: appError.title || intl.formatMessage({ id: `errors.title.${appError.category}` }),
    description,
    locationText: labels.length ? labels.join(' · ') : undefined,
    stepTaskText: appError.context?.step_task,
    resolution: resolutionKey
      ? intl.formatMessage({ id: resolutionKey })
      : appError.resolution?.detail,
    severity: appError.category === 'conflict' ? 'warning' : 'error',
    fieldErrors: issueFields.length > 0
      ? issueFields
      : fields ? Object.entries(fields).map(([field, message]) => ({ field, message })) : [],
    retryable: appError.retryable,
    traceId: appError.traceId,
  };
}

export function trackApiError(error: unknown, surface: string): void {
  const appError = toAppError(error);
  const attributes: Record<string, string | boolean> = {
    'error.code': appError.code,
    'error.category': appError.category,
    'error.source': appError.source,
    'error.surface': surface,
    'error.retryable': appError.retryable,
  };
  if (appError.traceId) attributes['error.trace_id'] = appError.traceId;
  emitSpan('api_error_presented', attributes);
}

/**
 * Convert any thrown error to a user-friendly localized string.
 * Never returns raw JSON — falls back to generic message if no code matches.
 */
export function formatApiError(e: unknown, intl: IntlShape, fallbackId = 'errors.api.generic'): string {
  if (e instanceof ApiError) {
    const code = extractErrorCode(e.body);
    // T-3.4 / F-10: the analyze endpoint degrades to a STRUCTURED 503
    // {error: "LLM_UNAVAILABLE", message: …} when the AI is not configured or
    // temporarily unreachable. Surface the friendly copy — checked BEFORE the
    // generic 5xx branch below, which would otherwise swallow it into
    // "Lỗi máy chủ" and the user would never learn the AI needs configuring.
    if (code === 'LLM_UNAVAILABLE') {
      return intl.formatMessage({
        id: 'errors.api.llm_unavailable',
        defaultMessage: 'AI chưa được cấu hình hoặc tạm thời không phản hồi. Vui lòng thử lại sau hoặc liên hệ quản trị viên để bật trợ lý AI.',
      });
    }
    // Canonical 5xx errors carry their stable code at the TOP LEVEL (not body.error),
    // so extractErrorCode() misses them. Prefer the ApiError's normalized code + its
    // already-localized detail before the generic server-error fallback below — else a
    // retryable KEYCLOAK_UNAVAILABLE / DEPENDENCY_UNAVAILABLE 503 would be swallowed into
    // "Lỗi máy chủ" and the user would lose the actionable message.
    if (e.source === 'canonical' && e.code && ERROR_CODE_TO_I18N[e.code]) {
      return intl.formatMessage({ id: ERROR_CODE_TO_I18N[e.code] });
    }
    if (e.source === 'canonical' && e.detail) {
      return e.detail;
    }
    // 5xx — server error, generic message regardless of body
    if (e.status >= 500) {
      return intl.formatMessage({ id: 'errors.api.server_error', defaultMessage: 'Lỗi máy chủ. Vui lòng thử lại sau ít phút.' });
    }
    if (code && ERROR_CODE_TO_I18N[code]) {
      return intl.formatMessage({ id: ERROR_CODE_TO_I18N[code] });
    }
    if (code) return presentApiError(e, intl).description;
  }
  if (e instanceof Error && !(e instanceof ApiError)) {
    // Network/parse error — generic
    return intl.formatMessage({ id: fallbackId, defaultMessage: 'Đã có lỗi xảy ra. Vui lòng thử lại.' });
  }
  const presented = presentApiError(e, intl);
  return presented.description || intl.formatMessage({ id: fallbackId, defaultMessage: 'Đã có lỗi xảy ra. Vui lòng thử lại.' });
}
