/*
 * GENERATED FILE — DO NOT EDIT.
 *
 * Source of truth: contracts/openapi/*.yaml + contracts/schemas/*.schema.json
 * Regenerate:      make contracts-gen
 * Drift gate:      make contracts-check   (regenerates, then fails on any diff)
 *
 * Hand-editing this file breaks the one guarantee it exists for: that
 * TypeScript, Python and Rust describe the same bytes on the wire. Change the
 * contract instead, regenerate, and commit both halves together.
 */

/**
 * Dotted lower-case family and action, for example `run.succeeded`, `step.degraded`, `approval.created`, `artifact.ready`. Left open rather than frozen as an enum because each feature adds its own events, but the shape is enforced so an ad-hoc name like `RunDone` cannot slip onto the wire.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "BffFrameEventName".
 */
export type BffFrameEventName = string;
/**
 * A card rendered by a conversational surface (Cowork). Closed union: an unknown card is skipped by the client.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ChatCard".
 */
export type ChatCard =
  | {
      card: "thinking";
      text: string;
    }
  | {
      card: "citation";
      doc_id: string;
      title: string;
      section: string;
      url: string | null;
    }
  | {
      card: "clarify";
      turn_id: string;
      reason: "ambiguous" | "low_confidence" | "missing_params" | "tier_unavailable";
      question: string;
      allow_free_text: boolean;
      options: {
        label: string;
        title: string;
        p: number;
      }[];
    }
  | {
      card: "next_steps";
      turn_id?: string | null;
      /**
       * @minItems 1
       */
      options: [
        {
          id: string;
          label: string;
          kind: "chip" | "link";
        },
        ...{
          id: string;
          label: string;
          kind: "chip" | "link";
        }[]
      ];
    }
  | {
      card: "form";
      form_id: string;
      turn_id: string;
      plan_hash: string;
      title: string;
      submit_label: string;
      fields: {
        name: string;
        type: "text" | "number" | "integer" | "date" | "datetime" | "enum" | "boolean" | "file";
        label: string;
        required: boolean;
        value: string | number | boolean | null;
        source?: "derived" | "user" | "default";
        note?: string | null;
        min?: number | null;
        max?: number | null;
        max_length?: number | null;
        values?: string[];
        value_hints?: (string | null)[];
        sample?: {
          workflow_id: string;
          input_name: string;
          version: number;
          filename: string;
        };
      }[];
      advanced: {
        name: string;
        type: "text" | "number" | "integer" | "date" | "datetime" | "enum" | "boolean" | "file";
        label: string;
        required: boolean;
        value: string | number | boolean | null;
        source?: "derived" | "user" | "default";
        note?: string | null;
        min?: number | null;
        max?: number | null;
        max_length?: number | null;
        values?: string[];
        value_hints?: (string | null)[];
        sample?: {
          workflow_id: string;
          input_name: string;
          version: number;
          filename: string;
        };
      }[];
    }
  | {
      card: "confirm";
      turn_id: string;
      plan_hash: string;
      title: string;
      effects: "read" | "write" | "irreversible_external";
      delegation_level: string;
      rows: {
        label: string;
        value: string;
      }[];
      confirm_label: string;
      cancel_label: string;
      edit_form?: {
        card: "form";
        form_id: string;
        turn_id: string;
        plan_hash: string;
        title: string;
        submit_label: string;
        fields: {
          name: string;
          type: "text" | "number" | "integer" | "date" | "datetime" | "enum" | "boolean" | "file";
          label: string;
          required: boolean;
          value: string | number | boolean | null;
          source?: "derived" | "user" | "default";
          note?: string | null;
          min?: number | null;
          max?: number | null;
          max_length?: number | null;
          values?: string[];
          value_hints?: (string | null)[];
          sample?: {
            workflow_id: string;
            input_name: string;
            version: number;
            filename: string;
          };
        }[];
        advanced: {
          name: string;
          type: "text" | "number" | "integer" | "date" | "datetime" | "enum" | "boolean" | "file";
          label: string;
          required: boolean;
          value: string | number | boolean | null;
          source?: "derived" | "user" | "default";
          note?: string | null;
          min?: number | null;
          max?: number | null;
          max_length?: number | null;
          values?: string[];
          value_hints?: (string | null)[];
          sample?: {
            workflow_id: string;
            input_name: string;
            version: number;
            filename: string;
          };
        }[];
      };
      auto_confirm?: boolean;
    }
  | {
      card: "run_status";
      run_id: string;
      workflow_id: string;
      phase:
        | "pending"
        | "running"
        | "awaiting_approval"
        | "awaiting_login"
        | "degraded"
        | "succeeded"
        | "partially_failed"
        | "failed"
        | "cancelled";
      step_index: number;
      steps_total: number;
      step_id: string | null;
      status_text: string;
      degraded_reason: string | null;
      wait_kind?: "session" | "connection";
      wait_for?: string;
      artifacts: string[];
    }
  | {
      card: "approval";
      approval_id: string;
      run_id: string;
      state: "pending" | "approved" | "rejected";
      approver_role: string;
      approver_display: string;
      manager_source: "keycloak" | "hrm" | "user_override";
      requested_at: string;
      decided_by: string | null;
      decided_at: string | null;
      comment: string | null;
      can_decide?: boolean;
      blocked_reason?: string | null;
    }
  | {
      card: "held";
      reason: "verify_failed" | "guard_blocked" | "policy_denied";
      text: string;
    }
  | {
      card: "run_result";
      run_id: string;
      numbers: {
        counts: {
          [k: string]: number;
        };
        rules?: {
          rule_id: string;
          label: string;
          rows_before: number;
          rows_after: number;
        }[];
      };
      /**
       * Non-null ONLY when narrative_status is 'verified' (held/none text is never shipped; enforced server-side by validate_card).
       */
      narrative: string | null;
      narrative_status: "verified" | "held" | "none";
      artifacts: {
        artifact_id: number;
        name: string;
      }[];
      diff?: {
        row_key: string;
        label: string;
        field: string;
        old: number | string | null;
        new: number | string | null;
        approx: boolean;
        note: string;
      }[];
      summary?: {
        ok: number;
        partial: number;
        failed: number;
        total: number;
      };
      /**
       * @maxItems 8
       */
      results?:
        | []
        | [RunResultTable]
        | [RunResultTable, RunResultTable]
        | [RunResultTable, RunResultTable, RunResultTable]
        | [RunResultTable, RunResultTable, RunResultTable, RunResultTable]
        | [RunResultTable, RunResultTable, RunResultTable, RunResultTable, RunResultTable]
        | [RunResultTable, RunResultTable, RunResultTable, RunResultTable, RunResultTable, RunResultTable]
        | [
            RunResultTable,
            RunResultTable,
            RunResultTable,
            RunResultTable,
            RunResultTable,
            RunResultTable,
            RunResultTable
          ]
        | [
            RunResultTable,
            RunResultTable,
            RunResultTable,
            RunResultTable,
            RunResultTable,
            RunResultTable,
            RunResultTable,
            RunResultTable
          ];
    }
  | {
      card: "work_plan";
      plan_id: string;
      file: {
        attachment_id: string;
        filename: string;
        sheet: string | null;
        rows: number;
        link_column: string | null;
        hosts: {
          host: string;
          count: number;
        }[];
      };
      /**
       * @minItems 1
       */
      steps: [
        {
          step_key: string;
          text: string;
          badge: "self" | "teach" | "permission";
          permission_level: "Q0" | "Q1" | "Q2" | "Q3";
          origin?: string;
          reader?: string;
        },
        ...{
          step_key: string;
          text: string;
          badge: "self" | "teach" | "permission";
          permission_level: "Q0" | "Q1" | "Q2" | "Q3";
          origin?: string;
          reader?: string;
        }[]
      ];
      readiness: {
        ok: boolean;
        missing: {
          step_key: string;
          text: string;
        }[];
      };
      plan_hash?: string;
    }
  | {
      card: "sheet_preview";
      attachment_id: string;
      filename: string;
      sheet: string | null;
      sheets: string[];
      row_count: number;
      columns: {
        name: string;
        kind: "url" | "number" | "date" | "text" | "empty";
        filled: number;
      }[];
      link_column: string | null;
      /**
       * @maxItems 5
       */
      sample_rows:
        | []
        | [string[]]
        | [string[], string[]]
        | [string[], string[], string[]]
        | [string[], string[], string[], string[]]
        | [string[], string[], string[], string[], string[]];
    }
  | {
      card: "permission_request";
      request_id: string;
      level: "Q1" | "Q2";
      origin: string;
      scope: "read" | "write";
      reason: string;
    }
  | {
      card: "error_recovery";
      run_id?: string;
      title: string;
      reason_text: string;
      failed_rows?: number;
      /**
       * @minItems 1
       */
      actions: [
        {
          id: string;
          label: string;
          kind: "retry_failed" | "open_login" | "reteach" | "dismiss";
        },
        ...{
          id: string;
          label: string;
          kind: "retry_failed" | "open_login" | "reteach" | "dismiss";
        }[]
      ];
    };
/**
 * Every message on the device channel — the outbound WebSocket and its long-poll fallback — between the Edge Gateway (Rust) and the Cowork host (Rust). One schema for all ten frame types (B-P1-03), and the job and policy-pack bodies are referenced from their own files rather than copied, so there is exactly one shape per concept. Unknown members are rejected on purpose: a frame the other side does not understand fails loudly instead of being silently half-applied. The machine always dials out; the server never opens a port into a user's machine.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrame".
 */
export type EdgeFrame =
  | EdgeFrameChallenge
  | EdgeFrameAuth
  | EdgeFrameHello
  | EdgeFrameJob
  | EdgeFrameAck
  | EdgeFrameHeartbeat
  | EdgeFramePolicyPack
  | EdgeFrameApprovalRequest
  | EdgeFrameApprovalResult
  | EdgeFrameRevoke;
/**
 * Protocol version. Present on every frame so an old client is rejected at the handshake instead of misreading a newer frame.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameVersion".
 */
export type EdgeFrameVersion = 1;
/**
 * Per-direction, per-device counter, 64-bit so it never wraps. A frame at or below the peer's high-water mark is a duplicate: drop it, count it, do not error.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameSeq".
 */
export type EdgeFrameSeq = number;
/**
 * Read-only by default; write access is granted explicitly per folder. `read_write` is what `approval.write_effects: "grant"` leans on: it is the one place a write authority can come from, and it only ever appears because a person picked that folder in a native dialog.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "PolicyPackGrantMode".
 */
export type PolicyPackGrantMode = "read" | "read_write";
/**
 * L0–L5. L3 and above is never auto-approved on the machine.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "PolicyPackDelegationLevel".
 */
export type PolicyPackDelegationLevel = number;
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobId".
 */
export type EdgeJobId = string;
/**
 * What the machine is asked to do. There is deliberately NO `op` kind: no interpreter is installed on a user machine, so deterministic operations run on the cluster and the machine only does the things that need to be there — the browser, the filesystem and the desktop (decisions 2026-10-14 §3). Adding `op` back would require reversing that decision in an ADR. Note this is a different vocabulary from a device *capability* (`file.read`, `screen`, …), which the user approves on their own machine. Spec teach-recorded-workflow-e2e adds three browser kinds that belong to no shift: `replay_test` — replay one recording with sample values to check it (R-6); read-only by construction: the host stops before any submit point and never sends. `session_probe` — open an origin in the given profile, detect a sign-in page, close the tab if signed in, report `ok` or `login_required` (R-13, L0). `open_login` — open the sign-in page of an origin in the given profile for the person to sign in themselves (R-8 / R-20c, L0). Spec cowork-folder-transfer adds three run-bound folder kinds, delivered only to a host that announced the `folder_transfer` feature: `file_list` — names, sizes and modified times of the files directly inside ONE granted folder, content never opened (L1); `file_upload` — read one named file of that folder and PUT it to the presigned link in the payload, whose host must be in PolicyPackAllowlist `upload_hosts` (L2); `file_move` — move one file this machine has proof of uploading into the done subfolder, never overwriting, renaming or deleting (L2).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobKind".
 */
export type EdgeJobKind =
  | "replay_web"
  | "record_web"
  | "file_read"
  | "file_write"
  | "desktop_action"
  | "replay_test"
  | "session_probe"
  | "open_login"
  | "file_list"
  | "file_upload"
  | "file_move";
/**
 * Lower-case hex SHA-256.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobSha256Hex".
 */
export type EdgeJobSha256Hex = string;
/**
 * Full lifecycle, matching the edge_jobs CHECK constraint. `degraded` and `resolved` exist so a job that needs a person (a login, a missing grant) is visibly waiting on a human instead of being reported as a failure.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobStatus".
 */
export type EdgeJobStatus =
  "queued" | "leased" | "running" | "succeeded" | "failed" | "degraded" | "resolved" | "cancelled";
/**
 * Effect class of a job, used by the enforcer and shown in the approval window. Anything other than `read` is an approval trigger under the default policy.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameEffect".
 */
export type EdgeFrameEffect = "read" | "write" | "delete" | "send_external";
/**
 * `payload.level` — delegation level of the step (L0–L5, the scale of PolicyPack.max_level). Kept out of `payload.required` on purpose: a typed payload would make the generated Rust/TS clients drop every other payload member. The server always sets it (services/runtime/activities/edge_dispatch.py) and the host treats a missing value as 5.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobLevel".
 */
export type EdgeJobLevel = number;
/**
 * Free text in the product language (display name, value, recipient, approver).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrLabel".
 */
export type ProcessIrLabel = string;
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrAcquire".
 */
export type ProcessIrAcquire = "device_recording" | "upload" | "mcp" | "api";
/**
 * Id of an earlier `upload` source: the items are the rows of that RUN file's `column` (H6 `over = {input, column, key: sheet_row}`) instead of `values`. Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`).
 */
export type ProcessIrElementRef = string;
/**
 * Header of the `from_input` file whose cells (hyperlink target first) are the items. Required with `from_input`. Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`).
 */
export type ProcessIrColumnName = string;
/**
 * A column header of a stream (enum injected in the request-time schema).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrColumnName".
 */
export type ProcessIrColumnName1 = string;
/**
 * Stable display letter of a skill (A…Z, AA…), assigned once in proposal (topological) order and never reused after a removal (D-21). The teacher wires skills by letter (D-26).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrSkillLetter".
 */
export type ProcessIrSkillLetter = string;
/**
 * State of one skill in the teaching loop (D-22): proposed = explained, no test result for the current digest; testing = test table shown, waiting for the teacher; locked = test_digest pinned, immutable to edits aimed at other elements.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrSkillState".
 */
export type ProcessIrSkillState = "proposed" | "testing" | "locked";
/**
 * Lower-case hex SHA-256 of canonical JSON (element_digest / input_digest / test_digest / ir_digest, D-22).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrDigest".
 */
export type ProcessIrDigest = string;
/**
 * Why a skill left `locked` back to `proposed` (D-22): an explicit unlock, a change of its input frame (propagates downstream like INV-1 stale), or a wiring change of its inputs.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrSkillStaleReason".
 */
export type ProcessIrSkillStaleReason = "unlocked" | "upstream_changed" | "wiring_changed";
/**
 * @minItems 1
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrEvidenceList".
 */
export type ProcessIrEvidenceList = [ProcessIrEvidence, ...ProcessIrEvidence[]];
/**
 * Pointer to where an element is grounded: a chat-turn quote, or a cell of a sample file.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrEvidence".
 */
export type ProcessIrEvidence = ProcessIrTurnEvidence | ProcessIrCellEvidence;
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrStepKind".
 */
export type ProcessIrStepKind = "clean" | "merge_concat" | "join" | "aggregate" | "reconcile";
/**
 * Id of another element of the same IR (source, step or output).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrElementRef".
 */
export type ProcessIrElementRef1 = string;
/**
 * One row step. Exactly one step kind per object.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrRowStep".
 */
export type RuleIrRowStep =
  | RuleIrKeepRows
  | RuleIrDropRows
  | RuleIrSelectColumns
  | RuleIrRename
  | RuleIrDerive
  | RuleIrNormalize
  | RuleIrDedupe
  | RuleIrAggregate;
/**
 * A boolean condition. Exactly one node kind per object.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrCond".
 */
export type RuleIrCond = RuleIrCmp | RuleIrTest | RuleIrAnd | RuleIrOr | RuleIrNot;
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrCmpOp".
 */
export type RuleIrCmpOp = "eq" | "ne" | "gt" | "ge" | "lt" | "le" | "contains" | "in";
/**
 * A value expression. Exactly one node kind per object.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrExpr".
 */
export type RuleIrExpr = RuleIrCol | RuleIrLit | RuleIrRunDate | RuleIrDateAdd | RuleIrArith | RuleIrMinMax | RuleIrIf;
/**
 * A column header of the stream. Narrowed to an enum of the stream's headers in the request-time schema.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrColumnName".
 */
export type RuleIrColumnName = string;
/**
 * A literal: number, string, boolean, or a list of numbers/strings (the right-hand side of `in`).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrLitValue".
 */
export type RuleIrLitValue = number | string | boolean | [RuleIrScalar, ...RuleIrScalar[]];
/**
 * One element of a list literal.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrScalar".
 */
export type RuleIrScalar = number | string;
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrArithOp".
 */
export type RuleIrArithOp = "add" | "sub" | "mul" | "div";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrMinMaxFn".
 */
export type RuleIrMinMaxFn = "min" | "max";
/**
 * Unary tests — a separate branch with no `right`.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrTestOp".
 */
export type RuleIrTestOp = "is_empty" | "not_empty";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrDedupeKeep".
 */
export type RuleIrDedupeKeep = "first" | "last";
/**
 * Mirrors the executor aggregate `func` vocabulary (operations/aggregate.py).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrAggFn".
 */
export type RuleIrAggFn = "sum" | "count" | "mean" | "min" | "max" | "nunique" | "first" | "last";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrJoinHow".
 */
export type ProcessIrJoinHow = "inner" | "left" | "right" | "outer";
/**
 * Executor key-normalizer name (enum injected in the request-time schema).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrKeyNormalizer".
 */
export type ProcessIrKeyNormalizer = string;
/**
 * Formats the report executor writes (operations/report.py).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrOutputFormat".
 */
export type ProcessIrOutputFormat = "xlsx" | "csv";
/**
 * Id of another element of the same IR (source, step or output).
 */
export type ProcessIrElementRef2 = string;
/**
 * Server checks (one place): text ≤ 512 chars, no control characters · number/integer with optional min/max · date/datetime ISO 8601 in, `format` out · enum ∈ enum_values · boolean true/false. `number` and `datetime` are also added to the chat card FIELD_TYPES (T-2).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RecordingParamType".
 */
export type RecordingParamType = "text" | "number" | "integer" | "date" | "datetime" | "enum" | "boolean";
/**
 * Where the value comes from: `fixed` = `default`, always · `runtime` = the person / the run input · `relative` = a date descriptor resolved per firing · `iterate` = one row of the map step's param set (R-7).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RecordingParamMode".
 */
export type RecordingParamMode = "fixed" | "runtime" | "relative" | "iterate";
/**
 * Why an element is pending (D-6). Shared by pending nodes and questions. `nothing_extracted`: no source, step or output was grounded at all; the question sits on the `step` kind and blocks activation. `sample_unbound`: a source has no uploaded sample file bound to it and more than one uploaded file could be it; the question names the uploaded files. `ir_field_ungrounded`: a value leaf written by a model (Rule IR literal, tolerance, amount, date, param default, recipient, channel, output file name) has no evidence in a teacher turn of that skill nor in a sample cell (D-34) — the value is reverted / nulled and the question asks to keep or fix it. `executor_error`: the step failed on the sample for a reason no other value names (not a missing column); the question quotes the executor's message.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrPendingReason".
 */
export type ProcessIrPendingReason =
  | "rule_not_expressible"
  | "rule_needs_values"
  | "schema_invalid"
  | "evidence_missing"
  | "rule_no_effect"
  | "column_missing"
  | "business_check_failed"
  | "nothing_extracted"
  | "sample_unbound"
  | "ir_field_ungrounded"
  | "executor_error";
/**
 * Where the value comes from. `skill` means another skill's output in the same workflow — this replaces the v2 value `agent`, since a node is a skill now.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "SkillSpecInputSource".
 */
export type SkillSpecInputSource = "user" | "skill" | "fetch" | "upload" | "const";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "SkillSpecAcceptanceKind".
 */
export type SkillSpecAcceptanceKind =
  "output_schema" | "no_nulls" | "invariant" | "row_count" | "value_range" | "custom";
/**
 * Session phase of the teaching loop (D-22). plan = whole-IR extraction (propose_v2); skills = one skill at a time; wiring = wiring + deterministic checks; exam = final exam; ready = exam passed at the current ir_digest (activation gate). Any IrEdit that changes ir_digest returns the phase to skills.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopPhase".
 */
