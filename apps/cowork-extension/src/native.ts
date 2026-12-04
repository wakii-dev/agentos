/**
 * The host ⇄ extension boundary (SDD ch.4 §4.3, §4.8 item 2).
 *
 * Contract-first caveat (ADR-0067): the frame bodies are owned by the server's
 * `native-msg.schema.json`, which lands with T-7/T-12. Until then this module
 * validates only the **envelope** (`v`, `id`, `type`) and passes the body
 * through untouched — deliberately, so there is no hand-written second copy of
 * the job shape to drift from the schema. When the schema lands, these types are
 * generated from it and the hand-written envelope here is deleted.
 *
 * Rule from the SDD that this file enforces today: *an unknown member is
 * rejected*. A frame the other side does not understand must fail loudly rather
 * than be half-applied — the extension is the side that can click things.
 */

/**
 * Registered native messaging host. The name is also the OS registry key
 * (Windows) / manifest filename (macOS, Linux), so it matches
 * `native-messaging/vn.frt.raicowork.host.json` and the Tauri bundle identifier
 * `vn.frt.raicowork`. Chrome allows lowercase alphanumerics, `_` and `.` only.
 */
export const NATIVE_HOST_NAME = "vn.frt.raicowork.host";

/** Envelope version. Bumped only when the envelope itself changes. */
export const ENVELOPE_VERSION = 1;

/**
 * Message types the host may send to the extension.
 *
 * Exactly the host's `native::HOST_MESSAGE_TYPES`, same order — the two lists
 * are pinned against each other by
 * `apps/cowork/src-tauri/tests/native_bridge.rs`.
 */
export const HOST_MESSAGE_TYPES = [
  "replay.start",
  "replay.cancel",
  "replay.resume",
  "record.start",
  "record.stop",
  "probe.start",
  "replay.continue",
] as const;

/**
 * Message types the extension may send back (host `EXTENSION_MESSAGE_TYPES`).
 * `replay.chunk` (spec cowork-sheet-row-enrich H12 §2) is appended last. No
 * comment inside the list: `native_bridge.rs` reads it as plain text.
 */
export const EXTENSION_MESSAGE_TYPES = [
  "replay.event",
  "replay.done",
  "record.event",
  "record.done",
  "probe.done",
  "replay.chunk",
] as const;

export type HostMessageType = (typeof HOST_MESSAGE_TYPES)[number];
export type ExtensionMessageType = (typeof EXTENSION_MESSAGE_TYPES)[number];

/** Envelope members every frame carries. */
export type Envelope<T extends string> = {
  readonly v: number;
  readonly id: string;
  readonly type: T;
};

export type HostMessage = Envelope<HostMessageType> & {
  /** Body owned by `native-msg.schema.json`; not interpreted here. */
  readonly [key: string]: unknown;
};

/** Thrown when a frame is not something this version understands. */
export class EnvelopeError extends Error {
  readonly code: "bad_envelope" | "unknown_type" | "version_mismatch";

  constructor(code: EnvelopeError["code"], detail: string) {
    super(`${code}: ${detail}`);
    this.name = "EnvelopeError";
    this.code = code;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * Validates an inbound host frame.
 *
 * Throws instead of returning `null`: a silently dropped frame would leave the
 * host waiting for an ack that never comes, which is the "degrade to something
 * nobody can resolve" failure mode the SDD forbids.
 */
export function parseHostMessage(raw: unknown): HostMessage {
  if (!isRecord(raw)) {
    throw new EnvelopeError("bad_envelope", `expected an object, got ${typeof raw}`);
  }
  if (raw.v !== ENVELOPE_VERSION) {
    throw new EnvelopeError("version_mismatch", `expected v${ENVELOPE_VERSION}, got ${String(raw.v)}`);
  }
  if (typeof raw.id !== "string" || raw.id.length === 0) {
    throw new EnvelopeError("bad_envelope", "id must be a non-empty string");
  }
  if (typeof raw.type !== "string") {
    throw new EnvelopeError("bad_envelope", "type must be a string");
  }
  if (!HOST_MESSAGE_TYPES.includes(raw.type as HostMessageType)) {
    throw new EnvelopeError("unknown_type", raw.type);
  }
  return raw as HostMessage;
}

/** Builds an outbound frame with the envelope filled in. */
export function extensionMessage(
  type: ExtensionMessageType,
  id: string,
  body: Record<string, unknown> = {},
): Envelope<ExtensionMessageType> & Record<string, unknown> {
  // Checked, not trusted, exactly as the host checks its own outbound types
  // (`native.rs::host_frame`): a mistyped type would be sent, rejected by the
  // host as `extension_type:…`, and the job would wait for an answer that has
  // already been thrown away.
  if (!EXTENSION_MESSAGE_TYPES.includes(type)) {
    throw new EnvelopeError("unknown_type", String(type));
  }
  if (id.length === 0) {
    throw new EnvelopeError("bad_envelope", "id must be a non-empty string");
  }
  for (const reserved of ["v", "id", "type"]) {
    if (reserved in body) {
      throw new EnvelopeError("bad_envelope", `body must not override ${reserved}`);
    }
  }
  return { ...body, v: ENVELOPE_VERSION, id, type };
}
