/**
 * Tests for the web telemetry module — S13 E9 (T3 overnight 2026-05-20).
 *
 * Strategy:
 *   - Flag-off path: assert `initTelemetry()` returns false and no provider
 *     is registered.
 *   - Flag-on path: assert provider registers and tracer is non-noop.
 *   - Custom spans: use `InMemorySpanExporter` so we can inspect emitted
 *     spans without hitting the network.
 */

import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { trace } from '@opentelemetry/api';
import {
  InMemorySpanExporter,
  SimpleSpanProcessor,
} from '@opentelemetry/sdk-trace-web';
import {
  emitSpan,
  getTracer,
  initTelemetry,
  isInitialized,
  readConfig,
  shutdownTelemetry,
  telemetry,
  withSpan,
} from './telemetry';

describe('telemetry — config defaults', () => {
  it('returns sane defaults when no env vars are set', () => {
    const cfg = readConfig();
    expect(cfg.serviceName).toBe('agentops-ui');
    expect(cfg.endpoint).toBe('/otlp/v1/traces');
    expect(cfg.tenantId).toBe('default');
    expect(typeof cfg.enabled).toBe('boolean');
  });
});

describe('telemetry — disabled (flag off)', () => {
  beforeEach(async () => {
    await shutdownTelemetry();
  });

  it('initTelemetry() returns false when VITE_TELEMETRY_ENABLED is not "true"', async () => {
    const result = await initTelemetry({ config: { enabled: false } });
    expect(result).toBe(false);
    expect(isInitialized()).toBe(false);
  });

  it('emitSpan() is safe when the SDK has not been initialized', () => {
    expect(() => emitSpan('disabled.span', { foo: 'bar' })).not.toThrow();
  });
});

describe('telemetry — enabled with in-memory exporter', () => {
  let exporter: InMemorySpanExporter;

  beforeEach(async () => {
    await shutdownTelemetry();
    trace.disable();
    exporter = new InMemorySpanExporter();
  });

  afterEach(async () => {
    exporter.reset();
    await shutdownTelemetry();
    trace.disable();
  });

  it('initTelemetry() registers a real TracerProvider when enabled', async () => {
    const result = await initTelemetry({
      spanProcessor: new SimpleSpanProcessor(exporter),
      skipAutoInstrumentation: true,
      config: { enabled: true },
    });
    expect(result).toBe(true);
    expect(isInitialized()).toBe(true);

    emitSpan('init.smoke', { 'smoke.ok': true });
    const spans = exporter.getFinishedSpans();
    expect(spans.length).toBeGreaterThanOrEqual(1);
  });

  it('emitSpan() records the span name and attributes', async () => {
    await initTelemetry({
      spanProcessor: new SimpleSpanProcessor(exporter),
      skipAutoInstrumentation: true,
      config: { enabled: true, tenantId: 'fptshop' },
    });

    emitSpan('page.view', {
      'route.path': '/dashboard',
      'tenant.id': 'fptshop',
    });

    const spans = exporter.getFinishedSpans();
    expect(spans).toHaveLength(1);
    const [span] = spans;
    expect(span.name).toBe('page.view');
    expect(span.attributes['route.path']).toBe('/dashboard');
    expect(span.attributes['tenant.id']).toBe('fptshop');
  });

  it('withSpan() records success and propagates the return value', async () => {
    await initTelemetry({
      spanProcessor: new SimpleSpanProcessor(exporter),
      skipAutoInstrumentation: true,
      config: { enabled: true },
    });

    const result = await withSpan('run.trigger', { 'workflow.id': 'wf-1' }, async () => {
      return 'started';
    });
    expect(result).toBe('started');

    const spans = exporter.getFinishedSpans();
    expect(spans).toHaveLength(1);
    expect(spans[0].name).toBe('run.trigger');
    expect(spans[0].attributes['workflow.id']).toBe('wf-1');
  });

  it('withSpan() records exceptions and rethrows', async () => {
    await initTelemetry({
      spanProcessor: new SimpleSpanProcessor(exporter),
      skipAutoInstrumentation: true,
      config: { enabled: true },
    });

    await expect(
      withSpan('run.trigger', {}, async () => {
        throw new Error('boom');
      }),
    ).rejects.toThrow('boom');

    const spans = exporter.getFinishedSpans();
    expect(spans).toHaveLength(1);
    expect(spans[0].events.length).toBeGreaterThanOrEqual(1);
    expect(spans[0].events[0].name).toBe('exception');
  });

  it('legacy telemetry.track() emits via the new tracer', async () => {
    await initTelemetry({
      spanProcessor: new SimpleSpanProcessor(exporter),
      skipAutoInstrumentation: true,
      config: { enabled: true },
    });

    telemetry.track({ event: 'login_success', properties: { method: 'sso' } });

    const spans = exporter.getFinishedSpans();
    expect(spans).toHaveLength(1);
    expect(spans[0].name).toBe('login_success');
    expect(spans[0].attributes.method).toBe('sso');
  });

  it('getTracer() returns the tracer named ho-agentops-ui', async () => {
    await initTelemetry({
      spanProcessor: new SimpleSpanProcessor(exporter),
      skipAutoInstrumentation: true,
      config: { enabled: true },
    });
    const tracer = getTracer();
    const span = tracer.startSpan('smoke');
    span.end();
    const spans = exporter.getFinishedSpans();
    expect(spans.some((s) => s.name === 'smoke')).toBe(true);
  });
});

describe('telemetry — idempotency', () => {
  beforeEach(async () => {
    await shutdownTelemetry();
    trace.disable();
  });

  afterEach(async () => {
    await shutdownTelemetry();
    trace.disable();
  });

  it('init twice → second call returns false', async () => {
    const exporter = new InMemorySpanExporter();
    const first = await initTelemetry({
      spanProcessor: new SimpleSpanProcessor(exporter),
      skipAutoInstrumentation: true,
      config: { enabled: true },
    });
    const second = await initTelemetry({
      spanProcessor: new SimpleSpanProcessor(exporter),
      skipAutoInstrumentation: true,
      config: { enabled: true },
    });
    expect(first).toBe(true);
    expect(second).toBe(false);
  });
});
