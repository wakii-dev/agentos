/**
 * Chat state for the React view — the same protocol `chat.ts` drove on raw DOM,
 * now as data: a list of turns the view renders with the ui-v2 components.
 *
 * Only the RENDERING moved; the wire stays in one place (`api.ts` parses the AI
 * SDK frames, `cards.ts` narrows the card union), so the two cannot disagree.
 */
import { useCallback, useMemo, useRef, useState } from "react";

import {
  ApiError,
  type ChatMessage,
  type Transport,
  type UiFrame,
  cardOf,
  chatRequest,
  errorOf,
  idempotencyKey,
  newConversationId,
  textDeltaOf,
} from "../api";
import {
  type ApprovalCard,
  type ChatCard,
  type ConfirmCard,
  type FormCard,
  type RunStatusCard,
  isChatCard,
} from "../cards";
import type { FormValues } from "../form";
import { isWaitingForPerson, parkedNotice } from "../runStatus";

export type Turn =
  | { readonly id: string; readonly role: "user"; readonly text: string }
  | {
      readonly id: string;
      readonly role: "assistant";
      text: string;
      streaming: boolean;
      cards: ChatCard[];
    }
  | { readonly id: string; readonly role: "notice"; readonly text: string; readonly tone: "info" | "error" };

export interface CoworkChat {
  readonly turns: readonly Turn[];
  /** Latest status per run — one live card per run, not one per frame. */
  readonly runs: Readonly<Record<string, RunStatusCard>>;
  readonly busy: boolean;
  /** The open conversation — what a chat attachment is uploaded into (H8). */
  conversationId(): string;
  ask(text: string): void;
  /** Sends one uploaded attachment (with the optional typed words) as one turn. */
  attach(attachment: { readonly attachmentId: string; readonly filename: string }, text?: string): void;
  pickChip(chipId: string, title: string): void;
  submitForm(card: FormCard, values: FormValues): void;
  confirm(card: ConfirmCard, decision: "approve" | "cancel"): void;
  resumeRun(runId: string): void;
  /** A `link` option: open that Portal page in the browser (not a chat turn). */
  openLink(path: string): void;
  reset(): void;
}

let seq = 0;
const nextId = (prefix: string): string => `${prefix}_${++seq}`;

/** What the user's own bubble says for each kind of turn. */
export function describeMessage(message: ChatMessage, title?: string): string {
  switch (message.kind) {
    case "text":
      return message.text;
    case "chip":
      return title ?? message.chip_id;
    case "form":
      return "Đã gửi thông tin.";
    case "confirm":
      return message.decision === "approve" ? "Xác nhận." : "Thôi.";
    case "attachment": {
      const file = `Tệp đính kèm: ${title ?? "bảng tính"}`;
      return message.text ? `${message.text}\n${file}` : file;
    }
  }
}

export function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Phiên đăng nhập đã hết. Anh chị đăng nhập lại nhé.";
    if (error.status === 403) return "Anh chị chưa có quyền cho việc này.";
    if (error.status === 409) return "Yêu cầu này đã được xử lý trước đó (hoặc kế hoạch đã thay đổi).";
    if (error.status === 429) return "Anh chị hỏi hơi nhanh — đợi một chút rồi thử lại giúp em.";
    return error.message;
  }
  return `Không gửi được: ${String(error)}`;
}

