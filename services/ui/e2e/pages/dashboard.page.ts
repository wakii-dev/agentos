import { BasePage } from './base.page';
import { type Page } from '@playwright/test';

export class DashboardPage extends BasePage {
  constructor(page: Page) { super(page); }
  async goto() { await super.goto('/dashboard'); await this.waitForReady(); }
  getRunCount() { return this.page.locator('[data-testid="run-count"], .stat-card').first(); }
  getRecentRuns() { return this.page.locator('[data-testid="recent-runs"], table, .run-list').first(); }
}
