/**
 * Chat attachments + drop routing — the H8 half of the host door (`ipc.ts`
 * re-exports it; spec cowork-sheet-row-enrich).
 *
 * The host owns the file and the request: the person picks a spreadsheet with
 * the host's dialog (`teachPickFiles("table")` — the same picker, reused) or drops it on
 * the window; the webview holds only a broker TOKEN and asks the host to upload
 * it into the open conversation (`chat_attach`). Nothing here reads a disk or
 * calls the network.
 *
 * A drop is ONE host event carrying where it landed. A token works once, so
 * exactly one consumer may take it: a drop over the chat column (an element
 * marked `data-drop-zone="chat"`) goes to the chat; any other drop keeps its
 * old destination, "Dạy việc" ([`onFilesDropped`]).
 */
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";

import type { OfferedFile } from "./ipc";

/** Host → main window: `{files, x, y}` or `{error, x, y}` (CSS px). */
export const FILES_DROPPED_EVENT = "cowork://files-dropped";
/** Host → main window: a drag is at `{x, y}` over the window, or `null` (left / dropped). */
export const FILES_DRAG_EVENT = "cowork://files-drag";
/** The `data-drop-zone` value of the chat column. */
export const CHAT_DROP_ZONE = "chat";

/** The commands this module calls; each is also literally in `IPC_COMMANDS` (`ipc.ts`). */
export const CHAT_ATTACH_COMMANDS = ["chat_attach"] as const;

/** Mirror of `cowork::ipc_chat_attach::ChatAttachment`. */
export type ChatAttachment = {
  readonly attachmentId: string;
  readonly filename: string;
  readonly bytes: number;
};

/** Mirror of `cowork::ipc_chat_attach::ChatAttachError` — `{code, message}`. */
export type ChatAttachError = { readonly code: string; readonly message: string };

/** One drop, as the webview reads it. */
export type FileDrop = {
  readonly files: OfferedFile[];
  readonly error: string | null;
  readonly x: number | null;
  readonly y: number | null;
};

/** Uploads ONE offered spreadsheet into `conversationId`; rejects with a [`ChatAttachError`]. */
export async function chatAttach(token: string, conversationId: string): Promise<ChatAttachment> {
  return await invoke<ChatAttachment>("chat_attach", { token, conversationId });
}

/** Reads a host drop payload; tolerant of the shapes the host may send. */
export function readDrop(payload: unknown): FileDrop {
  const raw = typeof payload === "object" && payload !== null ? (payload as Record<string, unknown>) : {};
  const num = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) ? value : null);
  return {
    files: Array.isArray(raw.files) ? (raw.files as OfferedFile[]) : Array.isArray(payload) ? (payload as OfferedFile[]) : [],
    error: typeof raw.error === "string" ? raw.error : null,
    x: num(raw.x),
    y: num(raw.y),
  };
}

/** The `data-drop-zone` under a window point (CSS px), or `null`. */
export function dropZoneAt(x: number | null, y: number | null): string | null {
  if (x === null || y === null || typeof document === "undefined" || !document.elementFromPoint) return null;
  const zone = document.elementFromPoint(x, y)?.closest<HTMLElement>("[data-drop-zone]");
  return zone?.dataset.dropZone ?? null;
}

const overChat = (drop: FileDrop): boolean => dropZoneAt(drop.x, drop.y) === CHAT_DROP_ZONE;

/** Files dropped anywhere BUT the chat column ("Dạy việc" takes these). */
export async function onFilesDropped(handler: (files: OfferedFile[]) => void): Promise<UnlistenFn> {
  return await listen<unknown>(FILES_DROPPED_EVENT, (event) => {
    const drop = readDrop(event.payload);
    // A refused drop (too many files, a directory) is an empty list here.
    if (!overChat(drop)) handler(drop.error ? [] : drop.files);
  });
}

/** Files dropped onto the chat column; `error` is the broker's refusal code. */
export async function onChatFilesDropped(handler: (files: OfferedFile[], error: string | null) => void): Promise<UnlistenFn> {
  return await listen<unknown>(FILES_DROPPED_EVENT, (event) => {
    const drop = readDrop(event.payload);
    if (overChat(drop)) handler(drop.files, drop.error);
  });
}

/** `true` while a drag hovers over the chat column. */
export async function onChatDrag(handler: (over: boolean) => void): Promise<UnlistenFn> {
  return await listen<unknown>(FILES_DRAG_EVENT, (event) => {
    const at = readDrop(event.payload);
    handler(dropZoneAt(at.x, at.y) === CHAT_DROP_ZONE);
  });
}
