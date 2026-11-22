/**
 * Theme core (spec portal-shell-layout R-1): bảng giải, ghi/xoá khoá, giá trị lạ, listener hệ thống,
 * kho lỗi, hook. Mỗi test đỏ nếu bỏ đúng luật nó canh (G4.3).
 */
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Mod = typeof import("./theme");

class FakeStore {
  data = new Map<string, string>();
  getItem(k: string) {
    return this.data.get(k) ?? null;
  }
  setItem(k: string, v: string) {
    this.data.set(k, v);
  }
  removeItem(k: string) {
    this.data.delete(k);
  }
}

class FakeMql {
  matches: boolean;
  private ls = new Set<() => void>();
  constructor(matches: boolean) {
    this.matches = matches;
  }
  addEventListener(_: string, l: () => void) {
    this.ls.add(l);
  }
  removeEventListener(_: string, l: () => void) {
    this.ls.delete(l);
  }
  emit(matches: boolean) {
    this.matches = matches;
    this.ls.forEach((l) => l());
  }
}

let store: FakeStore;
let mql: FakeMql;
const html = () => document.documentElement.dataset.theme;

/** Nạp lại module để trạng thái module (listener, fallback) sạch giữa các test. */
async function load(): Promise<Mod> {
  vi.resetModules();
  return import("./theme");
}

beforeEach(() => {
  store = new FakeStore();
  mql = new FakeMql(false);
  vi.stubGlobal("localStorage", store);
  Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: () => mql });
  delete document.documentElement.dataset.theme;
});

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(window, "matchMedia");
});

describe("theme", () => {
  it("(1) resolveTheme: system theo hệ thống, light/dark bỏ qua hệ thống", async () => {
    const { resolveTheme } = await load();
    expect(resolveTheme("system", true)).toBe("dark");
    expect(resolveTheme("system", false)).toBe("light");
    expect(resolveTheme("light", true)).toBe("light");
    expect(resolveTheme("dark", false)).toBe("dark");
  });

  it("(2) setThemeMode ghi khoá + thuộc tính; system xoá khoá", async () => {
    const { setThemeMode, THEME_KEY, readThemeMode } = await load();
    expect(THEME_KEY).toBe("agentos-v3.theme");
    setThemeMode("dark");
    expect(store.getItem(THEME_KEY)).toBe("dark");
    expect(html()).toBe("dark");
    expect(readThemeMode()).toBe("dark");
    setThemeMode("system");
    expect(store.getItem(THEME_KEY)).toBeNull();
    expect(html()).toBe("light"); // hệ thống đang sáng; không bao giờ ghi "system"
  });

  it("(3) giá trị lạ trong kho ⇒ system", async () => {
    const { THEME_KEY, readThemeMode, initTheme } = await load();
    store.setItem(THEME_KEY, "sepia");
    mql.matches = true;
    expect(readThemeMode()).toBe("system");
    initTheme();
    expect(html()).toBe("dark");
  });

  it("(4) change của matchMedia đổi thuộc tính chỉ khi mode = system; initTheme idempotent", async () => {
    const { initTheme, setThemeMode } = await load();
    const add = vi.spyOn(mql, "addEventListener");
    initTheme();
    initTheme();
    expect(add).toHaveBeenCalledTimes(1);
    expect(html()).toBe("light");
    mql.emit(true);
    expect(html()).toBe("dark");
    setThemeMode("light");
    mql.emit(false);
    mql.emit(true);
    expect(html()).toBe("light");
  });

  it("(5) kho ném lỗi ⇒ không ném, vẫn đổi trong phiên", async () => {
    const boom = () => {
      throw new Error("denied");
    };
    vi.stubGlobal("localStorage", { getItem: boom, setItem: boom, removeItem: boom });
    const { setThemeMode, readThemeMode, initTheme } = await load();
    expect(() => initTheme()).not.toThrow();
    expect(() => setThemeMode("dark")).not.toThrow();
    expect(html()).toBe("dark");
    expect(readThemeMode()).toBe("dark");
  });

  it("(5b) không có matchMedia (jsdom) ⇒ coi là sáng, không ném", async () => {
    Reflect.deleteProperty(window, "matchMedia");
    const { initTheme } = await load();
    expect(() => initTheme()).not.toThrow();
    expect(html()).toBe("light");
  });

  it("(6) useThemeMode cập nhật component khi setThemeMode", async () => {
    const { useThemeMode, setThemeMode } = await load();
    const { result } = renderHook(() => useThemeMode());
    expect(result.current).toBe("system");
    act(() => setThemeMode("dark"));
    expect(result.current).toBe("dark");
    act(() => setThemeMode("system"));
    expect(result.current).toBe("system");
  });
});
