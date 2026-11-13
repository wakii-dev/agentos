import { describe, expect, it } from "vitest";

import {
  CARD_FRAME_TYPE,
  DONE_PAYLOAD,
  SURFACE,
  cardOf,
  chatRequest,
  errorOf,
  idempotencyKey,
  newConversationId,
  parseFrames,
  textDeltaOf,
  type UiFrame,
} from "./api";

/** Builds an SSE block the way plan §2.2 shows it: `id:` then `data:`. */
function frame(seq: number, payload: unknown): string {
  const body = typeof payload === "string" ? payload : JSON.stringify(payload);
  return `id: ${seq}\ndata: ${body}\n\n`;
}

/** The exact turn from plan §2.2, used as one fixture for the grammar. */
const GOLDEN_TURN =
  frame(1, { type: "start", messageId: "msg_01J9ZR0C" }) +
  frame(2, { type: CARD_FRAME_TYPE, id: "c1", data: { card: "thinking", text: "Đang tra quy định…" } }) +
  frame(3, { type: "text-start", id: "t1" }) +
  frame(4, { type: "text-delta", id: "t1", delta: "Theo Quy chế nghỉ phép 2026, " }) +
  frame(5, { type: "text-delta", id: "t1", delta: "anh chị có 12 ngày phép năm." }) +
  frame(6, { type: "text-end", id: "t1" }) +
  frame(7, {
    type: CARD_FRAME_TYPE,
    id: "c2",
    data: { card: "citation", doc_id: "kb_7f1", title: "Quy chế nghỉ phép 2026", section: "Điều 4" },
  }) +
  frame(8, {
    type: CARD_FRAME_TYPE,
    id: "c3",
    data: {
      card: "next_steps",
      options: [{ id: "leave_request", label: "Xin nghỉ phép", kind: "chip" }],
    },
  }) +
  frame(9, { type: "finish", finishReason: "stop" }) +
  `data: ${DONE_PAYLOAD}\n\n`;

describe("parseFrames", () => {
  it("parses the golden turn of plan §2.2 in order", () => {
    const parsed = parseFrames(GOLDEN_TURN);
    expect(parsed.done).toBe(true);
    expect(parsed.rest).toBe("");
    expect(parsed.frames.map((f) => f.type)).toEqual([
      "start",
      CARD_FRAME_TYPE,
      "text-start",
      "text-delta",
      "text-delta",
      "text-end",
      CARD_FRAME_TYPE,
      CARD_FRAME_TYPE,
      "finish",
    ]);
    const text = parsed.frames
      .map(textDeltaOf)
      .filter((delta): delta is string => delta !== null)
      .join("");
    expect(text).toBe("Theo Quy chế nghỉ phép 2026, anh chị có 12 ngày phép năm.");
  });

  it("keeps an incomplete frame for the next chunk", () => {
    const whole = frame(1, { type: "text-delta", id: "t1", delta: "xin " });
    const split = Math.floor(whole.length / 2);

    const first = parseFrames(whole.slice(0, split));
    expect(first.frames).toEqual([]);
    expect(first.rest).toBe(whole.slice(0, split));

    const second = parseFrames(first.rest + whole.slice(split));
    expect(second.frames).toHaveLength(1);
    expect(textDeltaOf(second.frames[0] as UiFrame)).toBe("xin ");
  });

  it("accepts CRLF line endings and multi-line data", () => {
    const crlf = "id: 1\r\ndata: {\"type\":\"text-delta\",\"id\":\"t1\",\r\ndata: \"delta\":\"a\"}\r\n\r\n";
    const parsed = parseFrames(crlf);
    expect(parsed.frames).toHaveLength(1);
    expect(textDeltaOf(parsed.frames[0] as UiFrame)).toBe("a");
  });

  it("ignores comments and keep-alives without losing the next frame", () => {
    const buffer = ": keep-alive\n\n" + frame(2, { type: "finish" });
    const parsed = parseFrames(buffer);
    expect(parsed.frames.map((f) => f.type)).toEqual(["finish"]);
  });

  it("stops at [DONE] and does not parse past it", () => {
    const buffer = `data: ${DONE_PAYLOAD}\n\n` + frame(2, { type: "finish" });
    const parsed = parseFrames(buffer);
    expect(parsed.done).toBe(true);
    expect(parsed.frames).toEqual([]);
  });

  it("drops a frame that is not JSON or has no type, keeping the rest", () => {
    const buffer =
      "data: not-json\n\n" +
      frame(2, { noType: true }) +
      frame(3, { type: "finish", finishReason: "stop" });
    const parsed = parseFrames(buffer);
    expect(parsed.frames.map((f) => f.type)).toEqual(["finish"]);
  });
});

