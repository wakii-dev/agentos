import { BasePage } from './base.page';
import { type Page } from '@playwright/test';

export class BuilderPage extends BasePage {
  constructor(page: Page) { super(page); }
  async goto(templateId?: string) {
    await super.goto(templateId ? `/builder/${templateId}` : '/builder');
    await this.waitForReady();
  }
  getSaveButton() { return this.page.locator('button:has-text("Save"), button:has-text("Lưu")').first(); }
  getValidateButton() { return this.page.locator('button:has-text("Validate"), button:has-text("Kiểm tra")').first(); }
  getPublishButton() { return this.page.locator('button:has-text("Publish"), button:has-text("Xuất bản")').first(); }
  getStepNodes() { return this.page.locator('[data-testid="step-node"], .step-node, .react-flow__node'); }
}
