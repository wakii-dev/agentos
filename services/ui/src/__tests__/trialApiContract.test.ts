// Trial typed-API boundary contract (MR !394 packages 3A.4 + 3B).
//
// Pins the client-side trial mapping — the request body and payload TYPE of
// `POST /v1/teams/{id}/trial`, and the `GET /v1/teams/{id}` trial projection — for both
// wire shapes: a field ABSENT versus a field PRESENT-BUT-EMPTY (`[]` / `{}` / `null` /
// `''` / `false`).
//
// Package 3A.4 characterised the mapping and deliberately pinned the places where it
// ERASED information (absence and emptiness collapsing to one value), so that the
// verdict-lifecycle change would have to move a red test. Package 3B (Stage 18) is that
// change: the GET-detail projection now PRESERVES presence, and every superseded pin
// below says so in place — `SUPERSEDES '<old test name>'` plus the reason. Nothing was
// silently deleted. Two contract deltas are quoted as one-line type aliases (a new
// optional `trial_stale` on POST; three optional keys on the projection) so a third,
// unintended change still fails the compile-time guards.
//
// The producer of every fixture below is quoted with a file reference so both ends of
// the contract are read together:
//   • executed verdict — services/runtime/ai/trial_runner.py:487-497 (`run_real_trial`
//     returns {overall_status, duration_ms, results, mode, real_pass, any_simulated})
//     plus services/api/routes_teams_trial.py:312,315 (the route stamps
//     `sample_available` and `publish_gate_enabled` onto that same `data`), and the
//     Package-3B `except StaleTrialError:` branch which stamps `trial_stale`.
//   • readiness refusal — services/api/routes_teams_trial.py:71-80 (ready-path refusal)
//     and :83-97 (the fail-closed refusal), both returning {overall_status:'not_ready',
//     not_ready, mode, real_pass, any_simulated, unresolved, blocking, results:[]},
//     plus :218 where `canonical_issues` is merged into that same dict.
//   • detail projection — services/api/routes_teams_drafts.py:260,264,268
//     (`trial_results` or [], `trial_status` or {}, `publish_gate_enabled` bool).
//
// The last block traces one value END-TO-END across the boundary: wire → typed api →
// `hydrateTrialSlice` (the Stage-15 reducer owner), which is where the two layers must
// agree. The full chain down to the publish/activation gate decision lives in
// `trialLifecycleHydration.test.ts`.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { api } from '@/lib/api';
import type { Unresolved } from '@/lib/api';
import {
  mapTeamDetailTrial, trialRunRequestBody,
  type TeamDetailTrialProjection, type TeamDetailTrialWire, type TrialRunMode, type TrialRunWireData,
  type TrialWireAcceptance, type TrialWireBlocking, type TrialWireCanonicalIssue, type TrialWireErrorMeta,
  type TrialWireModeAgent, type TrialWireModeSummary, type TrialWireResult, type TrialWireStatus,
} from '@/lib/trialApi';
import type { TrialMode } from '@/pages-next/teamCreation/draftTrialSlice';

const BASE = '/api';
type FetchCall = { url: string; init: RequestInit };
let calls: FetchCall[] = [];

function stubJson(body: unknown, status = 200) {
  calls = [];
  const f = vi.fn(async (url: string, init: RequestInit = {}) => {
    calls.push({ url, init });
    return new Response(JSON.stringify(body), {
      status,
      statusText: 'OK',
      headers: { 'content-type': 'application/json' },
    });
  });
  vi.stubGlobal('fetch', f);
  return f;
}
const lastCall = (): FetchCall => calls[calls.length - 1];
const lastPath = (): string => lastCall().url.replace(BASE, '');
const lastBody = (): Record<string, unknown> => JSON.parse(String(lastCall().init.body));