export function useCoworkChat(
  transport: Transport,
  onApproval?: (card: ApprovalCard) => void,
): CoworkChat {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [runs, setRuns] = useState<Record<string, RunStatusCard>>({});
  const [busy, setBusy] = useState(false);
  const conversation = useRef(newConversationId());
  const lastTurn = useRef<string | null>(null);
  const sending = useRef(false);

  const notice = useCallback((text: string, tone: "info" | "error" = "error") => {
    setTurns((all) => [...all, { id: nextId("n"), role: "notice", text, tone }]);
  }, []);

  /** Applies one card; returns true when it belongs inside the answer bubble. */
  const absorb = useCallback(
    (card: ChatCard): boolean => {
      if ("turn_id" in card && typeof card.turn_id === "string") lastTurn.current = card.turn_id;
      if (card.card === "run_status") {
        setRuns((all) => ({ ...all, [card.run_id]: card }));
        if (isWaitingForPerson(card.phase)) {
          notice(parkedNotice(card.phase), "info");
        }
        return false;
      }
      if (card.card === "approval") onApproval?.(card);
      return card.card !== "thinking";
    },
    [notice, onApproval],
  );

  const send = useCallback(
    async (message: ChatMessage, key?: string, title?: string) => {
      if (sending.current) return;
      sending.current = true;
      setBusy(true);
      const answerId = nextId("a");
      setTurns((all) => [
        ...all,
        { id: nextId("u"), role: "user", text: describeMessage(message, title) },
        { id: answerId, role: "assistant", text: "", streaming: true, cards: [] },
      ]);
      const patch = (fn: (turn: Extract<Turn, { role: "assistant" }>) => void) =>
        setTurns((all) =>
          all.map((turn) => {
            if (turn.id !== answerId || turn.role !== "assistant") return turn;
            const copy = { ...turn, cards: [...turn.cards] };
            fn(copy);
            return copy;
          }),
        );
      const onFrame = (frame: UiFrame): void => {
        const delta = textDeltaOf(frame);
        if (delta !== null) return patch((turn) => void (turn.text += delta));
        const failure = errorOf(frame);
        if (failure !== null) return notice(`Lượt này bị lỗi: ${failure}`);
        const payload = cardOf(frame);
        // Unknown card kind: skip it, keep the turn (plan §2.2 invariant 3).
        if (payload !== null && isChatCard(payload) && absorb(payload)) {
          patch((turn) => void turn.cards.push(payload));
        }
      };
      try {
        await transport.chat(chatRequest(conversation.current, message), key, onFrame);
      } catch (error) {
        notice(messageFor(error));
      } finally {
        patch((turn) => void (turn.streaming = false));
        sending.current = false;
        setBusy(false);
      }
    },
    [absorb, notice, transport],
  );

  return useMemo<CoworkChat>(
    () => ({
      turns,
      runs,
      busy,
      conversationId: () => conversation.current,
      ask(text) {
        const trimmed = text.trim();
        if (trimmed) void send({ kind: "text", text: trimmed });
      },
      attach(attachment, text) {
        const trimmed = text?.trim();
        void send(
          { kind: "attachment", attachment_id: attachment.attachmentId, ...(trimmed ? { text: trimmed } : {}) },
          undefined,
          attachment.filename,
        );
      },
      pickChip(chipId, title) {
        // The contract needs `of_turn`; inventing one would resolve the chip
        // against the wrong turn.
        if (!lastTurn.current) return notice("Chưa xác định được lượt trước để gắn lựa chọn này.");
        void send({ kind: "chip", of_turn: lastTurn.current, chip_id: chipId }, undefined, title);
      },
      submitForm(card, values) {
        void send({ kind: "form", of_turn: card.turn_id, form_id: card.form_id, values });
      },
      confirm(card, decision) {
        void send(
          { kind: "confirm", of_turn: card.turn_id, plan_hash: card.plan_hash, decision },
          // Required for `confirm`, and why a double click cannot start a second run.
          idempotencyKey(conversation.current, card.plan_hash),
        );
      },
      resumeRun(runId) {
        void transport
          .runEvents(runId, undefined, (frame) => {
            const payload = cardOf(frame);
            if (payload !== null && isChatCard(payload)) absorb(payload);
          })
          .catch((error: unknown) => notice(messageFor(error)));
      },
      openLink(path) {
        void transport.openPortal(path).catch((error: unknown) => notice(messageFor(error)));
      },
      reset() {
        setTurns([]);
        setRuns({});
        conversation.current = newConversationId();
        lastTurn.current = null;
      },
    }),
    [absorb, busy, notice, runs, send, transport, turns],
  );
}
