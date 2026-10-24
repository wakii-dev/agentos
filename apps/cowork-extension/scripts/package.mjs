// Packages the extension for distribution (spec cowork-windows, R-3/R-11, §Design 4).
//
// Runs build.mjs (the one build path — `dist/` is its output), then zips two
// variants into `build/package/` (ignored repo-wide by `build/`; NOT inside
// `dist/`, which build.mjs wipes and which developers "Load unpacked"):
//
//   dev.zip    manifest WITH `key`  → fixed ID, same as Load unpacked.
//   store.zip  manifest WITHOUT `key` → for the first Chrome Web Store / Edge
//              Add-ons upload. Whether a store accepts `key` in the manifest is
//              unverified (§Design 4), so the store variant drops it.
//
// Keeping our own ID on the first store upload by shipping the private key as
// `key.pem` at the zip root is UNVERIFIED (§Design 4). It is pipeline-only: when
// COWORK_EXTENSION_STORE_KEY_PEM_FILE points to the key (fetched from Vault into
// a temp dir by the pipeline), it is copied into this script's temp staging dir
// only, zipped, and the staging dir is removed. The resulting store.zip then
// contains the private key: it is written 0600 and must be deleted after upload.
// Without that variable store.zip carries no key at all.
//
// Zipping shells out to the system `zip` (macOS/Linux ship it; no zip library
// is a declared dependency here). Missing `zip` fails loud.
import { spawnSync } from "node:child_process";
import { chmod, cp, mkdir, mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const dist = join(root, "dist");
const outDir = join(root, "build", "package");
const storeKeyPemFile = process.env.COWORK_EXTENSION_STORE_KEY_PEM_FILE ?? "";

function run(cmd, args, cwd) {
  const result = spawnSync(cmd, args, { cwd, stdio: "inherit" });
  if (result.error) {
    throw new Error(`${cmd} could not start (${result.error.message}) — is it installed and on PATH?`);
  }
  if (result.status !== 0) {
    throw new Error(`${cmd} ${args.join(" ")} exited with ${result.status}`);
  }
}

async function zipDir(srcDir, zipPath) {
  await rm(zipPath, { force: true });
  // -X: no extra file attributes (uid/gid, macOS metadata) — reproducible-ish.
  run("zip", ["-r", "-X", "-q", zipPath, "."], srcDir);
}

run(process.execPath, [join(root, "build.mjs")], root);

const manifest = JSON.parse(await readFile(join(dist, "manifest.json"), "utf8"));
if (typeof manifest.key !== "string" || manifest.key.length === 0) {
  throw new Error("dist/manifest.json has no `key` — the fixed extension ID (R-3) would be lost");
}

await mkdir(outDir, { recursive: true });
// Drop both outputs first so a failed run never leaves a stale zip (possibly an
// earlier store.zip with key.pem) looking like this run's result.
await rm(join(outDir, "dev.zip"), { force: true });
await rm(join(outDir, "store.zip"), { force: true });
const staging = await mkdtemp(join(tmpdir(), "cowork-extension-package-"));
try {
  const devDir = join(staging, "dev");
  await cp(dist, devDir, { recursive: true });
  await zipDir(devDir, join(outDir, "dev.zip"));

  const storeDir = join(staging, "store");
  await cp(dist, storeDir, { recursive: true });
  const storeManifest = { ...manifest };
  delete storeManifest.key;
  await writeFile(join(storeDir, "manifest.json"), `${JSON.stringify(storeManifest, null, 2)}\n`);
  if (storeKeyPemFile !== "") {
    const info = await stat(storeKeyPemFile); // throws if the pipeline path is wrong
    if (!info.isFile()) {
      throw new Error("COWORK_EXTENSION_STORE_KEY_PEM_FILE is not a regular file");
    }
    await cp(storeKeyPemFile, join(storeDir, "key.pem"));
    await chmod(join(storeDir, "key.pem"), 0o600);
  }
  const storeZip = join(outDir, "store.zip");
  await zipDir(storeDir, storeZip);
  if (storeKeyPemFile !== "") {
    await chmod(storeZip, 0o600);
    console.log("store.zip CONTAINS key.pem (private key) — upload it, then delete it");
  }
} finally {
  await rm(staging, { recursive: true, force: true });
}

console.log(`packaged ${join(outDir, "dev.zip")} (with key) and ${join(outDir, "store.zip")} (without key)`);
