/**
 * Stored conversations + "Việc của tôi" — the host half of the door, spec
 * cowork-chat-sessions R-5 – R-7 (contract H1 §4). Imported directly (not
 * re-exported by `ipc.ts`, which is at its size budget).
 *
 * The host holds the bearer and validates every value before it reaches the
 * core (`src-tauri/src/ipc_conversations.rs`: id `conv_` + 12 hex, title
 * 1..120 characters, limit 1..200, filter enum, cursor charset). A refused value
 * rejects the `invoke` with `invalid_request:<field>`; a core error rejects it
 * with the core's status — callers show it, never pretend.
 *
 * Each name below is also listed, literally, in `IPC_COMMANDS` (`ipc.ts`).
 * Bodies are returned as `unknown`; `conversationsTransport.ts` gives them the
 * contract's types.
 */
import { invoke } from "@tauri-apps/api/core";

/** The command names this module calls. */
export const CONVERSATION_COMMANDS = [
  "cowork_conversations_list",
  "cowork_conversation_get",
  "cowork_conversation_rename",
  "cowork_conversation_hide",
  "cowork_my_work_list",
] as const;

/** `GET /cowork/conversations?limit&cursor&q` — CoworkConversationPage. */
export async function coworkConversationsList(
  options: { limit?: number; cursor?: string; q?: string } = {},
): Promise<unknown> {
  return await invoke<unknown>("cowork_conversations_list", {
    limit: options.limit ?? null,
    cursor: options.cursor ?? null,
    q: options.q ?? null,
  });
}

/** `GET /cowork/conversations/{id}?limit&before` — CoworkConversationDetail. */
export async function coworkConversationGet(
  conversationId: string,
  options: { limit?: number; before?: number } = {},
): Promise<unknown> {
  return await invoke<unknown>("cowork_conversation_get", {
    conversationId,
    limit: options.limit ?? null,
    before: options.before ?? null,
  });
}

/** `PATCH /cowork/conversations/{id}` `{title}` — CoworkConversationRenamed. */
export async function coworkConversationRename(
  conversationId: string,
  title: string,
): Promise<unknown> {
  return await invoke<unknown>("cowork_conversation_rename", { conversationId, title });
}

/** `POST /cowork/conversations/{id}/hide` — CoworkConversationHidden (idempotent). */
export async function coworkConversationHide(conversationId: string): Promise<unknown> {
  return await invoke<unknown>("cowork_conversation_hide", { conversationId });
}

/** `GET /cowork/my-work?filter&limit&cursor` — CoworkMyWorkPage. */
export async function coworkMyWorkList(
  options: { filter?: string; limit?: number; cursor?: string } = {},
): Promise<unknown> {
  return await invoke<unknown>("cowork_my_work_list", {
    filter: options.filter ?? null,
    limit: options.limit ?? null,
    cursor: options.cursor ?? null,
  });
}