describe("frame accessors", () => {
  it("reads a text delta only from a text-delta frame", () => {
    expect(textDeltaOf({ type: "text-delta", delta: "a" })).toBe("a");
    expect(textDeltaOf({ type: "text-delta" })).toBeNull();
    expect(textDeltaOf({ type: "finish" })).toBeNull();
  });

  it("reads a card payload only from a card frame", () => {
    const card = { card: "thinking", text: "…" };
    expect(cardOf({ type: CARD_FRAME_TYPE, data: card })).toEqual(card);
    expect(cardOf({ type: "data-other", data: card })).toBeNull();
    expect(cardOf({ type: CARD_FRAME_TYPE })).toBeNull();
  });

  it("surfaces an error frame rather than swallowing it", () => {
    expect(errorOf({ type: "error", errorText: "guard chặn" })).toBe("guard chặn");
    // An error frame with no text is still an error, not silence.
    expect(errorOf({ type: "error" })).toBe("unknown");
    expect(errorOf({ type: "finish" })).toBeNull();
  });
});

describe("chatRequest", () => {
  it("always sends surface=cowork and leaves turn_id to the server", () => {
    const request = chatRequest("conv_8f21ac9b", { kind: "text", text: "xin chào" });
    expect(request).toEqual({
      surface: SURFACE,
      conversation_id: "conv_8f21ac9b",
      turn_id: null,
      message: { kind: "text", text: "xin chào" },
    });
    expect(SURFACE).toBe("cowork");
  });

  it("carries each of the four message kinds unchanged", () => {
    const conversation = "conv_1";
    expect(chatRequest(conversation, { kind: "chip", of_turn: "turn_a", chip_id: "leave_request" }).message)
      .toEqual({ kind: "chip", of_turn: "turn_a", chip_id: "leave_request" });
    expect(
      chatRequest(conversation, {
        kind: "form",
        of_turn: "turn_a",
        form_id: "leave_request",
        values: { start_date: "2026-10-20", days: 1, reason: "việc gia đình" },
      }).message,
    ).toEqual({
      kind: "form",
      of_turn: "turn_a",
      form_id: "leave_request",
      values: { start_date: "2026-10-20", days: 1, reason: "việc gia đình" },
    });
    expect(
      chatRequest(conversation, {
        kind: "confirm",
        of_turn: "turn_a",
        plan_hash: "sha256:7b9c",
        decision: "approve",
      }).message,
    ).toEqual({
      kind: "confirm",
      of_turn: "turn_a",
      plan_hash: "sha256:7b9c",
      decision: "approve",
    });
  });
});

describe("ids", () => {
  it("generates conversation ids that fit the 64-ASCII limit and differ", () => {
    const a = newConversationId();
    const b = newConversationId();
    expect(a).not.toBe(b);
    expect(a).toMatch(/^conv_[0-9a-f]{12}$/);
    expect(a.length).toBeLessThanOrEqual(64);
  });

  it("derives a stable idempotency key so a double click consumes one confirmation", () => {
    const first = idempotencyKey("conv_1", "sha256:7b9c");
    const second = idempotencyKey("conv_1", "sha256:7b9c");
    expect(first).toBe(second);
    expect(idempotencyKey("conv_1", "sha256:other")).not.toBe(first);
  });

  it("keeps the key inside the header charset and length the host accepts", () => {
    const key = idempotencyKey("conv_1 bad\n", "sha256:7b9c\r\nX-Injected: 1");
    expect(key).toMatch(/^[A-Za-z0-9._:-]+$/);
    expect(key.length).toBeLessThanOrEqual(128);
    expect(idempotencyKey("c".repeat(200), "sha256:7b9c").length).toBe(128);
  });
});
