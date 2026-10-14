#!/usr/bin/env python3
"""Generate EU AI Act Technical Documentation (Annex IV format).

Usage:
    python scripts/generate-tech-doc.py --workflow_id finance.tax_reconciliation.v2
    python scripts/generate-tech-doc.py --all
"""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib

_TEMPLATES_DIR = pathlib.Path("templates")
_OUTPUT_DIR = pathlib.Path("docs/eu_ai_act/tech-docs")
_RISK_REGISTER = pathlib.Path("docs/governance/risk-register.md")
_AI_POLICY = pathlib.Path("docs/governance/ai-policy.md")


def _load_template(workflow_id: str) -> dict | None:
    path = _TEMPLATES_DIR / f"{workflow_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _get_all_workflow_ids() -> list[str]:
    return [
        p.stem
        for p in _TEMPLATES_DIR.glob("*.json")
        if not p.stem.startswith("_")
    ]


def generate_tech_doc(workflow_id: str) -> str:
    """Generate Annex IV technical documentation for a workflow."""
    template = _load_template(workflow_id)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    name = template.get("name", workflow_id) if template else workflow_id
    description = template.get("description", "N/A") if template else "N/A"
    domain = template.get("domain", "unknown") if template else "unknown"
    version = template.get("version", "1.0.0") if template else "1.0.0"
    owner = template.get("owner_role", "N/A") if template else "N/A"

    inputs_desc = ""
    if template and "inputs" in template:
        for inp in template["inputs"]:
            inputs_desc += f"  - **{inp.get('name', 'N/A')}** ({inp.get('type', 'N/A')}): {inp.get('description', '')}\n"

    doc = f"""# Technical Documentation — {name}

> **EU AI Act Annex IV Compliance Document**
> **Workflow ID:** {workflow_id}
> **Version:** {version}
> **Generated:** {now}
> **Domain:** {domain}
> **Owner:** {owner}

---

## 1. General Description of the AI System

**Name:** {name}
**Purpose:** {description}
**Domain:** {domain}
**Version:** {version}

### 1.1 Intended Purpose

{description}

### 1.2 Persons Responsible

- **Provider:** FPT Retail / AgentOps Platform
- **Owner Role:** {owner}
- **Contact:** agentops@frt.vn

---

## 2. Design and Development

### 2.1 System Architecture

The AI system operates within the AgentOps platform using a workflow-based architecture:
- **Orchestration:** Temporal-based workflow executor
- **AI Models:** Claude (Anthropic) via LLM service with model routing
- **Data Layer:** PostgreSQL with JSONB for flexible schemas
- **Observability:** OpenTelemetry traces + metrics

### 2.2 Inputs and Outputs

**Inputs:**
{inputs_desc if inputs_desc else "  - See workflow template for full input specification"}

**Outputs:**
- Structured results per workflow step
- Audit trail of all AI decisions
- Artifacts stored in object storage (MinIO)

### 2.3 Training Data and Methodology

- **Foundation Model:** Pre-trained by Anthropic (Claude)
- **Fine-tuning:** `[DEFERRED-HUMAN]` — Domain-specific fine-tuning planned (WS 3.3)
- **Prompt Engineering:** Domain-specific prompts maintained in workflow templates
- **Data Lineage:** All input data sources documented in workflow template metadata

---

## 3. Monitoring, Functioning and Control

### 3.1 Performance Metrics

- Workflow success rate (target: ≥ 99%)
- Step-level latency (P50, P95, P99)
- AI invocation accuracy (evaluated via grounding harness)
- Cost per workflow run

### 3.2 Human Oversight Mechanisms

Per Article 14, the following oversight modes are available:
- **Stop:** Halt workflow execution immediately
- **Override:** Replace AI output with human decision
- **Intervene:** Modify AI operation parameters in real-time
- **Audit:** Post-hoc review of all AI decisions

### 3.3 Logging and Traceability

- All AI invocations logged via OpenTelemetry (agent_observability.py)
- Approval decisions recorded with actor, timestamp, and rationale
- Full audit trail maintained in PostgreSQL (ai_invocations table)

---

## 4. Risk Management

### 4.1 Identified Risks

See `docs/governance/risk-register.md` for the full risk register.
Key risks for this workflow:
- Prompt injection (R001)
- Data tampering (R009)
- Hallucination in multi-step workflows (R011)

### 4.2 Mitigation Measures

- Server-side prompt templates (not user-editable)
- Parameterized queries for all data access
- Grounding evaluation harness for AI outputs
- Human approval gates for high-impact decisions

---

## 5. Change Log

| Date | Version | Change | Author |
|------|---------|--------|--------|
| {now} | {version} | Initial Annex IV documentation generated | AgentOps Platform |

---

## 6. EU Declaration of Conformity

`[DEFERRED-HUMAN]` — Formal EU Declaration of Conformity requires legal review and notified body assessment per Article 47.

---

## 7. Post-Market Monitoring Plan

### 7.1 Monitoring Scope

- Continuous performance monitoring via OpenTelemetry metrics
- Complaint tracking via post-market monitoring system
- Serious incident detection and reporting (Article 73)

### 7.2 Reporting

- Quarterly performance reports to system owner
- Immediate escalation for serious incidents (2/10/15 day deadlines)
- Annual review of risk assessment

### 7.3 Corrective Actions

- Automated alerting on performance degradation
- Human oversight escalation path
- Incident response per `docs/governance/incident-response.md`
"""
    return doc


def save_tech_doc(workflow_id: str) -> pathlib.Path:
    """Generate and save technical documentation."""
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    content = generate_tech_doc(workflow_id)
    path = _OUTPUT_DIR / f"{workflow_id}.md"
    path.write_text(content, encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate EU AI Act Annex IV Technical Documentation")
    parser.add_argument("--workflow_id", type=str, help="Workflow ID to generate docs for")
    parser.add_argument("--all", action="store_true", help="Generate for all workflows")
    args = parser.parse_args()

    if not args.workflow_id and not args.all:
        parser.error("Provide --workflow_id or --all")

    if args.all:
        ids = _get_all_workflow_ids()
    else:
        ids = [args.workflow_id]

    for wid in ids:
        path = save_tech_doc(wid)
        print(f"✅ Generated: {path}")

    print(f"\nTotal: {len(ids)} technical documentation files generated.")


if __name__ == "__main__":
    main()
