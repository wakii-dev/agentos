import { BasePage } from './base.page';
import { type Page } from '@playwright/test';

export class ApprovalsPage extends BasePage {
  constructor(page: Page) { super(page); }
  async goto() { await super.goto('/approvals'); await this.waitForReady(); }
  getApprovalList() { return this.page.locator('[data-testid="approval-list"], table tbody, .approval-list').first(); }
  getApproveButton() { return this.page.locator('button:has-text("Approve"), button:has-text("Duyệt")').first(); }
  getRejectButton() { return this.page.locator('button:has-text("Reject"), button:has-text("Từ chối")').first(); }
}
