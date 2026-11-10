/**
 * Where the company's signs stand; pure numbers, drawn by BrandWall. On the default floor (owner: the company's logo must be visible in the default view; the
 * executive overview is on floor 2, the lobby's brand wall on floor 0). On the head rail of the glass meeting room at the back
 * centre, seen over everyone's heads against the sky: nothing in the room or the pods is covered, and no sight line to a person
 * crosses it (companyBoard.test.ts, at the default camera). In the lobby, the brand wall (BRAND_SIGNS).
 */
import { BRAND_LOGOS, VACCINE_LOGO } from "@/demo/brands";
import { MEETING_ROOM, PRESET_FLOOR } from "@/engine/presets";

/** The room's walls stand this high and its head rail is this thick (building/pieces/rooms.ts ROOM_H and the frame's box). */
const ROOM_HEAD_TOP_M = 3.1 + 0.05;
/** Fits the official logo (brands.ts COMPANY_LOGO, 3.2:1) with its clear space, on a white board: wider would be an empty white box. */
const BOARD_W_M = 4.1;
const BOARD_H_M = 1.0;
/** The frame round the face (BrandWall.CompanyBoard), so the board stands on the rail. */
const FRAME_M = 0.05;

/** The floor the board is on: the default view's. */
export const COMPANY_BOARD_FLOOR = PRESET_FLOOR["executive-overview"]!;

/** Centre in the storey's local space (y over its walking surface), and size of the face. */
export const COMPANY_BOARD = {
  x: MEETING_ROOM.x,
  y: ROOM_HEAD_TOP_M + FRAME_M + BOARD_H_M / 2,
  z: MEETING_ROOM.z + MEETING_ROOM.d / 2 + 0.06,
  w: BOARD_W_M,
  h: BOARD_H_M,
} as const;

const WALL_FACE_Z = MEETING_ROOM.z + MEETING_ROOM.d / 2 + 0.05;
const DOOR_HALF = 1.0;
const PLATE_H = 0.52;
const PLATE_GAP = 0.1;
/** FPT Shop's white plate; the other two are their files, whole, so their widths are the files' own at the plate's height. */
const SHOP_PLATE_W = 1.6;

/**
 * The lobby's signs' wall, right of the door, and what is on it (x centres, y centres, metres over the floor): the company's board
 * over the chains' row, so one look from 3 m takes in all of them (BRAND_WALL_POSE); the network's display beside them. Every sign is
 * clear of the cabinets' tops (2.2 m with what stands on them) from an eye 3 m away.
 */
export const BRAND_SIGNS = (() => {
  const l = MEETING_ROOM.x + DOOR_HALF + 0.06;
  const widths = [SHOP_PLATE_W, PLATE_H * BRAND_LOGOS.longChau.logo.aspect, PLATE_H * VACCINE_LOGO.aspect];
  const row = widths.reduce((a, b) => a + b, 0) + PLATE_GAP * 2;
  const x = l + 0.12 + row / 2;
  const plateY = 2.69;
  const board = { w: 2.5, h: 0.66 };
  const network = { w: 1.4 };
  let cursor = x - row / 2;
  const plates = widths.map((w) => {
    const px = cursor + w / 2;
    cursor += w + PLATE_GAP;
    return { x: px, y: plateY, w, h: PLATE_H };
  });
  return {
    z: WALL_FACE_Z,
    wall: { l, r: l + 0.12 + row + 0.1 + network.w + 0.12, top: 3.8 },
    plates,
    board: { x, y: 3.38, ...board },
    network: { x: l + 0.12 + row + 0.1 + network.w / 2, y: 3.0, ...network },
    bottom: plateY - PLATE_H / 2,
  };
})();

/** Where to stand to read the wall: 3.3 m in front, in the open floor before the cabinets; the frame holds the board and all three plates. */
export const BRAND_WALL_POSE = {
  position: [BRAND_SIGNS.board.x, 1.6, -10] as const,
  target: [BRAND_SIGNS.board.x, 2.85, -13.3] as const,
};
