/**
 * telemetry-init.ts — Heavy OTel SDK initialization (lazy-loaded).
 * Only imported when VITE_TELEMETRY_ENABLED=true or test injects a processor.
 */
import {
  WebTracerProvider,
  BatchSpanProcessor,
  type SpanProcessor,
} from '@opentelemetry/sdk-trace-web';
import { OTLPTraceExporter } from '@opentelemetry/exporter-trace-otlp-http';
import { ZoneContextManager } from '@opentelemetry/context-zone';
import { registerInstrumentations } from '@opentelemetry/instrumentation';
import { FetchInstrumentation } from '@opentelemetry/instrumentation-fetch';
import { DocumentLoadInstrumentation } from '@opentelemetry/instrumentation-document-load';
import { resourceFromAttributes } from '@opentelemetry/resources';
import {
  ATTR_SERVICE_NAME,
  ATTR_SERVICE_VERSION,
} from '@opentelemetry/semantic-conventions';
import type { TelemetryConfig } from './telemetry';

export type { SpanProcessor };

export interface InitOptions {
  spanProcessor?: SpanProcessor;
  skipAutoInstrumentation?: boolean;
  config: TelemetryConfig;
}

export function bootstrapProvider(opts: InitOptions): WebTracerProvider {
  const cfg = opts.config;

  const resource = resourceFromAttributes({
    [ATTR_SERVICE_NAME]: cfg.serviceName,
    [ATTR_SERVICE_VERSION]: cfg.serviceVersion,
    'deployment.environment.name': cfg.deploymentEnv,
    'tenant.id': cfg.tenantId,
  });

  const processor: SpanProcessor =
    opts.spanProcessor ??
    new BatchSpanProcessor(
      new OTLPTraceExporter({
        url: cfg.endpoint,
        timeoutMillis: 15_000,
      }),
    );

  const provider = new WebTracerProvider({
    resource,
    spanProcessors: [processor],
  });

  provider.register({
    contextManager: new ZoneContextManager(),
  });

  if (!opts.skipAutoInstrumentation) {
    registerInstrumentations({
      tracerProvider: provider,
      instrumentations: [
        new DocumentLoadInstrumentation(),
        new FetchInstrumentation({
          propagateTraceHeaderCorsUrls: [],
          applyCustomAttributesOnSpan: (span) => {
            span.setAttribute('tenant.id', cfg.tenantId);
          },
        }),
      ],
    });
  }

  return provider;
}
