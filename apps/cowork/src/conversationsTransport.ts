/**
 * The stored-conversation + "Việc của tôi" half of the [`Transport`] (spec
 * cowork-chat-sessions R-5 – R-7, contract H1 §4), kept beside `api.ts` so that
 * file stays one reviewable size — same split as `writeConfirmTransport.ts`.
 *
 * * desktop — every call is a host command (`ipcConversations.ts`), the host
 *   holds the bearer and validates each value first;
 * * web — the plain-web bundle / Playwright lane calls the same routes through
 *   the same-origin proxy with its in-memory bearer.
 *
 * Types are the generated contract types (`contracts/generated/ts/openapi.ts`,
 * schemas `Cowork*`), so a server shape change breaks `tsc` here, not at runtime.
 */
import type { components } from "../../../contracts/generated/ts/openapi";

import { ApiError } from "./apiError";
import {
  coworkConversationGet,
  coworkConversationHide,
  coworkConversationRename,
  coworkConversationsList,
  coworkMyWorkList,
} from "./ipcConversations";

type Schemas = components["schemas"];

/** One sidebar entry. */
export type CoworkConversationBrief = Schemas["CoworkConversationBrief"];
/** `GET /cowork/conversations` body. */
export type CoworkConversationPage = Schemas["CoworkConversationPage"];
/** A thread with its `title_source` and `created_at`. */
export type CoworkConversation = Schemas["CoworkConversation"];
/** One stored turn: `role` user | assistant | notice, `cards` as streamed (never `thinking`). */
export type CoworkTurn = Schemas["CoworkTurn"];
/** `GET /cowork/conversations/{id}` body. */
export type CoworkConversationDetail = Schemas["CoworkConversationDetail"];
/** `PATCH /cowork/conversations/{id}` body. */
export type CoworkConversationRenamed = Schemas["CoworkConversationRenamed"];
/** `POST /cowork/conversations/{id}/hide` body. */
export type CoworkConversationHidden = Schemas["CoworkConversationHidden"];
/** One "Việc của tôi" row; `status` is the bucket, `title` is never an id. */
export type CoworkMyWorkItem = Schemas["CoworkMyWorkItem"];
/** `GET /cowork/my-work` body. */
export type CoworkMyWorkPage = Schemas["CoworkMyWorkPage"];
/** `?filter=` of `GET /cowork/my-work`. */
export type CoworkMyWorkFilter = CoworkMyWorkItem["status"];

export interface ConversationListOptions {
  readonly limit?: number;
  /** `next_cursor` of the previous page. */
  readonly cursor?: string;
  /** Title or any turn text, diacritic-insensitive. */
  readonly q?: string;
}

export interface ConversationGetOptions {
  readonly limit?: number;
  /** `seq` of the oldest turn in hand (`turns[0].seq`) — loads the page before it. */
  readonly before?: number;
}

export interface MyWorkOptions {
  readonly filter?: CoworkMyWorkFilter;
  readonly limit?: number;
  readonly cursor?: string;
}

/** The five methods this module provides. */
export interface ConversationsTransport {
  conversations(options?: ConversationListOptions): Promise<CoworkConversationPage>;
  conversation(
    conversationId: string,
    options?: ConversationGetOptions,
  ): Promise<CoworkConversationDetail>;
  renameConversation(conversationId: string, title: string): Promise<CoworkConversationRenamed>;
  hideConversation(conversationId: string): Promise<CoworkConversationHidden>;
  myWork(options?: MyWorkOptions): Promise<CoworkMyWorkPage>;
}

/** Desktop: every call goes through the host. */
export function desktopConversations(): ConversationsTransport {
  return {
    async conversations(options = {}) {
      return (await coworkConversationsList(options)) as CoworkConversationPage;
    },
    async conversation(conversationId, options = {}) {
      return (await coworkConversationGet(conversationId, options)) as CoworkConversationDetail;
    },
    async renameConversation(conversationId, title) {
      return (await coworkConversationRename(conversationId, title)) as CoworkConversationRenamed;
    },
    async hideConversation(conversationId) {
      return (await coworkConversationHide(conversationId)) as CoworkConversationHidden;
    },
    async myWork(options = {}) {
      return (await coworkMyWorkList(options)) as CoworkMyWorkPage;
    },
  };
}

/** `?a=1&b=x` from the set values, or `""`. */
function queryOf(pairs: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(pairs)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** Web: authenticated requests to the core through the same-origin proxy. */
export function webConversations(
  base: string,
  authHeaders: (extra?: Record<string, string>) => Record<string, string>,
): ConversationsTransport {
  async function call<T>(path: string, what: string, init: RequestInit = {}): Promise<T> {
    const headers = authHeaders(init.body ? { "Content-Type": "application/json" } : {});
    const response = await fetch(`${base}${path}`, { ...init, headers });
    if (!response.ok) {
      throw new ApiError(response.status, `Không ${what} (${response.status}).`);
    }
    return (await response.json()) as T;
  }
  const one = (id: string): string => `/cowork/conversations/${encodeURIComponent(id)}`;

  return {
    async conversations(options = {}) {
      const query = queryOf({ limit: options.limit, cursor: options.cursor, q: options.q?.trim() });
      return await call(`/cowork/conversations${query}`, "đọc được danh sách hội thoại");
    },
    async conversation(conversationId, options = {}) {
      const query = queryOf({ limit: options.limit, before: options.before });
      return await call(`${one(conversationId)}${query}`, "mở được hội thoại");
    },
    async renameConversation(conversationId, title) {
      return await call(one(conversationId), "đổi được tên hội thoại", {
        method: "PATCH",
        body: JSON.stringify({ title }),
      });
    },
    async hideConversation(conversationId) {
      return await call(`${one(conversationId)}/hide`, "ẩn được hội thoại", { method: "POST" });
    },
    async myWork(options = {}) {
      const query = queryOf({ filter: options.filter, limit: options.limit, cursor: options.cursor });
      return await call(`/cowork/my-work${query}`, "đọc được Việc của tôi");
    },
  };
}
