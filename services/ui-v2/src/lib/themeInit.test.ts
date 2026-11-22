/**
 * Hợp đồng giữa `public/theme-init.js` (chạy trước bundle) và `lib/theme.ts` (spec R-1):
 * cùng khoá, cùng bảng giải, và kho lỗi không làm script ném.
 */
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { resolveTheme, THEME_KEY, type ThemeMode } from "./theme";

const SRC = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), "../../public/theme-init.js"),
  "utf8",
);

type FakeWin = {
  localStorage: { getItem: (k: string) => string | null };
  matchMedia?: (q: string) => { matches: boolean };
};

/** Chạy script nguyên văn với `window` giả; trả về khoá đã đọc. */
function run(win: FakeWin): string[] {
  const keys: string[] = [];
  const inner = win.localStorage.getItem;
  win.localStorage.getItem = (k) => {
    keys.push(k);
    return inner(k);
  };
  new Function("window", "document", SRC)(win, document);
  return keys;
}

const html = () => document.documentElement.getAttribute("data-theme");

beforeEach(() => document.documentElement.removeAttribute("data-theme"));
afterEach(() => document.documentElement.removeAttribute("data-theme"));

describe("public/theme-init.js", () => {
  it("đọc đúng khoá THEME_KEY", () => {
    const keys = run({ localStorage: { getItem: () => null }, matchMedia: () => ({ matches: false }) });
    expect(keys).toEqual([THEME_KEY]);
  });

  const stored: Array<[string | null, ThemeMode]> = [
    [null, "system"],
    ["light", "light"],
    ["dark", "dark"],
    ["sepia", "system"],
  ];
  for (const [raw, mode] of stored) {
    for (const prefersDark of [true, false]) {
      it(`kho=${String(raw)} hệ thống tối=${prefersDark} ⇒ giống resolveTheme`, () => {
        run({
          localStorage: { getItem: () => raw },
          matchMedia: () => ({ matches: prefersDark }),
        });
        expect(html()).toBe(resolveTheme(mode, prefersDark));
      });
    }
  }

  it("không có matchMedia ⇒ sáng", () => {
    run({ localStorage: { getItem: () => null } });
    expect(html()).toBe(resolveTheme("system", false));
  });

  it("kho ném lỗi ⇒ không ném", () => {
    const win: FakeWin = {
      localStorage: {
        getItem: () => {
          throw new Error("denied");
        },
      },
      matchMedia: () => ({ matches: true }),
    };
    expect(() => new Function("window", "document", SRC)(win, document)).not.toThrow();
  });
});
