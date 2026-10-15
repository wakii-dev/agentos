#!/usr/bin/env node
/**
 * bundle.mjs — fold contracts/schemas/*.schema.json into ONE self-contained
 * JSON Schema document, and hand that same document to all three code
 * generators.
 *
 * Why a bundle at all. The schema files reference each other on purpose
 * (edge-frame points at edge-job and policy-pack) so that a job and a policy
 * pack have exactly one definition each — B-P1-03 / B-P1-04. But the Rust
 * generator (typify) rejects cross-file $ref outright, and every generator
 * resolves external references a little differently. Feeding one bundled
 * document to all three removes that whole class of divergence: TypeScript,
 * Python and Rust see byte-identical input, so a type that exists on one side
 * exists on the others under the same name.
 *
 * The rewrite is intentionally narrow. Only two $ref forms are accepted
 * besides local ones, and anything else is a hard error rather than a
 * best-effort guess:
 *   "<name>.schema.json"              -> "#/$defs/<RootTitle>"
 *   "<name>.schema.json#/$defs/<Def>" -> "#/$defs/<Def>"
 * Local "#/$defs/<Def>" refs pass through untouched, which works because every
 * $defs key is prefixed with its owning contract (EdgeJobKind, PolicyPackGrant)
 * and therefore unique once hoisted. That uniqueness is not assumed — a
 * collision stops the build.
 *
 * Output is written to a gitignored temp path: it is an intermediate, not a
 * deliverable. The deliverables are the generated clients under
 * contracts/generated/, which ARE committed so a reviewer can see the shape
 * change in the diff.
 */