export type TeachSkillLoopPhase = "plan" | "skills" | "wiring" | "exam" | "ready";
/**
 * What a skill is (D-21): a Source, a Step of one ProcessIrStepKind, an Output or a Notification. Param and Approval are not skills. Also the `step_kind` label of agentos_teach_skill_corrections (D-28).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopSkillKind".
 */
export type TeachSkillLoopSkillKind =
  "source" | "clean" | "merge_concat" | "join" | "aggregate" | "reconcile" | "output" | "notification";
/**
 * Result of one skill test on the real sample rows (R-18/R-19, D-28). Only `pass` (or `no_effect` confirmed by the teacher) is lockable; `explain_mismatch` = the per-row reasons did not reproduce the executor's own result, so no reason is shown and the skill cannot be locked (fail-loud).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopTestResult".
 */
export type TeachSkillLoopTestResult = "pass" | "fail" | "no_rows" | "pending" | "no_effect" | "explain_mismatch";
/**
 * Per-row outcome of a skill test (R-18): kept / dropped / changed / added for row steps, and the reconcile executor's own `_match` values (operations/reconcile.py) verbatim for reconcile.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopRowOutcome".
 */
export type TeachSkillLoopRowOutcome =
  "kept" | "dropped" | "changed" | "added" | "match" | "mismatch" | "missing_left" | "missing_right";
/**
 * One cell value as read from the executor frame (JSON-safe: NaN/NaT → null). Shown to the teacher only; never sent to a model (R-27).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopCell".
 */
export type TeachSkillLoopCell = string | number | boolean | null;
/**
 * An operand value of a reason: one cell, or a list of cells (e.g. the member sample rows of an aggregate group).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopReasonValue".
 */
export type TeachSkillLoopReasonValue = TeachSkillLoopCell | TeachSkillLoopCell[];
/**
 * Lower-case hex SHA-256 of canonical JSON (element_digest / input_digest / test_digest / ir_digest, D-22).
 */
export type ProcessIrDigest1 = string;
/**
 * One edge [from, to] by skill letter. Maps onto an existing IR reference field (Step.inputs, Output.input, Notification.after, Approval.before_step) — never a new edge structure.
 *
 * @minItems 2
 * @maxItems 2
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopEdge".
 */
export type TeachSkillLoopEdge = [ProcessIrSkillLetter, ProcessIrSkillLetter];
/**
 * Who produced a wiring proposal (D-26): the deterministic grammar, the LLM fallback (proposal only, needs confirmation), or Tím from the IR's existing edges. Also the `source` label of agentos_teach_wiring_parse_total.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopWiringSource".
 */
export type TeachSkillLoopWiringSource = "grammar" | "llm" | "tim";
/**
 * Deterministic wiring checks of R-22: no cycle; upstream output columns ⊇ columns the downstream skill needs; join keys on both inputs; reconcile has exactly two sides with keys/compare columns on both; every skill reaches an output; an approval points at an existing step.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopWiringCheckCode".
 */
export type TeachSkillLoopWiringCheckCode =
  "no_cycle" | "columns_available" | "join_keys_present" | "reconcile_sides" | "reaches_output" | "approval_target";
/**
 * Final exam verdict (R-23) and `result` label of agentos_teach_exam_total (D-28). pass = 100 % match, no missing/extra row, no key_error.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopExamVerdict".
 */
export type TeachSkillLoopExamVerdict = "pass" | "fail" | "key_error";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileKind".
 */
export type VendorProfileKind = "vendor_rest" | "vendor_mcp";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileAuthScheme".
 */
export type VendorProfileAuthScheme = "oauth2_bearer" | "oauth2_query_token" | "hmac_sha256_signed" | "static_header";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileRefresh".
 */
export type VendorProfileRefresh = "rotating" | "reusable" | "none";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileAccountKind".
 */
export type VendorProfileAccountKind = "page" | "ig_account" | "waba_phone" | "oa" | "shop" | "ad_account";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileLimitScope".
 */
export type VendorProfileLimitScope = "server" | "account";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileWaitUnit".
 */
export type VendorProfileWaitUnit = "s" | "min";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileQuotaScope".
 */
export type VendorProfileQuotaScope = "tenant" | "account";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileQuotaClass".
 */
export type VendorProfileQuotaClass = "read" | "write" | "all";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileHttpMethod".
 */
export type VendorProfileHttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileAudience".
 */
export type VendorProfileAudience = "public" | "direct" | "none";
/**
 * The 15 keys, grouped 4+3+2+2+3+1 by the six 'RÕ' (problem, goal, deadline, output, owner, budget), in form order.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeSixClearFieldId".
 */
export type WorkIntakeSixClearFieldId =
  | "problem.current"
  | "problem.pain"
  | "problem.ask"
  | "problem.kpi"
  | "goal.why"
  | "goal.systems"
  | "goal.users"
  | "deadline.target"
  | "deadline.roadmap"
  | "output.steps"
  | "output.result"
  | "owner.pic"
  | "owner.teacher"
  | "owner.units"
  | "budget";
/**
 * Lane of the flow diagram a field (and the questions mapped to it) feeds: get = input data, do = processing, out = result. Fields outside the diagram have none (null where used).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeFlowGroup".
 */
export type WorkIntakeFlowGroup = "get" | "do" | "out";
/**
 * Where the field's text comes from (the six tags of the form): story = prefilled from the story; answer = prefilled from an ask-back answer; suggested = an Oshin số suggestion; override = edited by hand; missing = required and still empty; optional = not required and empty.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeSixClearState".
 */
export type WorkIntakeSixClearState = "story" | "answer" | "suggested" | "override" | "missing" | "optional";
/**
 * Where a step is done (the 11 places of the form, in form order). `other` is the fixed value of 'Khác': the typed system_name names the place.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeStepWhere".
 */
export type WorkIntakeStepWhere =
  | "internal_system"
  | "external_website"
  | "excel_file"
  | "shared_file"
  | "email"
  | "report_dashboard"
  | "marketplace_social"
  | "mobile_app"
  | "pdf_document"
  | "paper_notebook"
  | "other";
/**
 * For an e-mail step: one_way = only sends; two_way = sends and reads the replies.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeStepEmailMode".
 */
export type WorkIntakeStepEmailMode = "one_way" | "two_way";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeVolumePer".
 */
export type WorkIntakeVolumePer = "day" | "week" | "month";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeRunModeKind".
 */
export type WorkIntakeRunModeKind = "schedule" | "on_new_data" | "manual" | "other";
/**
 * A seed pack: DATA that installs one digital worker (and its workflows) or a set of shared skill-library definitions through the ONE loader services/runtime/workforce_seed/loader.py::seed_worker_pack (spec digital-worker-factory R-2, R-19). One format, three closed shapes told apart by the `schema` key: v1 (no `schema`, or `schema: 1`) is the original single-`workflow` pack and stays valid unchanged; v2 worker (`schema: 2` + `worker` + `workflows[]`) whose skill steps only REFERENCE library definitions (`skill_ref` + `params`); v2 library (`schema: 2` + `skills[]`, no worker) that publishes the shared definitions. A pack never carries a secret: an MCP skill only declares `credential: required`, and the owner binds a credential to each skill usage after seeding (token_strategy `skill_owner_secret`, mcp-enabler R-6/R-7).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPack".
 */
export type WorkerPack = WorkerPackV1 | WorkerPackV2 | WorkerPackLibrary;
/**
 * Pack identifier: ASCII lowercase kebab-case, English (rules §13.1). Matches the file name without .json.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackSlug".
 */
export type WorkerPackSlug = string;
/**
 * major.minor.patch — the same grammar as services/runtime/skills/versioning.py::parse_semver.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackSemver".
 */
export type WorkerPackSemver = string;
/**
 * Free-text notes for the person reading the pack. Ignored by the loader.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackComment".
 */
export type WorkerPackComment = string[];
/**
 * Machine identifier (worker, workflow, skill, step): ASCII lowercase snake_case, English (rules §13.1).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackId".
 */
export type WorkerPackId = string;
/**
 * How the client hub authenticates to the server. `skill_owner_secret` (mcp-enabler R-6, new) = the worker owner's registered credential, bound per skill usage after seeding — the pack only names the strategy, never the value. `runner_pat` / `approver_pat` (mcp-aegis-jira-confluence R-11) = the PAT of the person the run acts for / of the approver of the step's gating approval, registered by that person in My connections. `item_actor_sso` uses the per-item actor's SSO bearer for L0 reads, and `approver_sso` uses the gating human approver's SSO bearer or the requester's for reads without an approval gate. Mirror of services/runtime/tools/mcp_schema_ddl.py::TOKEN_STRATEGIES.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackTokenStrategy".
 */
export type WorkerPackTokenStrategy =
  | "user"
  | "client_credentials"
  | "skill_owner_secret"
  | "runner_pat"
  | "approver_pat"
  | "item_actor_pat"
  | "item_actor_sso"
  | "approver_sso";
/**
 * Mirror of services/runtime/tools/mcp_schema_ddl.py::DELEGATION_LEVELS.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackDelegationLevel".
 */
export type WorkerPackDelegationLevel = "L0" | "L1" | "L2" | "L3" | "L4" | "L5";
/**
 * Where the pack is installed (R-14). `tenant` (default) = the pack's `tenant_id`; `ho_shared` = one instance per listed tenant, each with its own data, bindings and intent examples.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackDeployment".
 */
export type WorkerPackDeployment = WorkerPackDeploymentTenant | WorkerPackDeploymentHoShared;
/**
 * Pack identifier: ASCII lowercase kebab-case, English (rules §13.1). Matches the file name without .json.
 */
export type WorkerPackSlug1 = string;
/**
 * One credential header name, e.g. X-Jira-Token. A name, never a value.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackCredentialHeader".
 */
export type WorkerPackCredentialHeader = string;
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackTrigger".
 */
export type WorkerPackTrigger =
  WorkerPackTriggerChat | WorkerPackTriggerSchedule | WorkerPackTriggerHandoff | WorkerPackTriggerTicket;
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackStep".
 */
export type WorkerPackStep = WorkerPackSkillUsageStep | WorkerPackOtherStep;
/**
 * A WorkerPackId, or (ho_shared pack only, hr-12-fptshop-tenant R-2) one with ${tenant.<name>} parts bound per tenant instance from deployment.tenant_params at install, so each tenant pins its own library definition (e.g. mcp_${tenant.hr_inside}_get_resigned_employees). The bound id is a WorkerPackId; the pack validation resolves every tenant's binding.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackSkillRefId".
 */
export type WorkerPackSkillRefId = string;
/**
 * The closed set of frame types. A new kind of work does NOT get a new frame type — the personal notebook, for instance, rides on file_read / file_write jobs with a purpose marker in the payload.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameType".
 */
export type EdgeFrameType =
  | "challenge"
  | "auth"
  | "hello"
  | "job"
  | "ack"
  | "heartbeat"
  | "policy_pack"
  | "approval_request"
  | "approval_result"
  | "revoke";
/**
 * Name of the subfolder, directly inside the granted folder, that holds files already sent. One path segment; the host refuses `.` and `..`.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobDoneDir".
 */
export type EdgeJobDoneDir = string;
/**
 * `payload.download_dir` (TD-1135, B 2026-10-23) — the folder a downloaded file is moved into on the machine: the `root` of a `read_write` PolicyPackGrant in the pack in force for the machine the job is pinned to (`job.device_id`), verbatim — the absolute device path the person picked (`routes_device_grants.py`). Set by the server (`services/runtime/devices/replay_payload.py::download_target`) on every `replay_web` / `replay_test` job whose recording has a `download` step, and on no other; with no `read_write` grant on any eligible machine the server refuses with `download_grant_missing` and queues nothing. The host puts it in the job's write set before the browser is told anything and moves the file from the person's download folder into it through the WRITE grant check (`browser_job.rs::upload_download`; missing ⇒ `payload:download_dir_missing`). Never forwarded to the browser extension. Kept out of `payload.required` for the same reason as EdgeJobLevel.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobDownloadDir".
 */
export type EdgeJobDownloadDir = string;
/**
 * One file of one folder transfer (`file_transfers.transfer_id`).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobTransferId".
 */
export type EdgeJobTransferId = string;
/**
 * Named refusals of the long-lesson harness (R-30…R-32). CONTEXT_BUDGET_EXCEEDED: the required context part of a call is over its budget — no model call, a split-the-skill question instead (D-33). LOCKED_ELEMENT_TOUCHED: an edit with model provenance changes the element_digest of a locked skill — the whole edit is refused, surfaced as HTTP 409 SKILL_LOCKED (D-35). IR_UNGROUNDED: the exam refuses an IR with value leaves no evidence points at — HTTP 409 (D-34).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopErrorCode".
 */
export type TeachSkillLoopErrorCode = "CONTEXT_BUDGET_EXCEEDED" | "LOCKED_ELEMENT_TOUCHED" | "IR_UNGROUNDED";
/**
 * Evidence for one IR leaf an edit wrote (D-34, IrEdit.grounding). The `by` member discriminates (TeachSkillLoopGroundingBy): turn ⇒ `turn`; cell ⇒ file/row/column; enum | schema ⇒ nothing else. A value leaf with no grounding is never stored: it is reverted (or nulled) and becomes an ir_field_ungrounded question.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopGrounding".
 */
export type TeachSkillLoopGrounding =
  TeachSkillLoopGroundingTurn | TeachSkillLoopGroundingCell | TeachSkillLoopGroundingVocabulary;
/**
 * Class of an IR leaf for the per-field grounding gate (D-34): value = a literal the model could invent (Rule IR lit, tolerance, amount, date, param default, recipient, channel, output file name); ref = a column name or skill letter/id (closed enum of headers / existing skills); structure = kind, operator, keep, how (closed schema vocabulary).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopLeafKind".
 */
export type TeachSkillLoopLeafKind = "value" | "ref" | "structure";
/**
 * What grounds one leaf (D-34): a span in the redacted instruction text of a teacher turn routed to this skill (or one of its evidence turns), a real sample cell, a closed enum built from data (headers, existing skills), or the schema's closed vocabulary.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopGroundingBy".
 */
export type TeachSkillLoopGroundingBy = "turn" | "cell" | "enum" | "schema";
/**
 * IrEdit kind (D-25). lock / unlock / invalidate touch `review` only.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopIrEditOp".
 */
export type TeachSkillLoopIrEditOp =
  "replace_element" | "add_element" | "remove_element" | "set_inputs" | "set_name" | "lock" | "unlock" | "invalidate";
/**
 * Provenance of an IrEdit (D-25).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopIrEditSource".
 */
export type TeachSkillLoopIrEditSource =
  | "teacher_turn"
  | "wiring_grammar"
  | "wiring_llm_confirmed"
  | "tim_proposal"
  | "upstream_change"
  | "runtime_adaptation";
/**
 * Lower-case hex SHA-256 of canonical JSON (element_digest / input_digest / test_digest / ir_digest, D-22).
 */
export type ProcessIrDigest2 = string;
/**
 * How a teacher turn was routed to a skill (D-36), written to loop.turn_index BEFORE any model call. cursor = no reference, the turn is about the skill under the cursor; explicit = exactly one deterministic reference (letter, name, id — process_ir/refs.py); classifier_confirmed = the topic classifier proposed a skill and the teacher confirmed; wiring = ≥ 2 references that the wiring grammar parsed (D-26); general = a question that changes nothing; ambiguous = unresolved, Tím asks which skill (nothing applied). Turns routed general/ambiguous are never context for any skill (AD-SPEC4-4). Also the `route` label of agentos_teach_route_total.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopRouteKind".
 */
export type TeachSkillLoopRouteKind =
  "cursor" | "explicit" | "classifier_confirmed" | "wiring" | "general" | "ambiguous";
/**
 * The input element ids a wiring proposal gives one target, in order.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopWiringInputs".
 */
export type TeachSkillLoopWiringInputs = ProcessIrElementRef1[];
/**
 * The element an approval of a wiring proposal gates.
 */
export type TeachSkillLoopWiringApprovalTarget = string;
/**
 * Id of another element of the same IR (source, step or output).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopWiringApprovalTarget".
 */
export type ProcessIrElementRef3 = string;
/**
 * `outcome` label of agentos_teach_wiring_parse_total (D-28).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopWiringOutcome".
 */
export type TeachSkillLoopWiringOutcome = "applied" | "proposed" | "rejected" | "unparsed";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileEnvironment".
 */
export type VendorProfileEnvironment = "ci" | "uat" | "prod";
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileIdempotency".
 */
export type VendorProfileIdempotency = "required" | "none";
/**
 * The 9 completeness items, in rail order (go_live is required only in the office mode).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeChecklistKey".
 */
export type WorkIntakeChecklistKey =
  "title" | "steps" | "input_files" | "volume_count" | "volume_minutes" | "run_mode" | "recipient" | "pic" | "go_live";

/**
 * Generated index of the AgentOS contract set — one entry per file in contracts/schemas/. Do not edit: it is rebuilt by scripts/contracts/bundle.mjs on every generation run. Its only job is to give the TypeScript, Python and Rust generators one identical, self-contained input so the three languages cannot drift apart at a boundary.
 */
export interface AgentosContracts {
  bff_frame?: BffFrame;
  chat_card?: ChatCard;
  edge_frame?: EdgeFrame;
  edge_job?: EdgeJob;
  policy_pack?: PolicyPack;
  process_ir?: ProcessIr;
  recording_param_schema?: RecordingParamSchema;
  rule_ir?: RuleIr;
  skill_spec?: SkillSpec;
  teach_skill_loop?: TeachSkillLoop;
  vendor_profile?: VendorProfile;
  work_intake_ask_back_question?: WorkIntakeAskBackQuestion;
  work_intake_six_clear?: WorkIntakeSixClear;
  work_intake_story?: WorkIntakeStory;
  worker_pack?: WorkerPack;
}
/**
 * One server-sent event as it reaches the browser through the BFF. The BFF relays what the core emitted UNCHANGED — same event name, same payload, same timestamp, same trace id — and only re-establishes the stream when it drops, resuming from the last event id. It must not re-wrap, rename, summarise or soften a frame: the browser and the core agree on this one shape, and the BFF is a pipe between them, which is what keeps a failure looking the same to the user as it does in the logs. `event` must equal the SSE `event:` line, because a client filtering on that line would otherwise silently miss payloads it was told it would get. This schema is the single owner of that envelope; the transport rules around it (an `id:` line the client echoes as Last-Event-ID, and a heartbeat sent as an SSE COMMENT rather than a data frame, so it never reaches onmessage and never invalidates a cache) live in the SSE convention and are deliberately not modelled as frames here. The BFF's own HTTP surface — login, callback, logout, session, the CSRF header — is an HTTP contract, not a frame, and is described by the BFF service's own OpenAPI document when that service is built.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "BffFrame".
 */
export interface BffFrame {
  event: BffFrameEventName;
  /**
   * Event-specific payload. Always a JSON object, never a bare string or array, so a consumer can add a field without the shape changing category. Never carries a token, a credential or an unredacted document body.
   */
  data: {
    [k: string]: unknown;
  };
  /**
   * When the core emitted the event: ISO 8601 UTC with a trailing Z. Not when the BFF forwarded it — the browser needs the origin time to order events across a reconnect.
   */
  ts: string;
  /**
   * Present on every shift-scoped envelope.
   */
  run_id?: string | null;
  /**
   * W3C trace id, the same value as in the portal request, the core span, the Temporal worker and the edge job — so one incident is one trace across all three languages.
   */
  trace_id?: string | null;
}
export interface RunResultTable {
  step_id: string;
  title: string;
  status: string;
  /**
   * @maxItems 40
   */
  columns: string[];
  /**
   * @maxItems 20
   */
  rows: unknown[][];
  row_count: number;
  truncated: boolean;
  /**
   * Aligned with columns; null = no declared label.
   *
   * @maxItems 40
   */
  column_labels?: (string | null)[];
  /**
   * Aligned with columns, set by the server: "page" = read from a web page on the person's machine, null = other source. Absent = unknown.
   *
   * @maxItems 40
   */
  column_sources?: (string | null)[];
  /**
   * column -> {raw cell value -> label}.
   */
  value_labels?: {
    [k: string]: {
      [k: string]: string;
    };
  };
  /**
   * The conclusion column (first table).
   */
  headline_column?: string;
  /**
   * @maxItems 8
   */
  key_columns?: string[];
}
/**
 * Server to device, first frame after the credential checks out: prove you hold the private key. Authentication finishes before the connection is accepted, not after.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameChallenge".
 */
