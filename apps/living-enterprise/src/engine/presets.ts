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
  "worker-closeup": { vi: "Cận cảnh nhân viên", en: "Worker close-up" },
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
/** …and none taller than this: hero size, not a close-up of the nearest desk (the 13:37 bar, 80–150 px). */
export const DEFAULT_FRAME_MAX_FIGURE_PX = 150;
/**
 * The default view looks across the floor at an angle (degrees off the desks' facing axis), not square-on.
 * Round 2b: min 8 → 5. With the eye raised to keep the atrium's balustrade below the clear stage (3.4 m),
 * every pod banner of the floor is placed only up to ~6° (at 8.9° the back-right pod's banner has no
 * free slot; grid search over position × eye × target, src/scene/defaultFrame.test.ts).
 */
export const DEFAULT_FRAME_ANGLE_DEG = { min: 5, max: 45 } as const;
/** The tower in section (on request): every figure of every floor at least this tall at 1440×900. */
export const SECTION_MIN_FIGURE_PX = 30;
/** The default view's pods at hero size: the centre of the back-office floor's middle row (src/demo/layout.ts). */
export const HERO_PODS: readonly string[] = ["h_ops_director", "h_cfo"];
/** Behind them, in frame head and shoulders: the AMS and IT pods those two hand their work to. */
export const HERO_BACKDROP_PODS: readonly string[] = ["h_ams_orders", "h_it_access"];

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
  "executive-overview": { position: [2, floorY(2) + 3.6, 11.8], target: [0, floorY(2) - 0.4, -10] },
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
  // One floor, the floors above lifted off; each frames that floor's pods (defaultFrame.test.ts).
  // R3 DENSITY: the ground floor's teams stand in two rows (FPT Shop in the middle and at the front right, Legal at the front left): from
  // the front right, 12.5 m up, every pod in the clear stage, the smallest figure 38.9 px at 900 px (grid search, defaultFrame.test).
  "floor-0": { position: [7.6, floorY(0) + 12.5, 31.8], target: [2.8, floorY(0), 13.2] },
  // Floor 1 (Gate 6B round 2b, was top-down over the stair void): an angled hero view from the front
  // right at a raised standing eye, Vaccination's pod at 109–154 px in the lower right, across the
  // floor to Long Châu Pharmacy's (~40–45 px) at the back left, the void out at the left edge. The two
  // pods stand 30 m apart: no pose holds both inside the stage with every figure at hero size (grid
  // search; at 18 m the far pod would need a 90° field of view).
  // R3 DENSITY: floor 1 holds the pharmacies' three teams on its left (two in the middle row, one behind) and Vaccination at the right:
  // from the front left, under the ceiling (4.1 m), looking back across the floor so all four pods stand in the clear stage, the smallest
  // figure 43.7 px at 900 px.
  "floor-1": { position: [-9.7, floorY(1) + 4.1, 23.9], target: [-4.2, floorY(1), 5.9] },
  "floor-2": { position: [0, floorY(2) + 10, 27], target: [0, floorY(2), 9] },
  isometric: { position: [44, 30, 44], target: [0, BUILDING_HEIGHT / 2 - 1, -1] },
  "eye-level": { position: [-3.4, 1.7, 18.6], target: [2.2, 1.35, -6] },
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