import { readFileSync, writeFileSync, mkdirSync, readdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const SCHEMA_DIR = join(REPO_ROOT, "contracts", "schemas");
const OUT_PATH = join(REPO_ROOT, "tmp", "contracts", "agentos-contracts.bundle.json");
const BUNDLE_ID = "https://agentos/contracts/agentos-contracts.bundle.json";

function die(message) {
  console.error(`[contracts/bundle] ERROR — ${message}`);
  process.exit(1);
}

/** edge-job.schema.json -> EdgeJob (also the type name every language gets). */
function rootTitleFromFile(file) {
  return file
    .replace(/\.schema\.json$/, "")
    .split("-")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join("");
}

/** edge-job.schema.json -> edge_job (the bundle's property key). */
function propertyKeyFromFile(file) {
  return file.replace(/\.schema\.json$/, "").replace(/-/g, "_");
}

const files = readdirSync(SCHEMA_DIR)
  .filter((f) => f.endsWith(".schema.json"))
  .sort();

if (files.length === 0) die(`no *.schema.json found in ${SCHEMA_DIR}`);

const ajv = new Ajv2020({ strict: false, allErrors: true, validateFormats: true });
addFormats(ajv);

const defs = Object.create(null);
const defOwner = Object.create(null); // $defs key -> file that contributed it
const rootTitleByFile = Object.create(null);

// Pass 1 — load, self-check, collect names. Collisions fail here, before any
// rewrite, so the error names both owners instead of a mangled result.
const loaded = files.map((file) => {
  const raw = readFileSync(join(SCHEMA_DIR, file), "utf8");
  let doc;
  try {
    doc = JSON.parse(raw);
  } catch (err) {
    die(`${file} is not valid JSON: ${err.message}`);
  }
  try {
    ajv.compile(doc);
  } catch (err) {
    // A ref to a sibling file cannot resolve in isolation; that is expected and
    // is checked again on the assembled bundle. Anything else is a real defect.
    if (!/can't resolve reference|resolve reference/i.test(String(err.message))) {
      die(`${file} is not a usable JSON Schema: ${err.message}`);
    }
  }
  const title = doc.title;
  if (typeof title !== "string" || title.length === 0) {
    die(`${file} has no "title" — the title becomes the generated type name in all three languages, so it is required.`);
  }
  const expected = rootTitleFromFile(file);
  if (title !== expected) {
    die(`${file} declares title "${title}" but its filename implies "${expected}". Keep them aligned, otherwise the generated type name stops matching the contract file a reader is told to open.`);
  }
  rootTitleByFile[file] = title;
  return { file, doc };
});

for (const { file, doc } of loaded) {
  const title = rootTitleByFile[file];
  if (title in defOwner) {
    die(`root type "${title}" is declared by both ${defOwner[title]} and ${file}`);
  }
  defOwner[title] = file;
  for (const key of Object.keys(doc.$defs ?? {})) {
    if (key in defOwner) {
      die(`$defs key "${key}" is declared by both ${defOwner[key]} and ${file} — prefix it with its owning contract so names stay unique once bundled.`);
    }
    defOwner[key] = file;
  }
}

/** Rewrite one $ref string into the bundle's flat #/$defs namespace. */
function rewriteRef(ref, file) {
  if (ref.startsWith("#/$defs/")) {
    const key = ref.slice("#/$defs/".length);
    if (!(key in defOwner)) die(`${file} references "${ref}" but no schema defines "${key}"`);
    return ref;
  }
  const m = /^([a-z0-9-]+\.schema\.json)(#\/\$defs\/([A-Za-z0-9_]+))?$/.exec(ref);
  if (!m) {
    die(`${file} uses an unsupported $ref "${ref}". Allowed: "#/$defs/<Def>", "<name>.schema.json", "<name>.schema.json#/$defs/<Def>".`);
  }
  const [, target, , defName] = m;
  if (!(target in rootTitleByFile)) {
    die(`${file} references "${ref}" but ${target} is not in ${SCHEMA_DIR}`);
  }
  const key = defName ?? rootTitleByFile[target];
  if (!(key in defOwner)) die(`${file} references "${ref}" but no schema defines "${key}"`);
  return `#/$defs/${key}`;
}

/** Deep copy with $ref rewriting and bundle-illegal keywords stripped. */
function transform(node, file, atRoot = false) {
  if (Array.isArray(node)) return node.map((item) => transform(item, file));
  if (node === null || typeof node !== "object") return node;

  const out = {};
  for (const key of Object.keys(node)) {
    // $schema and $id belong to a standalone document. Keeping a nested $id
    // would make the bundle a multi-resource document and change how each
    // generator resolves refs — exactly the inconsistency we are removing.
    if (atRoot && (key === "$schema" || key === "$id")) continue;
    if (key === "$defs" && atRoot) continue; // hoisted to the bundle root instead
    if (key === "$ref" && typeof node[key] === "string") {
      out[key] = rewriteRef(node[key], file);
      continue;
    }
    out[key] = transform(node[key], file);
  }
  return out;
}

for (const { file, doc } of loaded) {
  defs[rootTitleByFile[file]] = transform(doc, file, true);
  for (const [key, sub] of Object.entries(doc.$defs ?? {})) {
    defs[key] = transform(sub, file);
  }
}

// Stable ordering: the bundle is an input to three generators, so its byte
// order decides whether their output is reproducible.
const orderedDefs = Object.create(null);
for (const key of Object.keys(defs).sort()) orderedDefs[key] = defs[key];

const properties = Object.create(null);
for (const file of files) {
  properties[propertyKeyFromFile(file)] = { $ref: `#/$defs/${rootTitleByFile[file]}` };
}

const bundle = {
  $schema: "https://json-schema.org/draft/2020-12/schema",
  $id: BUNDLE_ID,
  title: "AgentosContracts",
  description:
    "Generated index of the AgentOS contract set — one entry per file in contracts/schemas/. " +
    "Do not edit: it is rebuilt by scripts/contracts/bundle.mjs on every generation run. " +
    "Its only job is to give the TypeScript, Python and Rust generators one identical, " +
    "self-contained input so the three languages cannot drift apart at a boundary.",
  type: "object",
  additionalProperties: false,
  properties,
  $defs: orderedDefs,
};

// Final gate: the assembled document must compile, which proves every rewritten
// reference resolves. A dangling ref here would otherwise surface as a silently
// missing type in one language only.
try {
  ajv.compile(bundle);
} catch (err) {
  die(`assembled bundle is not a valid JSON Schema: ${err.message}`);
}

mkdirSync(dirname(OUT_PATH), { recursive: true });
writeFileSync(OUT_PATH, `${JSON.stringify(bundle, null, 2)}\n`, "utf8");

console.log(
  `[contracts/bundle] ${files.length} schema file(s) -> ${Object.keys(orderedDefs).length} type(s) -> tmp/contracts/agentos-contracts.bundle.json`,
);
