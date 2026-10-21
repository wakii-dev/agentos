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
        type: "text" | "integer" | "date" | "enum" | "boolean";
        label: string;
        required: boolean;
        value: string | number | boolean | null;
        source?: "derived" | "user" | "default";
        note?: string | null;
        min?: number | null;
        max?: number | null;
        max_length?: number | null;
        values?: string[];
      }[];
      advanced: {
        name: string;
        type: "text" | "integer" | "date" | "enum" | "boolean";
        label: string;
        required: boolean;
        value: string | number | boolean | null;
        source?: "derived" | "user" | "default";
        note?: string | null;
        min?: number | null;
        max?: number | null;
        max_length?: number | null;
        values?: string[];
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
        | "failed"
        | "cancelled";
      step_index: number;
      steps_total: number;
      step_id: string | null;
      status_text: string;
      degraded_reason: string | null;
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
    }
  | {
      card: "held";
      reason: "verify_failed" | "guard_blocked" | "policy_denied";
      text: string;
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
 * What the machine is asked to do. There is deliberately NO `op` kind: no interpreter is installed on a user machine, so deterministic operations run on the cluster and the machine only does the things that need to be there — the browser, the filesystem and the desktop (decisions 2026-10-14 §3). Adding `op` back would require reversing that decision in an ADR. Note this is a different vocabulary from a device *capability* (`file.read`, `screen`, …), which the user approves on their own machine.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobKind".
 */
export type EdgeJobKind = "replay_web" | "record_web" | "file_read" | "file_write" | "desktop_action";
/**
 * Full lifecycle, matching the edge_jobs CHECK constraint. `degraded` and `resolved` exist so a job that needs a person (a login, a missing grant) is visibly waiting on a human instead of being reported as a failure.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobStatus".
 */
export type EdgeJobStatus =
  "queued" | "leased" | "running" | "succeeded" | "failed" | "degraded" | "resolved" | "cancelled";
/**
 * Lower-case hex SHA-256.
 *
 * This interface was referenced by `AgentosContracts`'s JSON-Schema
 * via the `definition` "EdgeJobSha256Hex".
 */
export type EdgeJobSha256Hex = string;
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
 * Generated index of the AgentOS contract set — one entry per file in contracts/schemas/. Do not edit: it is rebuilt by scripts/contracts/bundle.mjs on every generation run. Its only job is to give the TypeScript, Python and Rust generators one identical, self-contained input so the three languages cannot drift apart at a boundary.
 */
export interface AgentosContracts {
  bff_frame?: BffFrame;
  chat_card?: ChatCard;
  edge_frame?: EdgeFrame;
  edge_job?: EdgeJob;
  policy_pack?: PolicyPack;
  skill_spec?: SkillSpec;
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
   * The shift ('Ca làm') this job belongs to.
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
   * Inputs already resolved by the server. Never carries a plaintext secret: a secret destined for the machine is sealed to the device public key before it enters the payload. The per-kind payload shape is owned by the task that implements that kind (ch.4 / ch.5) and is added HERE, in $defs, rather than in a second schema. Every payload carries `level` — the step's delegation level (integer 0–5, the scale of PolicyPack.max_level) — see $defs/EdgeJobLevel; set by the server (`edge_dispatch`: the step's `inputs.level`, else the per-kind default, else the dispatch is refused); the host denies a job above the pack's `max_level` and treats a missing level as 5 (fail-closed). A recorded form submit (spec mcp-enablement R-13) also carries `confirm` — see $defs/EdgeJobWriteConfirm: the only way such a job runs past the ceiling is a server-signed EdgeWriteApprovalRef (edge-frame.schema.json) for exactly this summary.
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
