/**
 * The teach stream's grammar: what a person sees, and what moves the draft
 * server-side without an echo.
 */
import { describe, expect, it } from "vitest";

import {
  type TeachLine,
  appendFrame,
  isDraftSignalFrame,
  readTeachFrame,
  teachStartBlocker,
} from "./teach";

const frame = (event: string, data: unknown) =>
  `event: ${event}\ndata: ${typeof data === "string" ? data : JSON.stringify(data)}\n\n`;

describe("readTeachFrame", () => {
  it("reads the event name and the human text out of one frame", () => {
    expect(readTeachFrame(frame("delta", { text: "Em hiểu rồi" }))).toEqual({
      kind: "delta",
      text: "Em hiểu rồi",
    });
    expect(readTeachFrame(frame("ask_user", { question: "Sổ phụ của ngân hàng nào?" }))).toEqual({
      kind: "ask_user",
      text: "Sổ phụ của ngân hàng nào?",
    });
    expect(readTeachFrame(frame("error", { detail: "phiên đã hết" }))).toEqual({
      kind: "error",
      text: "phiên đã hết",
    });
  });

  it("treats a non-JSON payload as plain text — that is what a delta is", () => {
    expect(readTeachFrame(frame("delta", "mỗi sáng 8h"))).toEqual({
      kind: "delta",
      text: "mỗi sáng 8h",
    });
  });

  it("returns nothing for a keep-alive, so no empty bubble is rendered", () => {
    expect(readTeachFrame(": keep-alive\n\n")).toBeNull();
    expect(readTeachFrame("event: done\n\n")).toBeNull();
  });

  it("defaults the event name when the stream omits it", () => {
    expect(readTeachFrame("data: xin chào")).toEqual({ kind: "message", text: "xin chào" });
  });
});

describe("appendFrame", () => {
  const start: TeachLine[] = [{ who: "me", text: "dạy em đối soát" }];

  it("continues the last answer for a delta instead of starting a bubble", () => {
    // RED when the merge is dropped: a streamed answer renders as one bubble
    // per token, which is unreadable.
    let lines = appendFrame(start, { kind: "delta", text: "Em " });
    lines = appendFrame(lines, { kind: "delta", text: "hiểu rồi" });
    expect(lines).toEqual([
      { who: "me", text: "dạy em đối soát" },
      { who: "tim", text: "Em hiểu rồi" },
    ]);
  });

  it("starts a new bubble for a question", () => {
    const lines = appendFrame(
      [...start, { who: "tim", text: "Em hiểu rồi" }],
      { kind: "ask_user", text: "Ngân hàng nào?" },
    );
    expect(lines).toHaveLength(3);
    expect(lines[2]).toEqual({ who: "tim", text: "Ngân hàng nào?" });
  });

  it("shows nothing for frames that only move the draft", () => {
    for (const kind of ["tool_call", "draft_updated", "done"]) {
      expect(appendFrame(start, { kind, text: "{}" })).toEqual(start);
    }
    expect(appendFrame(start, { kind: "delta", text: "" })).toEqual(start);
  });
});

describe("teachStartBlocker", () => {
  const b = (
    hasDescription: boolean,
    hasInputSample: boolean,
    hasOutputSample: boolean,
  ) => teachStartBlocker({ hasDescription, hasInputSample, hasOutputSample });

  it("có mô tả ⇒ hợp lệ bất kể file mẫu (0 / chỉ input / input+output)", () => {
    expect(b(true, false, false)).toBeNull();
    expect(b(true, true, false)).toBeNull();
    expect(b(true, true, true)).toBeNull();
  });

  it("không mô tả nhưng đủ input + output ⇒ hợp lệ", () => {
    expect(b(false, true, true)).toBeNull();
  });

  it("không mô tả, không file ⇒ chặn, nêu cần mô tả hoặc đủ vào+ra", () => {
    expect(b(false, false, false)).toContain("mô tả công việc");
  });

  it("không mô tả, chỉ input (thiếu output) ⇒ chặn, nêu thiếu đầu ra", () => {
    expect(b(false, true, false)).toContain("đầu ra mẫu");
  });

  it("không mô tả, chỉ output (thiếu input) ⇒ chặn, nêu thiếu đầu vào", () => {
    expect(b(false, false, true)).toContain("đầu vào mẫu");
  });
});

describe("isDraftSignalFrame", () => {
  it("true cho draft_updated, false cho delta/ask_user/error", () => {
    expect(isDraftSignalFrame({ kind: "draft_updated", text: "" })).toBe(true);
    expect(isDraftSignalFrame({ kind: "delta", text: "x" })).toBe(false);
    expect(isDraftSignalFrame({ kind: "ask_user", text: "?" })).toBe(false);
    expect(isDraftSignalFrame({ kind: "error", text: "!" })).toBe(false);
  });
});
