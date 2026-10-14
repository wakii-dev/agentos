/**
 * Typed trial API mapping (MR !394 packages 3A.4 + 3B).
 *
 * The ONE client-side owner of the trial wire boundary. Extracted from `lib/api.ts`
 * (1,761 LOC — TD-0082) by 3A.4 WITHOUT any wire change; 3B then made the GET-detail
 * projection presence-aware. The WIRE is still untouched by the client: same endpoints,
 * same request body, same field names, same nullability. What 3B changed is (a) the
 * CLIENT-SIDE projection shape — three optional keys instead of three normalised ones,
 * see below — and (b) one additive optional field the producer already emits
 * (`trial_stale`). `lib/api.ts` keeps the `api.*` surface and delegates here.
 *
 * Two producers, one consumer chain:
 *
 * - `POST /v1/teams/{id}/trial` — `services/api/routes_teams_trial.py::trial_run`.
 *   Two DIFFERENT payload shapes on the same 200: the executed verdict (from
 *   `services/runtime/ai/trial_runner.py::run_real_trial` + `sample_available` +
 *   `publish_gate_enabled`, plus `trial_stale` when the completion CAS was refused) and
 *   the readiness refusal (`_trial_readiness_block` + `canonical_issues`). The client
 *   applies **no field mapping** to either — it returns `data` verbatim — so this
 *   module owns the payload's TYPE, not a transform. That is deliberate: the refusal
 *   branch is detected by reading `not_ready` / `overall_status` downstream
 *   (`useTrialOrchestration`), and collapsing the two shapes into one normalised object
 *   here would erase the absent-vs-present distinction the caller keys off.
 * - `GET /v1/teams/{id}` — `services/api/routes_teams_drafts.py::get_draft`
 *   projects three trial facts (`trial_results`, `trial_status`,
 *   `publish_gate_enabled`). `mapTeamDetailTrial` is the ONLY place those three
 *   become the `DraftState` HYDRATE input.
 *
 * ## Absent versus explicitly-present-empty — PRESENCE-PRESERVING since Stage 18
 *
 * Package 3A.4 characterised this mapping as TOTAL: `|| []` / `|| {}` / `!!` collapsed
 * "the wire carried nothing" into "the wire carried an empty value", so the reducer
 * could not tell them apart and its "key absent" branches were unreachable (TD-0098).
 * Package 3B needs exactly that distinction: after a readiness refusal the producer now
 * writes the `not_ready` state atomically — `trial_results: []` and a `trial_status`
 * holding ONLY `{latest: {…not_ready…}}` (the whole per-mode map, possibly a green,
 * is dropped) — and the FE must CLEAR the stale rows and the stale green authority
 * instead of keeping them. So the projection stops normalising and preserves presence:
 *
 * | wire field             | absent / `undefined` | present `null`     | present empty        | present value  |
 * |------------------------|----------------------|--------------------|----------------------|----------------|
 * | `trial_results`        | key OMITTED          | `[]` (present)     | `[]`, identity kept  | identity kept  |
 * | `trial_status`         | key OMITTED          | `{}` (present)     | `{}`, identity kept  | identity kept  |
 * | `publish_gate_enabled` | key OMITTED          | key OMITTED        | n/a (no empty bool)  | `!!value`      |
 *
 * The mapper is still TOTAL in the sense that matters — it never invents data and never
 * fails — but it is no longer SURJECTIVE onto all three keys: an omitted wire key yields
 * an omitted projection key, which `hydrateTrialSlice` reads as "keep the prior value".
 * A present-but-empty value yields a present-but-empty projection value, which the
 * reducer reads as "CLEAR". Every defensive normalisation above points the same way —
 * fail-closed: it may close the publish gate, never open it.
 *
 * Presence is expressed as `undefined`-versus-value, NOT with the `in` operator. This
 * repo does not enable `exactOptionalPropertyTypes` (verified: `services/ui/tsconfig.json`),
 * so an optional property may legally hold an explicit `undefined`, and TypeScript's own
 * conformance baselines are explicit that `in` tests EXISTENCE and does not narrow on an
 * `undefined` value. The host spreads the projection field-by-field
 * (`trialResults: d.trialResults` in `pages-next/TeamCreation.tsx`), which turns an
 * omitted key into a present key holding `undefined` — so `in` would disagree with the
 * only writer while `=== undefined` agrees with both spellings.
 *
 * There is still no `sample_available` on GET detail at all (only on POST), so a resume
 * cannot restore `sampleAvailable` — that one gap remains characterised by
 * `src/__tests__/trialApiContract.test.ts`. The trial-contract typing debt is now closed:
 * `canonical_issues` (TD-0100), the top-level `duration_ms`, `blocking[].severity` and the
 * per-mode summary's `agents`/`had_sample`/`not_ready` (TD-0102) are DECLARED below — the
 * producer always emitted them and the client no longer reads any through a structural
 * cast — and the dead request field `sample_data_mode` was dropped from the POST body
 * (TD-0102: `TrialBody` declared but never read it; the lane is `body.mode` alone).
 */
