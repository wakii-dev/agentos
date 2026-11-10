# living-enterprise — Stage 5 workforce — done (FAST MODE)

Contract: `docs/_handoff/living-enterprise.md`, section "Owner decision (2026-11-07): a bigger workforce…" (A + B, no per-worker "minh hoạ" tag, honesty guard). Everything is still untracked and uncommitted. No git command that changes state was run.

## Counts (read from the data, `DEMO_WORKERS` / `DEMO_HUMANS` / `DEMO_PODS`)

| | Count |
|---|---|
| Digital workers on the floor (what the KPIs count) | **61** (19 AI, 42 automation) |
| Real workers (`source: "platform"`) | 14, in **38** parallel runs |
| Runs per real worker | AMS coordinator 6 · order investigation 5 · tracing 4 · access admin 4 · TA data 1 (offline) · the other 9 workers 2 each |
| New demo roles (`source: "roster"`) | **23** (7 AI, 16 automation): FPT Shop 6, Long Châu pharmacies 6, Long Châu vaccination 5, CNTT 2, kế toán 2, pháp chế 2 |
| People (team leads) | **10** (was 5) |
| Pods | **10**, sizes 8 · 5 · 8 · 7 · 6 · 6 · 4 · 6 · 6 · 5 |
| Zones | 9 (added `fpt_shop`, `pharmacy`, `vaccination`) |
| Floor | 48×40 m (was 46×32) |

## Files changed (all under `apps/living-enterprise/` unless noted; LOC = current file length)

New:
- `src/demo/layout.ts` (81): pod grid and seat formation (`POD_SLOTS`, `rowsFor`, `memberOffset`, `headSeat`, `memberSeat`).
- `src/demo/instances.ts` (75): `instanceCount`, `instanceId`, `splitStats`, `expandInstances`, `withRunName`, `RUN_MSG`.
- `src/demo/rosterCast.ts` (78): `PLATFORM_SKILL_TYPES` (the 17 registered ids), `castRole` (fails loud on an unregistered skill type, and on an L3+ role without an approval step).
- `src/demo/rosterRoles.ts` (88): the 23 roles.
- `src/engine/ambient.ts` (122), `src/engine/ambientLabels.ts` (66), `src/engine/ambient.test.ts` (116).

Edited:
- `src/domain/types.ts` (additive only): `DepartmentId` and `Department.token` gain 3 values. `Worker` gains `source?`, `baseName?`, `instanceOf?`, `instance?`, `instances?`. `Actor` gains `supervisorId?` and `department?`. `MissionSnapshot` gains `ambientWorkerIds?`. `ActiveLink` is unchanged.
- `src/demo/workers.ts` (242): `PLATFORM_CAST` keeps the 14 castings without desks. The new lead assignments are `w_incident` → `h_ams_orders` and `w_collector`, `w_integrator` → `h_it_access`. `DEMO_WORKERS` is ordered as the 14 first runs, then the other runs, then the roles, and is seated by the layout.
- `src/demo/humans.ts` (85): 10 leads. Seats come from `headSeat`.
- `src/demo/departments.ts` (29): 9 zones that frame the pods.
- `src/engine/presets.ts`: `OFFICE` is now 48×40 and `MEETING_ROOM` moved to z = −16.4. `executive-overview` was re-solved to `[0,19,30.5] → [0,0,7]`. The `isometric`, `eye-level` and `collaboration-room` poses were moved to match.
- `src/engine/projection.ts` (331): adds `projectMission(…, { ambient })` and `missionActorIds`. The old body is now `projectMissionOnly`, unchanged.
- `src/engine/store.ts` (398): one `project()` helper with `ambient: mode === "demo"`. `actorsOf` is memoised. `setMode` re-projects. `selectActiveCount` excludes `ambientWorkerIds`.
- `src/scene/floorplan.ts`: new `COLUMN_XY` and `PLANT_SPOTS`. `loungeSpot` and `credenzaAt` return `null` where nothing fits. A* no longer cuts diagonal corners.
- `src/scene/ZoneDressing.tsx`: handles a missing lounge or credenza.
- `src/scene/encounters.ts`: the "always walk over" rule now applies to the same **pod**, not the same zone. `MEET_FROM_M` went from 11 to 8. A desk-to-desk "brief" waits until both people are at their desks and is booked like any other engagement.
- `src/scene/Workstation.tsx`: the `quality === "low"` tier draws every figure as the simple figure.
- `src/ui/profile/ProfileHeader.tsx` (45) and `src/ui/profile/messages.ts`: a platform worker shows "Từ nền tảng AgentOS (CI, 2026-11-07)". A worker with several runs shows "Đang chạy N bản song song". A roster role shows neither.
- `src/ui/shell/reveal/EvidenceStrip.tsx`: the card shows `baseName`. The full run name is in `title` and in the accessible name.
- `src/ui/labels.ts`: added 3 `DEPARTMENT_SHORT` entries. This file is not in my list, but the type change requires it (it is a `Record<DepartmentId, …>`), and no Stage 5 agent owns it. The edit is additive only.
- `README.md`: updated the `src/demo` line, the ambient line and the team-chip count, and added a "The workforce (Demo Mode)" section.
- Tests: `src/demo/{roster,pods,missions}.test.ts`, `src/scene/{defaultFrame,podBanner,encounters}.test.ts`, `src/ui/shell/{AppShell,missionHud}.test.tsx`, `src/ui/profile/profile.test.tsx`, `e2e/smoke.spec.ts`.

