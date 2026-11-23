/**
 * Cờ boolean nhớ trong localStorage ("1"/"0"), MỘT trạng thái cho mọi component cùng tab
 * (và đồng bộ sang tab khác qua sự kiện `storage`). Cùng mẫu với `useShowRoleCodes`.
 *
 *  • Giá trị lạ / không có trong store ⇒ `defaultValue`.
 *  • Store lỗi (chế độ riêng tư, quota, không có localStorage) KHÔNG ném: giá trị vẫn đổi trong phiên.
 */
import { useSyncExternalStore } from "react";

export interface StoredFlag {
  get: () => boolean;
  set: (value: boolean) => void;
  subscribe: (listener: () => void) => () => void;
}

function readRaw(key: string): string | null | undefined {
  try {
    return globalThis.localStorage?.getItem(key);
  } catch {
    return undefined;
  }
}

export function createStoredFlag(key: string, defaultValue: boolean): StoredFlag {
  const listeners = new Set<() => void>();
  /** Giá trị trong phiên khi store không ghi được (đọc lại từ store sẽ cũ). */
  let sessionOverride: boolean | undefined;

  const notify = () => listeners.forEach((l) => l());
  const onStorage = (e: StorageEvent) => {
    if (e.key === key || e.key === null) {
      sessionOverride = undefined;
      notify();
    }
  };

  const get = (): boolean => {
    if (sessionOverride !== undefined) return sessionOverride;
    const raw = readRaw(key);
    if (raw === "1") return true;
    if (raw === "0") return false;
    return defaultValue;
  };

  const set = (value: boolean): void => {
    sessionOverride = undefined;
    try {
      const store = globalThis.localStorage;
      if (!store) throw new Error("no localStorage");
      store.setItem(key, value ? "1" : "0");
    } catch {
      sessionOverride = value; // Không lưu được: cờ vẫn đổi trong phiên.
    }
    notify();
  };

  const subscribe = (listener: () => void): (() => void) => {
    if (listeners.size === 0) globalThis.addEventListener?.("storage", onStorage);
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
      if (listeners.size === 0) globalThis.removeEventListener?.("storage", onStorage);
    };
  };

  return { get, set, subscribe };
}

const flags = new Map<string, StoredFlag>();

function flagFor(key: string, defaultValue: boolean): StoredFlag {
  const id = `${key}\u0000${defaultValue ? 1 : 0}`;
  let flag = flags.get(id);
  if (!flag) {
    flag = createStoredFlag(key, defaultValue);
    flags.set(id, flag);
  }
  return flag;
}

export function useStoredFlag(key: string, defaultValue: boolean): [boolean, (value: boolean) => void] {
  const flag = flagFor(key, defaultValue);
  const value = useSyncExternalStore(flag.subscribe, flag.get, () => defaultValue);
  return [value, flag.set];
}
