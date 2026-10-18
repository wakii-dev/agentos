// Builds the test-only harness extension for the real-browser E2E (E2E 2).
//
// Separate from `build.mjs` on purpose: the shipped `dist/` must contain exactly
// the production service worker and nothing a test added. This writes a second,
// clearly-named unpacked extension that bundles the SAME `src/` modules behind a
// different entry point (`harness-sw.ts`), so the code under test is the code
// that ships.
import { mkdir, rm, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import { build } from "esbuild";

const here = fileURLToPath(new URL(".", import.meta.url));
const out = `${here}dist-harness`;

await rm(out, { recursive: true, force: true });
await mkdir(out, { recursive: true });

await build({
  entryPoints: [`${here}harness-sw.ts`],
  outfile: `${out}/sw.js`,
  bundle: true,
  format: "esm",
  target: "chrome136",
  platform: "browser",
  sourcemap: true,
  minify: false,
  logLevel: "info",
});

// Same permissions as the real manifest — `debugger` is what replay needs, and
// `downloads` is how a finished download is observed. `host_permissions` is
// widened to the local test server only; the shipped extension asks for
// `https://*/*` optionally, which a test server on http would not match.
await writeFile(
  `${out}/manifest.json`,
  `${JSON.stringify({
    manifest_version: 3,
    name: "RAI Cowork (E2E harness)",
    version: "0.0.0",
    description:
      "Test-only build: the production replay module behind a harness entry point.",
    minimum_chrome_version: "136",
    background: { service_worker: "sw.js", type: "module" },
    permissions: ["debugger", "downloads"],
    host_permissions: ["http://127.0.0.1/*", "http://localhost/*"],
  }, null, 2)}\n`,
);

console.log(`built ${out} — load unpacked for the E2E harness`);
