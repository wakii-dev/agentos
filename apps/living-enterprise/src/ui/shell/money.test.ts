import { afterEach, describe, expect, it } from "vitest";
import { setLocale } from "@/i18n";
import { money } from "./money";

describe("money", () => {
  afterEach(() => setLocale("vi"));

  it("picks decimals by magnitude, in the active locale, never more than two", () => {
    setLocale("en");
    expect(money(0)).toBe("$0");
    expect(money(0.2667)).toBe("$0.27");
    expect(money(0.0357)).toBe("$0.04");
    expect(money(1.535)).toBe("$1.54");
    expect(money(99.5)).toBe("$99.50");
    expect(money(46)).toBe("$46");
    expect(money(8)).toBe("$8");
    expect(money(1812)).toBe("$1,812");
    setLocale("vi");
    expect(money(1.535)).toBe("$1,54");
    expect(money(0.2667)).toBe("$0,27");
    expect(money(1812)).toBe("$1.812");
  });

  it("says that a tiny amount is not nothing", () => {
    setLocale("en");
    expect(money(0.004)).toBe("<$0.01");
    expect(money(0.006)).toBe("$0.01");
  });

  it("cannot print a small amount that reads like a big one", () => {
    setLocale("vi");
    for (const v of [1.535, 2.5, 10.125, 99.999, 0.2667]) expect(money(v)).not.toMatch(/,\d{3}$/);
  });

  it("keeps the sign", () => {
    setLocale("en");
    expect(money(-1812)).toBe("-$1,812");
  });
});
