import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import {
  ENVELOPE_VERSION,
  EnvelopeError,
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

  it("is MV3 with a module service worker", () => {
    expect(manifest.manifest_version).toBe(3);
    expect(manifest.background).toEqual({ service_worker: "sw.js", type: "module" });
  });
});