// `Unresolved` stays declared in `lib/api.ts` (it belongs to the intake lane, not the
// trial lane) and is pulled in TYPE-ONLY: the import is erased at compile time, so this
// module has no runtime dependency on the HTTP client and no import cycle exists at
// runtime. Moving the declaration would relocate a public type for no behavioural gain.
import type { Unresolved } from '@/lib/api';

/** The trial lane the run executes in — mirrors the `mode` field POST /trial accepts.
 *  Mode A ('sample') is the fetch-free logic check; Mode B ('real') is the real
 *  end-to-end replay and the only publish-eligible run. Structurally equal to the
 *  reducer's `TrialMode` (`pages-next/teamCreation/draftTrialSlice.ts`), which stays a
 *  separate literal union so the reducer has no dependency on the HTTP client; the
 *  contract test asserts the two agree. */
export type TrialRunMode = 'sample' | 'real';

/** One acceptance-criterion verdict on a trial row. `passed: null` = not evaluated. */
export interface TrialWireAcceptance {
  id: string;
  kind: string;
  passed: boolean | null;
  detail?: string;
}

/** Display-only friendly-error envelope on a failed/simulated row. Every field is
 *  independently nullable on the wire, and the whole object may be `null`. */
export interface TrialWireErrorMeta {
  error_code?: string | null;
  op_id?: string | null;
  available_columns?: string[] | null;
  did_you_mean?: string | null;
  detail?: string | null;
  agent_id?: string | null;
  recording_id?: string | null;
}

/** One per-agent trial row. `agent_id` is optional: older resumed drafts and the
 *  legacy preview path omit it. */
export interface TrialWireResult {
  agent_id?: string;
  agent_name: string;
  status: string;
  duration_ms: number;
  output_summary: string;
  mode?: string;
  acceptance?: TrialWireAcceptance[];
  error_meta?: TrialWireErrorMeta | null;
}

/** One blocking readiness issue on the refusal branch. `severity` (TD-0102) is emitted by
 *  the producer (`_trial_readiness_block` — 'error') and now declared; the client does not
 *  branch on it. */
export interface TrialWireBlocking {
  code?: string;
  message?: string;
  where?: string;
  severity?: string;
}

/** One canonical readiness issue (TD-0100) the route merges onto a not-ready refusal
 *  (`routes_teams_trial.py`: both the readiness block and the sample-resolution block).
 *  `pointer` is a raw `step:<agent_id>:op:<op_id>` location token on the wire — or `null`
 *  — which the consumer maps to a friendly "An X (bước N)" label; it is NEVER surfaced
 *  raw. Declared so `useTrialOrchestration` reads it typed, not through a structural cast. */
export interface TrialWireCanonicalIssue {
  code: string;
  detail: string;
  pointer?: string | null;
}

