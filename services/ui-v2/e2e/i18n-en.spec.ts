/**
 * Lane `i18n-en` (spec ui-i18n-en R-1 · R-6, T-11) — through the REAL ingress on dev EKS:
 *
 * 1. switch to English in Settings through the UI → chrome turns English at once (no
 *    reload), `<html lang="en">`, and the choice survives a reload;
 * 2. every sidebar page the account sees (read from the rendered nav — capability gates stay
 *    the product's business) + each of its tabs: 0 Vietnamese letters in sidebar / main /
 *    dialogs outside `[data-i18n="user-content"]` (allowlist: `helpers/i18nScan.ts`). The links
 *    are read only after /auth/me answers (the sidebar is fail-open before); a `fullPage` item (a
 *    separate app, new document) is scanned, then the crawl goes back to the portal (#2296);
 * 3. switch back to Vietnamese and see the Vietnamese nav again (cleanup).
 *
 * Runs for the two shared E2E personas of `kb-auth` — finance.lead (kb.admin, workforce,
 * tasks) and admin.platform (rbac / guard / audit admin) — so the union of their sidebars
 * is covered. Read-only: clicks links and tabs, never submits.
 */
import { expect, test, type Page } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";
import {
  EN_ALLOWLIST, SCAN_ROOTS, allowlistHits, collectUiText, enShell, msg, viMessages, vietnameseOffenders,
  type AllowedToken, type Offender,
} from "./helpers/i18nScan";

const EN = enShell();
const VI = viMessages();
const PER_ROUTE_SNIPPETS = 10;
const MAX_TABS_PER_ROUTE = 15;

const nav = (page: Page, label: string) => page.getByRole("navigation", { name: label, exact: true });

/** Settle a page: network quiet (an SSE page may never be — bounded), spinners gone (bounded). */
async function settle(page: Page): Promise<void> {
  await page.waitForLoadState("networkidle", { timeout: 15_000 }).catch(() => undefined);
  await expect(page.locator("main [role=status]:has(.animate-spin)")).toHaveCount(0, { timeout: 20_000 })
    .catch(() => undefined); // a spinner that never ends is still scanned (its label must be EN too)
}

async function scan(page: Page, allow: readonly AllowedToken[]): Promise<{ offenders: Offender[]; total: number; dataHits: string[] }> {
  const chunks = await page.evaluate(collectUiText, SCAN_ROOTS);
  const all = vietnameseOffenders(chunks, allow);
  const dataOnly = allow.filter((a) => !EN_ALLOWLIST.includes(a));
  return { offenders: all.slice(0, PER_ROUTE_SNIPPETS), total: all.length, dataHits: allowlistHits(chunks, dataOnly) };
}

type Catalog = Record<string, string>;

/** Open Settings from the sidebar and choose a language in its real select. `cur` = the
 *  catalog of the language the UI is in NOW (labels are read in that language). */
async function chooseLanguage(page: Page, cur: Catalog, value: "en" | "vi"): Promise<void> {
  await nav(page, msg(cur, "shell.app-shell.main-nav"))
    .getByRole("link", { name: msg(cur, "nav.settings"), exact: true }).click();
  await expect(page).toHaveURL(/\/settings$/);
  await page.getByLabel(msg(cur, "settings.locale.label"), { exact: true }).selectOption(value);
}

