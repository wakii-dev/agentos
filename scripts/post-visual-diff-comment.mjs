#!/usr/bin/env node
/**
 * post-visual-diff-comment.mjs — Stage 7 D4.3.
 *
 * Posts (or updates) a Markdown comment on the active GitLab Merge Request
 * summarising the visual-regression diff results for `services/ui/`.
 *
 * Inputs (all optional except the env block):
 *   --diff-dir <path>   Directory containing Playwright diff artefacts
 *                       (default: services/ui/test-results/).
 *   --report-url <url>  Public URL of the Playwright HTML report
 *                       (default: $CI_JOB_URL/artifacts/file/services/ui/playwright-report/index.html).
 *   --status <pass|fail>  Override status detection.
 *
 * Required env (set automatically by GitLab CI):
 *   CI_API_V4_URL          https://gitlab.example.com/api/v4
 *   CI_PROJECT_ID          numeric project ID
 *   CI_MERGE_REQUEST_IID   MR number (job is no-op if absent — branch pipeline)
 *   GITLAB_TOKEN           Personal/Project access token (`api` scope) —
 *                          configure as masked CI variable.
 *
 * Behaviour:
 *   • If no GITLAB_TOKEN or no CI_MERGE_REQUEST_IID → log + exit 0 (silent skip).
 *   • Idempotent: looks for an existing comment whose body starts with the
 *     marker `<!-- visual-regression-bot -->` and PUTs an update; otherwise POSTs.
 *   • Reads `<diffDir>` recursively for `*-diff.png` files; counts them.
 *   • Always exits 0 — this job exists to inform reviewers, never to gate.
 *     The Playwright job itself is the gate.
 */
import { readdirSync, statSync, existsSync } from 'node:fs';
import { join } from 'node:path';

const args = parseArgs(process.argv.slice(2));
const diffDir = args['diff-dir'] || 'services/ui/test-results';
const statusOverride = args['status']; // 'pass' | 'fail' | undefined

const {
  CI_API_V4_URL,
  CI_PROJECT_ID,
  CI_MERGE_REQUEST_IID,
  CI_JOB_URL = '',
  CI_COMMIT_SHA = '',
  GITLAB_TOKEN,
} = process.env;

if (!CI_MERGE_REQUEST_IID) {
  console.log('[visual-diff-bot] No CI_MERGE_REQUEST_IID — branch pipeline. Skipping.');
  process.exit(0);
}
if (!GITLAB_TOKEN) {
  console.log('[visual-diff-bot] GITLAB_TOKEN unset — skipping (configure in CI/CD settings).');
  process.exit(0);
}
if (!CI_API_V4_URL || !CI_PROJECT_ID) {
  console.log('[visual-diff-bot] Missing CI_API_V4_URL or CI_PROJECT_ID — not running in GitLab CI?');
  process.exit(0);
}

const reportUrl =
  args['report-url'] ||
  `${CI_JOB_URL}/artifacts/file/services/ui/playwright-report/index.html`;

// Walk diff dir for *-diff.png files (Playwright convention).
const diffs = collectDiffs(diffDir);
const status = statusOverride || (diffs.length === 0 ? 'pass' : 'fail');

const marker = '<!-- visual-regression-bot -->';
const body = renderBody({ marker, status, diffs, reportUrl, sha: CI_COMMIT_SHA });

console.log(`[visual-diff-bot] status=${status} diffs=${diffs.length}`);

const notesUrl = `${CI_API_V4_URL}/projects/${CI_PROJECT_ID}/merge_requests/${CI_MERGE_REQUEST_IID}/notes`;
const headers = {
  'PRIVATE-TOKEN': GITLAB_TOKEN,
  'Content-Type': 'application/json',
};

const existing = await findExistingComment(notesUrl, headers, marker);
if (existing) {
  console.log(`[visual-diff-bot] Updating note ${existing.id}`);
  const res = await fetch(`${notesUrl}/${existing.id}`, {
    method: 'PUT',
    headers,
    body: JSON.stringify({ body }),
  });
  if (!res.ok) {
    console.error(`[visual-diff-bot] PUT failed: ${res.status} ${res.statusText}`);
    process.exit(0); // never gate
  }
} else {
  console.log('[visual-diff-bot] Posting new note');
  const res = await fetch(notesUrl, {
    method: 'POST',
    headers,
    body: JSON.stringify({ body }),
  });
  if (!res.ok) {
    console.error(`[visual-diff-bot] POST failed: ${res.status} ${res.statusText}`);
    process.exit(0);
  }
}

console.log('[visual-diff-bot] Done.');

// ─────────────────────────────────────────────────────────────────────────────

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith('--')) {
      const key = a.slice(2);
      const next = argv[i + 1];
      if (next && !next.startsWith('--')) {
        out[key] = next;
        i++;
      } else {
        out[key] = true;
      }
    }
  }
  return out;
}

function collectDiffs(root) {
  if (!existsSync(root)) return [];
  const out = [];
  const stack = [root];
  while (stack.length) {
    const dir = stack.pop();
    let entries;
    try {
      entries = readdirSync(dir);
    } catch {
      continue;
    }
    for (const name of entries) {
      const full = join(dir, name);
      let s;
      try {
        s = statSync(full);
      } catch {
        continue;
      }
      if (s.isDirectory()) {
        stack.push(full);
      } else if (/-diff\.png$/.test(name)) {
        out.push(full);
      }
    }
  }
  return out;
}

function renderBody({ marker, status, diffs, reportUrl, sha }) {
  const icon = status === 'pass' ? '✅' : '⚠️';
  const verdict =
    status === 'pass'
      ? 'Visual regression — **no diffs detected** against the design-system baseline.'
      : `Visual regression — **${diffs.length} screen(s) differ** from the baseline.`;
  const list =
    status === 'pass'
      ? ''
      : '\n\n**Diff artefacts** (≤10 listed):\n' +
        diffs
          .slice(0, 10)
          .map((p) => `- \`${p.replace(/^services\/ui\/test-results\//, '')}\``)
          .join('\n');
  const tail =
    status === 'pass'
      ? ''
      : '\n\nIf the change is intentional, rebake the baseline:\n```\nnpx playwright test --project=visual-regression --update-snapshots\n```\nand commit the updated PNGs under `services/ui/e2e/screenshots/baseline-comprehensive/`.';

  return [
    marker,
    `### ${icon} Design-system visual regression`,
    '',
    verdict,
    list,
    tail,
    '',
    `[Open Playwright HTML report →](${reportUrl})`,
    '',
    `<sub>commit \`${sha.slice(0, 8)}\` · auto-posted by Stage 7 D4.3 visual-regression bot</sub>`,
  ]
    .filter(Boolean)
    .join('\n');
}

async function findExistingComment(notesUrl, headers, marker) {
  // Paginate up to 5 pages × 100 notes — newest first.
  for (let page = 1; page <= 5; page++) {
    const res = await fetch(`${notesUrl}?per_page=100&page=${page}&sort=desc&order_by=created_at`, {
      headers,
    });
    if (!res.ok) {
      console.error(`[visual-diff-bot] GET notes failed: ${res.status}`);
      return null;
    }
    const notes = await res.json();
    if (!Array.isArray(notes) || notes.length === 0) return null;
    const hit = notes.find((n) => typeof n.body === 'string' && n.body.startsWith(marker));
    if (hit) return hit;
    if (notes.length < 100) return null;
  }
  return null;
}
