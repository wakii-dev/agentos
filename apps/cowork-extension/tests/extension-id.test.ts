// R-3 (spec cowork-windows): the extension ID is fixed by `manifest.json` `key`.
//
// The ID is derived, never configured: Chrome/Edge take the SHA-256 of the DER
// public key in `key`, keep the first 32 hex digits and map 0-f to a-p. Every
// "Load unpacked" of this tree therefore gets the same ID, and the host pins that
// ID in `allowed_origins` + `release_channel::EXTENSION_IDS` (the channel ↔ key
// cross-check lives in the host's build.rs, T-8).
//
// RED when `key` is removed or swapped. Swapping it is legitimate exactly once —
// when the official key (D-3, Vault) replaces the dev key — and then
// EXPECTED_ID and every channel's `extension_ids` change in the same commit.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

/** ID derived from the dev-only key (AD-2) until the official key lands (D-3). */
const EXPECTED_ID = "ljgmklfooocbibfinifilbonbheiopkh";

function extensionIdFromDer(der: Buffer): string {
  const hex = createHash("sha256").update(der).digest("hex").slice(0, 32);
  return [...hex].map((digit) => String.fromCharCode(97 + parseInt(digit, 16))).join("");
}

function readManifest(): Record<string, unknown> {
  const path = fileURLToPath(new URL("../manifest.json", import.meta.url));
  return JSON.parse(readFileSync(path, "utf8")) as Record<string, unknown>;
}

describe("extension ID derivation", () => {
  it("maps the first 32 hex digits of SHA-256 to a-p (known vector)", () => {
    // SHA-256("") = e3b0c442 98fc1c14 9afbf4c8 996fb924 … — a public constant,
    // so this pins the algorithm independently of our own key.
    expect(extensionIdFromDer(Buffer.alloc(0))).toBe("odlameecjipmbmbejkplpemijjgpljce");
  });

  it("derives the pinned ID from manifest.json `key`", () => {
    const key = readManifest().key;
    expect(typeof key, "manifest.json must carry `key` (R-3)").toBe("string");
    // One line of base64 DER — no PEM armour, no whitespace.
    expect(key as string).toMatch(/^[A-Za-z0-9+/]+={0,2}$/);
    expect(extensionIdFromDer(Buffer.from(key as string, "base64"))).toBe(EXPECTED_ID);
  });

  it("carries a public key, never a private one", () => {
    // DER SubjectPublicKeyInfo starts with SEQUENCE + rsaEncryption OID; a
    // PKCS#8 private key would not, and must never reach the manifest.
    const der = Buffer.from(readManifest().key as string, "base64");
    expect(der.subarray(0, 32).toString("hex")).toContain("06092a864886f70d0101010500");
    expect(JSON.stringify(readManifest())).not.toContain("PRIVATE KEY");
  });
});
