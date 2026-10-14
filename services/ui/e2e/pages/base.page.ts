import { type Page, type Locator } from '@playwright/test';

export class BasePage {
  constructor(public readonly page: Page) {}

  async goto(path: string) {
    await this.page.goto(path);
  }

  async waitForReady() {
    await this.page.waitForLoadState('domcontentloaded');
    await this.page.waitForTimeout(1500);
  }

  getToast(): Locator {
    return this.page.locator('[role="alert"], [data-testid="toast"]').first();
  }

  getHeading(): Locator {
    return this.page.locator('h1').first();
  }

  async isLoaded(): Promise<boolean> {
    const text = await this.page.locator('body').innerText();
    return text.length > 50;
  }
}
