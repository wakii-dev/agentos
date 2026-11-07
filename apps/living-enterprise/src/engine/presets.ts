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
  "floor-0": { vi: "Tầng trệt · FPT Shop", en: "Ground floor · FPT Shop" },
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
/** The tower in section (on request): every figure of every floor at least this tall at 1440×900. */
export const SECTION_MIN_FIGURE_PX = 30;
/** The default view's pods at hero size: the centre of the back-office floor's middle row (src/demo/layout.ts). */
export const HERO_PODS: readonly string[] = ["h_ops_director", "h_cfo"];
/** Behind them, in frame head and shoulders: the AMS and IT pods those two hand their work to. */
export const HERO_BACKDROP_PODS: readonly string[] = ["h_ams_orders", "h_it_access"];

/** Fixed poses; `worker-closeup` and `follow-workflow` are computed by the rig from the people on the floor. */
export const PRESET_POSE: Record<Exclude<CameraPreset, "worker-closeup" | "follow-workflow">, CameraPose> = {
  // Default (owner, 2026-11-07 evening: the 13:37 captures are the minimum bar): inside the back-office
  // floor near eye level, the mission's pods filling the frame at hero size, the back windows, the
  // city and the sky behind them, the lit ceiling above. Only this floor is drawn in full
  // (PRESET_FLOOR). Solved by grid search (eye height × distance × target): smallest hero figure ≈ 98 px
  // at 1440×900. Asserted in src/scene/defaultFrame.test.ts.
  "executive-overview": { position: [0, floorY(2) + 3.0, 11.5], target: [0, floorY(2) + 1.4, -2] },
  // The whole tower in section, on request: the upper floors cut back along the atrium
  // (src/scene/building/plan.ts SECTION_Z), floors stepping back like terraces. Solved by grid search:
  // every pod of every floor in the clear stage at 1440×900 and 1280×720, no head or foot hidden by
  // the slab above, the smallest figure ≈ 33 px at 1440×900.
  "tower-section": { position: [0, 16, 33], target: [0, 6, 10] },
  // One floor, the floors above lifted off; each frames that floor's pods (defaultFrame.test.ts).
  "floor-0": { position: [0, floorY(0) + 13, 35], target: [0, floorY(0), 12] },
  "floor-1": { position: [0, floorY(1) + 12, 25], target: [0, floorY(1), 2] },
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
