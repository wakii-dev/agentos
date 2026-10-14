# CASAN Self-Assessment Tool

## Overview

`scripts/casan-assess.py` evaluates the AgentOps codebase against CASAN's 8 maturity axes. It reads a YAML rubric (`scripts/casan_assess_rubric.yaml`) and checks for the presence of specific artifacts (files, directories, patterns) to produce a score per axis (0-5).

## Usage

```bash
# Default: target 4.0 avg, floor 3.5 per axis
python scripts/casan-assess.py

# Custom thresholds
python scripts/casan-assess.py --target=3.0 --floor=2.5

# JSON output for CI
python scripts/casan-assess.py --json-only

# CI gate (exit 0 if pass, 1 if fail)
python scripts/casan-assess.py --target=4.0 || echo "CASAN gate failed"
```

## 8 Axes

| # | Axis | What it measures |
|---|------|-----------------|
| 1 | Architecture | 5-tier arch, sovereign stack, domain packs |
| 2 | Data | 6 data standards, lineage, quality gates |
| 3 | Agent & Tool | Agent types, delegation levels, registry |
| 4 | Orchestration & Harness | Temporal, eval harness, CI/CD |
| 5 | Governance | Policies, RBAC, audit, approvals |
| 6 | Roles & Skills | Team roles, JDs, playbooks |
| 7 | Process & BMAD | BMAD adoption, planning, AI-first |
| 8 | Outcomes | KPI dashboard, business metrics |

## Scoring

Each axis has 5 indicators. Each satisfied indicator contributes 1 point (max 5 per axis). The tool reports:
- Per-axis score (0-5)
- Average across all 8 axes
- Pass/fail against target and floor thresholds

## Rubric Customization

Edit `scripts/casan_assess_rubric.yaml` to add/modify indicators. Supported check types:
- `path` — file/directory exists
- `glob` — glob pattern matches N+ files
- `grep` — file contains pattern N+ times
- `env` — environment variable referenced in codebase
- `directory_has_children` — directory has N+ subdirectories

## CI Integration

Add to CI pipeline:
```yaml
casan-gate:
  script:
    - python scripts/casan-assess.py --target=4.0 --json-only
  allow_failure: false
```

## Phase Exit Gates

| Phase | Target | Floor |
|-------|--------|-------|
| Phase 1 (Hardening) | 4.0 | 3.5 |
| Phase 2 (Expansion) | 4.3 | 3.8 |
| Phase 3 (Cap5 Foundations) | 4.6 | 4.0 |
| Phase 4 (Native) | 4.8 | 4.5 |
