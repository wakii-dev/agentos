/**
 * Drop routing (H8): one host drop, ONE consumer — a drop over the chat column
 * goes to the chat, any other keeps going to "Dạy việc". A token works once, so
 * two consumers would race for the same file.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

const listeners = vi.hoisted(() => new Map<string, ((event: { payload: unknown }) => void)[]>());
vi.mock("@tauri-apps/api/event", () => ({
  listen: (name: string, handler: (event: { payload: unknown }) => void) => {
    listeners.set(name, [...(listeners.get(name) ?? []), handler]);
    return Promise.resolve(() => {});
  },
}));
vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));

import { IPC_COMMANDS } from "./ipc";
import {
  CHAT_ATTACH_COMMANDS, CHAT_DROP_ZONE, FILES_DRAG_EVENT, FILES_DROPPED_EVENT,
  onChatDrag, onChatFilesDropped, onFilesDropped, readDrop,
} from "./ipcChatAttach";

const FILE = { token: "tok_1", name: "a.xlsx", bytes: 3 };
const emit = (name: string, payload: unknown) => listeners.get(name)?.forEach((h) => h({ payload }));

function layout() {
  const chat = document.createElement("section");
  chat.dataset.dropZone = CHAT_DROP_ZONE;
  const inner = document.createElement("textarea");
  chat.append(inner);
  const aside = document.createElement("aside");
  document.body.append(chat, aside);
  // jsdom has no layout: x < 500 is the chat column, the rest the aside.
  document.elementFromPoint = (x: number) => (x < 500 ? inner : aside);
}

afterEach(() => {
  listeners.clear();
  document.body.innerHTML = "";
});

describe("drop routing", () => {
  it("gives a drop over the chat column to the chat ONLY, and any other drop to Dạy việc ONLY", async () => {
    layout();
    const chat = vi.fn();
    const teach = vi.fn();
    await onChatFilesDropped(chat);
    await onFilesDropped(teach);

    emit(FILES_DROPPED_EVENT, { files: [FILE], x: 120, y: 40 });
    expect(chat).toHaveBeenCalledWith([FILE], null);
    expect(teach).not.toHaveBeenCalled();

    emit(FILES_DROPPED_EVENT, { files: [FILE], x: 800, y: 40 });
    expect(teach).toHaveBeenCalledWith([FILE]);
    expect(chat).toHaveBeenCalledTimes(1);

    // A refused drop: the chat hears the code, Dạy việc an empty list (as before).
    emit(FILES_DROPPED_EVENT, { error: "too_many_files", x: 10, y: 1 });
    expect(chat).toHaveBeenLastCalledWith([], "too_many_files");
    emit(FILES_DROPPED_EVENT, { error: "too_many_files", x: 900, y: 1 });
    expect(teach).toHaveBeenLastCalledWith([]);
  });

  it("lights the chat column only while the drag is over it", async () => {
    layout();
    const over = vi.fn();
    await onChatDrag(over);
    emit(FILES_DRAG_EVENT, { x: 100, y: 5 });
    emit(FILES_DRAG_EVENT, { x: 700, y: 5 });
    emit(FILES_DRAG_EVENT, null);
    expect(over.mock.calls).toEqual([[true], [false], [false]]);
  });

  it("reads the old array payload and junk without throwing", () => {
    expect(readDrop([FILE]).files).toEqual([FILE]);
    expect(readDrop(null)).toEqual({ files: [], error: null, x: null, y: null });
  });

  it("names only commands on the host door", () => {
    for (const name of CHAT_ATTACH_COMMANDS) expect(IPC_COMMANDS as readonly string[]).toContain(name);
  });
});
