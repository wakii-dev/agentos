# CASAN Assessment CLI

Command-line tool for scoring a codebase against the 8 CASAN maturity axes.

## Features
- 8-axis scoring (Architecture, Data, Agent & Tool, Orchestration, Governance, Roles, Process, Outcomes)
- Artifact-based indicators (checks file existence, content patterns, directory structure)
- Configurable rubric (YAML-based, extensible)
- JSON and human-readable output
- CI/CD integration (exit code 0 = pass, 1 = fail)

## Usage

```bash
# Basic assessment
casan-assess --target=4.0 --floor=3.5

# JSON output for CI
casan-assess --json-only --target=5.0

# Custom rubric
casan-assess --rubric=my-rubric.yaml --target=4.5
```

## Installation

```bash
pip install agentops-casan-cli
```

## License
Apache 2.0
