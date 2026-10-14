import { BasePage } from './base.page';
import { type Page } from '@playwright/test';

export class RunsPage extends BasePage {
  constructor(page: Page) { super(page); }
  async goto() { await super.goto('/runs'); await this.waitForReady(); }
  getRunList() { return this.page.locator('[data-testid="run-list"], table tbody, .run-list'); }
  getFilterInput() { return this.page.locator('input[placeholder*="filter" i], input[placeholder*="search" i], [data-testid="filter"]').first(); }
  async clickRun(index: number) { await this.getRunList().locator('tr, [data-testid="run-row"]').nth(index).click(); }
}
