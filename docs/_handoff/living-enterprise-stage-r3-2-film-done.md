# Living Enterprise: film + review-fix (2026-11-09)

Done by the orchestrator session after `final-fix` died at 10:43. Nothing is committed. The next session starts here, then `tmp/le-orchestrator/NEXT.md`.

## Deliverable

`docs/guide/videos/living-enterprise-full-demo/` (untracked): 4:09, 16:9, 1080p, 60 fps, voice + score, README. Owner asked for landscape only. Owner has not yet watched or listened to it.

## Gates on the final tree (no app file changed after 14:05)

- Ran: tsc 0, eslint 0, vitest 187 files / 2791 tests (14:06).
- Ran before the review-fix slices, so stale: full e2e 124/124 (11:19); fps-probe (11:27: Smooth and Auto 59–60, High default 39.9 under 45).
- Slices reported, not rerun by the orchestrator: `e2e/look` 7/7, `e2e/intro` 5/5, `scene`, `floors`.
- **Not run on the final tree, required before commit or MR:** full e2e, fps-probe, flicker, blind review against `tmp/le-hero-r3`.

Debt issue: #1951.

## Known red

`e2e/flicker` `smooth · tower-section`: red when last run. Hiding `packet-lights-*` clears it, about 54.5–55.8 s of `m_today`. The owner of `src/scene/packets/` should fix it.

## Review-fix slices

Handoffs: `...-review-fix-figures-done.md`, `-camera-done.md`, `-camera-2-done.md`, `-ui-done.md`, `-ui-2-done.md`. Each lists tests changed and why; a senior review of those test changes is still owed. Owner decision at about 13:50: only the lobby logos had to be finished, the rest is debt.

Orchestrator's own edits: `src/scene/building/pieces/glass.ts` (`ROOM_GLASS`, new), wired into rooms, furniture, workplace; `src/scene/Nameplate.tsx` (status dot on bubbles).

`final-fix` itself has no handoff: its items were spot-checked in code (B items present) and A items went through the review slices. `docs/_handoff/living-enterprise-stage-r3-2-final-fix-done.md` was never written; this file replaces it.

## Capture facts worth keeping

- UI fades only progress when the browser paints. A capture that skips screenshots shows panels stuck (composer at opacity 0, drawers open). Judge UI only from every-frame capture.
- Restarting a mission fires the result card with zeros ("stopped"). The script dismisses it.
- About 1 frame in 1,100 of a Metal capture came out part or wholly black with a straight vertical edge. Not proven whether the live app also does it: **check this**, a one-frame black flash in the live demo would be a visible bug.
- `pkill -f chrome-headless-shell` also kills the capture's browser.

## Open owner decisions

1. Final-look's bar changes (`NEXT.md` step 6): hero group one pod, hero size cap 150 to 220 px, down-look up to 16 degrees, banners only for hero group and backdrop.
2. Character model: mannequin faces remain, a better model was ruled out earlier.
3. Morning light in the incident mission against dusk everywhere else.
4. Voice and music: George and the synthesised score were the orchestrator's choice on the owner's instruction, unheard by anyone yet.

## Update 2026-11-09 21:30: official logos, longer film, CTO

Owner supplied the official logos: the mark shown as FPT Retail was wrong. Fixed in the app (`...-logos-done.md`). Owner asked for more features and benefits in the film, following the work, with motivational music, and for Phạm Đăng Khôi (CTO, owner reports he agreed) at the head of the technology department (`...-cto-done.md`, `store.namedPeople`). Film is now 4:31.

The film project and 13 GB of frames moved to `tmp/le-film/` (gitignored): owner wants later cuts without re-shooting. README of the film explains how.

Verified at 19:24 on the capture's tree: tsc 0, eslint 0, vitest 189 files / 2806 tests. Reported by slices, not rerun: `look`, `intro`, `walk`, `floors`, `budget`, `office-life`. Two `smoke-reveal.spec:177` tests red after the logos, also red with the logo removed, not checked on a clean baseline. Still not run on the final tree: full e2e, fps-probe, flicker, senior review, blind review. Debt: #1951.

A capture bug worth knowing: a `.catch(() => {})` swallowed a ReferenceError in the film's stylesheet step, so every film control stayed visible for several takes. The script now fails loud.

Open owner decisions, in addition to those above: CTO visible in the default view; the department name ("Vận hành CNTT" against "Phòng Hệ thống và Công nghệ").

## Update 2026-11-09 23:15: CTO seated, one scene replaced

Owner rejected the standing CTO. He now sits at an executive desk on the floor's axis (`...-cto2-done.md`); no plants, brass plate, after a review warned of a memorial-portrait reading. The film replaces only this scene (`act7b_cto`, one continuous move plus a slow push). Other acts keep their frames, so he still stands, small, at the old place in a few wide shots. Commit a94623ac has the standing version; the seated work is **uncommitted**.

Capture lesson: a Vite left on 5291 since 12:21 served old code after the project moved. `run.sh` now refuses a taken port.

Kiro's monthly quota ran out at 23:11; `kiro-cli chat --no-interactive --trust-workspace` worked before that (without `-a`).
