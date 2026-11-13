/** Camera presets (meta-prompt §5). Positions/targets in scene metres; the rig tweens between them. */
import type { Vec3 } from "@/domain/types";
import { defineMessages } from "@/i18n";
import { CEILING_CLEAR, BUILDING_HEIGHT, FLOOR_COUNT, floorY, type FloorIndex } from "./levels";

export type CameraPreset =
  | "executive-overview"
  | "isometric"
  | "eye-level"
  | "collaboration-room"
  | "worker-closeup"
  /** Follows the running mission: the active step's worker and each handoff (owner, 2026-11-07). */
  | "follow-workflow"
  /** The whole tower in section, every floor at once (Stage 6B; on request only). */
  | "tower-section"
  /** One floor of the tower, the floors above it lifted off (Stage 6B). */
  | "floor-0"
  | "floor-1"
  | "floor-2";

export const CAMERA_PRESETS: readonly CameraPreset[] = [
  "executive-overview", "floor-0", "floor-1", "floor-2", "tower-section", "isometric", "eye-level", "collaboration-room", "worker-closeup", "follow-workflow",
];

export const PRESET_LABEL = defineMessages({
  "executive-overview": { vi: "Toàn cảnh điều hành", en: "Executive overview" },
  "tower-section": { vi: "Mặt cắt toà nhà", en: "Tower in section" },
  isometric: { vi: "Phối cảnh toàn tầng", en: "Isometric office" },
  "eye-level": { vi: "Đi dạo tầm mắt", en: "Eye-level walkthrough" },
  "collaboration-room": { vi: "Phòng phối hợp", en: "Collaboration room" },
  // A mid shot of one person since final-look (a digital worker is never filmed from closer than anchors DW_MID_M), not a close-up.
  "worker-closeup": { vi: "Theo một nhân viên", en: "Follow one worker" },
  "follow-workflow": { vi: "Theo luồng công việc", en: "Follow the workflow" },
  // Named after who works there (src/demo/layout.ts DEPARTMENT_FLOOR).
  "floor-0": { vi: "Tầng trệt · FPT Shop & Pháp chế", en: "Ground floor · FPT Shop & Legal" },
  "floor-1": { vi: "Tầng 1 · Long Châu", en: "Floor 1 · Long Châu" },
  "floor-2": { vi: "Tầng 2 · Khối văn phòng", en: "Floor 2 · Back office" },
});

/**
 * The floor a preset looks at: the building shows that floor and lifts off the ones above it
 * (src/scene/building/floorView.ts). `null` = the whole tower, in section.
 */
export const PRESET_FLOOR: Readonly<Partial<Record<CameraPreset, FloorIndex>>> = {
  "executive-overview": 2,
  "floor-0": 0,
  "floor-1": 1,
  "floor-2": 2,
  "eye-level": 0,
  "collaboration-room": 2,
};

export interface CameraPose { position: Vec3; target: Vec3 }

/**
 * Owner bar (2026-11-07 evening, "giao diện xấu hơn ban đầu"): the default view shows people at hero size,
 * near eye level, windows and sky in frame. Every seated figure of the hero pods is at least this tall at
 * 1440×900 (src/scene/defaultFrame.test.ts). Scale comes from the floors, not from shrinking everyone.
 */
export const DEFAULT_FRAME_MIN_FIGURE_PX = 80;
/**
 * …and none taller than this: hero size, not a close-up of the nearest desk. Was 150 (the 13:37 bar read as 80–150 px);
 * final-look (2026-11-09): the brief asks for people at least as large as in the owner's reference
 * (tmp/le-hero-r3/01-office-default.png), and two independent reviews measured its largest seated figure at 175–210 px
 * (head about 40 px), over the old cap. 220 lets the hero group stand that large; it is still a group, not one desk.
 */
export const DEFAULT_FRAME_MAX_FIGURE_PX = 220;
/**
 * The default view looks across the floor at an angle (degrees off the desks' facing axis), not square-on.
 * Round 2b: min 8 → 5. With the eye raised to keep the atrium's balustrade below the clear stage (3.4 m),
 * every pod banner of the floor is placed only up to ~6° (at 8.9° the back-right pod's banner has no
 * free slot; grid search over position × eye × target, src/scene/defaultFrame.test.ts).
 */
export const DEFAULT_FRAME_ANGLE_DEG = { min: 5, max: 45 } as const;
/**
 * …and looks down at most this far (degrees): near eye level. Was 12; final-look (2026-11-09: "framed on workers, a clear
 * hero group", the lower third of the frame was 72-78 % bare floor): 16, so the frame's lower third lands on the hero group
 * and not on the aisle in front of it, from a standing eye.
 */
