import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import {
  ENVELOPE_VERSION,
  EXTENSION_MESSAGE_TYPES,
  EnvelopeError,
  HOST_MESSAGE_TYPES,
  NATIVE_HOST_NAME,
  extensionMessage,
  parseHostMessage,
} from "../src/native";

function readJson(relative: string): Record<string, unknown> {
  const path = fileURLToPath(new URL(relative, import.meta.url));
  return JSON.parse(readFileSync(path, "utf8")) as Record<string, unknown>;
}

describe("native messaging envelope", () => {
  it("accepts a well-formed host frame and leaves the body untouched", () => {
    const frame = {
      v: ENVELOPE_VERSION,
      id: "nm_01J",
      type: "replay.start",
      job_id: "ej_01J",
      steps: [{ seq: 1, action: "navigate" }],
    };
    expect(parseHostMessage(frame)).toBe(frame);
  });

  it("rejects an unknown type instead of ignoring the frame", () => {
    // Red when `HOST_MESSAGE_TYPES.includes(...)` is dropped: a frame the
    // extension does not understand must not reach the handler.
    expect(() => parseHostMessage({ v: 1, id: "nm_1", type: "desktop.click" })).toThrowError(
      /unknown_type: desktop\.click/,
    );
  });

  it("rejects a version it was not built for", () => {
    expect(() => parseHostMessage({ v: 2, id: "nm_1", type: "replay.start" })).toThrowError(
      /version_mismatch/,
    );
  });

  it.each([
    ["a string", "replay.start"],
    ["an array", [{ v: 1, id: "nm_1", type: "replay.start" }]],
    ["null", null],
  ])("rejects %s as a frame", (_label, raw) => {
    expect(() => parseHostMessage(raw)).toThrowError(EnvelopeError);
  });

  it("requires a non-empty id so an ack can be correlated", () => {
    expect(() => parseHostMessage({ v: 1, id: "", type: "replay.start" })).toThrowError(
      /id must be a non-empty string/,
    );
  });

  it("builds an outbound frame with the envelope applied last", () => {
    expect(extensionMessage("replay.done", "nm_7", { status: "success" })).toEqual({
      v: ENVELOPE_VERSION,
      id: "nm_7",
      type: "replay.done",
      status: "success",
    });
  });

  it("refuses a body that would overwrite an envelope member", () => {
    expect(() => extensionMessage("replay.event", "nm_7", { type: "replay.done" })).toThrowError(
      /must not override type/,
    );
  });
});

describe("registered names", () => {
  it("uses the host name the sample host manifest registers", () => {
    const hostManifest = readJson("../native-messaging/vn.frt.raicowork.host.json");
    // Both sides of a boundary, compared in one place: the extension connects by
    // this string and the OS resolves the host by the same string. A typo here
    // is a silent "host not found" at run time.
    expect(hostManifest.name).toBe(NATIVE_HOST_NAME);
    expect(hostManifest.type).toBe("stdio");
    expect(NATIVE_HOST_NAME).toMatch(/^[a-z0-9_]+(\.[a-z0-9_]+)*$/);
  });
});

describe("the two sides of the native channel agree", () => {
  /** The host's `native.rs`, read as text — the other side of the boundary. */
  function hostSource(): string {
    const path = fileURLToPath(new URL("../../cowork/src-tauri/src/native.rs", import.meta.url));
    return readFileSync(path, "utf8");
  }

  /** Pulls a `&["a", "b"]` list out of the Rust source. */
  function rustList(source: string, name: string): string[] {
    const declaration = source.indexOf(`${name}: &[&str] =`);
    expect(declaration, `${name} must exist in native.rs`).toBeGreaterThan(-1);
    // From the `=`, not from the declaration: `&[&str]` has brackets too.
    const open = source.indexOf("[", source.indexOf("=", declaration));
    const close = source.indexOf("]", open);
    return source
      .slice(open + 1, close)
      // A `//` comment between entries is not an entry.
      .replace(/\/\/[^\n]*/g, "")
      .split(",")
      .map((part) => part.trim().replace(/^"|"$/g, ""))
      .filter((part) => part.length > 0);
  }

  const source = hostSource();

  it("sends exactly the frame types the host sends, in the same order", () => {
    // RED when one side adds a frame type alone: the host would emit a frame the
    // extension rejects as `unknown_type`, and the job would wait for an ack
    // that never comes.
    expect([...HOST_MESSAGE_TYPES]).toEqual(rustList(source, "HOST_MESSAGE_TYPES"));
  });

  it("answers with exactly the frame types the host accepts", () => {
    expect([...EXTENSION_MESSAGE_TYPES]).toEqual(rustList(source, "EXTENSION_MESSAGE_TYPES"));
  });

  it("shares the envelope version and the host name with the host", () => {
    expect(source).toContain(`pub const ENVELOPE_VERSION: u64 = ${ENVELOPE_VERSION};`);
    expect(source).toContain(`pub const NATIVE_HOST_NAME: &str = "${NATIVE_HOST_NAME}";`);
  });

  it("refuses to claim a host frame type as its own answer", () => {
    // The host enforces the same rule in reverse (`extension_type:replay.start`).
    for (const hostType of HOST_MESSAGE_TYPES) {
      expect(() =>
        extensionMessage(hostType as unknown as "replay.done", "nm_1", {}),
      ).toThrowError();
    }
  });
});

describe("manifest permissions stay minimal", () => {
  const manifest = readJson("../manifest.json");

  it("asks for exactly the three permissions the design justifies", () => {
    expect(manifest.permissions).toEqual(["debugger", "downloads", "nativeMessaging"]);
  });

  it("holds no host permission by default", () => {
    // SDD ch.4 §4.4: origins are granted per job from the signed policy pack's
    // allowlist, never baked into the installed extension.
    expect(manifest.host_permissions).toEqual([]);
    expect(JSON.stringify(manifest)).not.toContain("<all_urls>");
  });

  it("asks for no wildcard host permission, optional or not", () => {
    // TD-0430. RED when `optional_host_permissions: ["https://*/*"]` comes back:
    // nothing in src/ calls `chrome.permissions.request`, so a blanket optional
    // grant is unused surface — and once requested it would cover every https
    // site instead of the policy pack's per-job allowlist.
    const hosts = [
      ...((manifest.host_permissions as string[] | undefined) ?? []),
      ...((manifest.optional_host_permissions as string[] | undefined) ?? []),
    ];
    for (const pattern of hosts) {
      expect(pattern, `wildcard host permission ${pattern}`).not.toMatch(/^(\*|<all_urls>|[a-z*]+:\/\/\*)/);
    }
    expect(manifest.optional_host_permissions ?? []).toEqual([]);
  });

  it("is MV3 with a module service worker", () => {
    expect(manifest.manifest_version).toBe(3);
    expect(manifest.background).toEqual({ service_worker: "sw.js", type: "module" });
  });
});
