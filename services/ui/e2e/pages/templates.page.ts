import { BasePage } from './base.page';
import { type Page } from '@playwright/test';

export class TemplatesPage extends BasePage {
  constructor(page: Page) { super(page); }
  async goto() { await super.goto('/templates'); await this.waitForReady(); }
  getTemplateList() { return this.page.locator('[data-testid="template-list"], .template-card, table tbody').first(); }
  async selectTemplate(index: number) { await this.page.locator('[data-testid="template-card"], .template-card, table tbody tr').nth(index).click(); }
}
