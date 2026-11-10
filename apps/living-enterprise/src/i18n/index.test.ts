import { afterEach, describe, expect, it } from "vitest";
import { COMMON, LOCALE_KEY, defineMessages, fmt, getLocale, intlTag, setLocale, t } from "./index";

const HELLO = { vi: "Xin chào {name}, bạn có {n} việc", en: "Hello {name}, you have {n} tasks" };
const secondsOf = (hhmmss: string) => hhmmss.split(":").map(Number).reduce((a, b) => a * 60 + b, 0);

afterEach(() => setLocale("vi"));

describe("t()", () => {
  it("renders Vietnamese by default and substitutes {placeholders}", () => {
    expect(getLocale()).toBe("vi");
    expect(t(HELLO, { name: "An", n: 3 })).toBe("Xin chào An, bạn có 3 việc");
    expect(t(COMMON.na)).toBe("N/A");
  });
  it("leaves unknown placeholders visible instead of blanking them", () => {
    expect(t({ vi: "{x} và {y}", en: "{x} and {y}" }, { x: 1 })).toBe("1 và {y}");
    expect(t(HELLO)).toBe(HELLO.vi);
  });
  it("defineMessages is an identity that keeps both languages together", () => {
    const m = defineMessages({ a: { vi: "a-vi", en: "a-en" } });
    expect(m.a.en).toBe("a-en");
  });
});

describe("setLocale()", () => {
  it("switches every subsequent t() and persists + reflects on <html lang>", () => {
    setLocale("en");
    expect(getLocale()).toBe("en");
    expect(t(HELLO, { name: "An", n: 3 })).toBe("Hello An, you have 3 tasks");
    expect(t(COMMON.aiWorker)).toBe("AI worker");
    expect(localStorage.getItem(LOCALE_KEY)).toBe("en");
    expect(document.documentElement.lang).toBe("en");
    expect(intlTag()).toBe("en-GB");
    setLocale("vi");
    expect(t(COMMON.aiWorker)).toBe("Nhân viên AI");
    expect(intlTag()).toBe("vi-VN");
    expect(intlTag("en")).toBe("en-GB");
  });
});

describe("fmt", () => {
  it("tokens: K / M suffixes with one decimal, locale-aware separators", () => {
    setLocale("en");
    expect(fmt.tokens(999)).toBe("999");
    expect(fmt.tokens(1_000)).toBe("1K");
    expect(fmt.tokens(1_284)).toBe("1.3K");
    expect(fmt.tokens(49_400)).toBe("49.4K");
    expect(fmt.tokens(2_500_000)).toBe("2.5M");
    setLocale("vi");
    expect(fmt.tokens(1_284)).toBe("1,3K");
  });

  it("duration: ms → s → m s → h m", () => {
    expect(fmt.duration(850)).toBe("850ms");
    expect(fmt.duration(999.4)).toBe("999ms");
    expect(fmt.duration(45_000)).toBe("45s");
    expect(fmt.duration(83_000)).toBe("1m 23s");
    expect(fmt.duration(120_000)).toBe("2m");
    expect(fmt.duration(3_720_000)).toBe("1h 2m");
    expect(fmt.duration(600_000)).toBe("10m");
  });

  it("usd: the dollar sign in front, the language's own separators, at least 2 decimals up to `digits`", () => {
    setLocale("en");
    expect(fmt.usd(1_234.5)).toBe("$1,234.50");
    expect(fmt.usd(0)).toBe("$0.00");
    expect(fmt.usd(0.0357, 4)).toBe("$0.0357");
    expect(fmt.usd(2_400, 0)).toBe("$2,400");
    expect(fmt.usd(-2_400, 0)).toBe("-$2,400");
    setLocale("vi");
    expect(fmt.usd(1_234.5)).toBe("$1.234,50");
    expect(fmt.usd(26_551, 0)).toBe("$26.551");
    expect(fmt.usd(-26_551, 0)).toBe("-$26.551");
    expect(fmt.usd(26_551, 0, "en")).toBe("$26,551");
  });

  it("day: an ISO day as the language writes it", () => {
    setLocale("vi");
    expect(fmt.day("2026-11-07")).toBe("07/11/2026");
    setLocale("en");
    expect(fmt.day("2026-11-07")).toBe("07/11/2026");
    setLocale("vi");
  });

  it("clock: HH:MM:SS from a wall-clock start plus an offset (timezone-agnostic check)", () => {
    const start = "2026-11-06T09:00:00+07:00";
    const a = fmt.clock(start, 0);
    const b = fmt.clock(start, 61_000);
    expect(a).toMatch(/^\d{2}:\d{2}:\d{2}$/);
    expect(b).toMatch(/^\d{2}:\d{2}:\d{2}$/);
    expect(((secondsOf(b) - secondsOf(a)) % 86_400 + 86_400) % 86_400).toBe(61);
    setLocale("en");
    expect(fmt.clock(start, 195_000)).toMatch(/^\d{2}:\d{2}:\d{2}$/);
  });

  it("int / num / pct / hours", () => {
    setLocale("en");
    expect(fmt.int(1_284.6)).toBe("1,285");
    expect(fmt.num(3.14159, 2)).toBe("3.14");
    expect(fmt.pct(0.5)).toBe("50%");
    expect(fmt.pct(0.9789, 1)).toBe("97.9%");
    expect(fmt.hours(13.6)).toBe("13.6h");
    setLocale("vi");
    expect(fmt.int(1_284)).toBe("1.284");
    expect(fmt.pct(0.5)).toBe("50%");
  });
});
