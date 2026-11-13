import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import fixture from "./__fixtures__/feedback-context.sample.json";
import {
  clip,
  collectContext,
  consoleEntries,
  contextBytes,
  installDiagnostics,
  isDiagnosticsInstalled,
  MAX_CONSOLE_ENTRIES,
  MAX_CONTEXT_BYTES,
  MAX_FIELD_CHARS,
  MAX_MESSAGE_CHARS,
  recordEntry,
  uninstallDiagnostics,
} from "./diagnostics";
import { REDACTED } from "./redact";

const FAKE_PHONE = "09" + "00000000";

let origError: typeof console.error;
let origWarn: typeof console.warn;
let errorSpy: ReturnType<typeof vi.fn>;
let warnSpy: ReturnType<typeof vi.fn>;

beforeEach(() => {
  origError = console.error;
  origWarn = console.warn;
  errorSpy = vi.fn();
  warnSpy = vi.fn();
  console.error = errorSpy;
  console.warn = warnSpy;
});

afterEach(() => {
  uninstallDiagnostics();
  console.error = origError;
  console.warn = origWarn;
  document.head.querySelectorAll("script").forEach((el) => el.remove());
  document.documentElement.lang = "";
  window.history.replaceState(null, "", "/");
});

describe("installDiagnostics", () => {
  it("bọc console.error/warn, vẫn gọi bản gốc với đúng đối số", () => {
    installDiagnostics();
    const err = new TypeError("boom");
    console.error("a", 1, err);
    console.warn({ k: "v" });
    expect(errorSpy).toHaveBeenCalledWith("a", 1, err);
    expect(warnSpy).toHaveBeenCalledWith({ k: "v" });
    const entries = consoleEntries();
    expect(entries.map((e) => e.level)).toEqual(["error", "warn"]);
    expect(entries[0].message).toBe("a 1 TypeError: boom");
    expect(entries[1].message).toBe('{"k":"v"}');
    expect(() => new Date(entries[0].at).toISOString()).not.toThrow();
  });

  it("idempotent: cài 2 lần chỉ ghi 1 dòng, gỡ trả console gốc", () => {
    installDiagnostics();
    installDiagnostics();
    expect(isDiagnosticsInstalled()).toBe(true);
    console.error("once");
    expect(consoleEntries()).toHaveLength(1);
    expect(errorSpy).toHaveBeenCalledTimes(1);
    uninstallDiagnostics();
    expect(console.error).toBe(errorSpy);
    expect(console.warn).toBe(warnSpy);
    expect(isDiagnosticsInstalled()).toBe(false);
    expect(consoleEntries()).toEqual([]);
  });

  it("bắt window error và unhandledrejection", () => {
    installDiagnostics();
    window.dispatchEvent(
      new ErrorEvent("error", { message: "Script error", filename: "https://h/a.js?token=t", lineno: 3, colno: 7 }),
    );
    const rej = new Event("unhandledrejection") as PromiseRejectionEvent;
    Object.defineProperty(rej, "reason", { value: new Error("nope") });
    window.dispatchEvent(rej);
    const msgs = consoleEntries().map((e) => e.message);
    expect(msgs[0]).toBe(`Script error @ https://h/a.js?token=${REDACTED}:3:7`);
    expect(msgs[1]).toBe("unhandledrejection: Error: nope");
  });

  it("gỡ listener window khi uninstall", () => {
    installDiagnostics();
    uninstallDiagnostics();
    window.dispatchEvent(new ErrorEvent("error", { message: "late" }));
    expect(consoleEntries()).toEqual([]);
  });

  it("che dữ liệu trước khi vào buffer", () => {
    installDiagnostics();
    console.error(`login user@example.com ${FAKE_PHONE}`);
    expect(consoleEntries()[0].message).toBe(`login ${REDACTED} ${REDACTED}`);
  });

  it("ring buffer giữ 50 dòng mới nhất, mỗi dòng ≤ 2000 ký tự", () => {
    installDiagnostics();
    for (let i = 0; i < MAX_CONSOLE_ENTRIES + 7; i++) console.warn(`w${i}`);
    console.error("x".repeat(MAX_MESSAGE_CHARS + 500));
    const entries = consoleEntries();
    expect(entries).toHaveLength(MAX_CONSOLE_ENTRIES);
    expect(entries[0].message).toBe("w8");
    expect(entries.at(-1)!.message).toHaveLength(MAX_MESSAGE_CHARS);
  });

  it("đối số không serialize được không làm hỏng console", () => {
    installDiagnostics();
    const cyclic: Record<string, unknown> = {};
    cyclic.self = cyclic;
    expect(() => console.error(cyclic, undefined, () => 1)).not.toThrow();
    expect(consoleEntries()[0].message).toBe("[object] undefined [function]");
  });
});