export const DEFAULT_FRAME_PITCH_MAX_DEG = 16;
/** The tower in section (on request): every figure of every floor at least this tall at 1440×900. */
export const SECTION_MIN_FIGURE_PX = 30;
/**
 * The default view's hero group at hero size: the Operations Director's pod, centre left of the back-office floor's middle
 * row (src/demo/layout.ts), the team the hero mission (m_today) runs through and whose lead approves it. final-look (art
 * director, 2026-11-09): framing both middle pods put an empty aisle between them in the centre of the frame and no group
 * the eye lands on; one pod in the centre is the hero group, the floor's other pods stay identifiable around it.
 */
export const HERO_PODS: readonly string[] = ["h_ops_director"];
/** Behind it, in frame head and shoulders: the AMS pod it hands its work to. */
export const HERO_BACKDROP_PODS: readonly string[] = ["h_ams_orders"];

/** Fixed poses; `worker-closeup` and `follow-workflow` are computed by the rig from the people on the floor. */
export const PRESET_POSE: Record<Exclude<CameraPreset, "worker-closeup" | "follow-workflow">, CameraPose> = {
  // Default (owner, 2026-11-07 evening: the 13:37 captures are the minimum bar; Gate 6B blind review round
  // 2b; polish after Gate 6B): on the back-office floor, at the front of the atrium over its opening, at a
  // raised standing eye (3.6 m), turned ~5° towards the back left and looking 10.4° down, so the mission's
  // pods fill the middle and lower frame at hero size with the back windows, the sunset sky and the lit
  // ceiling behind and above them. Floor 2's slab runs over the back of the atrium (plan.ts
  // UPPER_OPENING_Z), so what lies between the camera and the pods is floor: the balustrade sits below
  // the clear stage and no void shows. Round 2 stood 2.1 m up over the full-depth void: its back rail
  // crossed the frame at y ≈ 500–640 for every pose that keeps the hero figures 80–150 px, under it the
  // empty shell of the floors below (~40 % of the frame). Polish: of the poses that pass every check
  // below (grid search: position × eye × target, 534 at 1440×900 and 1280×720), the one with the least
  // ceiling and least empty floor in the lower centre together with the lift shaft out of frame (ceiling
  // 31 → 27 % of the frame, empty floor 41 → 39 % of the lower-centre stage); the sofa that stood in the
  // lower centre moved to the front left (plan.ts). Every hero figure 80–150 px at 1440×900, nothing tall
  // between the camera and a hero, every banner placed, part of every rug in frame, no column or lift
  // shaft within 9 m in frame. Asserted in src/scene/defaultFrame.test.ts.
  // look-2 (art-director review against the owner's bar, tmp/le-hero-r3/01: "too high, people small"): 1 m lower, from a
  // standing eye of 3.6 m to 2.6 m, looking 5.5° down instead of 10.4°, 5 cm nearer: the hero figures 94-147 px at 1440x900
  // (were 92-139), more of the back windows and the sunset in frame. A grid search over position x eye x target with every
  // check below (src/scene/defaultFrame.test.ts) at 1440x900 and 1280x720 left a narrow window round x 2, z 11.75; 2.6 m is
  // its lowest eye. The hero pods face the camera across their monitors, so from this side no pose in that window keeps
  // every face clear of a screen top (10 of 13 hero faces at the old pose, 10 at this one; an oblique pose that would clear
  // them fails the hero-size band and the whole-pod frame: none of 2.7x10^5 passed); see the look-2 handoff.
  // final-look (second art-director review, 2026-11-09: "ceiling ~33-40 %, people small, no hero group, the eye lands on a
  // chart on the back wall"; the brief: people at least as large as in the reference): in front of the Operations
  // Director's pod (HERO_PODS), on the slab just behind the atrium's back rail (the floor-2 lounge stands behind the
  // camera), a 3.05 m standing eye looking 14° down onto the hero group. A grid search over position x eye x target with
  // every check below at 1440x900 and 1280x720, ranked by ceiling share, bare floor in the lower third and hero size: the
  // ceiling 33 % → 16 % of the frame, bare floor in the lower third 72 % → 32 %, the hero figures 94-147 → 127-219 px
  // (median 156). It needed the hero size cap (DEFAULT_FRAME_MAX_FIGURE_PX), the down-look (DEFAULT_FRAME_PITCH_MAX_DEG)
  // and the banner rule (defaultFrame.test.ts) brought to the brief; with the old ones the best pose kept 24 % ceiling and
  // 96-143 px. The left partition of floor 2 (plan.ts) was removed: it filled the lower left.
  // Review (look/overview, intro 10: a seated worker cut by the nav rail at x 0-15 and the desk by the frame's edge): turned 13° to the
  // right and 0.5 m left of the last pose, so no seated figure's head or feet land under the rail (RAIL_W + MARGIN) or at the frame's
  // left edge (grid search of position x target: 2 such figures before, 0 now; defaultFrame.test.ts "clear of the nav rail").
  "executive-overview": { position: [-8, floorY(2) + 3.05, 7.5], target: [-2, floorY(2), -4] },
  // The whole tower in section, on request: the upper floors cut back along the atrium
  // (src/scene/building/plan.ts SECTION_Z), floors stepping back like terraces. Polish after Gate 6B (blind
  // review: tiny people, "missing ceiling" on the top floor): a dollhouse shot, the eye level with the top
  // floor (2.8 m over its walking surface, under its ceiling, which is drawn and cut with the section,
  // building/shell.ts) and looking 14° down into the three floors from the street, framed from the top
  // floor's cut ceiling (just under the header) to the ground floor's front edge (just below the frame).
  // Solved by grid search: every pod of every
  // floor in the clear stage at 1440×900 and 1280×720, no head or foot hidden by the slab above, the
  // smallest figure ≈ 31 px at 1440×900 (the pods span the plate's width; the old high view had 33).
  // R3 DENSITY: Long ChÃ¢u's customer-care pod stands in floor 1's back row, the farthest seats of the section; a grid search over
  // position x target (every defaultFrame.test check at 1440x900 and 1280x720) left 29 poses, this the one with the most margin
  // (smallest figure 30.08 px; the eye 3.8 m over floor 2, as before under its ceiling).
  "tower-section": { position: [0, floorY(2) + 3.8, 34.5], target: [0, 3.5, 4.5] },
  // One floor, the floors above lifted off; each frames that floor's pods (defaultFrame.test.ts) and, since density-2, the occupied part
  // of the floor: at least DENSITY_MIN of the floor in frame lies under people or furniture, the floor fills at least 60 % of the frame,
  // the atrium's void stays out of it, and the frame's bottom edge lands on the floor itself, so no facade below the floor shows in
  // the foreground (building/density.test.ts). Each pose is the grid-search pick (position x target, every check at 1440x900 and
  // 1280x720) with the most occupied floor in frame. On floors 0 and 1 the camera stands just inside a front corner of the plate, above
  // the floor's ceiling line (the floors above are lifted off), and looks diagonally across the floor at the people facing the front.
  // Floor 0 (the old pose stood 12 m out in front: the tower's facade filled the bottom fifth and the bottom-left corner): from the front
  // right corner, 7 m up, over the lobby's right wing to FPT Shop's three teams and Legal at the far left: 80 % of the frame floor,
  // 77 % of it occupied, the smallest figure 38.3 px.
  "floor-0": { position: [23.5, floorY(0) + 7, 18], target: [12, floorY(0), 8] },
  // Floor 1 (the old pose stood 4.1 m up in front of the glass: a third of the frame sky, the stair to floor 2 over the ceiling
  // line; a high view from the front put the atrium's void and the stair in the lower middle): from the front left corner, 6 m up,
  // across the pharmacies' three teams to Vaccination: 74 % of the frame floor, 78 % of it occupied, the smallest figure 39.5 px.
  "floor-1": { position: [-23, floorY(1) + 6, 12], target: [-13, floorY(1), 2] },
  // Floor 2 (the old pose stood square-on in front: its lower half the bare front of the floor): over the front right, 16.5 m up,
  // looking back across the back office's pods: 77 % of the frame floor, 75 % of it occupied, the smallest figure 38.9 px.
  "floor-2": { position: [11, floorY(2) + 16.5, 12], target: [4.5, floorY(2), -5.5] },
  isometric: { position: [44, 30, 44], target: [0, BUILDING_HEIGHT / 2 - 1, -1] },
  // Walking the aisle by FPT Shop's teams at a standing eye, people at their desks on both sides and on down the floor (review of the film:
  // from the entrance a blank totem took a fifth of the frame): grid search of plan x heading x down-look, scored on the people within 11 m,
  // the nearest at 4 m, nobody cut at an edge, nothing tall in the middle of the frame within 6 m, the foreground clear.
  "eye-level": { position: [20, 1.7, -5], target: [14.34, 1, 0.66] },
  // From beside the room, looking in through the side glass at the table and the wall display (floor 2).
  "collaboration-room": { position: [9.8, floorY(2) + 2.1, -13.0], target: [-0.5, floorY(2) + 1.25, -16.6] },
};

/**
 * Office footprint (metres) — one floor plate, used by the scene and by the camera bounds. Stage 5: grown
 * from 46×32 to 48×40 for ten team pods in three rows (src/demo/layout.ts), about 70 desks. Stage 6B: three
 * floors of this plate (src/engine/levels.ts); `wallHeight` is one storey's clear height, `height` the
 * tower's, `floorY` the ground floor's walking surface (other floors: `floorY(i)`).
 */
export const OFFICE = { width: 48, depth: 40, wallHeight: CEILING_CLEAR, floorY: 0, floors: FLOOR_COUNT, height: BUILDING_HEIGHT } as const;

/** Collaboration room (glass meeting room) at the back centre of floor 2, behind the back row of pods (plan x/z). */
export const MEETING_ROOM = { x: 0, z: -16.4, w: 11, d: 6 } as const;
