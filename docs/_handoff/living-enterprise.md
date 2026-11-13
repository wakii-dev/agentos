# living-enterprise — Execution Prompt
> Plan: docs/specs/living-enterprise.html (SoT for requirements; approved by the owner 2026-11-07 via `approve spec living-enterprise`) · Stages: 3 · Deliverables: 14 (meta-prompt §22 definition of done)

## TASK
Build the "Digital Workforce — Living Enterprise" executive prototype: an isolated, cinematic, interactive 4D (3D + time)
digital-workforce office on top of AgentOS v3 (Demo Mode standalone; Live Mode read-only adapter).

## WORKING DIR
`agentos/apps/living-enterprise` (new Vite 8 app), branch `feat/living-enterprise` (cut from `ci`, 2026-11-06).

## CONTEXT
Portal = services/ui-v2 (Vite/React 19/TS/Tailwind v4 tokens/i18n gates). Real read-only APIs via BFF `/bff/api/*`:
`GET /workers`, `GET /v2/runs`, `GET /approvals`, `GET /metrics/value/summary`, SSE `GET /runs/stream` (see stage-0 discovery
in this file's §DISCOVERY). Per-worker token telemetry lives in table `ai_invocations` but has no read API ⇒ Live Mode shows N/A.
Test command: `npm run check` (eslint + tsc + vitest) · `npm run e2e` (Playwright, SwiftShader WebGL).

## OWNER DECISIONS (autonomous — meta-prompt §23 "make reasonable design decisions")
- Isolated app under `apps/` (not a portal route): heavy 3D deps stay out of the production bundle; Demo Mode needs no auth.
- Procedural 3D only (no GLB downloads, no HDR presets) — meta-prompt §21.8/§21.9.
- Missions are wall-clock scripts (09:00–09:1x) replayed at 8× by default; links/holds are mission-time constants.
- Chart palette = dataviz reference dark palette, validated on surface #111c38.

## CONSTRAINTS
rules.md G0/G4/G5/P4 (tokens, i18n vi+en, no jargon, ≤300 LOC tsx), G9 scan before commit, P8 (commit only after user confirms).
No production writes; Live Mode never shows simulated data.

## STAGES (DAG)
### Stage 0: foundation (orchestrator) — done
package/vite/tsconfig/eslint/playwright · styles tokens · i18n · domain types/pricing/economics · engine projection/store/clock/presets ·
demo departments + 12 workers · App.tsx composition · ui/common + labels · stubs for every stage entry point. Gate: `tsc` + `eslint` clean.

### Stage 1 (parallel, non-overlapping) — Reads: this file
| Agent | Deliverables | FILES TO WRITE |
|---|---|---|
| scene | D1 3D office, avatars, nameplates, links, camera rig, cinematic intro, effects, WebGL fallback | `src/scene/**` |
| shell | D2 AppShell/nav/header, KPI bar, colleagues roster, worker profile (5 tabs), timeline bar, intro overlay | `src/ui/{AppShell,KpiBar,TimelineBar,WorkerProfilePanel,ColleaguesPanel,IntroOverlay}.tsx`, `src/ui/{shell,profile,timeline}/**` |
| panels | D3 Mission Control, Collaboration DAG+Gantt, Performance, Economy, Token Intelligence, Time Travel, Settings, Presentation Mode, charts | `src/ui/{MissionControl,Collaboration,Performance,Economy,TokenIntelligence,TimeTravel,Settings}Panel.tsx`, `src/ui/PresentationMode.tsx`, `src/ui/{mission,collab,economy,tokens,presentation,charts}/**` |
| content | D4 missions A/B/C, demo + live adapters, unit tests | `src/demo/missions/**`, `src/adapters/**`, `src/**/*.test.ts` |
- Exit gate: `npx tsc --noEmit && npx eslint src --max-warnings=0 && npx vitest run` green; each stage writes `living-enterprise-stage-1-<slice>-done.md`.

### Stage 2: integration + real browser E2E + senior review + scan (orchestrator)
`npm run build` · `npm run e2e` (Playwright, 3 specs) · screenshot review via sub-agent · senior review loop (G8) · secret scan.

## ORCHESTRATOR
Verify every gate by command, never by narrative. Fix small integration issues inline; rerun missing slices narrowly.

## FINAL EXIT
Definition of done §22 all ✅ · e2e green · review 0 P0–P1 · scan CLEAN · commit ONLY after the user has tested and confirmed.

## Stage 3: full-bleed redesign (orchestrator decision, 2026-11-07) — Reads: stage-2-done + blind review below
Blind visual review of 9 real-browser captures: **FAIL** (stage about 36% of the viewport; flat carpets; figures about 30 px; nameplates about 8 px; clipped KPI values; sliced panel sections).
Contract: canvas fills the viewport, UI floats above it. `store.panelOpen` / `setPanelOpen` = contextual panel state (closed on /office, open elsewhere).
| Agent | FILES TO WRITE (no overlap) |
|---|---|
| shell | `src/App.tsx`, `src/ui/{AppShell,KpiBar,TimelineBar,ColleaguesPanel,WorkerProfilePanel,IntroOverlay,MissionHud}.tsx`, `src/ui/{shell,timeline,profile}/**`, `e2e/smoke.spec.ts`, `README.md` |
| scene | `src/scene/**`, `src/engine/presets.ts` |
| panels | `src/ui/{MissionControl,Collaboration,Performance,Economy,TokenIntelligence,TimeTravel,Settings}Panel.tsx`, `src/ui/PresentationMode.tsx`, `src/ui/{mission,collab,economy,tokens,presentation,charts}/**`, `src/styles.css`, `src/ui/labels.ts` |
Exit gate: `npm run check`, `npm run build`, `npm run e2e`, then a fresh blind visual review of new captures.

## Owner decision (2026-11-07): no light beams
The owner finds the beam/arc effect between workers unrealistic and not artful: "muốn cách các nhân viên số giao tiếp với nhau thực hơn".
This overrides the meta-prompt's "animated information stream" (§7, §9) in the 3D view: communication is shown by people (walking over, talking, handing over a document, calling). `showLinks` defaults to off. The 2D flow diagram keeps its edges.

## Owner decision (2026-11-07): setting = FPT Retail, Ho Chi Minh City
Chains: FPT Shop, FPT Long Châu pharmacies, FPT Long Châu vaccination. Real published facts live ONLY in `src/demo/company.ts` (dated, sourced).
Verified public landmarks: Landmark 81 (bundled-bamboo form, about 461 m), Bitexco Financial Tower (lotus-inspired, helipad, 262 m), Saigon River.
Not verified, so not shown: HQ address, official brand colours and logos (text signage only; the owner may supply assets). Ba Son bridge was not confirmed, so the river bridge is a generic cable-stayed one.
Named human approvers are removed from scripts: role titles only, so no fictional executive reads as a real person of the company. All mission content stays DEMO.

## Owner decision (2026-11-07): simulate the real roster
"Mô phỏng lại data các nhân viên số trong cty và trong nền tảng agentOS hiện tại". Identity comes from `src/demo/platformSnapshot.ts` (real CI snapshot). Operating numbers stay simulated and labelled.
Models: per rules P5.1 platform features run on the self-hosted tier, so demo workers must not show HR or finance data going to an external model. Token cost is $0 and their cost is infrastructure.

## Owner confirmed (2026-11-07): proposed scenario accepted
Real roster with simulated, labelled operating numbers; 4 AI of 14 by `execution_mode`; self-hosted models with $0 token cost; HR zone replaces marketing; vaccine mission marked illustrative; currency USD.
Defaults remain unless the owner changes them: text signage without logos, published press figures for company scale, no CI measured numbers in Demo Mode.

## Owner vision document (2026-11-07): gaps to close
Five acts: Living Headquarters, Meet Your Digital Colleagues, Give the Workforce a Mission, Watch Business Value Materialize, Rewind the Enterprise. Plus Digital Workforce Economy and two layers (Cinematic Experience, Enterprise Intelligence).
| Gap | Owner |
|---|---|
| All 14 real workers on the floor; hero mission with the owner's exact prompt; one execution that truly fails; value is 0 unless every step succeeded (`src/domain/economics.ts`) | content |
| One click: camera moves close and profile opens; avatar quality beyond primitives | scene |
| Typed or spoken mission, visible decomposition; every value number traces back to its execution events; bottleneck and failure-cause view in Time Travel; "what if we invest more" estimate; presentation follows the five acts | panels |
| Autonomy shown in Digital Trust in the worker profile | shell |
"Dozens of colleagues" is limited to the 14 real workers with workflows: no invented workers.

## Orchestrator proposal adopted (owner: "có đề xuất tốt hơn cứ xây dựng", 2026-11-07)
Executive-in-the-loop approval: a mission the executive starts waits at its approval gate until they press Duyệt (`store.grantApproval`, `holdAtApproval`). The attract loop, Presentation Mode and scrubbing play through. This is the governance component made visible, the moment the leader acts instead of watches.
Only approve is offered in this version: a rejection branch has no scripted path yet.

## Owner decision (2026-11-07): humans and digital workers share the office
Message: a digital worker is a colleague working with people, not a standalone system. `HumanColleague` is a separate type in `store.humans`, not `store.workers`: no tokens, no salary, never in KPIs, never owning a step. They take part through handoffs and as approvers (`approverId`). Illustrative role titles only, no real or invented personal names. Demo Mode only.

## Before any MR (recorded 2026-11-07)
Live adapter is a boundary contract: per local-overrides §2 it needs a real BFF run. Response shapes were read from the CI portal by GET on 2026-11-07, but the adapter itself has not run against it. Worker ids such as `w_marketing` (now An Sàng Lọc Ứng Viên) are stale names: rename them once agents have stopped.

## Owner decision (2026-11-07): one person leads many digital workers
5 people, each responsible for a team of at least 2 digital workers; each worker has exactly one `supervisorId`. Illustrative in Demo Mode, because the platform's CI data has owners on 3 accounts (11, 2, 1 workers) and no `manager_sub` values, whose real meaning is not established. Supersedes "about 8 people".

## Final state before owner test (2026-11-07)
Owner asked to stop extended testing to save tokens. Last blind review on final code: PARTIAL. Black rewind frame seen once in one capture (centre brightness 2.3), not reproduced on the final code by replaying the same path on Metal (83–117); cause not established. Not done: senior review (G8), issue, commit, Live Mode against a real BFF, real microphone. Open owner decisions: hourly rate behind converted value, leadership titles, vaccine approver.

## Owner feedback (2026-11-07): the office must SHOW humans + digital workers, one person leading many
Not visible enough at the default view (selection-only rings, people far apart, small figures). Direction: five visible TEAM PODS. Each pod = one person at the head plus their digital workers close around, a permanent pod marker on the floor and a hanging banner ("<role> · phụ trách N nhân viên số"), humans and digital workers distinguishable at a glance, a small legend. Camera default shows pods. Trailer render stopped; scenes to be recaptured after this lands.

## Owner direction (2026-11-07, after seeing the office): three experiences, keep the 3D office
Verbatim: "1. Văn phòng đẹp nhưng chưa thấy rõ các DW đang phối hợp … Nên thêm các luồng ánh sáng động và camera tự động theo workflow. 2. Business Value đang quá nhỏ … Nên có màn Value Reveal khi nhiệm vụ hoàn tất: hiển thị kết quả, số giờ tiết kiệm, chi phí thực hiện và bằng chứng công việc. 3. Chưa có khoảnh khắc lãnh đạo trực tiếp điều hành … Nên đưa Executive God Mode thành tính năng nổi bật: lãnh đạo giao nhiệm vụ, AI Coordinator huy động DW và quan sát kết quả ngay trong văn phòng. Giữ nguyên văn phòng 3D hiện tại, không cần dựng lại." Then: "bỏ qua claude thay tôi điều phối làm tiếp hoàn thiện và wow nha" ⇒ orchestrated with Kiro sub-agents, not Orca Claude workers (Claude Max session limit until 11:00).

**Supersedes "no light beams" (above) in part:** people encounters stay; animated handoff streams return, on by default (`showLinks: true`), drawn only for a live handoff and in its direction. Autonomous decision: keep both rather than replace one with the other; the owner asked for the streams explicitly.

Shared edits done by the orchestrator before Stage 4 so parallel agents do not touch the same file: `engine/presets.ts` gains preset `follow-workflow` (+ label), `PRESET_POSE` excludes it; `engine/store.ts` `showLinks: true`; `scene/CameraRig.tsx` maps the new preset to the overview pose until the scene agent implements it.

### Stage 4 (parallel, non-overlapping) — Reads: stage-3-shell-done + this section
| Agent | Experience | FILES TO WRITE |
|---|---|---|
| scene | E1 visible coordination: handoff streams, follow-workflow camera, handoff beats; plus pods verified in browser, rewind black frame, encounter sequence test, face/city polish | `src/scene/**`, `src/engine/presets.ts`, `src/demo/{workers,humans,departments}.ts` (seats/supervisor only), `e2e/scene*.spec.ts`, handoff `living-enterprise-stage-4-scene-done.md` |
| shell | E2 Value Reveal full-stage with evidence; failing AppShell test; legend + team strip verified | `src/ui/{AppShell,KpiBar,TimelineBar,ColleaguesPanel,WorkerProfilePanel,IntroOverlay,MissionHud}.tsx`, `src/ui/{shell,timeline,profile}/**`, `e2e/smoke.spec.ts`, `README.md`, handoff `…-stage-4-shell-done.md` |
| command | E3 Executive God Mode: commission on stage → AI Coordinator mobilises workers → follow camera → approve → hand over to Value Reveal; Presentation follows it | `src/engine/store.ts`, `src/App.tsx`, `src/ui/{MissionControl,Collaboration,Performance,Economy,TokenIntelligence,TimeTravel,Settings}Panel.tsx`, `src/ui/PresentationMode.tsx`, `src/ui/{mission,collab,economy,tokens,presentation,charts}/**`, `src/ui/labels.ts`, `src/styles.css`, `e2e/command*.spec.ts`, handoff `…-stage-4-command-done.md` |
Boundary contracts between agents (read-only for the others): `store.camera.preset === "follow-workflow"` (command sets it when the executive starts a mission; scene implements the rig); `snapshot.links` / `snapshot.currentStepId` (scene reads); `playback === "finished"` + `snapshot.steps[*].outputs` (shell's reveal reads); a new `store.commission` phase object is owned by command and may be read by shell and scene via `useStore`.
Exit gate: `npm run check` + `npm run build` + `npm run e2e` green, then a blind visual review of fresh captures by a sub-agent that reads images only.

## Owner decision (2026-11-07): real logos

Owner: "làm lại logo cty chỉnh chu tham khảo lấy logo thật cty Long Châu FPT Retail", then "down trên mạng về luôn". This supersedes "text signage only, no logos" (lines on brand facts and defaults above). The logo files were downloaded from public sources into `apps/living-enterprise/public/brand/` (provenance in `public/brand/SOURCES.md`) and are used as-is: no redraw, recolour, stretch or crop, always at the file's own aspect ratio with clear space.

- Mapping: `src/demo/brands.ts` (chain → files, mission → chain: `m_incident` → FPT Shop, `m_hr` and `m_vaccine` → Long Châu, `m_finance` and `m_today` → none), test `src/demo/brands.test.ts` (files exist, aspect ratios match the files, mapping).
- 3D: `src/scene/brandTextures.ts` rasterises a file at 2048 px wide into a shared CanvasTexture. Brand wall: FPT Shop and Long Châu logos (on-light files) on backlit white plates with a thin bezel; Tiêm chủng Long Châu and FPT Retail are text plates in the same style. Intro tower facade: FPT Retail · Long Châu lockup and FPT Shop logo (on-dark files) side by side on the dark plate. A file that fails to load falls back to the text plate / company name.
- UI: header shows the FPT tile mark (20 px, fixed box) before "FPT Retail · TP. Hồ Chí Minh"; the Value Reveal shows the mission's chain logo (20 px) above its title. Both hide if the file fails.
- Still no logo file for FPT Retail (corporate) or Tiêm chủng Long Châu: they stay text. Replace all files with brand-team originals when available.

## Owner decision (2026-11-07): a bigger workforce, and smarter communication than light beams
Verbatim: "tôi muốn nhìu nhân viên số hơn để demo hoành tránh" → choice "A và B nhưng k để là minh hoạ, với nghĩ các truyền thông tin nó thông minh hơn là việc bắn các tia sáng".
- **A (scale):** each of the 14 real workers runs several parallel instances ("bản chạy"), sized by its relative CI volume (`ciRuns30d`).
- **B (more roles):** new digital workers built from the platform's 17 real skill types, one job each, for FPT Shop, Long Châu pharmacies, Long Châu vaccination and back office. **No per-worker "minh hoạ" tag** (owner). Supersedes "Dozens of colleagues is limited to the 14 real workers" and "no invented workers".
  Guard kept by the orchestrator (honesty, G12): the app-level DEMO badge in the header stays; the 14 real workers keep their provenance line "Từ nền tảng AgentOS (CI, 2026-11-07)"; the new ones carry no provenance claim, so nothing states they exist on the platform. `Worker.source` ("platform" | "roster") records it in data.
- **Communication:** replace the light-beam streams with work that visibly moves between colleagues and says what it is (work packets on routes, a message, an acknowledgement). Supersedes the stage-4 "animated handoff streams" (which superseded "no light beams").
Orchestrator edit before Stage 5 (shared contract): `ActiveLink` gains `label?: Message` (filled from the handoff event) and `ambient?: boolean` (background traffic outside the running mission).

### Stage 5 (parallel, non-overlapping, FAST MODE: no captures, one e2e run at the end)
| Agent | Scope | FILES TO WRITE |
|---|---|---|
| workforce | A+B roster, more people + pods, floor layout for ~60 desks, background workload so the office is busy, KPI/roster/README numbers | `src/demo/**`, `src/domain/{types,economics}.ts` (additive only), `src/engine/{projection,store,autopilot}.ts` + new `src/engine/ambient*.ts`, `src/scene/{floorplan,pods,PodMarkers,PodBanner,Workstation,OfficeFurniture,ZoneDressing,people,anchors,encounters}*`, `src/scene/{WorkerAvatar,PersonFigure,KindBadges,Nameplate,NameplateProjector,nameplateLayout,occluders,sightline,liveAnchor,markerRules,defaultFrame*}*`, `src/engine/presets.ts`, `src/ui/{shell,profile}/**`, `src/ui/{ColleaguesPanel,KpiBar}.tsx`, `README.md`, `e2e/smoke.spec.ts` |
| comms | Work packets / routes / message + ack instead of beams; follow camera frames the packet | `src/scene/{CollaborationLinks,linkSlots,streams,followCamera,followFocus,FollowMarker,CameraRig,cameraShots}*`, new `src/scene/packets/**`, `src/ui/SettingsPanel.tsx`, `e2e/scene.spec.ts` |

## Owner direction (2026-11-07, evening): polish to "quao", three floors, first-person walk, calm display
Verbatim: "logo nhà thuốc Long châu phía ngoài k đúng, hiệu ứng cho mượt hơn art hơn lãnh đạo nhìn phải quao mọi thứ chỉnh chu hiện đại — bảng tên phía trên đầu nhân viên quá to để nhỏ thôi tôi nghĩ khi nào đưa chuột vào mới hiển thị thông tin và bản thông tin kiểu led nhìn cho hiện đại, công ty để nhiều tầng hơn và khi vào mình đóng vai là góc nhìn thứ 1 như 1 nhân viên đi vòng cty, có nút di chuyển và có thêm nhiều option tương tác, bỏ chữ demo biểu diễn như thật, và có mode hiển thị thông tin khi nào cần, bình thường nhìn các DW làm việc thôi hiển thị nhiều bị loạn có option cần hiển thị thông tin gì — tôi muốn ít nhất cty có 3 tầng, nội thất trong cty nên để xịn hơn nhiều hơn tí đang ít, logo trên đầu DW nhìn chưa AI lắm đổi logo led hoặc gì đó art hơn".

Decisions:
- **Long Châu logo:** the facade used the Wikimedia Commons reversed lockup (2023 upload, tile blue #034EA2), not the company's current file. Use only the file from the company's own CDN (`public/brand/longchau-on-light.svg`, tiemchunglongchau.com.vn) on a light backlit plate, as on real Long Châu signs; drop the Commons file from the scene.
- **"Bỏ chữ demo" (R6-6, coordinator guard, supersedes the first draft of this bullet):** DEMO badges are hidden by default. (a) Settings toggle "Hiện nhãn DEMO" / "Show DEMO labels", default OFF, restores every badge; (b) one discreet disclosure line in Settings → Giới thiệu: "Số liệu vận hành là mô phỏng" / "Operating figures are simulated"; (c) the 14 real workers keep their provenance line, roster roles carry none; (d) Live Mode unchanged and never shows simulated data.
- **Order (coordinator brief, `le-stage6-brief.md`):** Stage 6A first — the 3 failing e2e tests, the Stage 5 senior review (2 P1, 5 P2, 5 P3) and a measured FPS budget (≥ 45 fps at 1440×900 on this Mac's Metal; stable degraded tier on SwiftShader; only the active floor fully rendered once floors exist). Then Stage 6B (owner feedback R6-1…R6-7). No raised timeouts, no loosened assertions (G4.3).
- **Display:** default preset `watch` (only the office and people at work); presets `lead` and `detail`, plus per-layer toggles (`src/engine/display.ts`).
- **Three floors** (`src/engine/levels.ts`), first-person walk mode (`src/engine/walkStore.ts`), LED-style hover cards, smaller name tags, AI-looking head emblem, richer furniture, smoother and more artful effects.

### Stage 6A (parallel, non-overlapping) — stabilise before building more
| Agent | Scope | FILES TO WRITE |
|---|---|---|
| perf | FPS probe (Metal + SwiftShader); root cause of the e2e slowness (presentation typing at 1280); P1 Live Mode leak of packets/bubbles; P1 follow camera reading `missionPacketsOf`; P2 ambient/link identity + string churn; P2 ambient blocked slot; P2 routes (same-pod direct = 0, precomputed); P2 one `POD_REACH_M`; P2 shadows/lite figures when degraded; P3 dead streams code, `as unknown as`, encounters.ts split, ambient packets frozen under the reveal; ceiling lights for the new floor; 8/60 desk pairs without aisle | `src/scene/**`, `src/engine/{projection,ambient*,store,autopilot,clock,presets}.ts`, `src/demo/**`, `e2e/scene.spec.ts`, `tmp/fps-probe.cjs` |
| ui | smoke 92 (Escape on profile dialog), smoke 140 (nav tooltip opacity), smoke.spec split (> 800 LOC), smoke 735/787 "Live Mode" tests that never switch, pod banner overlapping the header (report positions; perf agent owns the banner file) | `src/ui/**`, `src/App.tsx`, `e2e/smoke*.spec.ts`, `e2e/command.spec.ts`, `e2e/helpers/**` |
Gate 6A: `npm run check` + `npm run build` + full `npm run e2e` green, FPS numbers recorded. Handoffs `living-enterprise-stage-6a-{perf,ui}-done.md`.

### Stage 6B (parallel, non-overlapping) — Reads: stage-6a handoffs
| Agent | Scope | FILES TO WRITE |
|---|---|---|
| building | 3 floors, floor plan + seats per floor, premium interior (furniture, screens, plants, lounges, meeting pods), ceiling lights per floor, cut-away by `viewFloor`, only the active floor fully rendered, walkable registration, floor presets, pods/banners read `display.teams` | `src/scene/{OfficeBuilding,OfficeFurniture,ZoneDressing,Workstation,floorplan,pods,PodMarkers,PodBanner,anchors,occluders,sightline,people,encounters*,defaultFrame*,Office3D,adaptiveQuality}*`, new `src/scene/building/**`, `src/engine/{presets,levels}.ts`, `src/demo/**` (seat positions / floor only), `e2e/scene.spec.ts` |
| look | R6-1 correct Long Châu pharmacy logo (find, verify, provenance) on the facade + brand wall; R6-7 art direction: lighting rig, tone mapping, post-FX within the FPS budget, materials, exterior tower with 3 storeys, intro, city | `src/scene/{Lighting,Effects,sceneMaterials,cityMaterial,WorldBackdrop,SaigonLandmarks,saigon,IntroExterior,CinematicIntro,introPath,BrandWall,brandTextures}*`, `public/brand/**`, `src/demo/{brands,company}.ts`, new `e2e/look.spec.ts` |
| walk | first-person walk mode: keys + on-screen pad + mouse/touch look, collisions, lift/stairs between floors, mini-map, interactions (talk, look at screen, follow a packet), `walkTo`, orbit⇄walk transitions; follow camera and packets across floors | `src/scene/{CameraRig,cameraShots,followCamera,followFocus,FollowMarker,CollaborationLinks}*`, `src/scene/packets/**`, new `src/scene/walk/**`, `src/engine/walkStore.ts`, `src/ui/walk/**`, new `e2e/walk.spec.ts` |
| hud | small name tags, hover-only LED info cards, AI emblem (LED/hologram), "Hiển thị" options panel + presets wired to every layer, DEMO toggle (default off) + disclosure, header polish, radial interactions, mount `WalkControls` | `src/scene/{Nameplate,NameplateProjector,nameplateLayout,KindBadges,WorkerBadge,HoloStatus,emblem,markerRules,liveAnchor,WorkerAvatar,PersonFigure,figure*,avatar*,humanRig,signGuard}*`, `src/engine/{store,display}.ts`, `src/ui/**` except `src/ui/walk/**`, `src/App.tsx`, `README.md`, `e2e/{smoke*,command}.spec.ts`, `e2e/helpers/**` |
Gate 6B: `npm run check` + `npm run build` + full `npm run e2e` green; FPS probe (`tmp/fps-probe.cjs`) ≥ 45 fps at 1440×900 on Metal in every scenario incl. walk mode and each floor; blind visual review of fresh Metal captures (default view, hover LED card, each floor, first person, exterior logo).

## Owner paused 2026-11-07
Owner: "TẠM DỪNG". All Stage 6B sub-agents stop. No new work, no more e2e or captures, no commit, no push.

State at the pause is in `docs/_handoff/living-enterprise-stage-6b-paused.md`: one section per slice (WALK by its agent; BUILDING filled in by the orchestrator because that agent was aborted without a handoff; LOOK and HUD summarised from their own handoffs), the gate, and the resume order. Gate at the pause (orchestrator re-ran once):
- tsc green;
- eslint green;
- vitest 1206/1208, with 2 red in BUILDING's `pods.test`/`podBanner.test`;
- `e2e/walk.spec.ts` red once, at the prompt after the auto-walk.

Visual regression rule (owner, "sao xây giao diện xấu hơn ban đầu"): the 13:37 captures (`tmp/le-hero-r3/01-office-default.png`, `04-running-follow.png`, `09-top-down-pods.png`) are the minimum bar. When the work resumes, the 6B exit gate adds a blind side-by-side of fresh Metal 1440×900 captures, which must be judged better or equal on every point listed in the paused file.

## Resumed 2026-11-07/08 on the Windows machine — end-to-end plan (orchestrator)

Workers are Kiro (`claude-opus-5.5`, effort high) dispatched through Orca; the orchestrator gates by command and never trusts a narrative (G2, G12). No commit or push until the owner has tested and confirmed (P8.1).

Owner decisions this session: resume order from the paused file; option A for banner tests (default camera = its floor, all floors at `tower-section`); procedural-only kept, reflections from drei `<Environment>` + `<Lightformer>`; "đồ hoạ 4D siêu thực nhưng nhẹ"; "tầng nào ra tầng đó, không được lỗi" (floor-integrity gate); Round 3 positioned on four pillars — quan sát, điều hành, dự báo, chứng minh giá trị.
Machine facts: no Metal, so FPS/captures use headed Chromium on the local GPU at 1440×900; the 13:37 captures are not on this machine, so the blind review uses the 8-point bar in the paused file.

| Stage | Who (parallel, no shared files) | Exit gate (command) |
|---|---|---|
| R1 (done) | BUILDING (walkable + building drawn, 2 red tests), HUD (`command.spec` 7/7), BRAND (`public/brand` restored, 10/10) | vitest 1202/1209 → brands fixed |
| R2 (running) | BUILDING2 (default camera, building ≤ 80 draw calls, fixtures, stale scene e2e, floor-integrity gate), LOOK (lighting floor bug, intro path, Lightformer env, post, exterior), FIGURES (floor hiding, opaque people, emblems, 10/10 banners), WALK (packet floor hiding, `walk.spec`, fly/lift/collision, light packets); SPEC-R3 drafts Round 3 in the spec | per slice: tsc + eslint + vitest green, own e2e spec green, `stage-6b-r2-<slice>-done.md` |
| Gate 6B | orchestrator, quiet window (no worker editing) | `npm run check` · `npm run build` · full `npm run e2e` (one runner) incl. `e2e/floors.spec.ts` 0 violations · draw calls default ≤ 250 / section ≤ 450 / walk ≤ 200 · FPS ≥ 45 · blind visual review (independent reviewer reads captures as text) ≥ the 8-point bar. Fail ⇒ back to the owning worker (`send`), 2-attempt rule |
| Approve | owner | `approve spec living-enterprise` on the Round 3 draft |
| R3-A | DOMAIN: capacity/SLA projection, cost of delay, savings, what-if model, heartbeat metrics (`src/domain`, engine selectors), demo + live data mapping with N/A | unit tests per formula; live adapter never fabricates |
| R3-B | feature workers per spec §Tasks file ownership (X-Ray lenses, Parallel Universe split view + What-If, Digital Consciousness detector + proposal, Ask-and-fly, Day in 60 s, living office + heartbeat) | same as Gate 6B + one e2e per feature + live-mode N/A tests |
| Review | senior reviewer worker (strongest model), review → patch → retest loop to 0 P0–P1 (G8) | review report; gate rerun green |
| Ship | orchestrator + owner | owner tests the demo and confirms → security scan of the full diff (G9) → commit with issue ref → update from `ci` (merge; no overlap with `apps/living-enterprise`) → ask before push/MR into `ci` |

## Gate 6B — result (2026-11-08, Windows, Intel UHD 630, quiet machine)

- Command gates: tsc 0 · eslint 0 · vitest 96 files / 1312 tests · vite build ok · full e2e on the GPU lane (ANGLE D3D11) 53/53 in 12.1 min (`tmp/gate-6b/e2e-full-5.txt`) · floor integrity 0 violations (e2e + in-browser `__le_floorCheck`).
- Probe (`tmp/gate-6b/probe.cjs`, 1440×900, headed): auto tier fps/worst/draw calls — default 33/57 ms/259, tower-section 28/76/475, floor-1 36/46/139, walk floor 0 38/45/95, walk floor 2 33/61/243; high tier 22–26 fps. FPS ≥ 45 is NOT met on this iGPU (fill-bound: walk floor 0 at 95 calls still 38 fps). The spec's "mainstream machine" (assumed Apple M1/M2) is not measured yet — owner to name the presentation machine.
- Blind review 2 (independent reviewer, mapping hidden, `tmp/gate-6b/blind2/`): the current build wins or ties on every point of the 8-point bar in all three pairs (default, floor-1, lobby walk) against the earlier captures. Remaining defects for Round 3: digital workers read as uniform green mannequins with visors; a dithered "ghost" column in the floor-1 view (camera occluder fade); lobby has no people; tower-section people tiny + bubble over the slab; default view spends ~28 % on ceiling beams and has a sofa back in the bottom centre.
- Assets restored this session (were gitignored, now committed with the branch): `public/brand/**` (official sources, `SOURCES.md`), `public/models/worker.glb` (Quaternius UAL, CC0, `LICENSE` + `README.md`).

## WIP handoff 2026-11-08 — moving from the Windows PC to the Mac (owner request)

Committed as a WIP snapshot (owner asked to stop all workers and push so work continues on the Mac). Tests were NOT re-run on the final snapshot; 3 workers were stopped mid-task.

Done and gated earlier (see each stage handoff): Gate 6B (e2e 53/53, floors 0, blind review ≥ bar), R3-0, R3-1 core/demo/live/perf (Smooth mode ≥ 45 fps on Intel UHD 630), LIVEFIX (per-source degrade, 401 → login), R3-2 ask (T-13), forecast (T-16: What-If + Two futures), xray (T-14), life (T-15), PORTAL (R-33: ui-v2 image serves /living-enterprise/, render-gated: the app checks the BFF session at start and draws nothing without one; nginx has no auth_request, so the static bundle loads without a session and holds only synthetic data, sidebar "Văn phòng số"), public/brand + public/models/worker.glb restored (CC0, LICENSE).

Stopped mid-task (resume on the Mac):
- KINDS (human / AI / automation look + behaviour; brief: same text as below). State: almost done — kind palette tokens edited in place (styles.css + src/ui/labels.ts KIND_HEX), automation = non-humanoid procedural stations that never leave their seat (src/scene/automation/**, encounters.ts), last open item: followCamera.handoffShot must keep the travelling packet's route points in the pair shot (scene.spec :202 'packet in frame' was red at NDC x 1.004). Approved decisions: kind colours must differ from every status colour (ΔE ≥ 20, both themes; AI teal, automation violet, human warm neutral), automation never walks, chair removed at automation seats (done by LIFE).
- SHOWCASE (T-17: Day in 60 s, watch/Digital Consciousness card, presentation always plays the intro even with prefers-reduced-motion — one rule read by CinematicIntro + IntroOverlay; WatchCard must dock while the Two-futures split is open; proposal card must not overflow the right edge; make engine/watch.ts the one owner of SLA context and have engine/ask import it). State: in progress, check its files under src/engine/{dayReplay,watch}.ts, src/ui/{day,watch}/**.
- DENSITY (owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều"): just started. Cause: floor 2 holds 5 departments, floors 0–1 two each. Plan: rebalance/grow the Demo roster per floor, fill dead floor with data-driven zones (meeting rooms with people, pantry, collaboration tables, storage, plants), a test that each floor is ≥ 70 % covered at the tower-section camera, Smooth ≥ 45 fps, floors 0 violations.

Known open items: rosterRenders.test and ambient-style 5 s timeouts only under parallel-agent load; 270–580 ms hitch left when entering presentation/follow (per-floor materials + the presentation light); FPS gate on the presentation machine (spec assumes Apple M1/M2, never measured); e2e GPU lane flags for macOS (`--use-angle=metal`) unverified; #1936 (Windows-only i18n path bug).
Next after the WIP: finish the 3 tasks → full gate (vitest, full e2e, budget, floors, blind review) → senior review (strongest model) → owner tests → merge ci into the branch (it is ~95 commits behind) → MR into ci with Closes/Refs #1932 → deploy-eks rolls out ui-v2 → check https://dev-agentos.frt.vn/living-enterprise/.
Live-data integration plan (phases 0–3, after the demo is complete) is summarised in the orchestrator chat: exec.read permission, run_brief.worker_id, org-unit → department mapping, server-side assumptions table, ai_invocations.worker_id rollup, real queue + step-level SSE.

## Owner decision (2026-11-08, Mac, after seeing the demo): digital workers are LED people

"các DW cũng làm hình người nhưng kiểu led chứ k phải làm 1 cục robot k đẹp". Replaces the KINDS decision that automation workers are non-humanoid stations. Every digital worker (AI and automation) is a human figure on the shared rig, drawn as an LED person in its kind colour (AI teal, automation violet); real people keep their look. Automation still never leaves its seat. The LED figure must be solid and readable, not a translucent "ghost" (rejected 2026-11-07). Slice `led-figures` runs after KINDS hands off, since both own `src/scene/automation/**`.

## Owner direction (2026-11-08, Mac): the bar and the intro

Bar: "hoàn hảo và wow, mượt, chuyển động mượt nét nhẹ"; on the owner's Apple M2 Retina the first demo looked broken up, with flashing lights that hurt the eyes (slice `crisp`, running). The orchestrator reviews each visual slice, sends it back once with direction, and fixes it directly if still short.
Intro: "intro vào phải wow từ cái nhìn đầu tiên, dạo cty các góc cinematic, sẵn demo công việc flow chạy như nào luôn". A 40–50 s data-driven tour in which a real Demo mission runs on the mission clock: tower → lobby → working floor → packets between workers → human approval → result → section of all floors → overview with no cut. Slice `intro` owns `CinematicIntro` + `IntroOverlay`.

## Owner decision (2026-11-08, 16:50): fewer features, finish the core first

Priority: `crisp` → `led-figures` → `density` → `intro` → full gate, blind review, M2 measurement on a quiet machine, senior review.
Main surface keeps: 3-floor office, free walk, one mission with human approval and its value result, the intro. Hidden from the main surface, code kept, reachable from a secondary menu: Ask-and-fly, X-Ray, What-If + Two futures, Day in 60 s, the watch card, the pulse HUD.
On hold: SHOWCASE (stopped 16:46 mid-task, no handoff; its uncommitted work is kept: tsc 0, 150 related tests green; `introReducedMotion` is in place; e2e/day + watch specs not re-run), Live Mode, any new feature.

## Owner decision (2026-11-08): digital workers have character

Cute, friendly, memorable, still professional. In slice `led-figures`: LED eyes (blink, happy, surprised) and reactions driven only by real state (finish, hand over, waiting for approval, failed), at most 3 prominent at once, no flashing. Per-department signature props come later, after the smooth + sharp bar is met.

## Owner decision (2026-11-08): office life

Free staff get up and move (pantry, a colleague's desk), 3–5 per floor at most, deterministic, data-driven destinations, Demo only, no effect on any KPI, automation stays seated. Slice `office-life` runs after `density` (pantry zones) and `led-figures` (shared `encounterPose` + `PersonFigure`) hand off.

## Owner design sheet (2026-11-08, 17:40): digital workers are uniformed people with status LEDs

Replaces the "LED people" and "LED eyes" entries above. A DW is a realistic person in a silver-grey tech uniform with a DW-001 staff badge. LED in 4 places only: collar, shoulders and arms, chest logo "DW//", one vertical line on the back. LED colour = status only: green online, blue processing, yellow waiting for approval, red error or blocked, purple updating capabilities (no such state in the data yet, never invented), dim white resting. AI Worker, Automation Worker and Coordinator are told apart by shoulder icon + staff badge, never by LED colour (the sheet's role thumbnails tint by role; the owner's text wins). Three intensities: soft steady, light running along the line while processing, slow pulse when intervention is needed; no continuous blinking. Pure-machine workers have no AI, so they show as token-free colleagues ("Đồng nghiệp miễn phí token"). Automation still stays seated, now as a person on a chair.
Owner final call on this design: "Digital Worker trông như một đồng nghiệp tương lai, không phải robot. Đủ siêu thực để lãnh đạo cảm thấy đây là một nhân viên thật trong văn phòng, nhưng chỉ cần nhìn LED và thẻ DW là nhận biết được trạng thái và vai trò."

## Held by the owner (2026-11-08, 17:50, Mac)

All workers stopped on request, uncommitted work kept in the tree; a copy of the 81 changed and new files is in `tmp/le-hold-1750.tar.gz` (gitignored). KINDS finished and was verified. CRISP, DENSITY, INTRO and LED were stopped mid-task with no handoff. State at the stop: tsc 8 errors, vitest 2376 passed / 6 failed in 4 files, all from code in progress: `humanDigital.test` + `avatarSkin.test` (LED removed what they import), `introPath.test` + `IntroOverlay.test` (INTRO rewrote the path). Scratch tests to delete on resume: `src/scene/density/probe.scratch.test.ts`, `src/scene/intro/zz_scratch{,2,3}.test.ts`.
To resume: rerun each slice from its brief (same text as the sections above), LED and INTRO first read the tree as it stands. Queued and not started: `office-life`, hiding the secondary features.

## Owner decision (2026-11-08): no rings on the floor, a progress bar over working DWs

Thin floor rings flash and break up. Slice `rings` (after `led-figures`) removes every ring around a worker: status and role live on the uniform LEDs and DW badge, automation progress runs along the shoulder LEDs, the followed or selected person gets a soft pool of light with no edge and no pulse. New: a small progress bar above a digital worker's head while it processes, filled from the real step on the mission clock; Live shows no invented percentage.

## WIP commit 2026-11-09 (Mac, owner request): final-fix in progress

Owner asked to commit and push while `final-fix` was unfinished (no handoff yet; brief items A1–10, B, C are partly done, the approval beat's signing pose and "high" resolution settle are unmeasured). At the commit: tsc 0, eslint 0, vitest 182 files / 2698 tests. Not re-run on this exact tree: e2e and fps-probe. The last full gate, before final-fix (06:08, M2 Retina, quiet): e2e 121/122 (whatif draw-call delta), Smooth 59–60 fps, Auto 58–60 fps at 0.75 px, High 35–40 fps (under the 45 bar). Next: Kiro finishes `final-fix`, then blind review, full gate, re-render the showcase video, owner test.

## Orchestrator handoff (2026-11-09, 10:30, Mac): next session starts here

Claude quota is nearly out. Everything needed to continue is in `tmp/le-orchestrator/NEXT.md` (gitignored, with all Kiro briefs, the lock script and the re-run commands). State: 5793c84c is pushed; Kiro `final-fix` is running on top of it, code done, gates in progress. Open after it: full gate, quiet M2 fps, final blind review, re-render the video, owner test, owner yes on final-look's bar changes (Request 1), then commit + merge `ci` + MR.