describe("collectContext", () => {
  it("trả đúng shape snake_case, đã che URL", () => {
    window.history.replaceState(null, "", "/kb?code=secret&tab=2");
    document.documentElement.lang = "vi";
    const s = document.createElement("script");
    s.type = "module";
    s.src = "/assets/index-AbC123.js";
    document.head.appendChild(s);
    installDiagnostics();
    console.warn("hello");
    const ctx = collectContext("/kb");
    expect(Object.keys(ctx).sort()).toEqual(
      ["app_build", "console", "locale", "route", "timestamp", "url", "user_agent", "viewport"].sort(),
    );
    expect(ctx.url).toBe(`${window.location.origin}/kb?code=${REDACTED}&tab=2`);
    expect(ctx.route).toBe("/kb");
    expect(new Date(ctx.timestamp).toISOString()).toBe(ctx.timestamp);
    expect(ctx.user_agent).toBe(navigator.userAgent);
    expect(ctx.viewport).toEqual({ w: window.innerWidth, h: window.innerHeight });
    expect(ctx.locale).toBe("vi");
    expect(ctx.app_build).toBe("index-AbC123.js");
    expect(ctx.console).toEqual([expect.objectContaining({ level: "warn", message: "hello" })]);
  });

  it("locale fallback navigator.language, build 'dev', console rỗng khi chưa cài", () => {
    const ctx = collectContext("/");
    expect(ctx.locale).toBe(navigator.language);
    expect(ctx.app_build).toBe("dev");
    expect(ctx.console).toEqual([]);
  });

  it("JSON ≤ 64 KiB: bỏ dòng console cũ nhất", () => {
    installDiagnostics();
    // Ký tự 3 byte UTF-8 ⇒ 50 × 2000 × 3 ≈ 300 KB, vượt xa ngân sách.
    for (let i = 0; i < MAX_CONSOLE_ENTRIES; i++) recordEntry("error", `${i}:` + "ệ".repeat(MAX_MESSAGE_CHARS));
    const ctx = collectContext("/x");
    expect(contextBytes(ctx)).toBeLessThanOrEqual(MAX_CONTEXT_BYTES);
    expect(ctx.console.length).toBeGreaterThan(0);
    expect(ctx.console.length).toBeLessThan(MAX_CONSOLE_ENTRIES);
    expect(ctx.console.at(-1)!.message.startsWith(`${MAX_CONSOLE_ENTRIES - 1}:`)).toBe(true);
    // không động vào buffer gốc
    expect(consoleEntries()).toHaveLength(MAX_CONSOLE_ENTRIES);
  });

  it("route được che như URL", () => {
    expect(collectContext("/cb?state=abc").route).toBe(`/cb?state=${REDACTED}`);
  });
});

/** Không còn high surrogate cuối chuỗi / surrogate lẻ ở bất kỳ đâu. */
function isWellFormed(s: string): boolean {
  return !/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(s);
}

describe("clip trên biên code point (review pass 4, finding 2)", () => {
  const EMOJI = "😀"; // 2 đơn vị UTF-16

  it("emoji vắt qua điểm cắt bị bỏ trọn, không để lại surrogate lẻ", () => {
    const s = "a".repeat(9) + EMOJI + "b";
    expect(clip(s, 10)).toBe("a".repeat(9));
    expect(clip(s, 11)).toBe("a".repeat(9) + EMOJI);
    expect(clip("ab", 5)).toBe("ab");
  });

  it("dòng console có emoji tại biên MAX_MESSAGE_CHARS vẫn well-formed", () => {
    recordEntry("error", "x".repeat(MAX_MESSAGE_CHARS - 1) + EMOJI + "tail");
    recordEntry("warn", "y".repeat(MAX_MESSAGE_CHARS * 2 - 1) + EMOJI);
    for (const e of consoleEntries()) {
      expect(isWellFormed(e.message)).toBe(true);
      expect(e.message.length).toBeLessThanOrEqual(MAX_MESSAGE_CHARS);
    }
    expect(consoleEntries()[0].message).toBe("x".repeat(MAX_MESSAGE_CHARS - 1));
  });

  it("route/url có emoji tại biên MAX_FIELD_CHARS vẫn well-formed", () => {
    const ctx = collectContext("/" + "r".repeat(MAX_FIELD_CHARS - 2) + EMOJI);
    expect(ctx.route).toBe("/" + "r".repeat(MAX_FIELD_CHARS - 2));
    expect(JSON.stringify(ctx)).not.toMatch(/\\ud[89ab]/i);
  });

  it("surrogate lẻ có sẵn trong chuỗi nguồn ⇒ thay bằng U+FFFD (server không 422)", () => {
    const hi = String.fromCharCode(0xd83d);
    const lo = String.fromCharCode(0xde00);
    expect(clip(`a${hi}b`, 10)).toBe("a\uFFFDb");
    expect(clip(`${lo}x`, 10)).toBe("\uFFFDx");
    expect(clip("ok😀", 10)).toBe("ok😀");
    recordEntry("error", `broken ${hi} string`);
    const last = consoleEntries().at(-1);
    expect(last && isWellFormed(last.message)).toBe(true);
  });
});

describe("fixture dùng chung FE ⇄ BE (review pass 4, finding 3)", () => {
  it("khoá của collectContext() (và của mỗi dòng console) đúng bằng fixture", () => {
    installDiagnostics();
    console.error("e");
    const ctx = collectContext("/x");
    expect(Object.keys(ctx).sort()).toEqual(Object.keys(fixture).sort());
    expect(Object.keys(ctx.viewport).sort()).toEqual(Object.keys(fixture.viewport).sort());
    expect(fixture.console.length).toBe(2);
    for (const entry of [...ctx.console, ...fixture.console]) {
      expect(Object.keys(entry).sort()).toEqual(Object.keys(fixture.console[0]).sort());
    }
  });
});
