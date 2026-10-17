/**
 * The chat screen: one turn in, frames out, cards rendered.
 *
 * Where the plan's invariants land in this file:
 *
 * * **Text only after the server released it** (plan §2.2 invariant 1). We never
 *   synthesise an answer: a turn whose verifier refused produces a `held` card
 *   and zero `text-delta`, and that is exactly what the user sees.
 * * **An unknown card is skipped and the text still renders** (invariant 3) —
 *   `renderCard` returns `null` and we move on.
 * * **The follow-up is the server's data, not ours.** A chip sends back the
 *   `chip_id` the server put in `next_steps`; this module never maps a label to
 *   an action itself.
 * * **A confirm sends the `plan_hash` from the card** (plan §2.5), with an
 *   idempotency key derived from it, so a double click consumes one
 *   confirmation rather than starting two runs.
 */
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
} from "./api";
import {
  type ApprovalCard,
  type CardHandlers,
  type ChatCard,
  type ConfirmCard,
  type FormCard,
  type RunStatusCard,
  isChatCard,
  renderCard,
} from "./cards";
import type { FormValues } from "./form";
import { createRunTracker, isWaitingForPerson } from "./runStatus";

/** What the chat screen needs from its host page. */
export interface ChatScreenOptions {
  /** Where turns are appended. */
  readonly feed: HTMLElement;
  readonly transport: Transport;
  /** Called when an approval lands, so the inbox can refresh. */
  onApproval?(card: ApprovalCard): void;
}

export interface ChatScreen {
  /** Sends a free-text question. */
  ask(text: string): Promise<void>;
  /** Re-attaches to a run's stream (plan §2.6, after a decision). */
  resumeRun(runId: string, lastEventId?: string): Promise<void>;
  /** Last `turn_id` seen, for callers that need to reply to a turn. */
  lastTurnId(): string | null;
}

function bubble(className: string): HTMLElement {
  const node = document.createElement("div");
  node.className = `bubble ${className}`;
  return node;
}

function notice(feed: HTMLElement, text: string): void {
  const node = bubble("error");
  node.dataset.testid = "chat-error";
  // textContent: an error string may quote server text.
  node.textContent = text;
  feed.append(node);
}

export function createChatScreen(options: ChatScreenOptions): ChatScreen {
  const { feed, transport } = options;
  const conversationId = newConversationId();
  const runs = createRunTracker(feed);
  let turnId: string | null = null;
  let sending = false;

  const send = async (message: ChatMessage, key?: string): Promise<void> => {
    if (sending) return;
    sending = true;

    const mine = bubble("user");
    mine.dataset.testid = "chat-user";
    mine.textContent = describe(message);
    feed.append(mine);

    // One node per turn: deltas append to it, so the answer grows in place.
    let answer: HTMLElement | null = null;
    const onFrame = (frame: UiFrame): void => {
      const delta = textDeltaOf(frame);
      if (delta !== null) {
        if (!answer) {
          answer = bubble("assistant");
          answer.dataset.testid = "assistant-text";
          feed.append(answer);
        }
        answer.textContent = `${answer.textContent ?? ""}${delta}`;
        return;
      }
      const failure = errorOf(frame);
      if (failure !== null) {
        notice(feed, `Lượt này bị lỗi: ${failure}`);
        return;
      }
      const card = cardOf(frame);
      if (card !== null) handleCard(card);
    };

    try {
      await transport.chat(chatRequest(conversationId, message), key, onFrame);
    } catch (error) {
      notice(feed, messageFor(error));
    } finally {
      sending = false;
    }
  };

  const handlers: CardHandlers = {
    onChip(chipId) {
      if (!turnId) {
        // The contract needs `of_turn`; inventing one would make the server
        // resolve the chip against the wrong turn.
        notice(feed, "Chưa xác định được lượt trước để gắn lựa chọn này.");
        return;
      }
      void send({ kind: "chip", of_turn: turnId, chip_id: chipId });
    },

    onFormSubmit(card: FormCard, values: FormValues) {
      void send({
        kind: "form",
        of_turn: card.turn_id,
        form_id: card.form_id,
        values,
      });
    },

    onConfirm(card: ConfirmCard, decision) {
      void send(
        {
          kind: "confirm",
          of_turn: card.turn_id,
          plan_hash: card.plan_hash,
          decision,
        },
        // Required by the contract for `confirm`, and the reason a double click
        // cannot start a second run.
        idempotencyKey(conversationId, card.plan_hash),
      );
    },

    onReview(card: ApprovalCard) {
      void transport.review(card.approval_id).catch((error: unknown) => {
        notice(feed, messageFor(error));
      });
    },
  };

  function handleCard(payload: unknown): void {
    if (!isChatCard(payload)) {
      // Unknown card kind: skip it, keep the turn (plan §2.2 invariant 3).
      return;
    }
    const card: ChatCard = payload;
    if ("turn_id" in card && typeof card.turn_id === "string") {
      turnId = card.turn_id;
    }
    if (card.card === "run_status") {
      runs.update(card as RunStatusCard);
      if (isWaitingForPerson(card.phase)) {
        // The turn ends here by design: the host does not hold an HTTP stream
        // open for hours while a manager decides (plan §2.6).
        notice(feed, "Đã gửi cho quản lý duyệt. Em sẽ cập nhật khi có kết quả.");
      }
      return;
    }
    if (card.card === "approval") {
      options.onApproval?.(card);
    }
    const node = renderCard(card, handlers);
    if (node) feed.append(node);
  }

  return {
    async ask(text) {
      const trimmed = text.trim();
      if (trimmed.length === 0) return;
      await send({ kind: "text", text: trimmed });
    },

    async resumeRun(runId, lastEventId) {
      try {
        await transport.runEvents(runId, lastEventId, (frame) => {
          const card = cardOf(frame);
          if (card !== null) handleCard(card);
        });
      } catch (error) {
        notice(feed, messageFor(error));
      }
    },

    lastTurnId() {
      return turnId;
    },
  };
}

/** What the user's own bubble shows for each kind of turn. */
function describe(message: ChatMessage): string {
  switch (message.kind) {
    case "text":
      return message.text;
    case "chip":
      return message.chip_id;
    case "form":
      return "Đã gửi thông tin.";
    case "confirm":
      return message.decision === "approve" ? "Xác nhận." : "Thôi.";
  }
}

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Phiên đăng nhập đã hết. Anh chị đăng nhập lại nhé.";
    if (error.status === 403) return "Anh chị chưa có quyền cho việc này.";
    if (error.status === 409) {
      return "Yêu cầu này đã được xử lý trước đó (hoặc kế hoạch đã thay đổi).";
    }
    return error.message;
  }
  return `Không gửi được: ${String(error)}`;
}
