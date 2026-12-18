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
  type ErrorRecoveryCard,
  type FormCard,
  type RunPhase,
  type RunResultCard,
  type RunStatusCard,
  isChatCard,
} from "../cards";
import type { CoworkTurn } from "../conversationsTransport";
import type { FormValues } from "../form";
import { asksFirst, restoreTurns } from "./restoreTurns";

export type Turn =
  | { readonly id: string; readonly role: "user"; readonly text: string }
  | {
      readonly id: string;
      readonly role: "assistant";
      text: string;
      streaming: boolean;
      cards: ChatCard[];
      /** The turn a `confirm` / `form` message answered — how its cards find their task block (R-2). */
      readonly ofTurn?: string;
      /** When the answer started (epoch ms) — the task block's header time. */
      readonly at?: number;
    }
  | { readonly id: string; readonly role: "notice"; readonly text: string; readonly tone: "info" | "error" };

/**
 * What a run told us AFTER its chat turn closed (R-3: the relay window ended
 * before the run did) — folded into its task block by `TaskBlock`.
 */
export interface LateRun {
  readonly phase: RunPhase | null;
  readonly result: RunResultCard | null;
  readonly recovery: ErrorRecoveryCard | null;
  /** Where and why a failed run stopped (`""` = not known); `null` = not asked yet (#3345). */
  readonly failure: string | null;
}

export type ConfirmDecision = "approve" | "cancel";

