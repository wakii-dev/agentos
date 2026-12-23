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
 * Generated index of the AgentOS contract set — one entry per file in contracts/schemas/. Do not edit: it is rebuilt by scripts/contracts/bundle.mjs on every generation run. Its only job is to give the TypeScript, Python and Rust generators one identical, self-contained input so the three languages cannot drift apart at a boundary.
 */
export interface AgentosContracts {
  bff_frame?: BffFrame;
  policy_pack?: PolicyPack;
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