/** `data` of POST /v1/teams/{id}/trial — the union of the executed-verdict branch and
 *  the readiness-refusal branch, exactly as declared inline before the extraction. Every
 *  field except `results` is optional because each branch emits a different subset:
 *  `sample_available` / `publish_gate_enabled` only on the executed branch,
 *  `not_ready` / `blocking` / `unresolved` only on the refusal branch, and `trial_stale`
 *  only when the executed branch's completion compare-and-set was refused. */
export interface TrialRunWireData {
  results: TrialWireResult[];
  overall_status?: string;
  mode?: string;
  real_pass?: boolean;
  any_simulated?: boolean;
  /** TD-0102: the executed branch's total wall-clock (`run_real_trial` returns it at the
   *  top level). Declared so the pass-through payload is fully typed; the FE does not
   *  render it. Absent on the refusal branch. */
  duration_ms?: number;
  sample_available?: boolean;
  publish_gate_enabled?: boolean;
  not_ready?: boolean;
  blocking?: TrialWireBlocking[];
  unresolved?: Unresolved[];
  /** TD-0100: the canonical readiness issues the route merges onto BOTH refusal branches
   *  (`routes_teams_trial.py`). Present only on a not-ready refusal; the consumer maps each
   *  to a friendly ErrorMessage. Declared so it is read typed, not via a structural cast. */
  canonical_issues?: TrialWireCanonicalIssue[];
  /** Package 3B (`routes_teams_trial.py`, the `StaleTrialError` branch): the run
   *  executed, but the completion compare-and-set matched no row — a newer start or an
   *  invalidation had already moved the trial authority on — so the server persisted
   *  NOTHING and this verdict has no authority. HTTP stays 200 because the run itself
   *  did not error; the flag is the ONLY signal that the payload must not be banked.
   *  Present only on that branch: `true` or absent, never `false`. */
  trial_stale?: boolean;
}

/** The `{ok, data}` envelope POST /trial returns. */
export interface TrialRunWireEnvelope {
  ok: boolean;
  data: TrialRunWireData;
}

/** The request body POST /trial carries. `mode` MUST be present: the backend defaults an
 *  absent mode to 'sample', so dropping it would silently run Mode A while the UI records
 *  a Mode B green (the false green R-13 removes). TD-0102 dropped the dead
 *  `sample_data_mode` field the backend declared on `TrialBody` but never read. */
export interface TrialRunRequestBody {
  mode: TrialRunMode;
}

/** Build the POST /trial body. */
export function trialRunRequestBody(mode: TrialRunMode): TrialRunRequestBody {
  return { mode };
}

/** One per-agent {status, mode} pair inside a persisted per-mode summary
 *  (`_summarize_trial` → `agents[]`). TD-0102: declared so the summary shape is honest. */
export interface TrialWireModeAgent {
  agent_id?: string;
  status?: string;
  mode?: string;
}

/** One persisted per-mode verdict inside `trial_status`. Mirrors the gate-relevant fields
 *  of `routes_teams_trial._summarize_trial`. TD-0102: `agents` / `had_sample` /
 *  `not_ready` are persisted by the producer (`_summarize_trial` + `record_trial_not_ready`)
 *  and now declared; the FE gate keys off `overall_status`/`mode`/`real_pass` only. */
export interface TrialWireModeSummary {
  overall_status?: string;
  mode?: string;
  real_pass?: boolean;
  any_simulated?: boolean;
  agents?: TrialWireModeAgent[];
  had_sample?: boolean;
  not_ready?: boolean;
}

/** `trial_status` on GET detail: the persisted per-mode verdict the publish gate reads. */
export interface TrialWireStatus {
  latest?: TrialWireModeSummary;
  mode_a?: TrialWireModeSummary;
  mode_b?: TrialWireModeSummary;
}

