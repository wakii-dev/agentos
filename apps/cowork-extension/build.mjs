// Bundles the MV3 service worker and assembles a loadable unpacked extension in
// `dist/`.
//
// esbuild rather than Vite: two small entry points — the service worker and the
// toolbar popup's script (#2658), one static HTML page copied as is, no dev
// server — and MV3 wants each as a single ES module file, which `esbuild` does
// in one call per entry, with no config to keep in sync.
//
// MV3 forbids remote code, so everything is bundled; nothing is fetched at run
// time.
import { spawnSync } from "node:child_process";
import { cp, mkdir, rm, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import { build } from "esbuild";

const root = fileURLToPath(new URL(".", import.meta.url));
const out = `${root}dist`;

await rm(out, { recursive: true, force: true });
await mkdir(out, { recursive: true });

await build({
  entryPoints: { sw: `${root}src/sw.ts`, popup: `${root}src/popup.ts` },
  outdir: out,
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
await cp(`${root}src/popup.html`, `${out}/popup.html`);

// Which source this dist was built from — the manifest `version` does not move
// per commit, so a stale dist is otherwise invisible (TD-1161). `--build-id <id>`
// wins (the Windows lane builds from a pushed tree without `.git` and passes the
// Mac's HEAD sha); else the git short sha; else "unknown", which no lane accepts.
const flag = process.argv.indexOf("--build-id");
let buildId = flag > 0 ? (process.argv[flag + 1] ?? "") : "";
if (!buildId) {
  const git = spawnSync("git", ["rev-parse", "--short=12", "HEAD"], { cwd: root, encoding: "utf8" });
  buildId = git.status === 0 ? git.stdout.trim() : "unknown";
}
if (!/^[0-9a-zA-Z._-]{1,64}$/.test(buildId)) {
  throw new Error(`--build-id '${buildId}' must be 1-64 of [0-9a-zA-Z._-]`);
}
await writeFile(`${out}/build-id.txt`, `${buildId}\n`);

console.log(`built dist/ (build-id ${buildId}) — load unpacked from apps/cowork-extension/dist`);
