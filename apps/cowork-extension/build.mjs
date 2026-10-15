// Bundles the MV3 service worker and assembles a loadable unpacked extension in
// `dist/`.
//
// esbuild rather than Vite: the only entry point is a service worker (no HTML, no
// dev server), and MV3 requires a single ES module file — `esbuild` does exactly
// that in one call, with no config to keep in sync.
//
// MV3 forbids remote code, so everything is bundled; nothing is fetched at run
// time.
import { cp, mkdir, rm } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import { build } from "esbuild";

const root = fileURLToPath(new URL(".", import.meta.url));
const out = `${root}dist`;

await rm(out, { recursive: true, force: true });
await mkdir(out, { recursive: true });

await build({
  entryPoints: [`${root}src/sw.ts`],
  outfile: `${out}/sw.js`,
  bundle: true,
  format: "esm",
  target: "chrome136",
  platform: "browser",
  sourcemap: true,
  // `minify: false` on purpose: a reviewer (and an enterprise security team
  // vetting the extension before MDM force-install) reads the shipped bundle.
  minify: false,
  logLevel: "info",
});

await cp(`${root}manifest.json`, `${out}/manifest.json`);

console.log("built dist/ — load unpacked from apps/cowork-extension/dist");