## Tasks

| Task | Status | Evidence |
|---|---|---|
| A: parallel runs | PASS | `roster.test.ts` › "parallel runs follow the CI volume" checks the runs are numbered 1..N on the log scale (1–6), the coordinator has 6, the offline worker 1, the total is 35–40 (actual 38), the rank follows `ciRuns30d`, and `splitStats` keeps every total. The vi/en run name ("· bản 2/N" / "· run 2/N") is tested in roster.test and profile.test. KPIs count all 61 (`AppShell.test` reads `workers.length`). |
| B: new roles | PASS | `roster.test.ts` › "demo roles…" checks only registered skill types are used and all 17 appear, there are 20–25 roles (actual 23), and the required departments are covered. It also checks that no worker's copy contains "minh hoạ/minh họa/illustrative" (the offline worker's summary was reworded to "để cho thấy trạng thái đó"). profile.test checks that platform workers show the provenance line and roster workers show none. |
| 3: people + pods | PASS | Every worker has exactly one existing supervisor. Pod sizes are 4–8. There are 9–10 people, and 60–75 people on the floor in total. Leads are named by role title only. Each member's nearest lead is their own (roster.test, pods.test). The banner copy "<role> · phụ trách N nhân viên số" was already in place. Team chips scroll at the strip width; e2e checks each chip is reachable after scrolling. |
| 4: floor for ~70 | PASS (geometry only) | `defaultFrame.test.ts` passes at 1440×900 and 1280×720: every rug, head and foot is inside the clear stage, and the smallest seated figure is ≥ 30 px (actual ≈ 30.0 px at 1440). In `roster.test` › "the desks", every desk sits in its zone, desks are ≥ 2.2 m apart and clear of columns and plants, and an A* route exists from every desk to the coordinator. `encounters.test` checks that every walk stays clear of every box. |
| 5: ambient workload | PASS | `ambient.test.ts` covers each of the 5 missions over 3,600 sampled times. The schedule is deterministic, with ≤ 4 links at once, no worker in two links, links within one pod, no mission actor, no person, no offline worker, at least 3 handoffs per minute and > 30 % of eligible workers working. Steps, tokens and cost are identical with ambient on and off. `selectActiveCount` excludes ambient workers. Live Mode has no ambient links. |
| 6: missions keep working | PASS | Mission scripts are unchanged. The full vitest suite is green: **71 files, 1090 tests**. Counts are read at runtime (see "Tests whose expectations changed"). |
| 7: README | PASS | See above. |

Exit gate (from `apps/living-enterprise`): `npx tsc --noEmit && npx eslint src --max-warnings=0 && npx vitest run` passes, with 71 files and 1090 tests.

E2E (`npx playwright test e2e/smoke.spec.ts --workers=1`, reusing the dev server on 127.0.0.1:5290):
- First full run: 19 passed, 2 failed.
  - "the legend… five team chips…" hard-coded 5. This is an intended change: the test now reads the count of leads and scrolls each chip into view before measuring it.
  - "the Value Reveal fits the free stage at 1440×900" overflowed by 24 px. This was a real regression: the longer run names wrapped the evidence cards. Fixed in `EvidenceStrip.tsx` (the card shows the base name).
- After the fixes I reran only those tests (`-g "Value Reveal fits|legend is always"`, 3 tests): 3 passed. The other 19 were not rerun after the fixes.

## Tests whose expectations changed (intended behaviour change, not loosened)

- **Pod size and reach** (pods.test): the pod count now comes from the roster. A member may be up to 6 m from the lead (was 3.5 m) and up to 4.5 m from the pod centre (was 3.2 m), because a pod of 8 sits in two rows of four. Several pods may share a zone (AMS & IT holds 3), all in one row.
- **"Sits with the team"** (roster.test): it now checks that the lead's nearest desk is a member's and that each member's nearest lead is their own. The old check "every member is nearer to the lead than any outsider" cannot hold with pods two rows deep one aisle apart.
- **Humans in missions** (missions.test): it now lists exactly the five department heads. The five new leads run the background work; the missions were deliberately left unchanged.
- **Default frame** (defaultFrame.test): the figure floor went from 40 px (19 people) to 30 px (≈70 people), per the brief.
- **Pod banners** (podBanner.test): pods wider than two seats keep the full-size banner. The 4-member pod (`h_ops_director`, rug ≈ 151 px wide on screen) may go compact; its rug must still be ≥ 0.8 × the threshold.
- **Encounters** (encounters.test): "always walk over" now applies within a pod (it was a zone). A video call needs a different pod and at least one pod pitch between the two people (min(10, 9.2) m; it was a fixed 12 m).
- **Roster filter by state** (AppShell.test): compares against the shown state rather than `baseState`, because background work changes it.
- **Evidence card** (missionHud.test): the card text shows `baseName`, and its aria-label carries the run.
- **Worker names** (roster/missions tests): identity checks use `baseName ?? name`.
- **Roster ids**: the roles use the `w_` prefix (`w_fs_price`…), so existing `/^colleague-w/` queries see them.