beforeEach(() => {
  localStorage.setItem('agentops.token', 'tkn');
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

// ── Producer fixtures (verbatim key sets, values simplified) ─────────────────

/** `trial_runner.py::run_real_trial` (return at :487-497) + the two flags
 *  `routes_teams_trial.py::trial_run` stamps at :312 / :315 — the EXECUTED branch.
 *  Note `duration_ms` at the top level: the producer sends it (:491), the client type has
 *  never declared it, and the verbatim pass-through therefore still carries it. */
const executedWire = () => ({
  overall_status: 'pass',
  duration_ms: 12,
  results: [{ agent_id: 'a1', agent_name: 'An A', status: 'pass', duration_ms: 5, output_summary: 'ok', mode: 'executed' }],
  mode: 'real_end_to_end',
  real_pass: true,
  any_simulated: false,
  sample_available: false,
  publish_gate_enabled: true,
});

/** `routes_teams_trial.py::_trial_readiness_block` — the fail-closed verdict at :83-97
 *  (the ready-path refusal at :71-80 has the same key set) — plus the `canonical_issues`
 *  the route merges in at :218. `results`, `unresolved` are PRESENT-BUT-EMPTY here;
 *  `sample_available` / `publish_gate_enabled` are ABSENT. */
const refusalWire = () => ({
  overall_status: 'not_ready',
  not_ready: true,
  mode: 'real_end_to_end',
  real_pass: false,
  any_simulated: false,
  unresolved: [],
  blocking: [{ code: 'READINESS_CHECK_FAILED', severity: 'error', where: 'trial.readiness', message: 'Không thể xác minh trạng thái sẵn sàng; vui lòng thử lại.' }],
  results: [],
  canonical_issues: [{ code: 'READINESS_CHECK_FAILED', detail: 'Quy trình chưa sẵn sàng.', pointer: 'trial.readiness' }],
});

const row = (status = 'pass'): TrialWireResult => ({ agent_name: 'An A', status, duration_ms: 1, output_summary: 'ok', mode: 'executed' });

// ── The pre-extraction contract, quoted verbatim, as a compile-time guard ─────
// These two aliases are the EXACT inline types `lib/api.ts` declared before package
// 3A.4 (git e20c144e: `teamTrial`'s `call<{ok, data:…}>` generic and the trial fields of
// `teamGet`'s). The `MutuallyAssignable` + `SameKeys` PAIR below fails to compile if the
// extracted types add, drop, rename or re-nullify a single field, at any depth — so "the
// typed contract is unchanged" is checked by tsc on every run, not asserted in prose.
type PreExtractionTrialRunData = { results: Array<{ agent_id?: string; agent_name: string; status: string; duration_ms: number; output_summary: string; mode?: string; acceptance?: Array<{ id: string; kind: string; passed: boolean | null; detail?: string }>; error_meta?: { error_code?: string | null; op_id?: string | null; available_columns?: string[] | null; did_you_mean?: string | null; detail?: string | null; agent_id?: string | null; recording_id?: string | null } | null }>; overall_status?: string; mode?: string; real_pass?: boolean; any_simulated?: boolean; sample_available?: boolean; publish_gate_enabled?: boolean; not_ready?: boolean; blocking?: Array<{ code?: string; message?: string; where?: string }>; unresolved?: Unresolved[] };
type PreExtractionDetailTrial = { trial_results?: Array<{ agent_name: string; agent_id?: string; status: string; duration_ms: number; output_summary: string; mode?: string; acceptance?: Array<{ id: string; kind: string; passed: boolean | null; detail?: string }>; error_meta?: { error_code?: string | null; op_id?: string | null; available_columns?: string[] | null; did_you_mean?: string | null; detail?: string | null; agent_id?: string | null; recording_id?: string | null } | null }>; trial_status?: { latest?: { overall_status?: string; mode?: string; real_pass?: boolean; any_simulated?: boolean }; mode_a?: { overall_status?: string; mode?: string; real_pass?: boolean; any_simulated?: boolean }; mode_b?: { overall_status?: string; mode?: string; real_pass?: boolean; any_simulated?: boolean } }; publish_gate_enabled?: boolean };

// TS 5.9 has no exact-type operator (`satisfies` only checks assignability, so it too
// tolerates an extra key), and `Exact` below is the bidirectional-assignability pattern
// TypeScript's own conditional-type baselines use. It is tuple-wrapped (`[A] extends [B]`)
// so a union type is compared as a whole instead of distributing member-by-member.
type Exact<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false;
type MutuallyAssignable<A, B> = Exact<A, B> extends true ? true : never;
// Assignability alone tolerates an ADDED optional property — at EVERY depth, not only at
// the top level (verified by mutation: adding `smuggled?: string` to the row's
// `error_meta`, to `blocking[]`, to `trial_status` or to a per-mode summary leaves
// `MutuallyAssignable` green). So each shape is ALSO pinned by its key set, and every
// nested shape is pinned in its own right rather than only through its wrapper. Together
// the two catch add / drop / rename / re-nullify anywhere in the trial contract.
type SameKeys<A, B> = Exact<keyof A, keyof B> extends true ? true : never;
type Pinned<Now, Pre> = [MutuallyAssignable<Now, Pre>, SameKeys<Now, Pre>];

// ── Package 3B (Stage 18) — the two DELIBERATE contract deltas, quoted ────────
// Everything above stays the verbatim PRE-3B contract. Stage 18 changes exactly two
// things, each declared here as a reviewable one-line delta against that transcription,
// so a THIRD (unintended) change still fails the pinned pairs below.
//
// (1) POST /trial gains ONE additive optional field. The producer stamps it only on the
//     executed branch whose completion compare-and-set was refused
//     (`services/api/routes_teams_trial.py`, `except StaleTrialError:` →
//     `data["trial_stale"] = True`): HTTP stays 200 and NOTHING was persisted.
type Stage3BTrialRunData = PreExtractionTrialRunData & { trial_stale?: boolean };
// Tech-debt burndown (TD-0100 / TD-0102): the client now DECLARES producer fields it
// previously ignored — `canonical_issues` (merged onto both refusal branches) and the
// top-level `duration_ms` on the run payload. The WIRE is unchanged (the producer always
// emitted them); only the client declaration catches up. Quoted here as an explicit delta
// against the Stage-3B shape so a further unintended field still fails the pinned pairs.
type CurrentTrialRunData = Stage3BTrialRunData & { canonical_issues?: TrialWireCanonicalIssue[]; duration_ms?: number };
// (2) The GET-detail PROJECTION — client-side only; the WIRE type `TeamDetailTrialWire`
//     is untouched — turns its three REQUIRED keys into three OPTIONAL ones, so a wire
//     key the server omitted stays omitted and `hydrateTrialSlice` can branch on
//     presence instead of on a normalised empty value (TD-0098).
type Stage3BDetailProjection = { trialResults?: TrialWireResult[]; trialStatus?: TrialWireStatus; publishGateEnabled?: boolean };
type PreStage3BDetailProjection = { trialResults: TrialWireResult[]; trialStatus: TrialWireStatus; publishGateEnabled: boolean };

// The pre-extraction nested shapes, derived from the two quoted aliases above so there is
// exactly ONE transcription of the old contract in this file.
type PreRow = NonNullable<PreExtractionDetailTrial['trial_results']>[number];
type PreAcceptance = NonNullable<PreRow['acceptance']>[number];
type PreErrorMeta = NonNullable<PreRow['error_meta']>;
type PreBlocking = NonNullable<PreExtractionTrialRunData['blocking']>[number];
type PreStatus = NonNullable<PreExtractionDetailTrial['trial_status']>;
type PreModeSummary = NonNullable<PreStatus['latest']>;
// Tech-debt burndown (TD-0102): a blocking item now declares `severity`, and a per-mode
// summary now declares `agents`/`had_sample`/`not_ready` — all producer-emitted, WIRE
// unchanged. Quoted as explicit deltas against the frozen nested pre-extraction shapes.
type CurrentBlocking = PreBlocking & { severity?: string };
type CurrentModeSummary = PreModeSummary & { agents?: TrialWireModeAgent[]; had_sample?: boolean; not_ready?: boolean };

const RUN_DATA_UNCHANGED: MutuallyAssignable<TrialRunWireData, CurrentTrialRunData> = true;
const RUN_DATA_KEYS_UNCHANGED: SameKeys<TrialRunWireData, CurrentTrialRunData> = true;
// The payload gained exactly THREE optional keys over the pre-extraction transcription —
// `trial_stale` (Stage 3B), plus `canonical_issues` and `duration_ms` (burndown TD-0100 /
// TD-0102). An ADDED optional property leaves `MutuallyAssignable` green (documented above),
// so the delta is pinned by key set: this resolves to `true` only while the difference is
// exactly those three names — a fourth smuggled field makes it `false` and fails the build.
const RUN_DATA_DELTA_VS_PRE_EXTRACTION: Exact<Exclude<keyof TrialRunWireData, keyof PreExtractionTrialRunData>, 'trial_stale' | 'canonical_issues' | 'duration_ms'> = true;
const DETAIL_TRIAL_UNCHANGED: MutuallyAssignable<TeamDetailTrialWire, PreExtractionDetailTrial> = true;
const DETAIL_TRIAL_KEYS_UNCHANGED: SameKeys<TeamDetailTrialWire, PreExtractionDetailTrial> = true;
// The PROJECTION is pinned to its new all-optional shape…
const PROJECTION_PINNED: Pinned<TeamDetailTrialProjection, Stage3BDetailProjection> = [true, true];
// …and proven to be genuinely presence-preserving rather than the old total one: `{a: T}`
// is assignable to `{a?: T}` but NOT the reverse, so mutual assignability with the
// all-required pre-3B shape must be FALSE. Re-collapsing any one key to required (the
// TD-0098 regression) flips this to `true` and breaks the build; `SameKeys` cannot see
// optionality at all, which is why this direction is asserted separately.
const PROJECTION_NO_LONGER_TOTAL: Exact<TeamDetailTrialProjection, PreStage3BDetailProjection> = false;
// The row shape is nested inside both aliases; pin it directly too so a field added to a
// trial ROW (the shape the results table renders) cannot slip through either wrapper.
const ROW_KEYS_UNCHANGED: SameKeys<TrialWireResult, PreRow> = true;
const ROW_UNCHANGED: MutuallyAssignable<TrialWireResult, PreRow> = true;
// …and the same for every shape nested BELOW the row / below `trial_status`, which
// assignability on the wrapper cannot see.
const ACCEPTANCE_PINNED: Pinned<TrialWireAcceptance, PreAcceptance> = [true, true];
const ERROR_META_PINNED: Pinned<TrialWireErrorMeta, PreErrorMeta> = [true, true];
const BLOCKING_PINNED: Pinned<TrialWireBlocking, CurrentBlocking> = [true, true];
const STATUS_PINNED: Pinned<TrialWireStatus, PreStatus> = [true, true];
const MODE_SUMMARY_PINNED: Pinned<TrialWireModeSummary, CurrentModeSummary> = [true, true];

// ── POST /trial — request body ───────────────────────────────────────────────

describe('trial API — POST /trial request body', () => {
  it('sends ONLY mode — the dead sample_data_mode field was dropped (TD-0102)', () => {
    expect(trialRunRequestBody('real')).toEqual({ mode: 'real' });
    expect(trialRunRequestBody('sample')).toEqual({ mode: 'sample' });
    // Exactly one key: the backend declared `sample_data_mode` on `TrialBody` but never
    // read it (the lane is `body.mode` alone), so the client no longer sends it. An older
    // client that still does is tolerated — `TrialBody` ignores unknown keys.
    expect(Object.keys(trialRunRequestBody('sample'))).toEqual(['mode']);
  });

  it('api.teamTrial posts that body to the unchanged path, defaulting mode to sample', async () => {
    stubJson({ ok: true, data: executedWire() });
    await api.teamTrial('s1');
    expect(lastPath()).toBe('/v1/teams/s1/trial');
    expect(lastCall().init.method).toBe('POST');
    // The default MUST be explicit in the body: the backend treats an absent mode as
    // Mode A, so a dropped arg would run the cheap lane while the UI records Mode B.
    expect(lastBody()).toEqual({ mode: 'sample' });

    stubJson({ ok: true, data: executedWire() });
    await api.teamTrial('s1', 'real');
    expect(lastBody()).toEqual({ mode: 'real' });
  });

  it('the client trial mode agrees with the reducer trial mode (two literal unions, one contract)', () => {
    const fromApi: TrialRunMode = 'real';
    const toReducer: TrialMode = fromApi;      // compiles only if the unions agree
    const back: TrialRunMode = toReducer;
    expect([fromApi, toReducer, back]).toEqual(['real', 'real', 'real']);
  });

  it('the extracted wire types are mutually assignable with the pre-extraction inline ones', () => {
    // The values are trivially `true`; the PROOF is that `MutuallyAssignable<…>` and
    // `SameKeys<…>` resolve to `true` rather than `never` under tsc — see the aliases
    // above. Adding, dropping, renaming or re-nullifying a trial field breaks the build,
    // at the top level AND inside a row / error_meta / blocking / trial_status. Package 3B
    // widened the POST payload by `trial_stale` and made the GET-detail PROJECTION
    // all-optional; the burndown then DECLARED `canonical_issues` + `duration_ms` (and
    // `severity` on blocking, `agents`/`had_sample`/`not_ready` on a per-mode summary);
    // every delta is quoted as a one-line alias and asserted here, so a further unintended
    // change still fails.
    expect([
      RUN_DATA_UNCHANGED, RUN_DATA_KEYS_UNCHANGED, RUN_DATA_DELTA_VS_PRE_EXTRACTION,
      DETAIL_TRIAL_UNCHANGED, DETAIL_TRIAL_KEYS_UNCHANGED,
      ROW_UNCHANGED, ROW_KEYS_UNCHANGED,
    ]).toEqual([true, true, true, true, true, true, true]);
    expect(PROJECTION_PINNED).toEqual([true, true]);
    expect(PROJECTION_NO_LONGER_TOTAL).toBe(false);
    expect([
      ACCEPTANCE_PINNED, ERROR_META_PINNED, BLOCKING_PINNED,
      STATUS_PINNED, MODE_SUMMARY_PINNED,
    ]).toEqual([[true, true], [true, true], [true, true], [true, true], [true, true]]);
  });
});

// ── POST /trial — response is a verbatim pass-through ────────────────────────

describe('trial API — POST /trial response: absent vs present-but-empty', () => {
  it('the EXECUTED payload passes through key-for-key, absent keys staying absent', async () => {
    const wire = executedWire();
    stubJson({ ok: true, data: wire });
    const res = await api.teamTrial('s1', 'real');

    expect(res).toEqual(wire);
    // Refusal-only keys are ABSENT (not `false`, not `[]`) — the consumer's
    // `res.not_ready || res.overall_status === 'not_ready'` test relies on that.
    expect('not_ready' in res).toBe(false);
    expect('blocking' in res).toBe(false);
    expect('unresolved' in res).toBe(false);
    // TD-0102: `duration_ms` is a DECLARED top-level field now — read it typed, no cast.
    expect(res.duration_ms).toBe(12);
  });

  it('the REFUSAL payload keeps present-but-empty results/unresolved and omits the two flags', async () => {
    const wire = refusalWire();
    stubJson({ ok: true, data: wire });
    const res = await api.teamTrial('s1', 'real');

    expect(res).toEqual(wire);
    expect(res.not_ready).toBe(true);
    // PRESENT-BUT-EMPTY: the key exists and is an empty array, distinguishable here.
    expect('results' in res).toBe(true);
    expect(res.results).toEqual([]);
    expect('unresolved' in res).toBe(true);
    expect(res.unresolved).toEqual([]);
    // ABSENT on this branch — the consumer's `typeof … === 'boolean'` guards therefore
    // skip both dispatches and the prior flags are kept.
    expect('sample_available' in res).toBe(false);
    expect('publish_gate_enabled' in res).toBe(false);
    expect(typeof res.sample_available === 'boolean').toBe(false);
    expect(typeof res.publish_gate_enabled === 'boolean').toBe(false);
    // TD-0100: `canonical_issues` is a DECLARED field now — read it typed, no cast. Its
    // items expose `code`/`detail`/`pointer` (pointer may be null) as the consumer reads them.
    expect(res.canonical_issues).toHaveLength(1);
    const issue = res.canonical_issues?.[0];
    expect(issue?.code).toBe('READINESS_CHECK_FAILED');
    expect(typeof issue?.detail).toBe('string');
    // The producer also emits `severity` on each blocking item — declared now (TD-0102).
    expect(res.blocking?.[0]?.severity).toBe('error');
  });

  it('an explicitly-false flag is NOT the same input as an absent one (both reach the caller)', async () => {
    stubJson({ ok: true, data: { ...executedWire(), sample_available: false, publish_gate_enabled: false } });
    const present = await api.teamTrial('s1', 'real');
    expect(typeof present.sample_available === 'boolean').toBe(true);
    expect(present.sample_available).toBe(false);
    expect(typeof present.publish_gate_enabled === 'boolean').toBe(true);
    expect(present.publish_gate_enabled).toBe(false);

    const { sample_available: _sa, publish_gate_enabled: _pge, ...withoutFlags } = executedWire();
    stubJson({ ok: true, data: withoutFlags });
    const absent = await api.teamTrial('s1', 'real');
    expect('sample_available' in absent).toBe(false);
    expect('publish_gate_enabled' in absent).toBe(false);
  });

  it('absent blocking/unresolved and present-but-empty ones give the caller the same pending count', async () => {
    // The consumer computes `(res.blocking?.length ?? 0) + (res.unresolved?.length ?? 0)`.
    const pending = (r: { blocking?: unknown[]; unresolved?: unknown[] }) =>
      (r.blocking?.length ?? 0) + (r.unresolved?.length ?? 0);
    stubJson({ ok: true, data: { ...refusalWire(), blocking: [], unresolved: [] } });
    expect(pending(await api.teamTrial('s1', 'real'))).toBe(0);
    const { blocking: _b, unresolved: _u, ...noLists } = refusalWire();
    stubJson({ ok: true, data: noLists });
    expect(pending(await api.teamTrial('s1', 'real'))).toBe(0);
  });

  it('an empty results list still arrives as an empty list (never coerced away)', async () => {
    stubJson({ ok: true, data: { ...executedWire(), results: [], overall_status: 'fail', real_pass: false } });
    const res = await api.teamTrial('s1', 'real');
    expect(res.results).toEqual([]);
    expect(Array.isArray(res.results)).toBe(true);
  });

  it('trial_stale is DECLARED and passes through; it is absent on a normal executed run', async () => {
    // Package 3B: stamped only when the completion compare-and-set was refused
    // (`routes_teams_trial.py`, `except StaleTrialError:`). HTTP is still 200 and the rows
    // are still real output — the flag is the ONLY signal that the server persisted
    // nothing, so the consumer must not bank the verdict.
    stubJson({ ok: true, data: { ...executedWire(), trial_stale: true } });
    const stale = await api.teamTrial('s1', 'real');
    expect(stale.trial_stale).toBe(true);
    // Reading it needs no cast any more — the field is part of the typed payload.
    const flag: boolean | undefined = stale.trial_stale;
    expect(flag).toBe(true);

    stubJson({ ok: true, data: executedWire() });
    const fresh = await api.teamTrial('s1', 'real');
    expect('trial_stale' in fresh).toBe(false);
    expect(fresh.trial_stale).toBeUndefined();
  });
});

// ── GET detail — the mapped trial projection ─────────────────────────────────

describe('trial API — GET detail projection: absent vs present-but-empty', () => {
  // ⚠ Package 3B (Stage 18) rewrote this block. Every Stage-17 pin that recorded the
  // absent→empty COLLAPSE was replaced by the pin for the presence-preserving rule, and
  // each replacement says which pin it supersedes and why. The collapse was the reason
  // `hydrateTrialSlice` could not tell "the server said nothing" from "the server said
  // empty" (TD-0098), which is precisely what the atomic not-ready transition needs.

  it('an ABSENT wire field yields NO projection key (the mapping is no longer surjective)', () => {
    // SUPERSEDES 'always yields all three keys (the mapping is TOTAL)'. Totality over the
    // key set is exactly what erased presence before the reducer ran. The mapper is still
    // total as a FUNCTION (never throws, never invents data) — it just stops inventing keys.
    const out = mapTeamDetailTrial({});
    expect(Object.keys(out)).toEqual([]);
    expect('trialResults' in out).toBe(false);
    expect('trialStatus' in out).toBe(false);
    expect('publishGateEnabled' in out).toBe(false);
    expect(out.trialResults).toBeUndefined();
    expect(out.trialStatus).toBeUndefined();
    expect(out.publishGateEnabled).toBeUndefined();
  });

  it('a PRESENT wire field yields exactly that projection key, in wire order', () => {
    expect(Object.keys(mapTeamDetailTrial({ trial_results: [] }))).toEqual(['trialResults']);
    expect(Object.keys(mapTeamDetailTrial({ trial_status: {} }))).toEqual(['trialStatus']);
    expect(Object.keys(mapTeamDetailTrial({ publish_gate_enabled: false }))).toEqual(['publishGateEnabled']);
    // The full producer projection (`routes_teams_drafts.py:260,264,268` always sends all
    // three) still maps to all three, in the same order the pre-3B mapper emitted.
    expect(Object.keys(mapTeamDetailTrial({ trial_results: [], trial_status: {}, publish_gate_enabled: true })))
      .toEqual(['trialResults', 'trialStatus', 'publishGateEnabled']);
  });

  it('trial_results PRESENT-BUT-EMPTY → the server\'s own array, identity kept', () => {
    const wire: TeamDetailTrialWire = { trial_results: [] };
    expect(mapTeamDetailTrial(wire).trialResults).toBe(wire.trial_results);
  });

  it('trial_results absent and present-empty are now DISTINGUISHABLE (the collapse is gone)', () => {
    // SUPERSEDES 'trial_results absent and present-empty are INDISTINGUISHABLE by value
    // (the collapse)'. This is the whole point of Stage 18: `[]` reaches the reducer as a
    // present empty list, absence reaches it as nothing at all.
    expect(mapTeamDetailTrial({}).trialResults).toBeUndefined();
    expect(mapTeamDetailTrial({ trial_results: [] }).trialResults).toEqual([]);
  });

  it('trial_results PRESENT-AND-NON-EMPTY passes through unchanged', () => {
    const rows = [row(), row('fail')];
    const out = mapTeamDetailTrial({ trial_results: rows });
    expect(out.trialResults).toBe(rows);
    expect(out.trialResults).toHaveLength(2);
  });

  it('trial_results PRESENT-AS-NULL becomes a present empty list (fail-closed, clears rows)', () => {
    // `null` is not admitted by the declared type but IS reachable at runtime (the
    // projection reads a JSONB column); the pre-3B `|| []` tolerated it. Kept as
    // PRESENT-empty rather than treated as absence, so a null can only clear a stale
    // table, never resurrect one. Pinned via a cast, not a widening of the wire type.
    const out = mapTeamDetailTrial({ trial_results: null } as unknown as TeamDetailTrialWire);
    expect('trialResults' in out).toBe(true);
    expect(out.trialResults).toEqual([]);
  });

  it('trial_status ABSENT is omitted, while PRESENT-EMPTY and PRESENT-NULL are kept as empty', () => {
    // SUPERSEDES 'trial_status ABSENT / PRESENT-EMPTY / PRESENT-NULL all yield an empty
    // status object'. Absence now means "the payload asserts nothing about the verdict";
    // both empty spellings still mean "no verdict", which hydrates the gate CLOSED.
    expect(mapTeamDetailTrial({}).trialStatus).toBeUndefined();
    const empty: TrialWireStatus = {};
    expect(mapTeamDetailTrial({ trial_status: empty }).trialStatus).toBe(empty);
    expect(mapTeamDetailTrial({ trial_status: null } as unknown as TeamDetailTrialWire).trialStatus).toEqual({});
  });

  it('trial_status PRESENT-WITH-VERDICTS passes through unchanged', () => {
    const ts: TrialWireStatus = { latest: { overall_status: 'pass', mode: 'real_end_to_end', real_pass: true }, mode_b: { real_pass: true } };
    expect(mapTeamDetailTrial({ trial_status: ts }).trialStatus).toBe(ts);
  });

  it('the not-ready wire shape maps to a PRESENT latest-only status and a PRESENT empty list', () => {
    // The Package-3B `not_ready` state as `teams_trial_state.not_ready_payload` writes it:
    // `trial_status` is REPLACED by `{latest: …}` (no mode_a/mode_b survives) and
    // `trial_results` is emptied in the same transaction.
    const out = mapTeamDetailTrial({
      trial_results: [],
      trial_status: { latest: { overall_status: 'not_ready', mode: 'real_end_to_end', real_pass: false } },
      publish_gate_enabled: true,
    });
    expect(out.trialResults).toEqual([]);
    expect(out.trialStatus).toEqual({ latest: { overall_status: 'not_ready', mode: 'real_end_to_end', real_pass: false } });
    expect(out.trialStatus?.mode_a).toBeUndefined();
    expect(out.trialStatus?.mode_b).toBeUndefined();
    expect(out.publishGateEnabled).toBe(true);
  });

  it('publish_gate_enabled ABSENT is omitted (enforcement inherited, never silently dropped)', () => {
    // SUPERSEDES 'publish_gate_enabled ABSENT collapses to false — the same value an
    // explicit false gives'. Collapsing absence to `false` DISARMED the FE gate against
    // an older server; omitting the key makes the reducer keep whatever it had, which can
    // only keep enforcement ON. A present boolean still overwrites.
    expect(mapTeamDetailTrial({}).publishGateEnabled).toBeUndefined();
    expect(mapTeamDetailTrial({ publish_gate_enabled: false }).publishGateEnabled).toBe(false);
    expect(mapTeamDetailTrial({ publish_gate_enabled: true }).publishGateEnabled).toBe(true);
    // A runtime `null` carries no boolean, so it is absence — a flag has no empty value.
    expect('publishGateEnabled' in mapTeamDetailTrial({ publish_gate_enabled: null } as unknown as TeamDetailTrialWire)).toBe(false);
  });

  it('the mapper is pure: it never mutates the wire object', () => {
    const wire: TeamDetailTrialWire = { trial_results: [row()], trial_status: { mode_a: { overall_status: 'pass' } }, publish_gate_enabled: true };
    const snapshot = JSON.stringify(wire);
    mapTeamDetailTrial(wire);
    expect(JSON.stringify(wire)).toBe(snapshot);
  });

  it('api.teamGet exposes exactly those three trial keys — and NO sampleAvailable', async () => {
    stubJson({ ok: true, data: { session_id: 's1', name: null, phase: 'trial', status: 'draft', analysis: null, team_proposal: null, current_graph: null, activation: null, trial_results: [row()], trial_status: { mode_b: { real_pass: true } }, publish_gate_enabled: true } });
    const r = await api.teamGet('s1');
    expect(r.trialResults).toEqual([row()]);
    expect(r.trialStatus).toEqual({ mode_b: { real_pass: true } });
    expect(r.publishGateEnabled).toBe(true);
    // GET detail carries NO sample-availability fact (only POST /trial does), so a
    // resume cannot restore it — the reducer keeps whatever it already had.
    expect('sampleAvailable' in r).toBe(false);
  });

  it('api.teamGet with every trial field absent exposes NO trial key at all', async () => {
    // SUPERSEDES 'api.teamGet with every trial field absent still yields the three
    // normalised values'. The real producer always sends all three keys; this shape is an
    // older server, and it must now leave the resumed draft's trial state untouched.
    stubJson({ ok: true, data: { session_id: 's1', name: null, phase: 'recruit', status: 'draft', analysis: null, team_proposal: null, current_graph: null, activation: null } });
    const r = await api.teamGet('s1');
    expect('trialResults' in r).toBe(false);
    expect('trialStatus' in r).toBe(false);
    expect('publishGateEnabled' in r).toBe(false);
  });
});

// ── Where the wire → typed api → reducer matrix went ─────────────────────────
// The Stage-15 agreement matrix (every superseded pin included, verbatim) MOVED to
// `trialLifecycleHydration.test.ts`, which owns the full GET → typed API → HYDRATE →
// DraftState → gate trace. Nothing was dropped: same test names, same assertions, same
// `SUPERSEDES` notes. This file keeps the two BOUNDARY halves — the POST payload type
// and the GET-detail projection — so it stays under the 500-line source gate.
