/**
 * The teach conversation's frame grammar — the webview's one parser.
 *
 * The host relays the stream's raw bytes because it holds the bearer; the
 * grammar stays here, exactly as it does for the chat surface, so there is one
 * place that knows what `delta` / `ask_user` / `done` / `error` mean
 * (`services/api/routes_teams_chat.py`).
 *
 * Pure on purpose: the panel renders, this module decides.
 */

/** One line of the conversation as the panel shows it. */
export type TeachLine = { readonly who: "me" | "tim"; readonly text: string };

/** One parsed SSE frame: the event name and the human-readable text in it. */
export type TeachFrame = { readonly kind: string; readonly text: string };

/**
 * Reads one SSE frame.
 *
 * Returns `null` for a frame with no data (a comment or a keep-alive), so the
 * caller never renders an empty bubble. A frame whose data is not JSON is
 * treated as plain text — that is what a `delta` is.
 */
export function readTeachFrame(raw: string): TeachFrame | null {
  const lines = raw.split("\n");
  const kind = lines.find((line) => line.startsWith("event:"))?.slice(6).trim() ?? "message";
  const data = lines
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trim())
    .join("\n");
  return teachFrameOf(kind, data);
}

/**
 * The same reading for an event already split off the stream (`sseEvents.ts`):
 * `kind` = the `event:` name, `data` = the joined data text.
 */
export function teachFrameOf(kind: string, data: string): TeachFrame | null {
  if (!data) {
    return null;
  }
  try {
    const parsed = JSON.parse(data) as Record<string, unknown>;
    const text = ["text", "message", "question", "detail"]
      .map((key) => parsed[key])
      .find((value): value is string => typeof value === "string" && value.length > 0);
    return { kind, text: text ?? "" };
  } catch {
    return { kind, text: data };
  }
}

/** Frames a person is meant to read. The rest move the draft server-side. */
const VISIBLE = new Set(["delta", "ask_user", "message"]);

/**
 * Folds one frame into the conversation.
 *
 * A `delta` continues the last answer rather than starting a new bubble — the
 * stream sends an answer in pieces, and a bubble per piece is unreadable.
 */
export function appendFrame(lines: readonly TeachLine[], frame: TeachFrame): TeachLine[] {
  if (!frame.text || !VISIBLE.has(frame.kind)) {
    return [...lines];
  }
  const last = lines[lines.length - 1];
  if (frame.kind === "delta" && last?.who === "tim") {
    return [...lines.slice(0, -1), { who: "tim", text: last.text + frame.text }];
  }
  return [...lines, { who: "tim", text: frame.text }];
}