export interface EdgeFrameChallenge {
  v: EdgeFrameVersion;
  t: "challenge";
  /**
   * Single-use random value, base64url. Replaying an old nonce is rejected.
   */
  nonce: string;
  /**
   * Opaque hint the device signs together with the nonce, binding the proof to this connection attempt.
   */
  lease_hint?: string | null;
}
/**
 * Device to server: the Ed25519 signature over the challenge, plus where the device left off in each direction. A bad signature closes the socket with 4001; a device that is not active closes with 4003. `last_seq_in` is the highest sequence the device received, so the server can replay its outbox from there; `last_seq_out` is the highest it sent, so the server can say what to resend.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameAuth".
 */
export interface EdgeFrameAuth {
  v: EdgeFrameVersion;
  t: "auth";
  /**
   * base64url Ed25519 signature over `nonce || lease_hint`. Possession of the key — not possession of the credential — is what authenticates the machine.
   */
  sig: string;
  last_seq_in?: EdgeFrameSeq;
  last_seq_out?: EdgeFrameSeq;
}
/**
 * Server to device, connection accepted: here is your lease, your current policy and the point to resume from.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameHello".
 */
export interface EdgeFrameHello {
  v: EdgeFrameVersion;
  t: "hello";
  /**
   * Identifies this connection's hold on the device. Only the pod holding the lease reads that device's outbox, so a job can never be delivered to a pod that is not attached to the machine.
   */
  lease_id: string;
  /**
   * Current signed pack. Null means the device has no valid policy yet, which denies every job — fail closed, not open.
   */
  policy_pack?: PolicyPack | null;
  /**
   * The sequence the device should resend from after a reconnect.
   */
  resume_from?: EdgeFrameSeq | null;
  server_time?: string | null;
}
/**
 * The signed rule set a workstation enforces locally. The server owns and signs it (services/runtime/devices/policy_pack.py); the Cowork host in Rust verifies the signature against the key pinned at pairing and then applies it. This file is the single owner of the shape (B-P1-04): the edge_policy_packs.policy column is documented as 'validated against this schema', and no chapter defines a second policy shape. The host fails closed — a bad signature, an expired pack, a policy_version that moved backwards or a scope that does not match the device denies every job with reason `policy_invalid`. Where tenant, user and device packs overlap, the stricter rule wins.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "PolicyPack".
 */
export interface PolicyPack {
  /**
   * Monotonic per scope. The host refuses a pack whose version is lower than the one it already holds, so an attacker cannot roll policy back to a looser state.
   */
  policy_version: number;
  issued_at: string;
  /**
   * After this instant the pack is invalid and every job is denied. There is no grace period: a machine that cannot refresh its policy stops acting, it does not keep acting on stale rules.
   */
  expires_at: string;
  tenant_id: string;
  scope: PolicyPackScope;
  /**
   * The only directories the machine may touch. A path outside every grant is denied with `grant_miss` and audited; the user can widen scope through a native folder dialog, never through web content.
   */
  grants: PolicyPackGrant[];
  allowlist: PolicyPackAllowlist;
  max_level: PolicyPackDelegationLevel;
  approval: PolicyPackApproval;
  /**
   * Policy-DSL rules, evaluated with the same semantics on the server and in the host enforcer. Each item follows the canonical DSL schema at templates/_schema/policy-dsl.v1.json (compiled by services/runtime/policy_dsl.py::compile_policy) — kept as an opaque object here on purpose, so the DSL keeps exactly one schema instead of a drifting copy. Evaluation context is {kind, level, paths, origin, app_id, effect}; `deny` denies, `requires_review` escalates to ask.
   */
  rules: {}[];
  signature: PolicyPackSignature;
}
/**
 * Who the pack applies to. Both members null means a tenant-wide pack.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "PolicyPackScope".
 */
export interface PolicyPackScope {
  /**
   * The owner identity: the Keycloak `preferred_username` the server records as the machine's owner (`Principal.username`, `edge_devices.user_sub`) — NOT the Keycloak `sub` UUID. The host compares it with the owner it stored at link time.
   */
  user_sub?: string | null;
  device_id?: string | null;
}
/**
 * One folder the user handed to the client through a native dialog. The host resolves every path to its real location before comparing it against `root`, rejecting `..`, empty and dot-prefixed names, symlinks that escape the root, and Windows reparse points; comparison is case-insensitive on Windows and macOS.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "PolicyPackGrant".
 */
export interface PolicyPackGrant {
  id: string;
  /**
   * Absolute directory on the user's machine.
   */
  root: string;
  mode: PolicyPackGrantMode;
  /**
   * Optional glob narrowing inside the root, e.g. `*.xlsx`. Empty or absent means every file under the root, subject to `mode`.
   */
  patterns?: string[];
  /**
   * Per-file size cap. Enforced while streaming the hash, not from a declared size, so a crafted file cannot exhaust memory.
   */
  max_bytes?: number | null;
}
/**
 * Where the machine may act. An origin or app outside the lists is denied with `allowlist_miss`. The browser extension holds no permanent host permission: it receives the origins of one job and may attach only to tabs on those origins.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "PolicyPackAllowlist".
 */