/** The trial subset of the GET /v1/teams/{id} `data` object. `trial_status` is optional
 *  but NON-nullable, and that is the ratified contract (TD-0101, direction "backend
 *  guarantees non-null"): the producer `routes_teams_drafts.get_draft` projects
 *  `sess.get("trial_status") or {}` / `... or []` / a plain bool, so the WIRE never carries
 *  `null` for any of the three keys. `mapTeamDetailTrial`'s `WireValue<T>` tolerance for an
 *  explicit `null` is defense-in-depth for the raw JSONB read only (reachable in tests via
 *  a cast), NOT a wire possibility — widening these to `| null` would make the type LESS
 *  honest about the producer. `publish_gate_enabled` absent-vs-`false` is handled by the
 *  presence-preserving mapper (TD-0098). Both are pinned by `trialApiContract.test.ts`. */
export interface TeamDetailTrialWire {
  trial_results?: TrialWireResult[];
  trial_status?: TrialWireStatus;
  publish_gate_enabled?: boolean;
}

/** What `api.teamGet` exposes for the trial half — the exact keys the host forwards
 *  into the reducer's HYDRATE payload.
 *
 *  Package 3B: all three are OPTIONAL, and that is the whole point. A key is present
 *  here if and only if the wire carried it, so `hydrateTrialSlice` can distinguish
 *  "the server said nothing about this" (absent → keep the prior value) from "the
 *  server said: empty" (present → clear). Making any of them required again re-collapses
 *  the distinction and breaks the compile-time guard in
 *  `src/__tests__/trialApiContract.test.ts`. */
export interface TeamDetailTrialProjection {
  trialResults?: TrialWireResult[];
  trialStatus?: TrialWireStatus;
  publishGateEnabled?: boolean;
}

/** A wire value read out of a JSONB column: it may be absent, explicitly `null`, or a
 *  real value. The declared `TeamDetailTrialWire` fields are non-nullable because the
 *  producer's `or []` / `or {}` never emits `null`, and widening them would be a pinned
 *  contract change — so the mapper reads them through this alias instead, which keeps
 *  the pre-3B `||` tolerance for `null` explicit and local. */
type WireValue<T> = T | null | undefined;

/**
 * Map the GET-detail trial fields onto the presence-preserving projection (Package 3B).
 *
 * - `trialResults` — omitted when `trial_results` is absent; otherwise present. A real
 *   array is returned BY IDENTITY (including the server's own `[]`); an explicit `null`
 *   becomes a present `[]`, i.e. "the server reports no rows", which clears the table.
 * - `trialStatus` — omitted when `trial_status` is absent; otherwise present. `{}` and
 *   `null` are both present-empty, so the per-mode greens hydrate CLOSED rather than
 *   surviving from the previous verdict. The `not_ready` state arrives here as a present
 *   `{latest: {…}}` with no `mode_a`/`mode_b` — present, non-empty, and still no green.
 * - `publishGateEnabled` — omitted when `publish_gate_enabled` carries no value (absent
 *   or `null`), so enforcement is INHERITED rather than silently dropped; a present
 *   boolean still overwrites (`!!value`, so an older non-boolean truthy value behaves as
 *   it always did). Omitting on absence can only keep enforcement ON, never turn it off.
 */
export function mapTeamDetailTrial(d: TeamDetailTrialWire): TeamDetailTrialProjection {
  const projection: TeamDetailTrialProjection = {};

  const results: WireValue<TrialWireResult[]> = d.trial_results;
  if (results !== undefined) projection.trialResults = results ?? [];

  // R-13: the backend's persisted per-mode trial verdict {latest, mode_a, mode_b}
  // — hydrates the FE publish gate from the SAME facts the activate gate reads.
  const status: WireValue<TrialWireStatus> = d.trial_status;
  if (status !== undefined) projection.trialStatus = status ?? {};

  // R-13: whether THIS tenant enforces the publish gate (teams.publish_gate
  // tenant_config flag). The FE disables the activate button only when the
  // backend would actually 409 — keeping the two gates in lock-step.
  const gate: WireValue<boolean> = d.publish_gate_enabled;
  if (gate !== undefined && gate !== null) projection.publishGateEnabled = !!gate;

  return projection;
}
