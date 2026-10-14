import type { Reporter, TestCase, TestResult, FullConfig, Suite } from '@playwright/test/reporter';

/**
 * Heartbeat reporter — prints periodic status so you know tests aren't hung.
 * Logs: running test name, elapsed time, pass/fail counts.
 *
 * Usage: already wired in playwright.config.ts for local runs.
 * Interval controlled by E2E_HEARTBEAT_INTERVAL (default 15s).
 */
export default class HeartbeatReporter implements Reporter {
  private interval: NodeJS.Timeout | null = null;
  private startTime = 0;
  private currentTest = '';
  private passed = 0;
  private failed = 0;
  private total = 0;

  onBegin(_config: FullConfig, suite: Suite) {
    this.startTime = Date.now();
    this.total = suite.allTests().length;
    const intervalMs = Number(process.env.E2E_HEARTBEAT_INTERVAL) || 15_000;
    this.interval = setInterval(() => {
      const elapsed = Math.round((Date.now() - this.startTime) / 1000);
      const pct = this.total ? Math.round(((this.passed + this.failed) / this.total) * 100) : 0;
      process.stderr.write(
        `\x1b[90m  ♥ e2e [${elapsed}s] ${pct}% done (${this.passed}✓ ${this.failed}✗ / ${this.total}) | running: ${this.currentTest || 'setup'}\x1b[0m\n`
      );
    }, intervalMs);
  }

  onTestBegin(test: TestCase) {
    this.currentTest = test.title;
  }

  onTestEnd(_test: TestCase, result: TestResult) {
    if (result.status === 'passed') this.passed++;
    else if (result.status === 'failed' || result.status === 'timedOut') this.failed++;
  }

  onEnd() {
    if (this.interval) clearInterval(this.interval);
    const elapsed = Math.round((Date.now() - this.startTime) / 1000);
    process.stderr.write(
      `\x1b[36m  ♥ e2e finished in ${elapsed}s — ${this.passed}✓ ${this.failed}✗ / ${this.total} total\x1b[0m\n`
    );
  }
}