export interface PolicyPackAllowlist {
  /**
   * Exact web origins, scheme included, e.g. `https://example.gov.vn`. No wildcard host.
   */
  origins: string[];
  /**
   * Desktop application identifiers allowed for `desktop_action` — bundle id on macOS, executable or AUMID on Windows.
   */
  apps: string[];
  /**
   * Exact web origins the machine's owner granted for READ jobs only (device_site_grants, spec cowork-sheet-row-enrich H9). For a job whose web effect is not `read` only `origins` counts. Same form as `origins`; never repeats an entry of `origins`; absent means none (the server omits it when empty, so a pack without site grants is unchanged).
   */
  read_origins?: string[];
  /**
   * Where a `file_upload` job may send a file without asking per file (spec cowork-folder-transfer D-5, D-25, ADR-0113): an exact host (`host` or `host:port`, https only), or a host and the first segments of the path (`host/bucket`) when several parties share it. Segments are compared whole; an entry with a path never covers a link whose path has an empty segment (one `/` at the end is fine), a dot segment, a `%`, a backslash or a character outside ASCII. Declared by the tenant's administrator. Absent means none: every upload is denied with `upload_host_miss`. The server sends it only to a machine whose host announced the `folder_transfer` feature, because an older host refuses a pack with an unknown member; an entry with a path only to one that announced `folder_transfer_form`.
   */
  upload_hosts?: string[];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "PolicyPackApproval".
 */
export interface PolicyPackApproval {
  /**
   * What to do when a job writes, deletes or sends something outward. `deny` refuses every such effect — the off switch, and what a machine that was never approved for `file.write` receives. `ask` suspends the job until a person approves it in the native approval window. `grant` means the folders the person already handed over ARE the authorisation: a write whose every path resolved inside a `read_write` grant proceeds without a prompt, which is what lets a scheduled download run at night with nobody sitting at the machine. `grant` widens nothing else — the host resolves and grant-checks every write path BEFORE it reads this field, so a path outside every grant is still `grant_miss` and a symlink that escapes a root is still refused, and a delete or an outbound send still asks a person. So there is still no value that approves an effect the grants do not already cover.
   */
  write_effects: "ask" | "deny" | "grant";
  /**
   * Whether the machine may fall back to reading the screen when the accessibility tree does not expose a control. Off by default.
   */
  allow_vision_fallback?: boolean;
  /**
   * How long the native approval window waits. On expiry the job degrades to a resolvable state instead of proceeding unapproved.
   */
  overlay_timeout_s?: number | null;
}
/**
 * Detached signature over the canonical JSON form of this pack with `signature` removed. Both sides must serialise canonically or verification fails for the wrong reason.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "PolicyPackSignature".
 */
export interface PolicyPackSignature {
  /**
   * EdDSA only. The edge layer has its own signing key; it deliberately does not reuse the shared vault key, so one compromised pod cannot mint policy for every machine.
   */
  alg: "Ed25519";
  kid: string;
  /**
   * base64url, unpadded.
   */
  sig: string;
}
/**
 * Dispatch and report, same body both ways. Server to device carries a queued job; device to server carries the same job with progress or its terminal state, which is what the gateway turns into the single workflow signal. Using one body in both directions is deliberate: there is no second 'job result' shape that could drift from the job itself.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameJob".
 */
export interface EdgeFrameJob {
  v: EdgeFrameVersion;
  t: "job";
  seq: EdgeFrameSeq;
  job: EdgeJob;
  /**
   * Artifacts the machine produced, sent with the terminal report: names, hashes, sizes and object keys — never file bytes. Its own schema (evidence-manifest) is added to contracts/schemas/ by the task that implements the Cowork host; it is referenced loosely here so this stage does not invent a shape the host has not been written against yet.
   */
  evidence_manifest?: {} | null;
}
/**
 * ONE unit of work handed to a paired user workstation. This file is the single owner of the job shape (B-P1-03): the Edge Gateway (Rust), the Cowork host (Rust), the Temporal worker (Python) and the portal (TypeScript) all use types generated from here, so no side hand-writes a second copy. Field names and value sets mirror the edge_jobs table exactly (SDD ch.5 §5.3) — if one changes, both change in the same merge request. Server->device frames carry a freshly dispatched job; device->server frames carry the same job with its progress or terminal state filled in.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJob".
 */
export interface EdgeJob {
  job_id: EdgeJobId;
  /**
   * The shift ('Ca làm') this job belongs to. For a job that belongs to no shift (`replay_test`, `session_probe`, and `open_login` raised from a probe) the `edge_jobs.run_id` column is NULL and no fake run exists; on the wire this field then carries the job's correlation id (`test_replay_id` or `probe_id`) so it stays a non-empty string for every consumer. A consumer MUST branch on `kind` (or on `test_replay_id` / `probe_id` being set) before treating it as a shift — e.g. the gateway never signals a workflow for these jobs.
   */
  run_id: string;
  /**
   * Step within the workflow definition. (run_id, step_id) is unique, so a retry never forks into two jobs.
   */
  step_id: string;
  /**
   * Null until the gateway picks a machine. Set means the job is pinned to that machine.
   */
  device_id?: string | null;
  /**
   * Keycloak `sub` the job may run for when no device is pinned — any active device of that person can lease it.
   */
  user_scope?: string | null;
  kind: EdgeJobKind;
  /**
   * Which Chrome profile the machine runs this job in (spec teach-recorded-workflow-e2e R-20). The server always sets it on `replay_web`, `replay_test`, `session_probe` and `open_login`; a host that knows R-20 refuses such a job without it with `profile_missing` (fail-loud, never a guess). Optional on the wire so jobs from an older server and file/desktop kinds stay valid.
   */
  profile?: EdgeJobProfile | null;
  /**
   * Set on `replay_test` only: the `edge_test_replays` row this job proves (spec D-6). A test replay is NOT a run — no `runs` row exists; `run_id` on the wire then carries this same id.
   */
  test_replay_id?: string | null;
  /**
   * The `device_session_probes` row (spec D-11): always set on `session_probe` and on `open_login` (an `open_login` is raised from a probe only — a shift parked in `awaiting_login` shows the person the sign-in box instead; review DEV-14). When set, `run_id` on the wire carries this id.
   */
  probe_id?: string | null;
  /**
   * Inputs already resolved by the server. Never carries a plaintext secret: a secret destined for the machine is sealed to the device public key before it enters the payload. The per-kind payload shape is owned by the task that implements that kind (ch.4 / ch.5) and is added HERE, in $defs, rather than in a second schema. Every payload carries `level` — the step's delegation level (integer 0–5, the scale of PolicyPack.max_level) — see $defs/EdgeJobLevel; set by the server (`edge_dispatch`: the step's `inputs.level`, else the per-kind default, else the dispatch is refused); the host denies a job above the pack's `max_level` and treats a missing level as 5 (fail-closed). A recorded form submit (spec mcp-enablement R-13) also carries `confirm` — see $defs/EdgeJobWriteConfirm: the only way such a job runs past the ceiling is a server-signed EdgeWriteApprovalRef (edge-frame.schema.json) for exactly this summary. A `replay_web` / `replay_test` job whose recording has a `download` step also carries `download_dir` — see $defs/EdgeJobDownloadDir.
   */
  payload: {
    [k: string]: unknown;
  };
  status: EdgeJobStatus;
  /**
   * Highest device->server frame sequence accepted for this job. 64-bit, so it never wraps. The server drops a report at or below it as a duplicate (the internal report answers `accepted: false, duplicate: true`, nothing is re-applied or re-audited) — not an error. Reset to 0 when the job is requeued, because device->server sequences are per machine; the machine-wide high-water mark is `edge_devices.seq_in`.
   */
  seq_last?: number;
  result_ref?: EdgeJobResultRef | null;
  /**
   * Terminal failure reason. Redacted before it is stored.
   */
  error?: string | null;
  /**
   * Why the job degraded instead of failing outright — for example `login_required`, `grant_miss`, `approval_timeout`. A degraded job is resolvable by a person, not a dead end.
   */
  degrade_reason?: string | null;
  /**
   * Version of the policy pack the machine enforced for this job. Pinned into evidence so a decision can be replayed against the rules that were actually in force.
   */
  policy_version?: number | null;
  /**
   * Hash of the enforcer's allow/ask decision input, written into evidence (ch.4 §4.7 step 7).
   */
  decision_hash?: EdgeJobSha256Hex | null;
  /**
   * Hard deadline. Past it the gateway degrades the job rather than waiting forever.
   */
  timeout_at: string;
  created_at?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
}
/**
 * Browser profile rule (spec teach-recorded-workflow-e2e R-20, B 2026-10-21). `default` = the person's own everyday Chrome profile — used for a machine step that runs once (not inside a map), so a site the person is already signed in to never asks again. `isolated` = a Cowork-managed profile (its own `--user-data-dir`, mode 0700 in the Cowork data area) for ONE row of a map step whose rows are different accounts: never shared between rows, kept across runs (one sign-in per period), deleted when the row or the workflow is deleted. The host refuses an `isolated` job whose profile cannot run the Cowork extension with `profile_unavailable` and never falls back to the default profile.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobProfile".
 */
export interface EdgeJobProfile {
  mode: "default" | "isolated";
  /**
   * Required when `mode` = `isolated`, null for `default` (the host refuses a mismatch with `profile_missing`). `sha256(tenant, workflow_id, step_id, row_key)` computed by the server — an opaque hash, NEVER an account name, branch name or login. The host uses it as the profile directory name.
   */
  key?: EdgeJobSha256Hex | null;
  /**
   * Label the host shows on the sign-in prompt (`Đăng nhập cho: Đà Nẵng`) — the param-set row label, business data, never a credential.
   */
  label?: string | null;
}
/**
 * Where the job's output landed in the object store. The bytes never travel through the control channel.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobResultRef".
 */
export interface EdgeJobResultRef {
  object_key: string;
  sha256: EdgeJobSha256Hex;
  bytes: number;
}
/**
 * Either side confirming it durably took a sequence. Unacknowledged frames stay in the per-device outbox, so pulling the network cable loses nothing. **Durably** is the whole content of this frame, and it is a promise about disk, not about memory: the sender may only ack once the frame survives its own process dying — the machine writes the job and the sequence mark to its job journal and fsyncs them first (`apps/cowork/src-tauri/src/journal.rs`, ordered by `supervisor::take_durably_then_ack`). Acking a frame that is only in RAM hands away the other side's only copy: the server retires the outbox entry, nothing ever reports the job, and the run waits for `timeout_at`. A machine that cannot write the job down does NOT ack it; it reports the job failed instead, so the run ends with a reason. After a restart the machine sends a terminal report for every job its journal still owes one for (`error = "host_restarted"`), and the durable sequence mark is what keeps an already-handled frame from being handled twice.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameAck".
 */
export interface EdgeFrameAck {
  v: EdgeFrameVersion;
  t: "ack";
  seq: EdgeFrameSeq;
  /**
   * Set when the acknowledgement is about one job's frame.
   */
  job_id?: string | null;
}
/**
 * Device to server on a short timer: renews the lease and keeps the connection alive through proxies. Missing heartbeats expire the lease, and the machine reconnects to whichever pod is available. Any further members belong in THIS schema, not in an ad-hoc extension.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameHeartbeat".
 */
export interface EdgeFrameHeartbeat {
  v: EdgeFrameVersion;
  t: "heartbeat";
  sent_at?: string | null;
  /**
   * How many jobs the machine currently holds — lets the gateway notice a stuck host without asking.
   */
  jobs_in_flight?: number | null;
}
/**
 * Server to device: policy changed, apply this pack now. Pushing it instead of waiting for the next poll is what makes a tightened rule take effect in seconds.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFramePolicyPack".
 */
export interface EdgeFramePolicyPack {
  v: EdgeFrameVersion;
  t: "policy_pack";
  seq: EdgeFrameSeq;
  policy_pack: PolicyPack;
}
/**
 * Device to server when the local enforcer decides a job needs a person: the server mirrors it as a human task so the same approval is visible in the portal and in the machine's native window. Approving on either surface resolves both. `level` is the job's delegation level and `effect` is what the job would do if approved — together they are why approval is being asked for.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameApprovalRequest".
 */
export interface EdgeFrameApprovalRequest {
  v: EdgeFrameVersion;
  t: "approval_request";
  seq: EdgeFrameSeq;
  job_id: string;
  kind: EdgeJobKind;
  level: PolicyPackDelegationLevel;
  effect: EdgeFrameEffect;
  /**
   * Plain-language description of the action shown to the person. Redacted; never raw page content.
   */
  summary: string;
  /**
   * Files or folders the job would touch, already checked against the grants.
   */
  paths?: string[];
  /**
   * Web origin for a browser job.
   */
  origin?: string | null;
  /**
   * Target application for a desktop job.
   */
  app_id?: string | null;
  decision_hash?: EdgeJobSha256Hex;
  /**
   * When the request lapses. On expiry the job degrades to a resolvable state; it never proceeds unapproved.
   */
  expires_at?: string;
}
/**
 * Server to device: a person decided. The machine continues or cancels — it does not re-evaluate the decision, and it will not accept a result whose arguments differ from the request it raised.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameApprovalResult".
 */
export interface EdgeFrameApprovalResult {
  v: EdgeFrameVersion;
  t: "approval_result";
  seq: EdgeFrameSeq;
  job_id: string;
  decision: "approved" | "rejected" | "expired";
  /**
   * Keycloak `sub` of the approver.
   */
  decided_by?: string | null;
  decided_at?: string | null;
  human_task_id?: string | null;
  /**
   * Echo of the hash from the request. A mismatch means the arguments changed after the person approved, so the machine must refuse.
   */
  decision_hash?: EdgeJobSha256Hex | null;
  reason?: string | null;
  /**
   * Spec mcp-enablement R-13. Present only with `decision = approved` for a job whose level is above the pack's `max_level` (a recorded form submit, L3): the server-signed reference that is the ONLY thing letting the host run that job past its ceiling. The host verifies it on its own (pinned key, bindings, expiry) — an approved result without a valid reference is refused (`write_ref_invalid`), never trusted on the strength of `decision`.
   */
  approval_ref?: EdgeWriteApprovalRef | null;
}
/**
 * Spec mcp-enablement R-13 (B 2026-10-21, OQ-R8-1). A person (or their standing approval) said yes to ONE write on ONE machine: the server signs this, the host checks it before it lets a job above the pack's `max_level` do its submit. Signed like a policy pack, with the same Edge signing key (`services/runtime/devices/credentials.sign_bytes`) and the same canonical form (`policy_pack.canonical_json` ⇄ host `policy.rs::canonical_json`): Ed25519 over the object WITHOUT its `signature` member, sorted keys, no whitespace, UTF-8 kept. Every binding is checked by the host against the job it is running: `job_id`/`run_id`/`step_id` = the job, `device_id` = this machine, `level` = `payload.level`, `summary_hash` = `payload.confirm.summary_hash` = SHA-256 of the canonical summary the machine actually filled, `expires_at` in the future.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeWriteApprovalRef".
 */
export interface EdgeWriteApprovalRef {
  v: 1;
  /**
   * The confirmation row (`edge_write_confirmations.confirmation_id`) this reference was issued for — manual or automatic, every write has one, so the stored form summary is always findable from the job.
   */
  approval_id: string;
  tenant_id: string;
  job_id: string;
  run_id: string;
  step_id: string;
  device_id: string;
  level: EdgeJobLevel;
  summary_hash: EdgeJobSha256Hex;
  /**
   * `manual` = a person pressed Xác nhận for this run; `standing` = issued automatically under a standing approval (`standing_id`) for this workflow step, user and machine.
   */
  mode: "manual" | "standing";
  standing_id?: string | null;
  issued_at: string;
  /**
   * A reference is single-use and short-lived: past this the host refuses it even if everything else matches.
   */
  expires_at: string;
  signature: {
    alg: "Ed25519";
    kid: string;
    /**
     * base64url Ed25519 signature.
     */
    sig: string;
  };
}
/**
 * Server to device: this credential is dead. The socket closes, running jobs degrade, and the host wipes the sealed secrets it held. Revocation also drops the identity-provider session, otherwise a lost laptop keeps calling the API as its user.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeFrameRevoke".
 */
export interface EdgeFrameRevoke {
  v: EdgeFrameVersion;
  t: "revoke";
  device_id: string;
  /**
   * Key id of the revoked device credential.
   */
  kid: string;
  reason?: string | null;
}
/**
 * Process IR v2.1 (spec teach-compose-v2 R-1, D-2; v2.1 = D-29, R-17/R-20) — the typed intermediate representation of a process taught by chat. The LLM only FILLS elements of this closed schema (one small extraction call per element kind); it never writes nodes or edges. The DAG is produced by the deterministic IR compiler (D-5, `compile_ir`), whose node id is the IR element id, so ids stay stable across clarification patches. Every element except Question carries `evidence[]` (minItems 1): an element without evidence is never compiled. Turn evidence is a verbatim `quote` of the teacher's instruction text of one chat turn; `start`/`end` are NOT written by the model — the IR assembler computes them deterministically by substring match on the REDACTED instruction text of that turn (the same text the model saw), which is why they are optional here and absent from the narrowed request-time schema. Column names, normalizer names and channel names are plain strings in this static contract; the request-time schema injects their enums. Persisted (v2 sessions only) at `team_sessions.data.process_ir = {ir: ProcessIr, patches: [...]}` (D-20). v2.1 adds two OPTIONAL, platform-owned fields on the four skill elements (Source, Step, Output, Notification): `letter` (the stable display letter, D-21) and `review` (the skill state of the teaching loop, D-22). Neither is ever written by the model: the request-time extraction schema strips them and the element/IR digests ignore them. A reader accepts `ir_version` 2.0 and 2.1; a 2.0 document is upgraded deterministically (assemble.upgrade_ir: version → 2.1, letters assigned in topological order). Every object is closed (`additionalProperties: false`) — asserted by services/tests/test_process_ir_schema.py, which also asserts no `nodes`/`edges` field exists anywhere in the IR.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIr".
 */
export interface ProcessIr {
  /**
   * Shape version of this contract. Writers emit 2.1; a reader accepts 2.0 and 2.1 (2.0 is upgraded deterministically, never rejected) and refuses any other value.
   */
  ir_version: "2.0" | "2.1";
  /**
   * Where the data comes from, each with its columns (the stream headers).
   */
  sources: ProcessIrSource[];
  /**
   * Processing steps in compile order (node order follows this list — D-5).
   */
  steps: ProcessIrStep[];
  /**
   * Declared deliverables only. Empty = no report node (R-8b).
   */
  outputs: ProcessIrOutput[];
  notifications: ProcessIrNotification[];
  /**
   * Only sentences classified as asking for approval (intent `approve`, D-9).
   */
  approvals: ProcessIrApproval[];
  params: ProcessIrParam[];
  /**
   * Open clarification questions, each tied to one element (R-9).
   */
  questions: ProcessIrQuestion[];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrSource".
 */
export interface ProcessIrSource {
  id: string;
  name?: ProcessIrLabel;
  acquire: ProcessIrAcquire;
  map_over?: ProcessIrMapSpec;
  /**
   * Page-reader profile id (H3, `services/runtime/page_readers/profiles/<id>.json`) of a `device_recording` source that captures a page: the compiler sets it on the device fetch op, so the captured page becomes its one-row read table (H4). Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`).
   */
  page_reader?: string;
  sample_file?: ProcessIrLabel;
  /**
   * Stream headers; they become the injected `RuleIrCol.col` enum for steps reading this source.
   */
  columns?: ProcessIrColumnName1[];
  letter?: ProcessIrSkillLetter;
  review?: ProcessIrSkillReview;
  evidence: ProcessIrEvidenceList;
}
/**
 * The source is acquired once per value of a parameter (a map around the device step + a concat merge with `expected_parts`).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrMapSpec".
 */
export interface ProcessIrMapSpec {
  /**
   * `key` of the iterated parameter (a ProcessIrParam whose param.mode is `iterate`).
   */
  over_param: string;
  /**
   * Values named by the teacher, when given.
   */
  values?: ProcessIrLabel[];
  /**
   * Number of parts the fan-in merge must receive; defaults to len(values) at compile time.
   */
  expected_parts?: number;
  from_input?: ProcessIrElementRef;
  column?: ProcessIrColumnName;
  /**
   * Absent = `fail` (the compiler's default). `fail` = one failed item fails the step; `collect` = a failed item becomes a failure part and the run ends `partially_failed` (OQ-2). Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`).
   */
  on_item_error?: "fail" | "collect";
}
/**
 * Teaching-loop review of one skill element (IR 2.1, D-22). Platform-owned: set only through a typed IrEdit (lock / unlock / invalidate, D-25), never by the model. Invariant enforced by the skill loop (not expressible for every generator): state `locked` ⇒ test_digest, locked_at and locked_by present.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrSkillReview".
 */
export interface ProcessIrSkillReview {
  state: ProcessIrSkillState;
  test_digest?: ProcessIrDigest;
  /**
   * When the teacher locked the skill (UTC ISO 8601).
   */
  locked_at?: string;
  /**
   * Actor (user id) who locked the skill.
   */
  locked_by?: string;
  stale_reason?: ProcessIrSkillStaleReason;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrTurnEvidence".
 */
export interface ProcessIrTurnEvidence {
  /**
   * Index of the chat turn whose instruction text is quoted.
   */
  turn: number;
  /**
   * Verbatim substring of that turn's redacted instruction text (never of a pasted data block — `ir_evidence_in_data`).
   */
  quote: string;
  /**
   * Character offset of `quote` in the redacted instruction text. Computed by the IR assembler, never by the model.
   */
  start?: number;
  /**
   * Exclusive end offset (start + len(quote)). Computed by the IR assembler, never by the model.
   */
  end?: number;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrCellEvidence".
 */
export interface ProcessIrCellEvidence {
  /**
   * Sample file name as attached to the session.
   */
  file: string;
  /**
   * 0-based data row index (header excluded).
   */
  row: number;
  /**
   * Header of the cell's column.
   */
  column: string;
}
/**
 * One processing step. `rule` (Rule IR) carries the cleaning logic of kind `clean`; `join` is required for kind `join` and `reconcile` for kind `reconcile` (validator, not expressible here).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrStep".
 */
export interface ProcessIrStep {
  id: string;
  name?: ProcessIrLabel;
  kind: ProcessIrStepKind;
  /**
   * Ids of the sources / steps this step reads, in order.
   *
   * @minItems 1
   */
  inputs: [ProcessIrElementRef1, ...ProcessIrElementRef1[]];
  rule?: RuleIr;
  join?: ProcessIrJoinSpec;
  reconcile?: ProcessIrReconcileSpec;
  letter?: ProcessIrSkillLetter;
  review?: ProcessIrSkillReview;
  evidence: ProcessIrEvidenceList;
}
/**
 * Rule IR (spec teach-compose-v2 R-2, D-3) — a CLOSED, typed AST for one cleaning rule of a teach session: an ordered list of row steps whose conditions and expressions are built only from the node kinds below. The LLM fills this shape; it never writes a predicate string. The deterministic Rule IR compiler (D-4) lowers it onto the EXISTING executor vocabulary (transform rules keep_rows/drop_rows/rename/derive/normalize/dedupe/select, op aggregate; expression engine incl. dt_add_days and the run_date context). Column names and normalizer names are plain strings here: the request-time schema sent to the model narrows `RuleIrCol.col` to the stream's headers and `RuleIrNormalize.normalizer` to the executor's normalizer table (injected enums). `clamp` is `max(min(…))`; there is no separate node. Adding a node kind is a contract change plus a short ADR (D-19). Every object is closed (`additionalProperties: false`) — asserted by services/tests/test_process_ir_schema.py.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIr".
 */
export interface RuleIr {
  /**
   * Row steps applied IN THIS ORDER (transform / aggregate interleave as written — D-4).
   *
   * @minItems 1
   */
  steps: [RuleIrRowStep, ...RuleIrRowStep[]];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrKeepRows".
 */
export interface RuleIrKeepRows {
  keep_rows: RuleIrCond;
}
/**
 * Binary comparison. For `in`, `right` is a `lit` holding a list.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrCmp".
 */
export interface RuleIrCmp {
  cmp: RuleIrCmpOp;
  left: RuleIrExpr;
  right: RuleIrExpr;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrCol".
 */
export interface RuleIrCol {
  col: RuleIrColumnName;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrLit".
 */
export interface RuleIrLit {
  lit: RuleIrLitValue;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrRunDate".
 */
export interface RuleIrRunDate {
  /**
   * The run's business date, bound by the executor in the transform context (never the wall clock at compile time).
   */
  run_date: true;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrDateAdd".
 */
export interface RuleIrDateAdd {
  date_add: RuleIrDateAddArgs;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrDateAddArgs".
 */
export interface RuleIrDateAddArgs {
  x: RuleIrExpr;
  /**
   * Signed day offset (lowered to dt_add_days).
   */
  days: number;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrArith".
 */
export interface RuleIrArith {
  op: RuleIrArithOp;
  /**
   * Folded left to right: sub(a, b, c) = (a − b) − c.
   *
   * @minItems 2
   */
  args: [RuleIrExpr, RuleIrExpr, ...RuleIrExpr[]];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrMinMax".
 */
export interface RuleIrMinMax {
  fn: RuleIrMinMaxFn;
  /**
   * @minItems 2
   */
  args: [RuleIrExpr, RuleIrExpr, ...RuleIrExpr[]];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrIf".
 */
export interface RuleIrIf {
  if: RuleIrCond;
  then: RuleIrExpr;
  else: RuleIrExpr;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrTest".
 */
export interface RuleIrTest {
  test: RuleIrTestOp;
  arg: RuleIrExpr;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrAnd".
 */
export interface RuleIrAnd {
  /**
   * @minItems 2
   */
  and: [RuleIrCond, RuleIrCond, ...RuleIrCond[]];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrOr".
 */
export interface RuleIrOr {
  /**
   * @minItems 2
   */
  or: [RuleIrCond, RuleIrCond, ...RuleIrCond[]];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrNot".
 */
export interface RuleIrNot {
  not: RuleIrCond;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrDropRows".
 */
export interface RuleIrDropRows {
  drop_rows: RuleIrCond;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrSelectColumns".
 */
export interface RuleIrSelectColumns {
  /**
   * Columns kept, in output order.
   *
   * @minItems 1
   */
  select_columns: [RuleIrColumnName, ...RuleIrColumnName[]];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrRename".
 */
export interface RuleIrRename {
  /**
   * @minItems 1
   */
  rename: [RuleIrRenamePair, ...RuleIrRenamePair[]];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrRenamePair".
 */
export interface RuleIrRenamePair {
  from: RuleIrColumnName;
  to: RuleIrColumnName;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrDerive".
 */
export interface RuleIrDerive {
  derive: RuleIrDeriveSpec;
}
/**
 * `as` = target column (new or overwritten).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrDeriveSpec".
 */
export interface RuleIrDeriveSpec {
  as: RuleIrColumnName;
  expr: RuleIrExpr;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrNormalize".
 */
export interface RuleIrNormalize {
  normalize: RuleIrNormalizeSpec;
}
/**
 * Normalize one column with one executor normalizer; `as` omitted = in place.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrNormalizeSpec".
 */
export interface RuleIrNormalizeSpec {
  column: RuleIrColumnName;
  /**
   * Executor normalizer name. Narrowed to the executor's normalizer table in the request-time schema; a name outside it is a business-check question (D-8), never silently dropped.
   */
  normalizer: string;
  as?: RuleIrColumnName;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrDedupe".
 */
export interface RuleIrDedupe {
  dedupe: RuleIrDedupeSpec;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrDedupeSpec".
 */
export interface RuleIrDedupeSpec {
  /**
   * Key columns; empty = whole row.
   */
  keys: RuleIrColumnName[];
  keep: RuleIrDedupeKeep;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrAggregate".
 */
export interface RuleIrAggregate {
  aggregate: RuleIrAggregateSpec;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrAggregateSpec".
 */
export interface RuleIrAggregateSpec {
  /**
   * Grouping columns; empty = one global row.
   */
  group_by: RuleIrColumnName[];
  /**
   * @minItems 1
   */
  measures: [RuleIrMeasure, ...RuleIrMeasure[]];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RuleIrMeasure".
 */
export interface RuleIrMeasure {
  col: RuleIrColumnName;
  fn: RuleIrAggFn;
  as: RuleIrColumnName;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrJoinSpec".
 */
export interface ProcessIrJoinSpec {
  /**
   * @minItems 1
   */
  left_on: [ProcessIrColumnName1, ...ProcessIrColumnName1[]];
  /**
   * @minItems 1
   */
  right_on: [ProcessIrColumnName1, ...ProcessIrColumnName1[]];
  how: ProcessIrJoinHow;
  key_normalize?: ProcessIrKeyNormalizer[];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrReconcileSpec".
 */
export interface ProcessIrReconcileSpec {
  /**
   * Reconciliation key columns; must cover every key column in the evidence (R-7a).
   *
   * @minItems 1
   */
  keys: [ProcessIrColumnName1, ...ProcessIrColumnName1[]];
  /**
   * @minItems 1
   */
  compare_fields: [ProcessIrColumnName1, ...ProcessIrColumnName1[]];
  key_normalize?: ProcessIrKeyNormalizer[];
  /**
   * Absolute tolerance; must equal the quoted amount (R-7b).
   */
  tolerance?: number;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrOutput".
 */
export interface ProcessIrOutput {
  id: string;
  name: ProcessIrLabel;
  format: ProcessIrOutputFormat;
  input: ProcessIrElementRef1;
  /**
   * Report projection; omitted = every column of the input.
   */
  columns?: ProcessIrColumnName1[];
  template?: ProcessIrOutputTemplate;
  letter?: ProcessIrSkillLetter;
  review?: ProcessIrSkillReview;
  evidence: ProcessIrEvidenceList;
}
/**
 * The workbook an xlsx Output writes into: a COPY of the run file of the upload source `source` (compiled to the report deliverable `template`, `input` = that source's run-input name — `operation_kinds.schema.json` `params_report.deliverables[].template` validates the rest). Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrOutputTemplate".
 */
export interface ProcessIrOutputTemplate {
  source: ProcessIrElementRef2;
  /**
   * Absent = `fill` (the deliverable's default).
   */
  mode?: "fill" | "update_by_key";
  sheet?: string;
  sheet_pattern?: string;
  key?: ProcessIrTemplateKey;
  /**
   * @minItems 1
   */
  set?: [ProcessIrTemplateSet, ...ProcessIrTemplateSet[]];
  stamp?: ProcessIrTemplateStamp;
  note?: ProcessIrTemplateNote;
}
/**
 * Which row a record updates (`update_by_key`): `from` = the frame column holding `r<excel_row>`.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrTemplateKey".
 */
export interface ProcessIrTemplateKey {
  header?: string | null;
  from: string;
  kind: "sheet_row";
}
/**
 * One cell per row: column `header` ← frame field `from` (+ its `__approx`/`__reason` columns); `label` = the diff label.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrTemplateSet".
 */
export interface ProcessIrTemplateSet {
  header: string;
  from: string;
  approx_from?: string;
  reason_from?: string;
  label?: string;
  /**
   * `text` ⇒ the cell is written as text (no number rules, formula-guarded); absent ⇒ number.
   */
  kind?: "number" | "text";
}
/**
 * Time column stamped when at least one number of the row was written.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrTemplateStamp".
 */
export interface ProcessIrTemplateStamp {
  header: string;
}
/**
 * Note column (✅/⚠/❌ per row); `create` adds it after the last header when absent.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrTemplateNote".
 */
export interface ProcessIrTemplateNote {
  header: string;
  /**
   * Absent = false.
   */
  create?: boolean;
}
/**
 * A notification. `after` omitted = end of the flow. Recipients are resolved through notify_recipient_policy, never taken from sample cells (R-13).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrNotification".
 */
export interface ProcessIrNotification {
  id: string;
  /**
   * Channel name from the channel registry (data); the evidence must contain a phrase matching it (R-8c).
   */
  channel: string;
  /**
   * Recipients as named in the instruction; resolved through notify_recipient_policy, never taken from sample cells (R-13).
   */
  recipients?: ProcessIrLabel[];
  after?: ProcessIrElementRef1;
  letter?: ProcessIrSkillLetter;
  review?: ProcessIrSkillReview;
  evidence: ProcessIrEvidenceList;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrApproval".
 */
export interface ProcessIrApproval {
  id: string;
  /**
   * Only `approve` is kept; notify/output/none sentences are not approvals (D-9).
   */
  intent: "approve";
  before_step: ProcessIrElementRef1;
  approver?: ProcessIrLabel;
  evidence: ProcessIrEvidenceList;
}
/**
 * A process parameter; `param` is the SAME type as a recording parameter, not redefined (D-2).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrParam".
 */
export interface ProcessIrParam {
  id: string;
  param: RecordingParam;
  evidence: ProcessIrEvidenceList;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RecordingParam".
 */
export interface RecordingParam {
  /**
   * Machine name, ASCII identifier — new keys are snake_case (rules §13.1 — never a transliterated label); upper-case letters are accepted only so legacy placeholder keys such as `from_Date` stay readable and editable (spec teach-recorded-workflow-e2e D-19, S1-I). Becomes the workflow input name and the `{{key}}` placeholder of the bound step.
   */
  key: string;
  /**
   * Display label in the product language (`Từ ngày`).
   */
  label: string;
  type: RecordingParamType;
  /**
   * Output format typed into the page for `date` / `datetime` (`dd/MM/yyyy`, `dd/MM/yyyy HH:mm`); ignored for other types. Values travel ISO 8601 and are formatted only when substituted into the step.
   */
  format?: string | null;
  /**
   * Allowed values when `type` = `enum` (required non-empty then; validator). A value outside the list is `param_invalid`.
   *
   * @maxItems 200
   */
  enum_values?: string[] | null;
  required: boolean;
  mode: RecordingParamMode;
  /**
   * `fixed`: the value always used. `runtime`: pre-filled in the run form. `relative`: a RecordingParamRelative resolved at each firing in the schedule's time zone (Q2 default for `date_from`/`date_to` = last month: `M-1:SOM` / `M-1:EOM`). `iterate`: unused — the value comes from the map's param-set row.
   */
  default?: string | number | boolean | RecordingParamRelative | null;
  /**
   * Inclusive lower bound for `number` / `integer`.
   */
  min?: number | null;
  /**
   * Inclusive upper bound for `number` / `integer`.
   */
  max?: number | null;
  /**
   * Which recorded step receives the value. A parameter with neither `bind` nor `check` is refused (validator: it would do nothing).
   */
  bind?: RecordingParamBind | null;
  /**
   * Account check (R-8): the value read from the page at `step_seq` must satisfy `op` against this parameter's value, else the replay stops with `account_mismatch` before any download.
   */
  check?: RecordingParamCheck | null;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RecordingParamRelative".
 */
export interface RecordingParamRelative {
  /**
   * Grammar of `services/runtime/relative_date.py`: `<UNIT D|W|M|Y><±N>[:ANCHOR]` plus the aliases of `recording_params._RELATIVE_ALIASES`. Last month = `M-1:SOM` … `M-1:EOM`.
   */
  relative: string;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RecordingParamBind".
 */
export interface RecordingParamBind {
  /**
   * `seq` of the recorded step (stable within one recording version; a new version re-validates every bind).
   */
  step_seq: number;
  /**
   * Which attribute of the step is substituted: the typed/selected `value`, or the `url` of a navigate step.
   */
  field: "value" | "url";
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RecordingParamCheck".
 */
export interface RecordingParamCheck {
  /**
   * `seq` of a read step after the sign-in boundary whose text is compared.
   */
  step_seq: number;
  /**
   * Comparison after trimming and Unicode NFC normalisation; case-sensitive.
   */
  op: "equals" | "contains";
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "ProcessIrQuestion".
 */
export interface ProcessIrQuestion {
  id: string;
  element_id: ProcessIrElementRef1;
  reason: ProcessIrPendingReason;
  /**
   * Question shown to the teacher, product language.
   */
  text: string;
}
/**
 * Typed dynamic-parameter schema of ONE recording (spec teach-recorded-workflow-e2e D-5, R-5) — stored in `skill_recordings.dynamic_param_config` (JSONB, no new column) and served by `GET/PUT /recordings/{recording_id}/params`. ONE validator owns it (`services/runtime/recording_params.py`); the run form, the schedule, the chat form card and the map step all read this same object, so a parameter is typed once and checked in one place. `schema_version` 2 is this shape; the validator still READS the legacy v1 shape (`params[] = {key, mode: fixed|runtime|relative, value?, relative?}` or a bare list of names) and upgrades it on the next write. Values are business data (dates, branch codes, expected account labels) — never a password, OTP or captcha: sign-in is done by the person in their own browser (R-8) and a recording never stores the value of a password field.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RecordingParamSchema".
 */
export interface RecordingParamSchema {
  /**
   * Shape version. 2 = typed (this file).
   */
  schema_version: 2;
  /**
   * Declared parameters, in display order. `key` is unique within the array (validator, not expressible here).
   *
   * @maxItems 50
   */
  params: RecordingParam[];
  /**
   * What a correct test replay (R-6) produces. The deterministic diff expected ↔ actual is computed from this; null = only 'every step ran' is checked.
   */
  expectations?: RecordingParamExpectations | null;
}
/**
 * Declared at teach time (proposed from the sample file the person attached, editable). The diff is deterministic (spec D-6).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "RecordingParamExpectations".
 */
export interface RecordingParamExpectations {
  /**
   * Kind of the downloaded file; null = not checked.
   */
  file_kind?: "xlsx" | "xls" | "csv" | "pdf" | "json" | null;
  /**
   * Header names that must be present after `load_download_frame` (exact match after trim).
   *
   * @maxItems 200
   */
  required_columns?: string[];
  /**
   * Inclusive bounds on data rows; a null bound is open.
   */
  row_range?: {
    min?: number | null;
    max?: number | null;
  } | null;
  /**
   * True when every parameter with a `check` must pass for the replay to pass.
   */
  account_check?: boolean;
}
/**
 * Versioned, schema-validated description of ONE skill's detailed work. It captures requirement logic as PARAMETERS (merging six files becomes expected_parts: 6 plus on_missing_part: 'fail') rather than as prose labels, so the runtime can execute it faithfully and the trial can assert the acceptance criteria instead of a human eyeballing the output. This is the AgentOS successor of the v2 `agent_spec`: a node is a SKILL, not a persona — personas live only on workers.display_name (spec D-4b). Stored in skill_versions.spec_json; a published version is immutable, so a change always produces a new version.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "SkillSpec".
 */
export interface SkillSpec {
  /**
   * Identifier of this skill WITHIN a workflow definition — the key other steps bind to. This is not the skills table row id used on the /skills paths; that one is server-generated and opaque. Keeping them distinct is deliberate: the definition-local name has to stay stable and readable inside a definition, while the row id has to stay globally unique.
   */
  skill_id: string;
  /**
   * Human-readable name of the work. A skill never carries a person's name.
   */
  name: string;
  /**
   * Authoring vocabulary for what kind of work this is — what v2 called an archetype. Validated DYNAMICALLY in the semantic layer against the persisted skill-type registry, deliberately NOT a static enum here, so a newly approved skill type works without a contract bump.
   */
  skill_type: string;
  /**
   * One sentence on why this skill exists, shown to the person reviewing it.
   */
  mission?: string;
  /**
   * Explicit tool allow-list. When omitted the skill inherits its skill type's default tools. Deny-by-default: a tool outside the resolved list is rejected both when the spec is captured and again at runtime, so an edit cannot quietly widen reach.
   */
  allowed_tools?: string[];
  /**
   * Everything the skill needs before it can run. An input that cannot be resolved produces a resolvable error for a person, not a guess.
   */
  inputs: SkillSpecInput[];
  /**
   * What the skill produces. At least one, otherwise the step cannot be verified or chained.
   *
   * @minItems 1
   */
  outputs: [SkillSpecOutput, ...SkillSpecOutput[]];
  /**
   * The ordered deterministic steps this skill performs. Each item is validated server-side against the operation-kind catalog (today services/runtime/specs/schemas/operation_kinds.schema.json), which stays the single owner of the operation vocabulary and moves into contracts/schemas/ as one unit in its own task. It is referenced loosely here rather than copied, because a second copy of that catalogue is exactly the drift this directory exists to prevent.
   *
   * @minItems 1
   */
  operations: [SkillSpecOperation, ...SkillSpecOperation[]];
  iteration?: SkillSpecIteration;
  /**
   * Deterministic checks the trial asserts. This is how a skill is proven, instead of trusting that it looked right once.
   */
  acceptance_criteria?: SkillSpecAcceptanceCriterion[];
  code_gen?: SkillSpecCodeGen;
  provenance?: SkillSpecProvenance;
  /**
   * Spec revision counter. The published semantic version of the skill lives on the skill_versions row.
   */
  version: number;
  /**
   * Hash of the generated implementation, used to tell a real change from a re-save.
   */
  code_hash?: string;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "SkillSpecInput".
 */
export interface SkillSpecInput {
  name: string;
  type: string;
  source?: SkillSpecInputSource;
  constraint?: string;
  schema?: {};
  required?: boolean;
  description?: string;
  accept?: string | unknown[];
  default?: unknown;
  format?: string;
  values?: unknown[];
  /**
   * Workbook upload: the exact sheet to read.
   */
  sheet?: string;
  /**
   * Workbook upload: confirmed period pattern for a sheet that gets renamed every month ('*' matches one run of digits).
   */
  sheet_pattern?: string;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "SkillSpecOutput".
 */
export interface SkillSpecOutput {
  name: string;
  type: string;
  schema?: {};
}
/**
 * One deterministic operation. `kind` selects the entry in the operation-kind catalog, and the remaining members are that kind's parameters, validated against the catalog server-side.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "SkillSpecOperation".
 */
export interface SkillSpecOperation {
  kind: string;
  [k: string]: unknown;
}
/**
 * Run this skill's operations once per item in a list. Each pass's outputs are fanned out under a per-item suffix, and a failure on one item is reported rather than fatal, so one bad branch does not discard the work that succeeded.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "SkillSpecIteration".
 */
export interface SkillSpecIteration {
  /**
   * An explicit list of items, or the name of a list-typed input to iterate.
   */
  over: [string, ...string[]] | string;
  /**
   * Loop variable injected into each pass's inputs and context.
   */
  as: string;
  /**
   * Resolve a captured browser session per pass by matching this dimension.
   */
  bind_session_by?: "entity";
  /**
   * Template for the per-item output suffix; defaults to `__<item>`.
   */
  output_suffix?: string;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "SkillSpecAcceptanceCriterion".
 */
export interface SkillSpecAcceptanceCriterion {
  id: string;
  kind: SkillSpecAcceptanceKind;
  expect: string;
  /**
   * Business rules this criterion came from, so a check can be traced back to the requirement that asked for it.
   */
  source_br?: string[];
}
/**
 * Escape hatch for work the operation catalog cannot express. Off by default and visible in review, because custom code is the part no catalog check can verify.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "SkillSpecCodeGen".
 */
export interface SkillSpecCodeGen {
  escape_hatch?: boolean;
  /**
   * Runs on the cluster only. No interpreter is shipped to a user machine.
   */
  custom_python?: string | null;
}
/**
 * Where this spec came from — which business rules, which generator, how confident. Kept so a wrong result can be traced to the decision that produced the spec.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "SkillSpecProvenance".
 */
export interface SkillSpecProvenance {
  source_br?: string[];
  generated_by?: string;
  confidence?: number;
  [k: string]: unknown;
}
/**
 * Teaching-loop contracts (spec teach-compose-v2 D-29, R-17…R-23, R-27). The ROOT type is the LoopView: everything the Portal (and the simulated student, D-27) sees of a v3 teaching session — phase, cursor, one card per skill with its deterministic explanation and per-row test table, the wiring proposal and the exam result. It deliberately carries no Process IR (the student must not read it). $defs also hold the server-side IrEdit, the durable lesson state (TeachSkillLoopLessonState, D-32 — team_sessions.data.process_ir.loop) and the shared enums. Cell values are for the teacher only and never enter a prompt (R-27). Every object is closed except the explicit value maps (RowReason.values, RowKey, LessonState.skills).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoop".
 */
export interface TeachSkillLoop {
  phase: TeachSkillLoopPhase;
  /**
   * element_id of the skill being taught; null outside the skills phase or when every skill is locked.
   */
  cursor: string | null;
  ir_digest: ProcessIrDigest;
  /**
   * team_sessions draft_version — send back as expect_version on lock/unlock/confirm.
   */
  draft_version: number;
  /**
   * In proposal (topological) order.
   */
  skills: TeachSkillLoopSkillView[];
  wiring?: TeachSkillLoopWiringProposal;
  exam?: TeachSkillLoopExamResult;
  resume: TeachSkillLoopResume;
  pending_route: TeachSkillLoopPendingRoute | null;
  pending_unlock: TeachSkillLoopPendingUnlock | null;
}
/**
 * One skill card (D-29): an IR element (Source/Step/Output/Notification) with its stable letter, state, explanation and latest test.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopSkillView".
 */
export interface TeachSkillLoopSkillView {
  element_id: ProcessIrElementRef1;
  letter: ProcessIrSkillLetter;
  /**
   * IR `name`, or the platform default name of the kind when the element has none.
   */
  name: string;
  kind: TeachSkillLoopSkillKind;
  state: ProcessIrSkillState;
  stale_reason?: ProcessIrSkillStaleReason;
  /**
   * Teacher corrections applied to this skill (report only; no cap in v3, AD-SPEC4-1).
   */
  corrections: number;
  explanation: TeachSkillLoopExplanation;
  test?: TeachSkillLoopSkillTest;
  question?: ProcessIrQuestion;
  element_digest: ProcessIrDigest1;
  /**
   * Every question still open on this skill (resume shows them, R-28); `question` is the one Tím asks now.
   */
  open_questions: ProcessIrQuestion[];
}
/**
 * Tím's explanation of a skill, generated deterministically from the IR (D-24): it always describes exactly what will run.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopExplanation".
 */
export interface TeachSkillLoopExplanation {
  inputs: TeachSkillLoopExplanationInput[];
  /**
   * Deterministic verbalisation of the element's rule (process_ir/verbalize.py) — never LLM text.
   */
  rule_text: string;
  /**
   * Output columns from the compiled column schema.
   */
  output: string[];
}
/**
 * One input of a skill as the explanation names it (D-24).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopExplanationInput".
 */
export interface TeachSkillLoopExplanationInput {
  letter: ProcessIrSkillLetter;
  name: string;
  /**
   * Columns of that input the skill uses.
   */
  columns: string[];
}
/**
 * Result of running ONE skill's compiled node through the real executor on the sample rows (R-18). test_digest = sha256(element_digest ‖ input_digest ‖ run_clock); a lock must send the current one (R-20).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopSkillTest".
 */
export interface TeachSkillLoopSkillTest {
  result: TeachSkillLoopTestResult;
  test_digest: ProcessIrDigest;
  rows_before: number;
  rows_after: number;
  /**
   * True when the table was cut at EXPLAIN_MAX_ROWS or the test ran on the first SAMPLE_MAX_ROWS rows of a longer sample (rows_before of a Source = rows of the file); stated, never silent.
   */
  truncated: boolean;
  table: TeachSkillLoopTestTable;
}
/**
 * The before/after table of a skill test, at most EXPLAIN_MAX_ROWS rows (see SkillTest.truncated).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopTestTable".
 */
export interface TeachSkillLoopTestTable {
  columns: string[];
  rows: TeachSkillLoopTestRow[];
}
/**
 * One row of the before/after table of a skill test.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopTestRow".
 */
export interface TeachSkillLoopTestRow {
  /**
   * 1-based sample row number the teacher sees (the hidden __row). For a row the step creates (aggregate group, join/reconcile pair) it is the 1-based position in the step output; its source rows are in the reasons' values.
   */
  row: number;
  outcome: TeachSkillLoopRowOutcome;
  /**
   * Values in the order of table.columns.
   */
  cells: TeachSkillLoopCell[];
  /**
   * ≥ 1 per row when result ≠ explain_mismatch; empty when the reasons were withheld.
   */
  reasons: TeachSkillLoopRowReason[];
}
/**
 * One deterministic reason for a row's outcome, produced from the executor's own evaluation (D-23) — never by an LLM and never fed to a prompt (R-19, R-27).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopRowReason".
 */
export interface TeachSkillLoopRowReason {
  /**
   * Reason code (D-23); the vocabulary and its copy are owned by process_ir/explain_copy.py.
   */
  code: string;
  /**
   * Platform copy rendered from code + values (vi-VN number format), e.g. 'dòng 3 bị loại vì Chênh lệch = 1.500 > 1.000'. Never model text.
   */
  text: string;
  /**
   * Real operand values read from the executor frames, by operand name.
   */
  values: {
    [k: string]: TeachSkillLoopReasonValue;
  };
}
/**
 * A wiring proposal (D-26) — the `wiring` member of the loop view. Confirmable only when every check is ok.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopWiringProposal".
 */
export interface TeachSkillLoopWiringProposal {
  proposal_digest: ProcessIrDigest;
  edges: TeachSkillLoopEdge[];
  source: TeachSkillLoopWiringSource;
  /**
   * True once the teacher confirmed it (wiring.confirm with proposal_digest); an LLM proposal is never applied unconfirmed.
   */
  confirmed: boolean;
  /**
   * Deterministic read-back, e.g. 'Em hiểu: A → B, …'.
   */
  readback: string;
  checks: TeachSkillLoopWiringCheck[];
}
/**
 * Outcome of one deterministic wiring check.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopWiringCheck".
 */
export interface TeachSkillLoopWiringCheck {
  code: TeachSkillLoopWiringCheckCode;
  ok: boolean;
  /**
   * Skills the check is about (named in the message on failure).
   */
  letters: ProcessIrSkillLetter[];
  /**
   * Platform copy naming the letters.
   */
  text: string;
}
/**
 * Final exam (R-23): full-DAG dry run vs the expected result, compared by _intake_golden.compute_golden_diff. Activation of a v3 session requires result = pass at the current ir_digest.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopExamResult".
 */
export interface TeachSkillLoopExamResult {
  result: TeachSkillLoopExamVerdict;
  ir_digest: ProcessIrDigest;
  /**
   * null on key_error (never a silent 0/100 %).
   */
  match_pct: number | null;
  /**
   * Expected rows absent from the actual result (capped, see truncated).
   */
  missing: TeachSkillLoopRowKey[];
  extra: TeachSkillLoopRowKey[];
  value_differs: TeachSkillLoopValueDiffer[];
  /**
   * Expected columns the actual result lacks (accent/case folded, keys excluded) — named by the exam so the Portal can show 'thiếu cột X' (AD-X6-1); a non-empty list forces result = fail. Absent on results written before it existed.
   */
  missing_columns?: string[];
  /**
   * Last skill writing each differing column, by deterministic column lineage.
   */
  suspects: ProcessIrSkillLetter[];
  keys?: string[];
  truncated?: boolean;
  /**
   * Why the comparison could not key the two tables (result = key_error).
   */
  key_error?: string;
  grounding: TeachSkillLoopExamGrounding;
}
/**
 * Raw key values of a row, by the teacher's key column names (compute_golden_diff `_present_key`).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopRowKey".
 */
export interface TeachSkillLoopRowKey {
  [k: string]: TeachSkillLoopCell;
}
/**
 * One differing cell (compute_golden_diff value_differs item).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopValueDiffer".
 */
export interface TeachSkillLoopValueDiffer {
  key: TeachSkillLoopRowKey;
  col: string;
  actual: TeachSkillLoopCell;
  expected: TeachSkillLoopCell;
}
/**
 * Per-field grounding audit of the IR the exam ran on (D-34, R-34 b). An exam is refused (IR_UNGROUNDED) while ungrounded > 0, so a stored result carries 0; the long-lesson scorer sums it.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopExamGrounding".
 */
export interface TeachSkillLoopExamGrounding {
  /**
   * Value leaves audited.
   */
  value_leaves: number;
  /**
   * Value leaves without evidence.
   */
  ungrounded: number;
}
/**
 * Who last wrote the lesson and at which draft version (D-32) — what a new session / device resumes from (R-28).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopResume".
 */
export interface TeachSkillLoopResume {
  updated_at: string;
  /**
   * Actor of the last write; null for a state upgraded from a session that predates the lesson state.
   */
  updated_by: string | null;
  /**
   * team_sessions draft_version of that write.
   */
  draft_version: number;
}
/**
 * A topic-classifier proposal waiting for the teacher (D-36): nothing is applied until it is confirmed.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopPendingRoute".
 */
export interface TeachSkillLoopPendingRoute {
  /**
   * The routed turn (index into process_ir.turns).
   */
  turn: number;
  proposed: ProcessIrElementRef1;
  /**
   * Skills offered as buttons (the proposal first).
   */
  candidates: ProcessIrElementRef1[];
}
/**
 * A correction aimed at a locked skill: Tím asks to unlock it (D-35). Only the teacher's confirmation (or a Portal click) produces the unlock edit — never model output.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopPendingUnlock".
 */
export interface TeachSkillLoopPendingUnlock {
  element_id: ProcessIrElementRef1;
  /**
   * The correction turn to apply after the unlock.
   */
  turn: number;
}
/**
 * One vendor plugged into the external MCP gateway as DATA (spec mcp-external-gateway R-13). Stored platform-level in vendor_profiles.profile (services/runtime/tools/vendor_profiles.py validates against this file, then applies the semantic rules the schema cannot express: every *_by_env URL passes the R-12 URL guard, app_ref_by_env.<env> names exactly that environment's app in vault scope mcp-ext, path templates carry no host or '..', egress_classes respect the data-class egress policy, no secret-shaped value). No secret ever lives here — app id/secret are vault references, tokens live in mcp_credentials.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfile".
 */
export interface VendorProfile {
  /**
   * Lowercase kebab-case, no '_' (the gateway's target prefix separator). Same key as mcp_servers / mcp_endpoints / the catalog fixture.
   */
  server_key: string;
  /**
   * Label of the 'Kết nối' button in the Portal.
   */
  display_name?: string;
  kind: VendorProfileKind;
  /**
   * Value of the {api_version} placeholder in tool paths.
   */
  api_version?: string;
  auth: VendorProfileAuth;
  /**
   * @minItems 1
   */
  account_kinds: [VendorProfileAccountKind, ...VendorProfileAccountKind[]];
  rate_limit?: VendorProfileRateLimit;
  mcp_url_by_env?: VendorProfileUrlByEnv1;
  /**
   * vendor_rest only: tool name -> HTTP mapping.
   */
  tools?: {
    [k: string]: VendorProfileTool;
  };
  /**
   * A fictitious vendor used only by tests/E2E (R-13 proof).
   */
  synthetic?: boolean;
  base_url_by_env?: VendorProfileUrlByEnv2;
  /**
   * Values of path/query placeholders that are constant per vendor (e.g. api_version).
   */
  vars?: {
    [k: string]: string;
  };
  timeout_s?: number;
  errors?: VendorProfileErrors;
  /**
   * Annotation for reviewers (e.g. _comment, _pending_t1); never read by code.
   *
   * This interface was referenced by `VendorProfile`'s JSON-Schema definition
   * via the `patternProperty` "^_[a-z0-9_]{1,40}$".
   */
  [k: string]:
    | string
    | string[]
    | VendorProfileKind
    | VendorProfileAuth
    | [VendorProfileAccountKind, ...VendorProfileAccountKind[]]
    | VendorProfileRateLimit
    | VendorProfileUrlByEnv1
    | {
        [k: string]: VendorProfileTool;
      }
    | boolean
    | VendorProfileUrlByEnv2
    | {
        [k: string]: string;
      }
    | number
    | VendorProfileErrors
    | undefined;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileAuth".
 */
export interface VendorProfileAuth {
  scheme: VendorProfileAuthScheme;
  oauth?: VendorProfileOauth;
  app_ref_by_env: VendorProfileAppRefByEnv;
  /**
   * Header (named in mcp_servers.credential_headers) on which the hub hands the adapter the vendor token.
   */
  token_header?: string;
  /**
   * Header carrying the connected account_ref.
   */
  account_header?: string;
  /**
   * static_header / hmac_sha256_signed: the vendor's own header or parameter that carries the token.
   */
  header_name?: string;
  signing?: VendorProfileSigning;
  token_placement?: VendorProfileTokenPlacement;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileOauth".
 */
export interface VendorProfileOauth {
  authorize_url_by_env: VendorProfileUrlByEnv;
  token_url_by_env: VendorProfileUrlByEnv;
  pkce?: boolean;
  scopes: string[];
  refresh: VendorProfileRefresh;
  /**
   * Seconds; 0 = the vendor issues non-expiring tokens.
   */
  token_ttl_hint_s?: number;
  /**
   * How the scopes are joined into the authorize URL's scope parameter.
   */
  scope_separator?: "space" | "comma";
  authorize_params?: VendorProfileTemplate;
  /**
   * Extra query parameters the vendor adds to the redirect (e.g. an account id); exposed to templates as $.callback.<name>.
   *
   * @maxItems 5
   */
  callback_params?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string];
  exchange?: VendorProfileOauthRequest;
  upgrade?: VendorProfileOauthRequest1;
  refresh_request?: VendorProfileOauthRequest2;
  revoke?: VendorProfileOauthRequest3;
  accounts?: VendorProfileOauthAccounts;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileUrlByEnv".
 */
export interface VendorProfileUrlByEnv {
  ci?: string;
  uat?: string;
  prod?: string;
}
/**
 * Query parameters of the authorize URL. Refs: $.client_id, $.redirect_uri, $.state, $.scope, $.code_challenge, $.code_challenge_method. Absent = standard OAuth 2.0 (RFC 6749 + RFC 7636).
 */
export interface VendorProfileTemplate {
  [k: string]: unknown;
}
/**
 * Authorization code → token. Absent = standard form POST to token_url.
 */
export interface VendorProfileOauthRequest {
  /**
   * Host of the request: the environment's token_url_by_env or base_url_by_env (no other URL).
   */
  url_from?: "token_url" | "base_url";
  /**
   * Replaces the token URL path / is appended to the base URL. No '..'.
   */
  path?: string;
  method: "GET" | "POST" | "DELETE";
  /**
   * Where params go. Default: query for GET/DELETE, form for POST.
   */
  encoding?: "query" | "form" | "json";
  params?: VendorProfileTemplate1;
  headers?: {
    [k: string]: string;
  };
  returns?: VendorProfileOauthReturns;
  error_code_path?: string;
  /**
   * @maxItems 8
   */
  success_codes?:
    | []
    | [string | number]
    | [string | number, string | number]
    | [string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number, string | number, string | number]
    | [
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number
      ]
    | [
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number
      ];
}
/**
 * Mapping template (vr_mapping language: "$.ref", {"$const": v}, {"$json": …}, nested objects).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileTemplate".
 */
export interface VendorProfileTemplate1 {
  [k: string]: unknown;
}
/**
 * Where each token field sits in the vendor answer. *_expires_at = epoch seconds; *_expires_in = seconds from now.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileOauthReturns".
 */
export interface VendorProfileOauthReturns {
  access_token?: string;
  refresh_token?: string;
  expires_in?: string;
  expires_at?: string;
  refresh_expires_in?: string;
  refresh_expires_at?: string;
  scope?: string;
  account_ref?: string;
  display_name?: string;
}
/**
 * Optional second step on the exchanged token (e.g. short → long-lived).
 */
export interface VendorProfileOauthRequest1 {
  /**
   * Host of the request: the environment's token_url_by_env or base_url_by_env (no other URL).
   */
  url_from?: "token_url" | "base_url";
  /**
   * Replaces the token URL path / is appended to the base URL. No '..'.
   */
  path?: string;
  method: "GET" | "POST" | "DELETE";
  /**
   * Where params go. Default: query for GET/DELETE, form for POST.
   */
  encoding?: "query" | "form" | "json";
  params?: VendorProfileTemplate1;
  headers?: {
    [k: string]: string;
  };
  returns?: VendorProfileOauthReturns;
  error_code_path?: string;
  /**
   * @maxItems 8
   */
  success_codes?:
    | []
    | [string | number]
    | [string | number, string | number]
    | [string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number, string | number, string | number]
    | [
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number
      ]
    | [
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number
      ];
}
/**
 * Refresh token → new token pair. Absent = standard form POST to token_url (when refresh ≠ none).
 */
export interface VendorProfileOauthRequest2 {
  /**
   * Host of the request: the environment's token_url_by_env or base_url_by_env (no other URL).
   */
  url_from?: "token_url" | "base_url";
  /**
   * Replaces the token URL path / is appended to the base URL. No '..'.
   */
  path?: string;
  method: "GET" | "POST" | "DELETE";
  /**
   * Where params go. Default: query for GET/DELETE, form for POST.
   */
  encoding?: "query" | "form" | "json";
  params?: VendorProfileTemplate1;
  headers?: {
    [k: string]: string;
  };
  returns?: VendorProfileOauthReturns;
  error_code_path?: string;
  /**
   * @maxItems 8
   */
  success_codes?:
    | []
    | [string | number]
    | [string | number, string | number]
    | [string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number, string | number, string | number]
    | [
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number
      ]
    | [
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number
      ];
}
/**
 * Optional vendor-side revocation of a token on disconnect.
 */
export interface VendorProfileOauthRequest3 {
  /**
   * Host of the request: the environment's token_url_by_env or base_url_by_env (no other URL).
   */
  url_from?: "token_url" | "base_url";
  /**
   * Replaces the token URL path / is appended to the base URL. No '..'.
   */
  path?: string;
  method: "GET" | "POST" | "DELETE";
  /**
   * Where params go. Default: query for GET/DELETE, form for POST.
   */
  encoding?: "query" | "form" | "json";
  params?: VendorProfileTemplate1;
  headers?: {
    [k: string]: string;
  };
  returns?: VendorProfileOauthReturns;
  error_code_path?: string;
  /**
   * @maxItems 8
   */
  success_codes?:
    | []
    | [string | number]
    | [string | number, string | number]
    | [string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number, string | number, string | number]
    | [
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number
      ]
    | [
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number
      ];
}
/**
 * How one OAuth grant becomes one connection per vendor account (page, shop, OA…).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileOauthAccounts".
 */
export interface VendorProfileOauthAccounts {
  from: "request" | "token_answer" | "callback";
  /**
   * GET on base_url with the granted token placed + signed like a tool call.
   */
  request?: {
    path: string;
    query?: VendorProfileTemplate1;
  };
  /**
   * A list (or one object) of accounts.
   */
  list: string;
  map: {
    account_ref: string;
    display_name?: string;
    access_token?: string;
  };
  account_kind?: VendorProfileAccountKind;
}
/**
 * vault:mcp-ext/<server_key>/app/<env> — one app per environment; ci/uat may never reference the prod app (R-11).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileAppRefByEnv".
 */
export interface VendorProfileAppRefByEnv {
  ci?: string;
  uat?: string;
  prod?: string;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileSigning".
 */
export interface VendorProfileSigning {
  algorithm: "hmac_sha256_hex";
  sign_param?: string;
  app_key_param?: string;
  timestamp_param?: string;
  exclude_params?: string[];
  string_to_sign?: ("path" | "sorted_params" | "body")[];
  wrap_with_secret?: boolean;
}
/**
 * Where the adapter puts the vendor token on each request (T-5 IR-2, T-1: four styles).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileTokenPlacement".
 */
export interface VendorProfileTokenPlacement {
  in: "header" | "query";
  name: string;
  prefix?: string;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileRateLimit".
 */
export interface VendorProfileRateLimit {
  requests_per_s: number;
  burst: number;
  retry_after_header?: string;
  quota_error_codes?: string[];
  max_retries?: number;
  max_wait_s?: number;
  /**
   * Extra token bucket per tool class (read = catalog readOnly, write = the rest); scope server = one per profile, account = one per vendor account (account header).
   */
  classes?: {
    read?: VendorProfileClassBucket;
    write?: VendorProfileClassBucket;
  };
  per_recipient?: VendorProfilePerRecipient;
  /**
   * Vendor usage headers read as retry/backoff hints for READS only (writes are never delayed into a retry or repeated).
   *
   * @maxItems 4
   */
  usage_headers?:
    | []
    | [VendorProfileUsageHeader]
    | [VendorProfileUsageHeader, VendorProfileUsageHeader]
    | [VendorProfileUsageHeader, VendorProfileUsageHeader, VendorProfileUsageHeader]
    | [VendorProfileUsageHeader, VendorProfileUsageHeader, VendorProfileUsageHeader, VendorProfileUsageHeader];
  /**
   * Platform-side request budgets per tenant or per account over a sliding window; over budget = upstream_rate_limited before any request.
   *
   * @maxItems 8
   */
  quotas?:
    | []
    | [VendorProfileQuota]
    | [VendorProfileQuota, VendorProfileQuota]
    | [VendorProfileQuota, VendorProfileQuota, VendorProfileQuota]
    | [VendorProfileQuota, VendorProfileQuota, VendorProfileQuota, VendorProfileQuota]
    | [VendorProfileQuota, VendorProfileQuota, VendorProfileQuota, VendorProfileQuota, VendorProfileQuota]
    | [
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota
      ]
    | [
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota
      ]
    | [
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota,
        VendorProfileQuota
      ];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileClassBucket".
 */
export interface VendorProfileClassBucket {
  requests_per_s: number;
  burst: number;
  scope?: VendorProfileLimitScope;
}
/**
 * At least min_interval_s between two calls of these tools to the same recipient (value of argument arg) of one account.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfilePerRecipient".
 */
export interface VendorProfilePerRecipient {
  /**
   * @minItems 1
   */
  tools: [string, ...string[]];
  arg: string;
  min_interval_s: number;
}
/**
 * A response header holding JSON; every numeric wait_field anywhere in it is a time to regain access.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileUsageHeader".
 */
export interface VendorProfileUsageHeader {
  header: string;
  wait_field: string;
  wait_unit: VendorProfileWaitUnit;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileQuota".
 */
export interface VendorProfileQuota {
  name: string;
  scope: VendorProfileQuotaScope;
  class: VendorProfileQuotaClass;
  limit: number;
  window_s: number;
}
/**
 * vendor_mcp only: the vendor's MCP endpoint per environment (relay mode).
 */
export interface VendorProfileUrlByEnv1 {
  ci?: string;
  uat?: string;
  prod?: string;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileTool".
 */
export interface VendorProfileTool {
  method: VendorProfileHttpMethod;
  /**
   * Path template; {name} placeholders only; no host, query or '..'.
   */
  path: string;
  query?: {
    [k: string]: string | {};
  };
  body?: {};
  returns?: {};
  audience: VendorProfileAudience;
  /**
   * Name of the input argument that identifies who receives the message. Required when audience is direct (validated: it must be an argument the tool's path/query/body reads); the egress guard binds the recipient's own personal data to it.
   */
  recipient_arg?: string;
  /**
   * Data classes allowed out; default []. A write with audience public/direct must declare ≥1.
   */
  egress_classes?: string[];
  /**
   * Default none; a tool with audience public/direct or method PUT/PATCH/DELETE must say required (read/write itself comes from the catalog readOnlyHint; conformance --strict covers the rest).
   */
  idempotency?: "required" | "none";
  idempotency_header?: string;
  /**
   * Output carries user-generated vendor content ⇒ provenance external_untrusted (R-7).
   */
  untrusted_content?: boolean;
  requires_consent?: boolean;
}
/**
 * vendor_rest: API base per environment; its host must be in that environment's mcp_endpoints.allowed_hosts (vendor_profiles.profile_host_gaps).
 */
export interface VendorProfileUrlByEnv2 {
  ci?: string;
  uat?: string;
  prod?: string;
}
/**
 * How the adapter reads a vendor error body and maps vendor codes to its closed reason set.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileErrors".
 */
export interface VendorProfileErrors {
  code_path?: string;
  map?: {
    [k: string]: string;
  };
  success_codes?: (number | string)[];
}
/**
 * One closed question of 'Oshin số hỏi lại' (spec work-intake R-25, §Design 'Hợp đồng câu hỏi'): the ONE shape stored in work_intake.askback and rendered by the Portal as is. Bank questions (origin=bank) are deterministic; LLM questions (origin=llm, phase 2) are shown only after the deterministic checks + the output guard pass. The Portal derives the visible source label from `from` (+ file_ref / question_id) through one fixed table; it never infers anything else. `field` is the one Phiếu 6 RÕ field the answer fills.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeAskBackQuestion".
 */
export interface WorkIntakeAskBackQuestion {
  /**
   * Stable id (AD-23): bank.<key> for a bank question; llm.<field>.<first 8 hex of sha256(text)> for an LLM question — asking again keeps the earlier answer when the id is unchanged.
   */
  question_id: string;
  origin: "bank" | "llm";
  field: WorkIntakeSixClearFieldId;
  /**
   * Why the question is asked: grounded in the story, in an uploaded file, or about something the story does not say.
   */
  from: "story" | "file" | "missing";
  /**
   * Name of an uploaded file of this ticket the question is about (from=file, or from=story with a file).
   */
  file_ref?: string | null;
  /**
   * Substring of the redacted story the question is grounded in (from=story).
   */
  evidence?: string | null;
  text: string;
  /**
   * Distinct closed choices. With allow_other=true the LAST option is the open one (e.g. 'Còn thứ khác'): choosing it opens the free-text box.
   *
   * @minItems 2
   * @maxItems 4
   */
  options: [string, string] | [string, string, string] | [string, string, string, string];
  /**
   * true = the LAST option opens a free-text box (other_text); false = closed choices only.
   */
  allow_other: boolean;
  /**
   * Flow-diagram lane, set by the server from `field` (deterministic table); null = not a diagram node.
   */
  group: WorkIntakeFlowGroup | null;
  /**
   * Short label of the diagram node (bank: fixed; llm: the field's short label).
   */
  node_label: string;
  /**
   * files = the file-map question (only bank.files); choice = every other question.
   */
  kind: "files" | "choice";
}
/**
 * Phiếu 6 RÕ of one work-intake ticket (spec work-intake R-6, OQ-1): the 15 fields in form order, each with its current text and where that text came from. The ONE list of the 15 keys is WorkIntakeSixClearFieldId below; the server (services/runtime/work_intake/six_ro.py) projects the fields from the story + the ask-back answers and stores only the fields a person edited by hand. Which fields are required depends on the workplace mode (deadline.target only for office) and is published by GET /work-intake/settings (six_ro_fields).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeSixClear".
 */
export interface WorkIntakeSixClear {
  /**
   * Exactly the 15 fields (the server always sends all of them), each field_id once, in WorkIntakeSixClearFieldId order.
   */
  fields: WorkIntakeSixClearField[];
}
/**
 * One field of the form.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeSixClearField".
 */
export interface WorkIntakeSixClearField {
  field_id: WorkIntakeSixClearFieldId;
  /**
   * Current text (redacted); empty string when there is none.
   */
  value: string;
  state: WorkIntakeSixClearState;
  /**
   * Must have text before submit, for this ticket's workplace mode.
   */
  required: boolean;
  /**
   * True for a hand-edited field whose prefill source changed after the edit (the edit is kept).
   */
  stale: boolean;
}
/**
 * The structured story of a work-intake ticket (spec work-intake R-5): steps, pain, volume, run mode, go-live, recipient, pic_name / teacher_name as typed names (never accounts), pii_attested, extra. Closed shape (unknown key => 422); every key optional (completeness is the checklist, not the schema); an empty object for a new draft. OWNER: services/runtime/work_intake/story_schema.py (published by scripts/contracts/dump-owned.py; do not edit the JSON by hand). Stored redacted.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeStory".
 */
export interface WorkIntakeStory {
  /**
   * @maxItems 20
   */
  steps?:
    | []
    | [WorkIntakeStoryStep]
    | [WorkIntakeStoryStep, WorkIntakeStoryStep]
    | [WorkIntakeStoryStep, WorkIntakeStoryStep, WorkIntakeStoryStep]
    | [WorkIntakeStoryStep, WorkIntakeStoryStep, WorkIntakeStoryStep, WorkIntakeStoryStep]
    | [WorkIntakeStoryStep, WorkIntakeStoryStep, WorkIntakeStoryStep, WorkIntakeStoryStep, WorkIntakeStoryStep]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ]
    | [
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep,
        WorkIntakeStoryStep
      ];
  /**
   * The step that most often goes wrong or takes longest.
   */
  pain?: string | null;
  volume?: WorkIntakeStoryVolume;
  run_mode?: WorkIntakeStoryRunMode;
  go_live?: WorkIntakeStoryGoLive;
  /**
   * Who receives the result.
   */
  recipient?: string | null;
  /**
   * Person in charge, as typed (not an account).
   */
  pic_name?: string | null;
  /**
   * Who will teach the job, as typed (not an account).
   */
  teacher_name?: string | null;
  /**
   * The submitter confirms customer data in the sample files is masked (required before submit).
   */
  pii_attested?: boolean;
  extra?: string | null;
}
/**
 * One step of the job. `key` is its stable id (attachments and missing-file notes refer to it); unique within the story.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeStoryStep".
 */
export interface WorkIntakeStoryStep {
  key: string;
  where?: WorkIntakeStepWhere | null;
  /**
   * Name of the system / site / file; for where=other the place itself.
   */
  system_name?: string | null;
  /**
   * http(s) link, no user-info; never fetched.
   */
  access_link?: string | null;
  email_mode?: WorkIntakeStepEmailMode | null;
  /**
   * @maxItems 20
   */
  actions?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string]
    | [string, string, string, string, string, string]
    | [string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ];
  /**
   * What the person has in hand when the step is done.
   */
  have_after?: string | null;
}
/**
 * n times per day|week|month, `minutes` each; hours per month = n x minutes x {day 26, week 4, month 1} / 60 (computed, never stored).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeStoryVolume".
 */
export interface WorkIntakeStoryVolume {
  n?: number | null;
  per?: WorkIntakeVolumePer | null;
  minutes?: number | null;
}
/**
 * How the job should run; `detail` = the schedule / condition (not used by manual).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeStoryRunMode".
 */
export interface WorkIntakeStoryRunMode {
  kind?: WorkIntakeRunModeKind | null;
  detail?: string | null;
}
/**
 * Wanted go-live date (YYYY-MM-DD; required only in the office mode) and why.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkIntakeStoryGoLive".
 */
export interface WorkIntakeStoryGoLive {
  date?: string | null;
  why?: string | null;
}
/**
 * Original pack: one worker, one workflow with embedded skill specs. Unchanged; still loads.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackV1".
 */
export interface WorkerPackV1 {
  pack_id: WorkerPackSlug;
  pack_version: WorkerPackSemver;
  schema?: 1;
  tenant_id?: string;
  _comment?: WorkerPackComment;
  worker: WorkerPackWorker;
  mcp_servers?: WorkerPackMcpServer[];
  manager_overrides?: WorkerPackManagerOverride[];
  workflow: WorkerPackLegacyWorkflow;
  intent_labels?: string[];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackWorker".
 */
export interface WorkerPackWorker {
  worker_id: WorkerPackId;
  display_name?: string;
  description?: string;
  owner_role?: string;
  /**
   * Keycloak `sub` of the worker owner (R-18). Only this owner (or a tenant admin) binds credentials to the worker's skill usages.
   */
  owner_sub?: string;
  visibility?: string;
  workplace?: string;
  delegation_level?: number;
  status?: string;
  risk_level?: string;
  /**
   * Slug of the worker's org unit (org_units.slug, ASCII kebab-case). The loader resolves it per tenant to workers.org_unit_id; a slug the tenant lacks refuses the pack; a unit already set on the row (Portal) is kept.
   */
  org_unit?: string;
  version?: WorkerPackSemver;
}
/**
 * An MCP server the pack uses. Closed on purpose: there is no field that can hold a token, key or password. A v2 pack may declare only `server_key` + `allow_tools` and take the tool schemas from the mcp-enabler contract fixture.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackMcpServer".
 */
export interface WorkerPackMcpServer {
  server_key: WorkerPackSlug;
  display_name?: string;
  base_url?: string;
  token_strategy?: WorkerPackTokenStrategy;
  delegation_level?: WorkerPackDelegationLevel;
  timeout_s?: number;
  /**
   * Servers naming the same system share ONE personal connection (mcp-aegis-jira-confluence R-12), e.g. 'jira'. Mirror of mcp_schema_ddl.py::CREDENTIAL_SYSTEM_PATTERN.
   */
  credential_system?: string;
  /**
   * Per-server wire path (spec mcp-aegis-inside R-1): 'aegis' = dialled at its own base_url with unprefixed tool names; absent = the global AGENTOS_MCP_TRANSPORT switch.
   */
  transport?: "aegis";
  /**
   * Per mail-worker AD-8, only AgentOS servers built with agentos_mcp_sdk and using transport 'aegis' may declare this. When true, the hub sends the tenant in the reserved _agentos_tenant argument. Absent defaults to false.
   */
  tenant_via_args?: boolean;
  allow_tools?: string[];
  tools?: WorkerPackMcpTool[];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackMcpTool".
 */
export interface WorkerPackMcpTool {
  name: string;
  description?: string;
  effects?: "read" | "write";
  delegation_level?: WorkerPackDelegationLevel;
  idempotency?: "run_step" | "none";
  input_schema?: {};
  output_schema?: {};
  /**
   * MCP tool hints, as the server publishes them. destructiveHint=false is what lets a declared L0-L2 write keep its level (mcp_catalog_levels.derived_level); absent means destructive.
   */
  annotations?: {
    readOnlyHint?: boolean;
    destructiveHint?: boolean;
    idempotentHint?: boolean;
    openWorldHint?: boolean;
  };
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackManagerOverride".
 */
export interface WorkerPackManagerOverride {
  user_username: string;
  manager_username: string;
  manager_email?: string;
  manager_display_name?: string;
}
/**
 * The v1 single workflow. Steps embed `config.skill_spec`; the definition is validated by the loader (spec_workflow shape), not re-described here.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackLegacyWorkflow".
 */
export interface WorkerPackLegacyWorkflow {
  id: WorkerPackId;
  name?: string;
  description?: string;
  domain?: string;
  version?: WorkerPackSemver;
  visibility?: string;
  status?: string;
  owner_role?: string;
  definition: {
    /**
     * @minItems 1
     */
    steps: [{}, ...{}[]];
    [k: string]: unknown;
  };
}
/**
 * One worker, many workflows; every skill step references the library.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackV2".
 */
export interface WorkerPackV2 {
  pack_id: WorkerPackSlug;
  pack_version: WorkerPackSemver;
  schema: 2;
  tenant_id?: string;
  deployment?: WorkerPackDeployment;
  /**
   * R-22: who asked for the worker.
   */
  requested_by?: string;
  /**
   * R-22: who built the pack.
   */
  built_by?: string;
  _comment?: WorkerPackComment;
  worker: WorkerPackWorker;
  mcp_servers?: WorkerPackV2McpServer[];
  manager_overrides?: WorkerPackManagerOverride[];
  /**
   * spec hr-07b-econtract-signing-reminder R-21: the web portals the workflows sign in to; the installer writes each into the tenant's portal_catalog (pack_portals).
   */
  portals?: WorkerPackPortal[];
  /**
   * @minItems 1
   */
  workflows: [WorkerPackWorkflow, ...WorkerPackWorkflow[]];
  tables?: WorkerPackTable[];
  intent_labels?: string[];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackDeploymentTenant".
 */
export interface WorkerPackDeploymentTenant {
  kind: "tenant";
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackDeploymentHoShared".
 */
export interface WorkerPackDeploymentHoShared {
  kind: "ho_shared";
  /**
   * @minItems 1
   */
  tenants: [string, ...string[]];
  /**
   * Per-tenant install-time parameters (R-14 trigger tenancy): `{tenant: {name: value}}`. A trigger query or step param references one as `${tenant.<name>}`; each instance binds its own tenant's value at install (pack_v2.instance_view). A ticket trigger of an ho_shared pack MUST reference one, and the bound queries must differ per tenant (loader + lint refuse otherwise).
   */
  tenant_params?: {
    [k: string]: {
      [k: string]: string;
    };
  };
  /**
   * Per-workflow tenant scope (R-14, factory S1d G-c): `{workflow id: [tenant, …]}` — a workflow listed here installs ONLY into those tenants (a subset of `tenants`); an unlisted workflow installs into every tenant. Generated from the template's tenant of each use case (scripts/pack_from_template.py); pack_v2.instance_view leaves an out-of-scope workflow out of that tenant's instance.
   */
  workflow_tenants?: {
    /**
     * @minItems 1
     */
    [k: string]: [string, ...string[]];
  };
}
/**
 * An MCP server used by a v2 (worker or library) pack. Closed: no field can hold a token, key or password, and no `base_url` — the endpoint comes from the mcp-enabler catalog, so swapping mock → real never edits a pack (R-4) — except a `transport: aegis` server (mcp-aegis-jira-confluence R-1), dialled at its own URL: the deployment's AGENTOS_MCP_AEGIS_BASE_URL/mcp/<server_key> when set, else the pack's `base_url` (the kind mock), exactly as a v1 aegis server (mcp-aegis-inside R-6). `credential_headers` names where the hub may put the owner's secret (`skill_owner_secret`); names only, never values.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackV2McpServer".
 */
export interface WorkerPackV2McpServer {
  server_key: WorkerPackSlug;
  display_name?: string;
  /**
   * Per-server wire path (spec mcp-aegis-inside R-1): 'aegis' = dialled at its own base_url with unprefixed tool names; absent = the global AGENTOS_MCP_TRANSPORT switch.
   */
  transport?: "aegis";
  /**
   * Only with transport 'aegis' (dependentRequired): the kind mock URL; AGENTOS_MCP_AEGIS_BASE_URL overrides it at seed.
   */
  base_url?: string;
  aegis_server?: WorkerPackSlug1;
  /**
   * Per mail-worker AD-8, only AgentOS servers built with agentos_mcp_sdk and using transport 'aegis' may declare this. When true, the hub sends the tenant in the reserved _agentos_tenant argument. Absent defaults to false.
   */
  tenant_via_args?: boolean;
  token_strategy?: WorkerPackTokenStrategy;
  delegation_level?: WorkerPackDelegationLevel;
  timeout_s?: number;
  allow_tools?: string[];
  tools?: WorkerPackMcpTool[];
  /**
   * Servers naming the same system share ONE personal connection (mcp-aegis-jira-confluence R-12), e.g. 'jira'. Mirror of mcp_schema_ddl.py::CREDENTIAL_SYSTEM_PATTERN.
   */
  credential_system?: string;
  /**
   * Header names that receive the owner's secret. Mirrors services/runtime/tools/mcp_credentials_resolve.py::credential_header_rules (pattern + max); the reserved-name check stays in check_credential_headers, which the seed writer calls.
   *
   * @minItems 1
   * @maxItems 4
   */
  credential_headers?:
    | [WorkerPackCredentialHeader]
    | [WorkerPackCredentialHeader, WorkerPackCredentialHeader]
    | [WorkerPackCredentialHeader, WorkerPackCredentialHeader, WorkerPackCredentialHeader]
    | [WorkerPackCredentialHeader, WorkerPackCredentialHeader, WorkerPackCredentialHeader, WorkerPackCredentialHeader];
}
/**
 * A portal_catalog row the pack owns (spec hr-07b R-21 / AD-16). The installer updates an existing row only on the same host; checks mirrored by workforce_seed/pack_portals.check_portals.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackPortal".
 */
export interface WorkerPackPortal {
  /**
   * Catalog slug (pack_portals.SLUG_PATTERN).
   */
  source_system: string;
  display_name: string;
  /**
   * https URL with a host: the probe target of the portal's sessions.
   */
  login_url: string;
  /**
   * Regex over the URL that means signed in (validate_success_pattern).
   */
  success_pattern: string;
  entities?: string[];
}
/**
 * One workflow of a v2 worker pack. Seeded idempotently by its definition hash, all workflows of the pack in one transaction.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackWorkflow".
 */
export interface WorkerPackWorkflow {
  id: WorkerPackId;
  name: string;
  description?: string;
  domain?: string;
  version: WorkerPackSemver;
  visibility?: string;
  /**
   * Requested status. Seed lands on `tested` while any MCP skill usage lacks a credential binding; `published` only via the publish gate (R-13).
   */
  status?: "tested" | "published";
  owner_role?: string;
  /**
   * Trace back to the template row.
   */
  source_ref?: string;
  /**
   * Processing purpose (R-15, Decree 13/2023).
   */
  data_purpose: string;
  /**
   * Data classes the workflow touches (R-15). Empty array = none.
   */
  data_classes: string[];
  intent?: WorkerPackIntent;
  triggers?: WorkerPackTrigger[];
  /**
   * Repo-relative path of the workflow's golden cases (R-8).
   */
  golden?: string;
  /**
   * The ONE channel for a gap the pack cannot infer from its shape (spec wf-readiness R-5). Authored in the overlay; absent = none declared.
   */
  declared_gaps?: WorkerPackDeclaredGap[];
  definition: WorkerPackDefinition;
}
/**
 * Author-written routing examples (R-7), seeded via intent.events.upsert_example(origin='seed', source_ref='pack:<pack_id>').
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackIntent".
 */
export interface WorkerPackIntent {
  /**
   * @minItems 8
   */
  examples: [string, string, string, string, string, string, string, string, ...string[]];
  /**
   * @minItems 3
   */
  negative_examples: [string, string, string, ...string[]];
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackTriggerChat".
 */
export interface WorkerPackTriggerChat {
  kind: "chat";
}
/**
 * Installed through temporal_schedule.build_scheduled_run_schedule. A ticket poll is a schedule on the poll workflow, which hands each new ticket off to its target.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackTriggerSchedule".
 */
export interface WorkerPackTriggerSchedule {
  kind: "schedule";
  /**
   * 5-field cron, evaluated in `time_zone` (default: the tenant's).
   */
  cron: string;
  /**
   * Optional 5-field cron used INSTEAD of `cron` only in a test environment (AGENTOS_TICKET_POLL_SUMMARY_PREFIXES set), e.g. `* /5 * * * *`; prod/dev ignore it (triggers.arming.effective_cron).
   */
  test_cron?: string;
  /**
   * IANA zone, e.g. Asia/Ho_Chi_Minh.
   */
  time_zone?: string;
  /**
   * Default run inputs for each firing.
   */
  inputs?: {};
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackTriggerHandoff".
 */
export interface WorkerPackTriggerHandoff {
  kind: "handoff";
  from: WorkerPackId;
}
/**
 * Run once per new or updated ticket (R-6c, T-5 ticket_poll). The poller calls `server`.`tool` with `query` and updated_since = watermark every `interval_s`; dedup on (tenant, source, issue_key, updated). The watermark/cursor lives in the trigger_cursor table, never in the pack. Closed: no credential field — the poll call uses the skill usage's owner binding.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackTriggerTicket".
 */
export interface WorkerPackTriggerTicket {
  kind: "ticket";
  server: WorkerPackSlug;
  /**
   * Search tool, e.g. jira_search / search_tickets.
   */
  tool: string;
  /**
   * JQL or the server's filter expression.
   */
  query: string;
  /**
   * Poll interval, 2–5 minutes (Design §Trigger). Default chosen by the poller.
   */
  interval_s?: number;
}
/**
 * A gap the pack cannot infer from its own shape (spec wf-readiness R-5): a missing capability, a structure waiting for a real file, data or a file not yet obtained. Written by the author in the overlay (`packs/authoring/`), carried into the finished pack unchanged, listed by scripts/wf_readiness.py under its `owner`.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackDeclaredGap".
 */
export interface WorkerPackDeclaredGap {
  kind: "capability" | "structure" | "data" | "file" | "other";
  /**
   * Who closes the gap (the readiness tool's closed owner set).
   */
  owner: "agentos" | "mcp_team" | "data_owner" | "business" | "devops" | "builder";
  /**
   * What is missing, one sentence.
   */
  text: string;
  /**
   * Optional repo path or document that tracks the gap.
   */
  ref?: string;
}
/**
 * Workflow definition in the spec_workflow shape. Only `steps` is pinned here; next_steps, tenant_timezone… stay owned by the definition compiler. `inputs[]` is open (the compiler owns its attributes) except the two provenance fields a file input may carry (spec wf-readiness R-5).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackDefinition".
 */
export interface WorkerPackDefinition {
  /**
   * @minItems 1
   */
  steps: [WorkerPackStep, ...WorkerPackStep[]];
  /**
   * Optional (spec ams-inc-08-1-aegis T-15): THIS definition's steps whose table output the run result page shows as the "Kết quả" card, in this order (GET /runs/{id}/summary `results`). An item is a step id, or {"step": id, "columns": [..]} declaring the table's column display order (AD-26: declared columns first — one the table lacks is still listed, empty; the table's other columns follow in stored order). A step that is not in the definition, or one named twice ⇒ install / lint fail (workforce_seed/pack_checks.check_result_steps).
   *
   * @minItems 1
   */
  result_steps?: [
    (
      | WorkerPackId
      | {
          step: WorkerPackId;
          /**
           * Column display order of this step's result table.
           *
           * @minItems 1
           */
          columns?: [string, ...string[]];
          /**
           * Optional (spec chat-run-result-tables §1): column -> display label, shown by the run page and the chat. Needs `columns`; every column named must be in this item's `columns` (cross-field rule — pack_checks.check_result_steps).
           */
          labels?: {
            [k: string]: string;
          };
          /**
           * Optional: column -> {raw cell value -> display label} (a string cell matches whole, an integer cell by its decimal text; anything else is shown raw). Needs `columns`; every column named must be in this item's `columns` (pack_checks.check_result_steps).
           */
          value_labels?: {
            [k: string]: {
              [k: string]: string;
            };
          };
          /**
           * Optional: true shows ONLY the declared `columns` (undeclared stored columns are hidden). Needs `columns` (pack_checks.check_result_steps).
           */
          columns_only?: boolean;
          /**
           * Optional, FIRST item only: the column whose cell is the run's conclusion sentence (the chat shows it verbatim as "Kết luận: …"). Must be in this item's `columns` (pack_checks.check_result_steps).
           */
          headline?: string;
          /**
           * Optional, FIRST item only and only with `headline`: the key fields the chat shows under the conclusion, in this order. Each must be in this item's `columns` (pack_checks.check_result_steps).
           *
           * @minItems 1
           * @maxItems 8
           */
          key_columns?:
            | [string]
            | [string, string]
            | [string, string, string]
            | [string, string, string, string]
            | [string, string, string, string, string]
            | [string, string, string, string, string, string]
            | [string, string, string, string, string, string, string]
            | [string, string, string, string, string, string, string, string];
        }
    ),
    ...(
      | WorkerPackId
      | {
          step: WorkerPackId;
          /**
           * Column display order of this step's result table.
           *
           * @minItems 1
           */
          columns?: [string, ...string[]];
          /**
           * Optional (spec chat-run-result-tables §1): column -> display label, shown by the run page and the chat. Needs `columns`; every column named must be in this item's `columns` (cross-field rule — pack_checks.check_result_steps).
           */
          labels?: {
            [k: string]: string;
          };
          /**
           * Optional: column -> {raw cell value -> display label} (a string cell matches whole, an integer cell by its decimal text; anything else is shown raw). Needs `columns`; every column named must be in this item's `columns` (pack_checks.check_result_steps).
           */
          value_labels?: {
            [k: string]: {
              [k: string]: string;
            };
          };
          /**
           * Optional: true shows ONLY the declared `columns` (undeclared stored columns are hidden). Needs `columns` (pack_checks.check_result_steps).
           */
          columns_only?: boolean;
          /**
           * Optional, FIRST item only: the column whose cell is the run's conclusion sentence (the chat shows it verbatim as "Kết luận: …"). Must be in this item's `columns` (pack_checks.check_result_steps).
           */
          headline?: string;
          /**
           * Optional, FIRST item only and only with `headline`: the key fields the chat shows under the conclusion, in this order. Each must be in this item's `columns` (pack_checks.check_result_steps).
           *
           * @minItems 1
           * @maxItems 8
           */
          key_columns?:
            | [string]
            | [string, string]
            | [string, string, string]
            | [string, string, string, string]
            | [string, string, string, string, string]
            | [string, string, string, string, string, string]
            | [string, string, string, string, string, string, string]
            | [string, string, string, string, string, string, string, string];
        }
    )[]
  ];
  inputs?: WorkerPackWorkflowInput[];
  [k: string]: unknown;
}
/**
 * One USAGE of a library skill in a v2 workflow. Closed: `config` admits only `input_constraints`, so a v2 step cannot embed a `skill_spec` (R-19). `params` may only fill parameters the definition declares — enforced by the loader.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackSkillUsageStep".
 */
export interface WorkerPackSkillUsageStep {
  id: WorkerPackId;
  type: "ai_generated";
  title?: string;
  depends_on?: WorkerPackId[];
  skill_ref: WorkerPackSkillRef;
  /**
   * Usage-specific values for the definition's declared parameters (JQL template, field, key, threshold). Values may use ${…} bindings.
   */
  params?: {};
  guard?: string;
  /**
   * One ordinary sentence of what this write does, shown as the main line of its row on the approval card instead of the step title (spec approval-ux-wave-3 A-1; tools/approval_preview.py). No system or tool name.
   */
  approval_text?: string;
  /**
   * When this guarded write may not happen, in plain words, shown under the row on the approval card (spec approval-ux-wave-3 A-2). Absent: the card shows a generic sentence; the guard expression itself is never shown.
   */
  approval_condition?: string;
  /**
   * Readable value of a written field on the approval card (spec approval-card-concise R-3): field id → `${…}` binding of its display (an option's name, the person's email). Display only; the sent arguments never change. An unresolvable binding shows the raw value.
   */
  approval_values?: {
    [k: string]: string;
  };
  degrade_when_skipped?: WorkerPackDegrade;
  /**
   * Run-time data of the definition's `source: skill|user|upload|fetch` inputs (S1c-data): input name → `${<workflow input>}`, `${<earlier step>.<declared output>[.<i>…]}`, `${table.<pack table>}` (bound at install), `${<for_each as>…}`, a template string or a literal that nests refs (`[{"k": "${x}"}]` = one-row table). Parameters stay in `params`. Unknown input, type mismatch or a required input left unbound ⇒ install / lint fail (workforce_seed/data_flow.py).
   */
  inputs?: {};
  for_each?: WorkerPackForEach;
  /**
   * Usage-side config. Closed to `input_constraints` only (never a `skill_spec`, R-19): the declared argument constraints the workflow precheck and the hub write guard enforce (#2167 R-4, services/runtime/tools/option_exclusions.py).
   */
  config?: {
    input_constraints?: WorkerPackInputConstraints;
  };
  /**
   * Trace back to the template row.
   */
  source_ref?: string;
}
/**
 * A pin on a published library definition: skill_id@version. Resolved by the loader against skill_versions; missing or deprecated ⇒ PackValidationError.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackSkillRef".
 */
export interface WorkerPackSkillRef {
  skill_id: WorkerPackSkillRefId;
  version: WorkerPackSemver;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackDegrade".
 */
export interface WorkerPackDegrade {
  reason: string;
  /**
   * Expected skip (spec mcp-aegis-jira-confluence R-18): a guard that, true on the run's blackboard, means the step had no job on this run, so its skip does not degrade the run (specs/run_terminal.py).
   */
  unless?: string;
  /**
   * The person can remove the cause of this skip themselves (a first sign-in, a connection, a permission) and the SAME request run again may get further: a degraded run whose sentence carries it offers the chat chip «Em đăng nhập rồi, kiểm lại» (GitLab #1828, spec access-request-chat-self-service R-8). Absent/false = a business stop: the run reached its conclusion and a person takes it from here, no chip (specs/run_terminal.py RECHECK_KEY).
   */
  recheck?: boolean;
  /**
   * The stop is a case the AI was not sure about: a run degraded by it opens a «AI chưa chắc» row (kind needs_review) in the «Cần xử lý» tab of the approvals page instead of a ticket comment; the code names the case (GitLab #2489, spec ams-needs-review-queue; specs/run_terminal.py REVIEW_KEY).
   */
  review?: string;
  /**
   * Which precondition failed (spec mcp-aegis-jira-confluence R-5/R-16): when the step is skipped, every case whose `when` guard is true on the run's blackboard gives its `reason` (a sentence with `${ref}`s; a list reads `a, b`) instead of the plain `reason` (specs/run_terminal.py).
   *
   * @minItems 1
   */
  cases?: [
    {
      when: string;
      reason: string;
      /**
       * Same as the top-level `recheck`, for this case's sentence.
       */
      recheck?: boolean;
      /**
       * Same as the top-level `review`, for this case.
       */
      review?: string;
    },
    ...{
      when: string;
      reason: string;
      /**
       * Same as the top-level `recheck`, for this case's sentence.
       */
      recheck?: boolean;
      /**
       * Same as the top-level `review`, for this case.
       */
      review?: string;
    }[]
  ];
}
/**
 * Run the step once per item of a list (services/runtime/step_for_each.py): children `<id>[i]`, results collected as `{items, count, succeeded, failed, skipped, report}`; more than max_items ⇒ fail loud; empty list (or a list read from a SKIPPED step) ⇒ count 0; `gather` adds flat lists to the result.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackForEach".
 */
export interface WorkerPackForEach {
  /**
   * One `${ref}` that resolves to a list (e.g. `${s01_search.issues}`).
   */
  over: string;
  /**
   * Name the current item is bound to (`${item.key}`).
   */
  as?: string;
  max_items?: number;
  /**
   * `fail`: run every item, then fail the step when any failed; `continue`: keep a partial result.
   */
  on_item_error?: "fail" | "continue";
  /**
   * Fan-in: `{name: path}` — one flat, distinct list per name walked on every succeeded item's result (`*` projects a list), e.g. `{"groups": "actors.*.group"}`; a name may not be a result key (items, count, succeeded, failed, skipped, report).
   */
  gather?: {
    [k: string]: string;
  };
  /**
   * One `${<as>.<field>}` ref read on each item to the acting person's sub, stamped per child as `_item_actor_sub` for an `item_actor_pat` MCP call (e.g. the ticket's Monitor via `${item.monitor_name}`; spec ams-w1-03-monitor-pat-auto).
   */
  actor_from?: string;
  /**
   * Identity used for an item whose `actor_from` field is blank (a named person who cannot act never falls back); needs `actor_from` (spec ams-w1-auto-access-monitor).
   */
  actor_fallback?: "approver";
  /**
   * One call per group of at most this many items: the item is then the list of the group, `gather` merges the calls, `max_items` bounds the calls; not with `actor_from` (services/runtime/for_each_batch.py).
   */
  batch?: number;
}
/**
 * Argument (dotted path in the tool arguments) → the definition's `option_exclusions` policy that refuses its value; `value_from` reads the value from a blackboard path instead (copied-permission provenance).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackInputConstraints".
 */
export interface WorkerPackInputConstraints {
  [k: string]: {
    exclude_policy: string;
    value_from?: string;
  };
}
/**
 * Any non-skill step of the closed executable vocabulary (services/runtime/specs/step_vocab.py::EXECUTABLE_STEP_TYPES minus ai_generated): approval, governance_gate, noop, activity. The remaining members follow spec_workflow.build_workflow_definition and are validated by the loader.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackOtherStep".
 */
export interface WorkerPackOtherStep {
  id: WorkerPackId;
  type: "approval" | "governance_gate" | "noop" | "activity";
  depends_on?: WorkerPackId[];
  [k: string]: unknown;
}
/**
 * One run input of a workflow (`definition.inputs[]`). Open: name, type, label, required, advanced, note… are owned by the definition compiler (spec_workflow / interpreter). Pinned here only: where a FILE input's sample comes from (spec wf-readiness R-5) — absent = unknown, which the readiness tool reports instead of guessing.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackWorkflowInput".
 */
export interface WorkerPackWorkflowInput {
  /**
   * Only meaningful for file inputs (`type: file` / `file[]`): `synthetic` = the sample file was made up for the mock / golden lane; `real` = an anonymised file from the owning system.
   */
  provenance?: "synthetic" | "real";
  /**
   * A single-file input (`type: file`) the runner uploads every run offers a sample file to download (spec run-input-sample-file R-1): the workflow owner saves it on the workflow settings page (`?role=sample` of the stored-templates routes); a run never uses it as its data. Never together with `stored: true` (the pack lint / seed refuses it).
   */
  sample?: boolean;
  /**
   * Only meaningful for file inputs: the team or role that supplies the real file (e.g. `hr.c-and-b`) — never a person.
   */
  owner?: string;
  [k: string]: unknown;
}
/**
 * A small named, versioned reference table (masterdata: role/group names, codes — never a person; S1c-data, workforce_seed/pack_tables.py). Installed per tenant into `pack_tables`, bound by `${table.<name>}`.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackTable".
 */
export interface WorkerPackTable {
  name: string;
  version: WorkerPackSemver;
  description?: string;
  /**
   * @minItems 1
   * @maxItems 30
   */
  columns: [
    {
      name: string;
      /**
       * array = a list of short texts (e.g. Jira labels); account_list = up to 20 mail accounts without the domain, each matching ^[a-z0-9._-]{1,64}$ (the workflow appends the domain)
       */
      type: "string" | "number" | "integer" | "boolean" | "array" | "account_list";
    },
    ...{
      name: string;
      /**
       * array = a list of short texts (e.g. Jira labels); account_list = up to 20 mail accounts without the domain, each matching ^[a-z0-9._-]{1,64}$ (the workflow appends the domain)
       */
      type: "string" | "number" | "integer" | "boolean" | "array" | "account_list";
    }[]
  ];
  /**
   * @minItems 1
   * @maxItems 500
   */
  rows: [{}, ...{}[]];
  /**
   * ho_shared packs only (spec pack-table-owner-tenant, #3213): the one tenant of deployment.tenants that edits this table. The other tenants hold an exact copy, written when the owner saves on the Portal and on pack sync; they cannot edit it. Absent = every tenant edits its own copy.
   */
  owner_tenant?: string;
  /**
   * Columns (string, number, integer or boolean) that identify a row across versions, for the three-way merge of a newer pack version with Portal edits (spec pack-sync-skip-older AD-8). Absent = match by every scalar column of the earlier row; an unmatched row is only added.
   *
   * @minItems 1
   * @maxItems 30
   */
  row_key?: [string, ...string[]];
  /**
   * Roles allowed to edit this table in the holder's own tenant. An omitted or empty list leaves editing to holders of admin_flags.manage.
   *
   * @maxItems 8
   */
  edit_roles?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string]
    | [string, string, string, string, string, string]
    | [string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string];
  /**
   * Where the rows come from (spec wf-readiness R-5): `synthetic` = made up for the mock / golden lane; `real` = taken from the owning system. Absent = unknown — the readiness tool reports it, never guesses. Not part of the content hash.
   */
  provenance?: "synthetic" | "real";
  /**
   * Team or role that owns the rows (e.g. `hr.c-and-b`) — never a person.
   */
  owner?: string;
}
/**
 * Library pack (packs/library-<system>.json): shared skill definitions only, no worker.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackLibrary".
 */
export interface WorkerPackLibrary {
  pack_id: WorkerPackSlug;
  pack_version: WorkerPackSemver;
  schema: 2;
  tenant_id?: string;
  deployment?: WorkerPackDeployment;
  requested_by?: string;
  built_by?: string;
  _comment?: WorkerPackComment;
  mcp_servers?: WorkerPackV2McpServer[];
  /**
   * @minItems 1
   */
  skills: [WorkerPackSkillDefinition, ...WorkerPackSkillDefinition[]];
}
/**
 * One shared library definition (R-19 layer 1), stored as skill_versions.spec_json. Same skill_id@version ⇒ same definition_hash in every tenant. Carries `credential: required` but never a credential.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackSkillDefinition".
 */
export interface WorkerPackSkillDefinition {
  skill_id: WorkerPackId;
  version: WorkerPackSemver;
  status?: "draft" | "published" | "deprecated";
  /**
   * Library team that maintains the definition.
   */
  owner?: string;
  mcp_server?: WorkerPackSlug;
  tools?: string[];
  /**
   * `required` ⇒ every usage needs an owner credential binding before publish/run.
   */
  credential?: "required" | "none";
  delegation_level?: WorkerPackDelegationLevel;
  parameters?: WorkerPackSkillParameter[];
  spec: SkillSpec;
}
/**
 * A parameter a usage may set through `params`. Anything not declared here cannot be overridden (the op-chain is fixed by the definition).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "WorkerPackSkillParameter".
 */
export interface WorkerPackSkillParameter {
  name: WorkerPackId;
  description?: string;
  required?: boolean;
  default?: unknown;
}
/**
 * The file the destination confirmed, as the approved listing had it. Sent only to a machine that announced `folder_transfer_form`.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobConfirmedFile".
 */
export interface EdgeJobConfirmedFile {
  bytes: number;
  modified_at: number;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobExternalUpload".
 */
export interface EdgeJobExternalUpload {
  url: string;
  /**
   * Headers the link was signed with. The host accepts `content-type`, `content-md5` and names starting `x-amz-` or `x-goog-` only; any other name refuses the job.
   */
  headers?: {
    [k: string]: string;
  };
  /**
   * `PUT`: the body is the file. `POST`: a `multipart/form-data` form (S3 POST policy) of every `fields` entry, then the file last under `file_field`, with a fixed file name. The server sends `method`, `fields` and `file_field` only to a machine that announced `folder_transfer_form` (spec cowork-folder-transfer D-24, D-29).
   */
  method?: "PUT" | "POST";
  /**
   * Form fields the link was signed with, sent back unchanged. `POST` only.
   */
  fields?: {
    [k: string]: string;
  };
  /**
   * Name of the form field that carries the file; required with `POST`, refused with `PUT`.
   */
  file_field?: string;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobFileEntry".
 */
export interface EdgeJobFileEntry {
  /**
   * File name exactly as the disk stores it. It is the key later `file_upload` / `file_move` jobs send back; a reader that matches text normalises it to NFC first.
   */
  name: string;
  bytes: number;
  /**
   * Modification time, milliseconds since the Unix epoch.
   */
  modified_at: number;
}
/**
 * Payload members of a `file_list` job (spec cowork-folder-transfer R-1). Kept out of `payload.required` for the same reason as EdgeJobLevel. The host lists the granted folder itself, not its subfolders, and uploads an EdgeJobFileListing to `upload_url`.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobFileList".
 */
export interface EdgeJobFileList {
  /**
   * `grant_id` of a `read_write` PolicyPackGrant in force on this machine. The server never sends a path.
   */
  grant_id: string;
  done_dir: EdgeJobDoneDir;
  /**
   * Version of the pack that first carries this folder. A host still holding an older pack waits for it for a short time instead of refusing with `grant_miss`.
   */
  policy_version?: number;
}
/**
 * The JSON document a `file_list` job reports through `result_ref`. `count` is the official number of files and always equals `files.length`.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobFileListing".
 */
export interface EdgeJobFileListing {
  grant_id: string;
  count: number;
  /**
   * Hidden and operating-system files left out of `files` (for example `.DS_Store`, `Thumbs.db`).
   */
  skipped_hidden: number;
  /**
   * Subfolders left out, the done subfolder included.
   */
  skipped_dirs: number;
  /**
   * @maxItems 5000
   */
  files: EdgeJobFileEntry[];
}
/**
 * Payload members of a `file_move` job (spec cowork-folder-transfer R-4). The host moves the file only when it holds the sent mark of `transfer_id`, or when the server says with `confirmed` that the destination has it (the answer to the sending was lost) and the file is still the one named there; a file of the same name already in `done_dir` leaves both in place and reports `name_taken`.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobFileMove".
 */
export interface EdgeJobFileMove {
  grant_id: string;
  transfer_id: EdgeJobTransferId;
  name: string;
  done_dir: EdgeJobDoneDir;
  confirmed?: EdgeJobConfirmedFile;
}
/**
 * Payload members of a `file_upload` job (spec cowork-folder-transfer R-3). `external_upload.url` is a capability: the server removes it from the stored payload once the job is terminal and neither side ever logs it. The host refuses a link that is not https, that no `upload_hosts` entry covers, or that answers with a redirect. It writes a local sent mark as soon as the destination answers 2xx, so a repeated job for the same `transfer_id` reports success without sending twice.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobFileUpload".
 */
export interface EdgeJobFileUpload {
  grant_id: string;
  transfer_id: EdgeJobTransferId;
  name: string;
  /**
   * Size in the approved listing. A file whose size or modified time changed since is refused with `file_changed`.
   */
  bytes: number;
  modified_at: number;
  max_bytes: number;
  external_upload: EdgeJobExternalUpload;
}
/**
 * What the person is asked to confirm: which workflow and step, which site, and every field with the value the machine filled in. The same object is stored with the confirmation (`edge_write_confirmations.summary`) for audit, for manual and standing approvals alike.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobFormSummary".
 */
export interface EdgeJobFormSummary {
  workflow_id?: string | null;
  workflow_name: string;
  step_name: string;
  /**
   * `scheme://host[:port]` of the form.
   */
  origin: string;
  page_url?: string | null;
  /**
   * @maxItems 100
   */
  fields: {
    seq: number;
    label: string;
    /**
     * The resolved value typed or selected; null for a field recorded as sensitive (shown as hidden, never sent here).
     */
    value: string | null;
    sensitive: boolean;
  }[];
}
/**
 * `payload.confirm` (spec mcp-enablement R-13, B 2026-10-21). Present on every `replay_web` job whose recording is classified `write` — or never classified, which is treated as `write` (B 2026-10-21, TD-0674) — whether or not it reads a result back; never on a `read` one. The machine runs every step whose `seq` is below `before_seq` (fills the form), pauses, raises an `approval_request` whose `decision_hash` is `summary_hash`, and runs `before_seq` onwards (the submit and the read-back) ONLY after an `approval_result{approved}` carrying an EdgeWriteApprovalRef bound to this job and this hash. Built by the server from the same substituted steps it sends (`services/runtime/devices/write_approvals.py`); the host checks `summary_hash = sha256(canonical_json(summary))` and that every filled value equals `summary.fields[].value` before it asks. Kept out of `payload.required` for the same reason as EdgeJobLevel.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobWriteConfirm".
 */
export interface EdgeJobWriteConfirm {
  /**
   * `seq` of the commit step — the EARLIEST state-changing step once filling begins: a step marked `submits`, a click / navigate / download / new_page / close_page, or an input/select that navigates (TD-0675; with no field, the first state-changing step after the opening navigations): nothing from here on runs before a valid reference.
   */
  before_seq: number;
  summary: EdgeJobFormSummary;
  summary_hash: EdgeJobSha256Hex;
  /**
   * How long the paused machine waits for a decision before it cancels the submit (`write_confirm_timeout`). Never longer than the job's own `timeout_at`.
   */
  timeout_s: number;
}
/**
 * A leaf grounded on a teacher turn (D-34).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopGroundingTurn".
 */
export interface TeachSkillLoopGroundingTurn {
  /**
   * JSON Pointer (RFC 6901) of the leaf in the IR.
   */
  path: string;
  leaf: TeachSkillLoopLeafKind;
  by: "turn";
  /**
   * Index into process_ir.turns (original index, never renumbered).
   */
  turn: number;
}
/**
 * A leaf grounded on a real sample cell (D-34; same coordinates as ProcessIrCellEvidence).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopGroundingCell".
 */
export interface TeachSkillLoopGroundingCell {
  /**
   * JSON Pointer (RFC 6901) of the leaf in the IR.
   */
  path: string;
  leaf: TeachSkillLoopLeafKind;
  by: "cell";
  file: string;
  /**
   * 0-based data row index (header excluded).
   */
  row: number;
  column: string;
}
/**
 * A ref / structure leaf grounded on a closed vocabulary: a data enum (headers, existing skills) or the schema (D-34).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopGroundingVocabulary".
 */
export interface TeachSkillLoopGroundingVocabulary {
  /**
   * JSON Pointer (RFC 6901) of the leaf in the IR.
   */
  path: string;
  leaf: TeachSkillLoopLeafKind;
  by: "enum" | "schema";
}
/**
 * A typed IR edit with provenance (D-25) — the ONLY way the IR changes in a v3 session. Stored in process_ir.patches; one audit event each.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopIrEdit".
 */
export interface TeachSkillLoopIrEdit {
  /**
   * Increasing within the session.
   */
  seq: number;
  op: TeachSkillLoopIrEditOp;
  element_id: ProcessIrElementRef1;
  patch: TeachSkillLoopJsonPatchOp[];
  before_digest: ProcessIrDigest;
  after_digest: ProcessIrDigest;
  source: TeachSkillLoopIrEditSource;
  turn: number | null;
  /**
   * Teacher words the edit is grounded on.
   */
  evidence: ProcessIrTurnEvidence[];
  actor: string;
  at: string;
  /**
   * Per-leaf evidence of every leaf this edit added or changed (D-34); [] for lock / unlock / invalidate.
   */
  grounding: TeachSkillLoopGrounding[];
}
/**
 * One RFC 6902 operation (as produced by clarify.ops_between).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopJsonPatchOp".
 */
export interface TeachSkillLoopJsonPatchOp {
  op: "add" | "remove" | "replace" | "move" | "copy" | "test";
  /**
   * JSON Pointer (RFC 6901).
   */
  path: string;
  from?: string;
  /**
   * Any JSON value.
   */
  value?: {
    [k: string]: unknown;
  };
}
/**
 * Cache key of a skill's latest test (D-22).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopLastTest".
 */
export interface TeachSkillLoopLastTest {
  test_digest: ProcessIrDigest;
  result: TeachSkillLoopTestResult;
  at: string;
}
/**
 * Cache of the last exam (D-32).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopLessonExam".
 */
export interface TeachSkillLoopLessonExam {
  result: TeachSkillLoopExamVerdict;
  ir_digest: ProcessIrDigest;
  at: string;
}
/**
 * Per-skill lesson bookkeeping (D-32), keyed by element_id.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopLessonSkill".
 */
export interface TeachSkillLoopLessonSkill {
  element_digest: ProcessIrDigest2;
  /**
   * Ids of the IR questions still open on this skill.
   */
  open_questions: string[];
  /**
   * Teacher corrections applied (no cap in v3, AD-SPEC4-1).
   */
  corrections: number;
  last_test: TeachSkillLoopLastTest | null;
}
/**
 * element_id → per-skill bookkeeping.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopLessonSkillMap".
 */
export interface TeachSkillLoopLessonSkillMap {
  [k: string]: TeachSkillLoopLessonSkill;
}
/**
 * Durable lesson state (D-32, R-28/R-29): team_sessions.data.process_ir.loop, next to ir / patches / turns. Together with the IR it is the SoT of a v3 lesson — the chat transcript is display only and no prompt ever receives it. Written only through mutate_draft with expect_version (lesson_state.save, T-33); a v2 session without it is upgraded deterministically (phase plan, empty index).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopLessonState".
 */
export interface TeachSkillLoopLessonState {
  /**
   * Shape version of this object.
   */
  lesson_schema: "1";
  phase: TeachSkillLoopPhase;
  /**
   * element_id of the skill being taught.
   */
  cursor: string | null;
  /**
   * Cursors pushed by a temporary topic switch (D-36); popped when the switched-to skill is locked or the teacher goes back.
   */
  focus_stack: ProcessIrElementRef1[];
  /**
   * One entry per teacher turn, in turn order (idempotent by message_id).
   */
  turn_index: TeachSkillLoopTurnIndexEntry[];
  skills: TeachSkillLoopLessonSkillMap;
  /**
   * Highest skill letter ever assigned in this lesson, so a removed skill's letter is never reused (D-21, AD-T16-2).
   */
  letter_high_water: ProcessIrSkillLetter | null;
  pending_route: TeachSkillLoopPendingRoute | null;
  pending_unlock: TeachSkillLoopPendingUnlock | null;
  wiring: TeachSkillLoopLessonWiring;
  exam: TeachSkillLoopLessonExam | null;
  resume: TeachSkillLoopResume;
}
/**
 * Which skill(s) one teacher turn belongs to (D-32/D-36). Points at the chat message by id; never copies chat text.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopTurnIndexEntry".
 */
export interface TeachSkillLoopTurnIndexEntry {
  /**
   * Index into process_ir.turns.
   */
  turn: number;
  /**
   * team_chat_messages id of the turn (null when the turn did not come through chat, e.g. the plan description).
   */
  message_id: string | null;
  at: string;
  route: TeachSkillLoopRouteKind;
  /**
   * Skills this turn is context for (D-33); one for cursor/explicit/classifier_confirmed, the wired skills for wiring, empty for general/ambiguous.
   */
  skill_ids: ProcessIrElementRef1[];
}
/**
 * Wiring bookkeeping (D-32). `pending` holds the last unconfirmed proposal's plan (the LLM reading is not reproducible, so the plan — not the text — is what wiring.confirm applies).
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopLessonWiring".
 */
export interface TeachSkillLoopLessonWiring {
  proposal_digest?: ProcessIrDigest;
  confirmed_digest?: ProcessIrDigest;
  pending?: TeachSkillLoopWiringPending | null;
}
/**
 * A wiring proposal awaiting the teacher's confirmation (wiring.WiringPlan.state(), D-26/D-35): wiring.confirm_edits re-plans it against the current IR and refuses with WIRING_STALE when proposal_digest no longer matches.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "TeachSkillLoopWiringPending".
 */
export interface TeachSkillLoopWiringPending {
  source: TeachSkillLoopWiringSource;
  /**
   * Target element id → its input element ids, in order.
   */
  assign: {
    [k: string]: TeachSkillLoopWiringInputs;
  };
  /**
   * Approval element id → the element it gates.
   */
  approvals: {
    [k: string]: TeachSkillLoopWiringApprovalTarget;
  };
  proposal_digest: ProcessIrDigest;
}
/**
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "VendorProfileOauthRequest".
 */
export interface VendorProfileOauthRequest4 {
  /**
   * Host of the request: the environment's token_url_by_env or base_url_by_env (no other URL).
   */
  url_from?: "token_url" | "base_url";
  /**
   * Replaces the token URL path / is appended to the base URL. No '..'.
   */
  path?: string;
  method: "GET" | "POST" | "DELETE";
  /**
   * Where params go. Default: query for GET/DELETE, form for POST.
   */
  encoding?: "query" | "form" | "json";
  params?: VendorProfileTemplate1;
  headers?: {
    [k: string]: string;
  };
  returns?: VendorProfileOauthReturns;
  error_code_path?: string;
  /**
   * @maxItems 8
   */
  success_codes?:
    | []
    | [string | number]
    | [string | number, string | number]
    | [string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number, string | number]
    | [string | number, string | number, string | number, string | number, string | number, string | number]
    | [
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number
      ]
    | [
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number,
        string | number
      ];
}
