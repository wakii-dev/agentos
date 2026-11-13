/**
 * Resume a stored conversation into the chat (spec cowork-chat-sessions R-5):
 * `GET /cowork/conversations/{id}` (newest page) → `chat.restore`, and
 * "Tải tin cũ hơn" with `before` = the oldest `seq` shown → `chat.prependOlder`.
 *
 * Switching never cancels a running job: the chat only stops listening to the
 * old conversation's stream (`useCoworkChat` generation). An unknown, hidden or
 * foreign id (404) ⇒ a plain message and a fresh conversation.
 */
import { useCallback, useRef, useState } from "react";

import { ApiError, type Transport } from "../api";
import type { CoworkChat } from "./useCoworkChat";

export const TURN_PAGE = 50;

export const NOT_FOUND_COPY =
  "Không mở được hội thoại này — có thể nó đã bị ẩn hoặc không còn nữa. Em mở một hội thoại mới cho anh chị nhé.";

/** 404 on the web; the host forwards the core's error text (`CONVERSATION_NOT_FOUND`) or refuses the id. */
export function isNotFound(error: unknown): boolean {
  if (error instanceof ApiError) return error.status === 404;
  const text = String(error);
  return /\b404\b|CONVERSATION_NOT_FOUND|invalid_request/.test(text);
}

export interface ConversationResume {
  readonly opening: boolean;
  readonly loadingOlder: boolean;
  readonly error: string;
  open(conversationId: string): void;
  loadOlder(): void;
  /** "Hội thoại mới": a fresh conversation id, nothing loaded. */
  startNew(): void;
}

export function useConversationResume(chat: CoworkChat, transport: Transport): ConversationResume {
  const [opening, setOpening] = useState(false);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [error, setError] = useState("");
  const latest = useRef(chat);
  latest.current = chat;
  /** The open request that still counts (a later click wins). */
  const ticket = useRef(0);

  const open = useCallback((conversationId: string) => {
    const mine = ++ticket.current;
    setOpening(true);
    setError("");
    void transport
      .conversation(conversationId, { limit: TURN_PAGE })
      .then((detail) => {
        if (mine !== ticket.current) return;
        latest.current.restore(conversationId, detail.turns, Boolean(detail.has_more));
      })
      .catch((e: unknown) => {
        if (mine !== ticket.current) return;
        if (isNotFound(e)) {
          latest.current.reset();
          setError(NOT_FOUND_COPY);
        } else {
          setError(`Không mở được hội thoại (${String(e)}). Anh chị thử lại sau ít phút nhé.`);
        }
      })
      .finally(() => mine === ticket.current && setOpening(false));
  }, [transport]);

  const loadOlder = useCallback(() => {
    const now = latest.current;
    if (!now.hasOlder || now.oldestSeq === null || loadingOlder) return;
    const mine = ticket.current;
    const conversationId = now.activeConversation;
    setLoadingOlder(true);
    void transport
      .conversation(conversationId, { limit: TURN_PAGE, before: now.oldestSeq })
      .then((detail) => {
        if (mine !== ticket.current || latest.current.activeConversation !== conversationId) return;
        latest.current.prependOlder(detail.turns, Boolean(detail.has_more));
      })
      .catch((e: unknown) => setError(`Không tải được tin cũ hơn (${String(e)}).`))
      .finally(() => setLoadingOlder(false));
  }, [loadingOlder, transport]);

  const startNew = useCallback(() => {
    ticket.current += 1;
    setOpening(false);
    setError("");
    latest.current.reset();
  }, []);

  return { opening, loadingOlder, error, open, loadOlder, startNew };
}
