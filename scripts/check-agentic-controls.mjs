#!/usr/bin/env node
/**
 * CI gate: verify OWASP Agentic Top 10 mapping doc completeness.
 * Exit 0 = pass, Exit 1 = fail.
 */
import { readFileSync, existsSync } from "fs";

const MAPPING_DOC = "docs/security/owasp-agentic-mapping.md";
const REQUIRED_FILES = [
  "services/runtime/ai/redactor.py",
  "services/api/auth.py",
  "services/runtime/workers/policy_engine.py",
  "services/runtime/ai/audit.py",
];
const MIN_H2_SECTIONS = 10;

let failures = 0;

// Check 1: mapping doc exists
if (!existsSync(MAPPING_DOC)) {
  console.log(`❌ Missing: ${MAPPING_DOC}`);
  process.exit(1);
}
console.log(`✅ ${MAPPING_DOC} exists`);

// Check 2: ≥10 H2 sections
const content = readFileSync(MAPPING_DOC, "utf-8");
const h2Count = (content.match(/^## /gm) || []).length;
if (h2Count >= MIN_H2_SECTIONS) {
  console.log(`✅ H2 sections: ${h2Count} (≥${MIN_H2_SECTIONS})`);
} else {
  console.log(`❌ H2 sections: ${h2Count} (need ≥${MIN_H2_SECTIONS})`);
  failures++;
}

// Check 3: OWASP LLM Top 10 Delta subsection
if (content.includes("OWASP LLM Top 10 Delta")) {
  console.log(`✅ 'OWASP LLM Top 10 Delta' section present`);
} else {
  console.log(`❌ Missing 'OWASP LLM Top 10 Delta' section`);
  failures++;
}

// Check 4: key control files exist
for (const f of REQUIRED_FILES) {
  if (existsSync(f)) {
    console.log(`✅ Control file: ${f}`);
  } else {
    console.log(`❌ Missing control file: ${f}`);
    failures++;
  }
}

process.exit(failures > 0 ? 1 : 0);
