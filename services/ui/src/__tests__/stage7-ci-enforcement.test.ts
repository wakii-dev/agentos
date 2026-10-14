/**
 * Stage 7 D4.2 — ESLint legacy-CSS-class ban regression guard.
 *
 * Proves the `services/ui/eslint.config.js` `no-restricted-syntax` rule still
 * contains the Stage 7 selector matching all 12 banned legacy classes. If the
 * rule is removed or weakened, this test fails so the convention can't silently
 * drift.
 *
 * NOTE: the constants below intentionally mirror the banlist — the very rule
 * we're testing flags the same string literals here. Disable the rule
 * file-wide so the regression guard can store the canonical list.
 */
/* eslint-disable no-restricted-syntax */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ESLINT_CFG = resolve(__dirname, '../../eslint.config.js');
// Group G (2026-06-09) consolidated to ONE active hook at .githooks/pre-commit
// (git core.hooksPath=.githooks). The old scripts/hooks/pre-commit is now a thin
// shim that execs the canonical hook (the previously-dead duplicate path).
const HOOK_PATH = resolve(__dirname, '../../../../.githooks/pre-commit');
const LEGACY_HOOK_PATH = resolve(__dirname, '../../../../scripts/hooks/pre-commit');
const CI_PATH = resolve(__dirname, '../../../../.gitlab-ci.yml');

const BANNED_CLASSES = [
  'page-container',
  'text-heading-lg',
  'text-heading-md',
  'input-field',
  'wizard-header',
  'step-list',
  'gap-md',
  'gap-lg',
  'mb-md',
  'mb-lg',
  'p-md',
  'p-lg',
];

describe('Stage 7 D4.2 — ESLint legacy CSS class ban', () => {
  const cfg = readFileSync(ESLINT_CFG, 'utf8');

  // Slice from the Stage 7 marker to the end-of-rule bracket so we don't
  // accidentally match the same class name in unrelated config sections.
  const stage7Block = (() => {
    const start = cfg.indexOf('Stage 7 D4.2');
    expect(start, 'Stage 7 D4.2 marker missing in eslint.config.js').toBeGreaterThan(-1);
    // ~600 chars covers both Literal + TemplateElement entries.
    return cfg.slice(start, start + 1200);
  })();

  it('contains the Stage 7 D4.2 marker comment', () => {
    expect(cfg).toContain('Stage 7 D4.2 — legacy CSS classes banned');
  });

  it('declares a Literal selector entry', () => {
    expect(stage7Block).toContain('Literal[value=');
  });

  it('declares a TemplateElement selector entry (template literals)', () => {
    expect(stage7Block).toContain('TemplateElement[value.raw=');
  });

  it.each(BANNED_CLASSES)('Stage 7 D4.2 banlist includes %s', (cls) => {
    expect(stage7Block).toContain(cls);
  });

  it('error message points reviewers at design-system.md §12', () => {
    expect(stage7Block).toContain('design-system.md §12');
  });
});

describe('pre-commit gate integrity (Group G — local guardrail consolidation)', () => {
  const hook = readFileSync(HOOK_PATH, 'utf8');

  it('always runs the staged secret/PII scan', () => {
    expect(hook).toContain('scripts/secret-scan.sh');
  });

  it('lints staged UI source files with eslint, diff-scoped + errors-only', () => {
    expect(hook).toContain('eslint');
    expect(hook).toContain('--quiet');
  });

  it('runs code-health guardrails on staged python (--staged, diff-scoped)', () => {
    expect(hook).toContain('lint-guardrails.sh --staged');
  });

  it('scopes UI detection to services/ui/{src,public}/', () => {
    expect(hook).toMatch(/services\/ui\/\(src\|public\)\//);
  });

  it('still runs prototype drift check when prototypes are staged', () => {
    expect(hook).toContain('node scripts/check-proto-drift.mjs');
  });

  it('legacy scripts/hooks/pre-commit delegates to the canonical .githooks hook (no dead duplicate)', () => {
    const legacy = readFileSync(LEGACY_HOOK_PATH, 'utf8');
    expect(legacy).toContain('.githooks/pre-commit');
  });
});

describe('Stage 7 D4.1 + D4.3 — GitLab CI enforcement', () => {
  const ci = readFileSync(CI_PATH, 'utf8');

  it('fe-checks job runs npm run check:fe in test stage', () => {
    expect(ci).toMatch(/fe-checks:[\s\S]*?stage: test[\s\S]*?npm run check:fe/);
  });

  it('fe-checks runs on MR pipelines and default branch', () => {
    // Pulled out separately so a future maintainer doesn't accidentally
    // restrict it to changes-only and lose default-branch enforcement.
    expect(ci).toMatch(
      /fe-checks:[\s\S]*?CI_PIPELINE_SOURCE == "merge_request_event"[\s\S]*?CI_COMMIT_BRANCH == \$CI_DEFAULT_BRANCH/,
    );
  });

  it('e2e-visual-regression job exists in e2e stage', () => {
    expect(ci).toMatch(/e2e-visual-regression:\s*\n\s*stage: e2e/);
  });

  it('visual-regression job posts MR comment via post-visual-diff-comment.mjs', () => {
    expect(ci).toContain('post-visual-diff-comment.mjs');
  });

  it('visual-regression job uploads diff + html-report artefacts', () => {
    expect(ci).toContain('services/ui/test-results/');
    expect(ci).toContain('services/ui/playwright-report/');
  });

  it('visual-regression triggers only on MR with UI source changes', () => {
    expect(ci).toMatch(
      /e2e-visual-regression:[\s\S]*?CI_PIPELINE_SOURCE == "merge_request_event"[\s\S]*?services\/ui\/src\/\*\*\/\*/,
    );
  });

  it('visual-regression is informational (allow_failure: true) — never blocks merge by itself', () => {
    expect(ci).toMatch(/e2e-visual-regression:[\s\S]*?allow_failure: true/);
  });
});