export interface CoworkChat {
  readonly turns: readonly Turn[];
  /** Latest status per run — one live card per run, not one per frame. */
  readonly runs: Readonly<Record<string, RunStatusCard>>;
  /** run_id → the assistant turn its first status arrived in (where its task block stands, R-2). */
  readonly runOrigin: Readonly<Record<string, string>>;
  /** run_id → what the run's own event stream said after the chat turn closed (R-3). */
  readonly late: Readonly<Record<string, LateRun>>;
  /** A card's `turn_id` → what the person answered it with: it takes one answer (#3300). */
  readonly decisions: Readonly<Record<string, ConfirmDecision>>;
  /** Records a late phase / result of a run (non-null fields win over what was known). */
  settleRun(runId: string, update: LateRun): void;
  readonly busy: boolean;
  /** The open conversation — what a chat attachment is uploaded into (H8). */
  conversationId(): string;
  /** The open conversation's id as render state (the sidebar's active row, R-6). */
  readonly activeConversation: string;
  /** A stored conversation has turns older than the ones shown (R-5, "Tải tin cũ hơn"). */
  readonly hasOlder: boolean;
  /** `seq` of the oldest stored turn shown — the `before` of the older page. */
  readonly oldestSeq: number | null;
  /** Shows a stored conversation (newest page); the next message continues it. */
  restore(conversationId: string, stored: readonly CoworkTurn[], hasOlder: boolean): void;
  /** Puts an older page of the open stored conversation above what is shown. */
  prependOlder(stored: readonly CoworkTurn[], hasOlder: boolean): void;
  ask(text: string): void;
  /** Sends one uploaded attachment (with the optional typed words) as one turn. */
  attach(attachment: { readonly attachmentId: string; readonly filename: string }, text?: string): void;
  pickChip(chipId: string, title: string): void;
  submitForm(card: FormCard, values: FormValues): void;
  confirm(card: ConfirmCard, decision: ConfirmDecision): void;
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
    // The server wrote the refusal for a person (and names the fix): show it as is.
    if (error.fromServer) return error.message;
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
  /** A chat turn finished (the server has stored it) — e.g. refresh the sidebar (R-6). */
  onTurnDone?: () => void,
): CoworkChat {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [runs, setRuns] = useState<Record<string, RunStatusCard>>({});
  const [runOrigin, setRunOrigin] = useState<Record<string, string>>({});
  const [late, setLate] = useState<Record<string, LateRun>>({});
  const [decisions, setDecisions] = useState<Record<string, ConfirmDecision>>({});
  const [busy, setBusy] = useState(false);
  const conversation = useRef(newConversationId());
  const [activeConversation, setActiveConversation] = useState(conversation.current);
  const [history, setHistory] = useState<{ hasOlder: boolean; oldestSeq: number | null }>(
    { hasOlder: false, oldestSeq: null },
  );
  /** The stored rows shown (oldest first) — re-restored whole when an older page lands. */
  const stored = useRef<CoworkTurn[]>([]);
  const lastTurn = useRef<string | null>(null);
  const sending = useRef(false);
  /**
   * Bumped whenever another conversation is shown. A turn still streaming for the
   * previous one keeps running server-side (switching never cancels a job), but
   * its frames no longer touch this view.
   */
  const generation = useRef(0);
  const turnDone = useRef(onTurnDone);
  turnDone.current = onTurnDone;

  const notice = useCallback((text: string, tone: "info" | "error" = "error") => {
    setTurns((all) => [...all, { id: nextId("n"), role: "notice", text, tone }]);
  }, []);

  /**
   * Applies one card; returns true when it belongs inside the answer bubble.
   * A `run_status` replaces the run's one live status (no notice per frame: the
   * run's task block says "waiting for …" once, in place — R-2).
   */
  const absorb = useCallback(
    (card: ChatCard, turnId?: string): boolean => {
      if ("turn_id" in card && typeof card.turn_id === "string") lastTurn.current = card.turn_id;
      if (card.card === "run_status") {
        setRuns((all) => ({ ...all, [card.run_id]: card }));
        if (turnId) {
          setRunOrigin((all) => (card.run_id in all ? all : { ...all, [card.run_id]: turnId }));
        }
        return false;
      }
      if (card.card === "approval") onApproval?.(card);
      return card.card !== "thinking";
    },
    [onApproval],
  );

  const settleRun = useCallback((runId: string, update: LateRun) => {
    setLate((all) => {
      const known = all[runId];
      const next: LateRun = {
        phase: update.phase ?? known?.phase ?? null,
        result: update.result ?? known?.result ?? null,
        recovery: update.recovery ?? known?.recovery ?? null,
        failure: update.failure ?? known?.failure ?? null,
      };
      if (known && known.phase === next.phase && known.result === next.result && known.recovery === next.recovery &&
          known.failure === next.failure) {
        return all;
      }
      return { ...all, [runId]: next };
    });
  }, []);

  const send = useCallback(
    async (message: ChatMessage, key?: string, title?: string) => {
      if (sending.current) return;
      sending.current = true;
      setBusy(true);
      const gen = generation.current;
      const current = () => gen === generation.current;
      const answerId = nextId("a");
      if (message.kind === "confirm") {
        setDecisions((all) => ({ ...all, [message.of_turn]: message.decision }));
      }
      // A confirm / form answers a card of an earlier turn: its cards join that task block.
      const ofTurn = message.kind === "confirm" || message.kind === "form" ? message.of_turn : undefined;
      setTurns((all) => [
        ...all,
        { id: nextId("u"), role: "user", text: describeMessage(message, title) },
        {
          id: answerId, role: "assistant", text: "", streaming: true, cards: [], at: Date.now(),
          ...(ofTurn ? { ofTurn } : {}),
        },
      ]);
      const patch = (fn: (turn: Extract<Turn, { role: "assistant" }>) => void): void => {
        if (!current()) return;
        setTurns((all) =>
          all.map((turn) => {
            if (turn.id !== answerId || turn.role !== "assistant") return turn;
            const copy = { ...turn, cards: [...turn.cards] };
            fn(copy);
            return copy;
          }),
        );
      };
      /** The confirm card is open again: the server answered, or refused, without taking it. */
      const reopen = () => {
        if (message.kind !== "confirm" || !current()) return;
        setDecisions(({ [message.of_turn]: _open, ...rest }) => rest);
      };
      const answer: ChatCard[] = [];
      let answering = false;
      const onFrame = (frame: UiFrame): void => {
        answering = true;
        if (!current()) return;
        const delta = textDeltaOf(frame);
        if (delta !== null) return patch((turn) => void (turn.text += delta));
        const failure = errorOf(frame);
        if (failure !== null) return notice(`Lượt này bị lỗi: ${failure}`);
        const payload = cardOf(frame);
        if (payload !== null && isChatCard(payload)) answer.push(payload);
        // Unknown card kind: skip it, keep the turn (plan §2.2 invariant 3).
        if (payload !== null && isChatCard(payload) && absorb(payload, answerId)) {
          patch((turn) => void turn.cards.push(payload));
        }
      };
      try {
        await transport.chat(chatRequest(conversation.current, message), key, onFrame);
        if (asksFirst(answer)) reopen();
      } catch (error) {
        if (current()) notice(messageFor(error));
        if (!answering) reopen();  // a stream that broke later did start something
      } finally {
        if (current()) {
          patch((turn) => void (turn.streaming = false));
          sending.current = false;
          setBusy(false);
        }
        turnDone.current?.();
      }
    },
    [absorb, notice, transport],
  );

  /** Shows `rows` (+ the live turns typed since) as the open conversation's state. */
  const show = useCallback((rows: CoworkTurn[], live: readonly Turn[], hasOlder: boolean) => {
    stored.current = rows;
    const restored = restoreTurns(rows);
    setTurns([...restored.turns, ...live]);
    setRuns((all) => ({ ...restored.runs, ...all }));
    setDecisions((all) => ({ ...restored.decisions, ...all }));
    // The earliest turn a run's status arrived in is where its block stands.
    setRunOrigin((all) => ({ ...all, ...restored.runOrigin }));
    lastTurn.current ??= restored.lastTurn;
    setHistory({ hasOlder, oldestSeq: rows.length > 0 ? Math.min(...rows.map((r) => r.seq)) : null });
  }, []);

  /** Clears the view for another conversation (the previous one's jobs keep running). */
  const clear = useCallback((id: string) => {
    generation.current += 1;
    sending.current = false;
    setBusy(false);
    setTurns([]);
    setRuns({});
    setRunOrigin({});
    setLate({});
    setDecisions({});
    stored.current = [];
    setHistory({ hasOlder: false, oldestSeq: null });
    conversation.current = id;
    setActiveConversation(id);
    lastTurn.current = null;
  }, []);

  return useMemo<CoworkChat>(
    () => ({
      turns,
      runs,
      runOrigin,
      late,
      decisions,
      settleRun,
      busy,
      conversationId: () => conversation.current,
      activeConversation,
      hasOlder: history.hasOlder,
      oldestSeq: history.oldestSeq,
      restore(id, rows, hasOlder) {
        clear(id);
        show([...rows], [], hasOlder);
      },
      prependOlder(rows, hasOlder) {
        const known = new Set(stored.current.map((r) => r.turn_id));
        const merged = [...rows.filter((r) => !known.has(r.turn_id)), ...stored.current];
        const storedIds = new Set(stored.current.map((r) => r.turn_id));
        show(merged, turns.filter((t) => !storedIds.has(t.id)), hasOlder);
      },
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
        clear(newConversationId());
      },
    }),
    [absorb, activeConversation, busy, clear, decisions, history, late, notice, runOrigin, runs, send, settleRun, show,
      transport, turns],
  );
}
