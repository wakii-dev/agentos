#!/usr/bin/env node
/**
 * gen-ts-schemas.mjs — JSON Schema bundle -> TypeScript types.
 *
 * Used for the contracts that are NOT HTTP shapes (the device frames, the
 * policy pack, the skill spec, the BFF relay frame); the HTTP surface is
 * generated straight from the OpenAPI document by openapi-typescript.
 *
 * `unreachableDefinitions` is on deliberately: a type such as EdgeJobKind is
 * referenced from Rust and Python but may not be reachable from the TypeScript
 * root, and a contract type that silently fails to appear in one language is
 * the drift this directory exists to prevent.
 */
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { compile } from "json-schema-to-typescript";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const BUNDLE = join(REPO_ROOT, "tmp", "contracts", "agentos-contracts.bundle.json");
const OUT = join(REPO_ROOT, "contracts", "generated", "ts", "schemas.ts");

const bundle = JSON.parse(readFileSync(BUNDLE, "utf8"));

const ts = await compile(bundle, "AgentosContracts", {
  bannerComment: "", // gen.sh prepends the same banner to all three languages
  declareExternallyReferenced: true,
  unreachableDefinitions: true,
  enableConstEnums: false,
  strictIndexSignatures: false,
  additionalProperties: false,
  format: true,
});

mkdirSync(dirname(OUT), { recursive: true });
writeFileSync(OUT, ts.endsWith("\n") ? ts : `${ts}\n`, "utf8");
console.log("[contracts/gen] ts  <- schemas  -> contracts/generated/ts/schemas.ts");