## Decisions I made alone

1. **Run count** = clamp(2 + round(4·ln(1+runs)/ln(1+maxRuns)), 1, 6). An offline worker runs 1. This gives 38 runs. A worker with no CI runs keeps two copies so the total lands in the requested 35–40.
2. **Run 1 keeps the real id** (missions reference it). Runs k ≥ 2 have the id `<id>__<k>`. Every run carries `instanceOf`, `instance`, `instances` and `baseName`. A run's `name` is a locale-aware getter, "<name> · bản k/N" (vi) or "· run k/N" (en). That way every panel, including ones I do not own, shows distinct names. A copy made with object spread freezes the current locale's text, which is acceptable for copies.
3. **Stats are shared between the runs**: integer fields are floor-divided and the first run takes the rest, so the totals and the CI-calibration test are unchanged. The average duration is not divided. The success-rate and rank tests are checked per real worker (all runs together).
4. **Pods of the real workers**: AMS was split into three IT pods (coordinator; order investigation; tracing + access admin) so that every pod is 4–8. Each real worker's runs stay in one pod, with one lead.
5. **Layout**: 4 pod columns 10 m apart and 3 rows 9.2 m apart. Seats are 2.3 m across and 2.25 m between rows. Everyone faces +z. A zone that is full of desks gets no lounge and no credenza: `floorplan` returns `null` and `ZoneDressing` skips it.
6. **Ambient schedule**: a link may start every 6 s of mission time with probability 0.6 and lasts 20 s, which gives at most 4 at once. Consecutive slots go to pods in a seeded order, so concurrent links fall on different pods. Desk work runs in 24 s cycles with a 0.55 busy share. "Busy" means everyone the mission references at any time, not only at the current moment (the safer reading). People never take part. Ambient `stepId` is `ambient:<k>`. Labels are concrete Messages with the number already filled in, so the packet layer can render them as they are.
7. **Encounter fixes** (the generic tier, exposed by the denser floor): A* no longer cuts corners. A "brief" now books both people and waits until both are at their desks. "Walk over" is decided by pod rather than zone.
8. **Lite figures**: only the user-chosen `low` quality tier switches everyone to the simple figure. The adaptive "degraded" state lives in `Office3D.tsx`, which I do not own.

## Requests to other agents

- **comms**:
  - `e2e/scene.spec.ts` hard-codes 5 pods, 5 rugs and 19 figures (around lines 314–583). These will fail; please read the counts from the store.
  - `snapshot.links` now also holds up to 4 `ambient: true` links. Their `stepId` (`ambient:<k>`) names no mission step, and they come with a filled `label`. The follow camera should ignore them, and the packets can draw them quieter.
  - `OFFICE` is now 48×40 and `MEETING_ROOM` is at z = −16.4. The `collaboration-room` pose was moved.
  - Before Stage 5, `src/scene/CollaborationLinks.tsx` did not type-check against `linkSlots` (mid-edit); it type-checks now.
- **scene / orchestrator**: `Lighting.tsx` (lights at x ±15) and the `OfficeBuilding.tsx` ceiling light slots (x ±18.5, z ±11) were laid out for 46×32. The floor is now 48×40, so the back row (z −7 to −12) and the front row (z +11) may be under-lit. I could not see this; it is not checked.
- **owner of `styles.css`**: no `--color-dept-fpt-shop`, `--color-dept-pharmacy` or `--color-dept-vaccination` tokens exist yet. Nothing in the UI uses `bg-dept-*` today, so nothing breaks.
- **panels (Performance / Economy / Tokens / Time Travel)**: per-worker charts now list 61 bars. Grouping by `instanceOf` (one bar per real worker, with its runs summed) would read better.
- **Live Mode**: the smoke spec notes a pre-existing crash when switching the real page to Live Mode (scene pods "not on the floor"). I did not touch that path.

## Chưa kiểm (not checked)

- Nothing was checked visually: no screenshot was taken or viewed.
- It is not checked:
  - how 70 figures look or perform in a real browser (frame rate, draw calls, shadow cost);
  - whether ~70 nameplates clutter the default view;
  - whether lighting covers the new back and front rows;
  - whether the packets of ambient links read well.
- The default-frame and banner results are computed from geometry only.
- The comms agent's `e2e/scene.spec.ts` was not run; it is expected to fail on the hard-coded counts.
- After the two fixes, only the affected smoke tests were rerun; the other 19 smoke tests passed in the first run but were not rerun.