for (const persona of ["lead", "admin"] as const) {
  test.describe(`EN UI · ${persona}`, () => {
    test.use({ storageState: AUTH_STATE[persona] });

    test(`English everywhere in the chrome (${persona})`, async ({ page }) => {
      test.setTimeout(600_000);
      await page.goto("/overview");
      await expect(nav(page, msg(VI, "shell.app-shell.main-nav"))).toBeVisible();

      // The signed-in user's name in the sidebar footer is tagged data-i18n="user-content"
      // (AppShell), so no data-name allowlist is needed here.
      const allow = [...EN_ALLOWLIST];

      const report: string[] = [];
      const hrefs: string[] = [];
      try {
        // ── 1. switch to English through the UI: immediate, no reload ──
        await chooseLanguage(page, VI, "en");
        const enNav = nav(page, msg(EN, "shell.app-shell.main-nav"));
        await expect(enNav).toBeVisible();
        await expect(enNav.getByRole("link", { name: msg(EN, "nav.settings"), exact: true })).toBeVisible();
        await expect(page.getByRole("heading", { level: 1, name: msg(EN, "settings.page.title"), exact: true })).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.lang)).toBe("en");
        // Proof it was not a reload: the navigation entry is still the Settings click.
        expect(await page.evaluate(() => (performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming).type))
          .not.toBe("reload");

        // The sidebar is fail-open until /auth/me answers (AppShell + useCapabilitySet): links of
        // capabilities this persona lacks are shown meanwhile. Collect the links only after it (#2296).
        // networkidle: every request of the NEW document has answered, /auth/me included.
        const appMe = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith("/auth/me"));
        await page.reload({ waitUntil: "networkidle" });
        expect((await appMe).status(), "the app's own /auth/me after reload").toBe(200);
        const me = await page.evaluate(async () => {
          const r = await fetch("/bff/api/auth/me");
          const caps = r.ok ? ((await r.json()) as { capabilities?: unknown }).capabilities : undefined;
          return { status: r.status, caps: Array.isArray(caps) ? caps.length : -1 };
        });
        expect(me.status, "/auth/me after reload").toBe(200);
        expect(me.caps, "/auth/me returned no capabilities (the sidebar would stay fail-open)").toBeGreaterThan(0);
        await settle(page);
        await expect(nav(page, msg(EN, "shell.app-shell.main-nav"))).toBeVisible();
        await expect(page.getByLabel(msg(EN, "settings.locale.label"), { exact: true })).toHaveValue("en");
        expect(await page.evaluate(() => document.documentElement.lang)).toBe("en");

        // ── 2. every page in the rendered sidebar ──
        hrefs.push(...await enNav.getByRole("link").evaluateAll((as) => as.map((a) => a.getAttribute("href") ?? "")));
        expect(hrefs.length, "sidebar has no links").toBeGreaterThan(0);
        const dataSeen = new Set<string>();
        for (const href of hrefs) {
          const docBefore = await page.evaluate(() => performance.timeOrigin);
          await enNav.locator(`a[href="${href}"]`).click();
          await expect(page).toHaveURL((url) => url.pathname === href || url.pathname.startsWith(`${href}/`));
          await settle(page);
          const surfaces: Array<[string, Awaited<ReturnType<typeof scan>>]> = [[href, await scan(page, allow)]];
          // Each tab of the page (KB admin, admin, insights…): click + scan. Read-only.
          const tabs = page.locator("main [role=tab]:not([disabled]):not([aria-disabled=true])");
          const n = Math.min(await tabs.count(), MAX_TABS_PER_ROUTE);
          for (let i = 0; i < n; i += 1) {
            const tab = tabs.nth(i);
            if (!(await tab.isVisible())) continue;
            const name = (await tab.innerText()).trim().slice(0, 40);
            await tab.click();
            await settle(page);
            surfaces.push([`${href} › tab "${name}"`, await scan(page, allow)]);
          }
          for (const [where, r] of surfaces) {
            r.dataHits.forEach((h) => dataSeen.add(h));
            if (r.total === 0) continue;
            report.push(`${where}: ${r.total} Vietnamese chunk(s)` +
              `${r.total > r.offenders.length ? ` (first ${r.offenders.length})` : ""}\n` +
              r.offenders.map((o) => `    [${o.where}] ${o.snippet}`).join("\n"));
          }
          // A `fullPage` nav item (a separate app, e.g. /living-enterprise/) replaces the portal in the
          // tab: it is scanned above like any page, then the crawl goes back to the portal before the
          // next link (#2296). Only a NEW document counts (its timeOrigin differs) — a router route never
          // makes one, so a portal page that lost its sidebar still fails on the next click.
          if ((await page.evaluate(() => performance.timeOrigin)) !== docBefore) {
            // a separate app has no portal sidebar; a portal route that reloaded the tab still has it
            await expect(enNav, `new document at ${href} but the portal sidebar is still there — a portal route reloaded the tab`)
              .toHaveCount(0);
            test.info().annotations.push({ type: "full-page app (left the portal, came back)", description: href });
            await page.goto("/overview");
            await expect(enNav).toBeVisible();
          }
        }
        test.info().annotations.push({ type: "routes", description: hrefs.join(" ") });
        if (dataSeen.size > 0) {
          test.info().annotations.push({
            type: "allowed data names",
            description: `shown outside user-content, allowed as identity data: ${[...dataSeen].join(", ")}`,
          });
        }

      } finally {
        // ── 3. cleanup: back to Vietnamese (shared account), even when a step above failed ──
        // (a failure inside a separate full-page app leaves no portal sidebar to reach Settings from)
        if ((await nav(page, msg(EN, "shell.app-shell.main-nav")).count()) === 0
          && (await nav(page, msg(VI, "shell.app-shell.main-nav")).count()) === 0) await page.goto("/overview");
        if ((await page.evaluate(() => document.documentElement.lang)) === "en") await chooseLanguage(page, EN, "vi");
      }
      // Vietnamese nav returns, immediately.
      const viNav = nav(page, msg(VI, "shell.app-shell.main-nav"));
      await expect(viNav.getByRole("link", { name: msg(VI, "nav.settings"), exact: true })).toBeVisible();
      await expect(viNav.getByRole("link", { name: msg(VI, "nav.overview"), exact: true })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.lang)).toBe("vi");

      expect(report, `Vietnamese text in EN mode (${hrefs.length} pages):\n${report.join("\n")}`).toEqual([]);
    });
  });
}
