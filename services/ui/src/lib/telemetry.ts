/**
 * Web Telemetry — lightweight facade.
 *
 * Heavy OTel SDK is lazy-loaded via dynamic import() only when telemetry is
 * enabled (VITE_TELEMETRY_ENABLED=true). This keeps the main bundle small
 * (~80KB gzipped reduction) for the common case where telemetry is off.
 *
 * Configuration:
 *   VITE_TELEMETRY_ENABLED   "true" to enable (default off)
 *   VITE_OTLP_ENDPOINT       Full OTLP HTTP traces URL (default `/otlp/v1/traces`)
 *   VITE_SERVICE_NAME        Service name attribute (default `agentops-ui`)
 *   VITE_SERVICE_VERSION     Service version attribute (default `0.0.0`)
 *   VITE_TENANT_ID           Tenant attribute (default `default`)
 *   VITE_DEPLOYMENT_ENV      `production`|`staging`|`development` (default `development`)
 */

import {
  trace,
  type Tracer,
  type Attributes,
  type SpanOptions,
  SpanStatusCode,
} from '@opentelemetry/api';

const TRACER_NAME = 'ho-agentops-ui';

export interface TelemetryConfig {
  enabled: boolean;
  endpoint: string;
  serviceName: string;
  serviceVersion: string;
  tenantId: string;
  deploymentEnv: string;
}

interface InitOptions {
  spanProcessor?: import('@opentelemetry/sdk-trace-web').SpanProcessor;
  skipAutoInstrumentation?: boolean;
  config?: Partial<TelemetryConfig>;
}

let _initialized = false;
let _provider: { forceFlush(): Promise<void>; shutdown(): Promise<void> } | null = null;

/**
 * The configured telemetry tenant id — single source of truth (TD-0071b).
 * `VITE_TENANT_ID` with a `default` fallback: the exact resolution the `run.trigger` and
 * `page.view` spans previously inlined in App.tsx + useRunNewStart.ts, and what `readConfig`
 * uses below.
 */
export function tenantId(): string {
  return ((typeof import.meta !== 'undefined' && import.meta.env?.VITE_TENANT_ID) as string | undefined) || 'default';
}

/**
 * Read telemetry config from Vite env. Pure — safe to call multiple times.
 */
export function readConfig(): TelemetryConfig {
  const env = (typeof import.meta !== 'undefined' && import.meta.env) || ({} as Record<string, string | undefined>);
  return {
    enabled: env.VITE_TELEMETRY_ENABLED === 'true',
    endpoint: env.VITE_OTLP_ENDPOINT || '/otlp/v1/traces',
    serviceName: env.VITE_SERVICE_NAME || 'agentops-ui',
    serviceVersion: env.VITE_SERVICE_VERSION || '0.0.0',
    tenantId: tenantId(),
    deploymentEnv: env.VITE_DEPLOYMENT_ENV || (env.DEV ? 'development' : 'production'),
  };
}

/**
 * Initialize the OpenTelemetry browser SDK. Idempotent — repeat calls are
 * silent no-ops. Dynamically imports the heavy SDK only when needed.
 */
export async function initTelemetry(opts: InitOptions = {}): Promise<boolean> {
  if (_initialized) return false;

  const cfg = { ...readConfig(), ...(opts.config ?? {}) };
  if (!cfg.enabled && !opts.spanProcessor) {
    return false;
  }

  const { bootstrapProvider } = await import('./telemetry-init');
  const provider = bootstrapProvider({
    spanProcessor: opts.spanProcessor,
    skipAutoInstrumentation: opts.skipAutoInstrumentation,
    config: cfg,
  });

  _provider = provider;
  _initialized = true;
  return true;
}

/**
 * Returns the active tracer. Falls back to the global no-op tracer when the
 * SDK has not been initialized — safe to call from any module at import time.
 */
export function getTracer(): Tracer {
  return trace.getTracer(TRACER_NAME);
}

/**
 * Convenience: emit a custom span synchronously.
 */
export function emitSpan(
  name: string,
  attributes: Attributes = {},
  options: SpanOptions = {},
): void {
  const tracer = getTracer();
  const span = tracer.startSpan(name, { attributes, ...options });
  try {
    span.setStatus({ code: SpanStatusCode.OK });
  } finally {
    span.end();
  }
}

/**
 * Convenience: wrap an async function in a span.
 */
export async function withSpan<T>(
  name: string,
  attributes: Attributes,
  fn: () => Promise<T>,
): Promise<T> {
  const tracer = getTracer();
  const span = tracer.startSpan(name, { attributes });
  try {
    const result = await fn();
    span.setStatus({ code: SpanStatusCode.OK });
    return result;
  } catch (err) {
    span.recordException(err as Error);
    span.setStatus({
      code: SpanStatusCode.ERROR,
      message: err instanceof Error ? err.message : String(err),
    });
    throw err;
  } finally {
    span.end();
  }
}

/**
 * Test/teardown helper — flush + shut down the provider.
 */
export async function shutdownTelemetry(): Promise<void> {
  if (_provider) {
    await _provider.forceFlush();
    await _provider.shutdown();
  }
  _provider = null;
  _initialized = false;
}

export function isInitialized(): boolean {
  return _initialized;
}

/**
 * Legacy interface — backward compatibility with `telemetry.track()` callers.
 */
type TelemetryEvent =
  | 'page_view'
  | 'run_started'
  | 'run_completed'
  | 'approval_decided'
  | 'file_uploaded'
  | 'mapping_confirmed'
  | 'session_started'
  | 'session_captured'
  | 'login_success'
  | 'login_failure'
  | 'sso_initiated'
  | 'notification_read'
  | 'settings_changed';

interface TelemetryPayload {
  event: TelemetryEvent;
  properties?: Record<string, string | number | boolean>;
}

export const telemetry = {
  track({ event, properties }: TelemetryPayload) {
    emitSpan(event, (properties ?? {}) as Attributes);
  },
};
