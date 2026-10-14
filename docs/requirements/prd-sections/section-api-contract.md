# API Contract — AI-Native Workflow Creation

All endpoints: `Authorization: Bearer <token>`, response: `{ok: bool, data: ..., error?: string}`

## 1. POST /api/v1/teams/from-requirement

Upload requirement doc → AI analysis.

**Request**: `multipart/form-data`
- `file`: .docx | .pdf (max 10MB)
- `description`: string (optional, natural language context)
- `tenant_id`: string

**Response**:
```json
{
  "ok": true,
  "data": {
    "session_id": "uuid",
    "analysis": {
      "domain_detected": "finance | hr | ops | supply_chain | customer_service | unknown",
      "confidence": 0.85,
      "data_sources": [
        {"name": "Report FRT", "type": "api | file | database", "access_method": "report.frt.vn/fafFundReport"}
      ],
      "business_rules": [
        {"id": "r1", "condition": "transaction.type == 'e-wallet'", "action": "include", "priority": 1}
      ],
      "decision_points": [
        {"id": "d1", "condition": "discrepancy > threshold", "branches": ["escalate", "auto_approve"]}
      ],
      "human_gates": [
        {"role": "accounting_lead", "trigger": "report_ready", "required_action": "review_and_approve"}
      ],
      "summary": "Reconciliation of e-wallet transactions between Report FRT and Bravo ledger"
    }
  }
}
```

## 2. POST /api/v1/teams/{session_id}/propose

Generate AI team proposal from analysis.

**Request**: `{}`  (uses session analysis)

**Response**:
```json
{
  "ok": true,
  "data": {
    "agents": [
      {
        "id": "agent_1",
        "name": "An Fetch Report",
        "archetype": "fetch",
        "mission": "Retrieve fund report from Report FRT",
        "config_draft": {"url": "report.frt.vn/fafFundReport", "method": "GET"},
        "is_new_type": false
      }
    ],
    "new_types_needed": [
      {"proposed_id": "ewallet_reconcile", "reason": "No existing type handles e-wallet specific matching logic"}
    ],
    "orchestration": {
      "nodes": ["agent_1", "agent_2", "..."],
      "edges": [{"source": "agent_1", "target": "agent_3"}, {"source": "agent_2", "target": "agent_3"}]
    }
  }
}
```

## 3. POST /api/v1/teams/{session_id}/directive

Apply natural language directive to modify team/workflow.

**Request**:
```json
{
  "directive": "Move approval before reporting step",
  "scope": "team | agent | orchestration",
  "agent_id": "agent_3 (optional, when scope=agent)"
}
```

**Response**:
```json
{
  "ok": true,
  "data": {
    "directive_id": "uuid",
    "interpretation": "Reorder: move agent_6 (Approval) before agent_5 (Report)",
    "changes": [
      {"type": "edge_remove", "before": {"source": "agent_5", "target": "agent_6"}, "after": null},
      {"type": "edge_add", "before": null, "after": {"source": "agent_4", "target": "agent_6"}},
      {"type": "edge_add", "before": null, "after": {"source": "agent_6", "target": "agent_5"}}
    ],
    "preview_graph": { "nodes": [], "edges": [] },
    "validation_errors": []
  }
}
```

## 4. POST /api/v1/teams/{session_id}/directive/approve

**Request**: `{"directive_id": "uuid"}`
**Response**: `{"ok": true, "data": {"applied": true}}`

## 5. POST /api/v1/teams/{session_id}/directive/undo

**Request**: `{"directive_id": "uuid"}` (optional, defaults to last)
**Response**: `{"ok": true, "data": {"reverted": true, "current_graph": {...}}}`

## 6. POST /api/v1/teams/{session_id}/trial

**Request**: `{"sample_data_mode": "ai_generated | user_uploaded", "file"?: multipart}`

**Response**:
```json
{
  "ok": true,
  "data": {
    "overall_status": "pass | partial | fail",
    "duration_ms": 4500,
    "results": [
      {"agent_name": "An Fetch Report", "status": "pass", "duration_ms": 2300, "output_summary": "Retrieved 150 rows"},
      {"agent_name": "An Reconcile", "status": "warning", "duration_ms": 300, "output_summary": "145 matched, 5 discrepancies"}
    ]
  }
}
```

## 7. POST /api/v1/teams/{session_id}/activate

**Request**:
```json
{
  "schedule": "Mon-Fri 07:00",
  "department_scope": ["accounting_longchau"],
  "notify_on": ["discrepancy_found", "trial_failed"],
  "supervisor": "user_id_123"
}
```

**Response**: `{"ok": true, "data": {"workflow_id": "uuid", "status": "active", "next_run": "2026-05-25T07:00:00Z"}}`

## Error Codes

| Code | Meaning |
|------|---------|
| PARSE_FAILED | Document could not be parsed |
| ANALYSIS_TIMEOUT | LLM analysis exceeded 30s |
| INVALID_DIRECTIVE | Could not interpret directive |
| VALIDATION_ERROR | Graph has structural errors (cycles, missing edges) |
| TYPE_NOT_FOUND | Referenced agent type not in registry |
| BREAKER_OPEN | LLM circuit breaker open, retry later |
