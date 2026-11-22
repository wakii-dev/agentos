import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { createStoredFlag, useStoredFlag } from "@/lib/useStoredFlag";

function installStore(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  const store = {
    getItem: (k: string) => (data.has(k) ? data.get(k)! : null),
    setItem: (k: string, v: string) => { data.set(k, v); },
    removeItem: (k: string) => { data.delete(k); },
  };
  vi.stubGlobal("localStorage", store);
  return data;
}

let n = 0;
const uniqueKey = () => `test.flag.${++n}`;

beforeEach(() => { installStore(); });
afterEach(() => { vi.unstubAllGlobals(); });

describe("createStoredFlag", () => {
  it("returns the default when nothing is stored", () => {
    expect(createStoredFlag(uniqueKey(), false).get()).toBe(false);
    expect(createStoredFlag(uniqueKey(), true).get()).toBe(true);
  });

  it("writes '1' for true and '0' for false", () => {
    const data = installStore();
    const key = uniqueKey();
    const flag = createStoredFlag(key, false);
    flag.set(true);
    expect(data.get(key)).toBe("1");
    flag.set(false);
    expect(data.get(key)).toBe("0");
  });

  it("falls back to the default for an unexpected stored value", () => {
    const key = uniqueKey();
    installStore({ [key]: "yes" });
    expect(createStoredFlag(key, true).get()).toBe(true);
    expect(createStoredFlag(key, false).get()).toBe(false);
  });

  it("restores the stored value, overriding the default", () => {
    const k1 = uniqueKey();
    const k2 = uniqueKey();
    installStore({ [k1]: "1", [k2]: "0" });
    expect(createStoredFlag(k1, false).get()).toBe(true);
    expect(createStoredFlag(k2, true).get()).toBe(false);
  });

  it("never throws and still changes in-session when the store throws", () => {
    const boom = () => { throw new Error("denied"); };
    vi.stubGlobal("localStorage", { getItem: boom, setItem: boom });
    const flag = createStoredFlag(uniqueKey(), false);
    expect(flag.get()).toBe(false);
    expect(() => flag.set(true)).not.toThrow();
    expect(flag.get()).toBe(true);
    flag.set(false);
    expect(flag.get()).toBe(false);
  });

  it("works when localStorage is missing", () => {
    vi.stubGlobal("localStorage", undefined);
    const flag = createStoredFlag(uniqueKey(), false);
    expect(() => flag.set(true)).not.toThrow();
    expect(flag.get()).toBe(true);
  });

  it("notifies on a storage event for its key from another tab, ignoring other keys", () => {
    const key = uniqueKey();
    const data = installStore();
    const flag = createStoredFlag(key, false);
    const listener = vi.fn();
    const off = flag.subscribe(listener);
    data.set(key, "1");
    window.dispatchEvent(new StorageEvent("storage", { key: "other.key", newValue: "1" }));
    expect(listener).not.toHaveBeenCalled();
    window.dispatchEvent(new StorageEvent("storage", { key, newValue: "1" }));
    expect(listener).toHaveBeenCalledTimes(1);
    expect(flag.get()).toBe(true);
    off();
    window.dispatchEvent(new StorageEvent("storage", { key, newValue: "0" }));
    expect(listener).toHaveBeenCalledTimes(1);
  });
});

describe("useStoredFlag", () => {
  it("starts at the default and persists changes", () => {
    const data = installStore();
    const key = uniqueKey();
    const { result } = renderHook(() => useStoredFlag(key, false));
    expect(result.current[0]).toBe(false);
    act(() => result.current[1](true));
    expect(result.current[0]).toBe(true);
    expect(data.get(key)).toBe("1");
  });

  it("keeps two hook instances of the same key in sync", () => {
    const key = uniqueKey();
    const a = renderHook(() => useStoredFlag(key, false));
    const b = renderHook(() => useStoredFlag(key, false));
    act(() => a.result.current[1](true));
    expect(b.result.current[0]).toBe(true);
    act(() => b.result.current[1](false));
    expect(a.result.current[0]).toBe(false);
  });

  it("updates when another tab changes the stored value", () => {
    const key = uniqueKey();
    const data = installStore();
    const { result } = renderHook(() => useStoredFlag(key, false));
    expect(result.current[0]).toBe(false);
    act(() => {
      data.set(key, "1");
      window.dispatchEvent(new StorageEvent("storage", { key, newValue: "1" }));
    });
    expect(result.current[0]).toBe(true);
  });

  it("changes in-session without throwing when the store throws", () => {
    const boom = () => { throw new Error("denied"); };
    vi.stubGlobal("localStorage", { getItem: boom, setItem: boom });
    const key = uniqueKey();
    const { result } = renderHook(() => useStoredFlag(key, false));
    act(() => result.current[1](true));
    expect(result.current[0]).toBe(true);
  });
});
