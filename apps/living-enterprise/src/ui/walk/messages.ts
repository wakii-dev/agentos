/** Copy for walk mode (vi first, en alongside). */
import { defineMessages, type Message } from "@/i18n";
import type { FloorIndex } from "@/engine/levels";

export const WALK = defineMessages({
  enter: { vi: "Đi bộ trong công ty", en: "Walk the office" },
  enterHint: { vi: "Nhìn văn phòng bằng mắt một nhân viên", en: "See the office through an employee's eyes" },
  exit: { vi: "Về toàn cảnh", en: "Back to overview" },
  dock: { vi: "Điều khiển đi bộ", en: "Walking controls" },
  pad: { vi: "Di chuyển", en: "Move" },
  forward: { vi: "Đi tới", en: "Walk forward" },
  back: { vi: "Lùi lại", en: "Step back" },
  turnLeft: { vi: "Quay trái", en: "Turn left" },
  turnRight: { vi: "Quay phải", en: "Turn right" },
  strafeLeft: { vi: "Bước sang trái", en: "Step left" },
  strafeRight: { vi: "Bước sang phải", en: "Step right" },
  stick: { vi: "Cần điều khiển: kéo để đi", en: "Joystick: drag to walk" },
  floors: { vi: "Chọn tầng", en: "Choose a floor" },
  goFloor: { vi: "Đi thang máy lên {floor}", en: "Take the lift to {floor}" },
  here: { vi: "Bạn đang ở {floor}", en: "You are on {floor}" },
  talk: { vi: "Trò chuyện", en: "Talk" },
  screen: { vi: "Xem màn hình", en: "See their screen" },
  follow: { vi: "Đi theo phiếu công việc", en: "Follow the work item" },
  keysHint: { vi: "W A S D hoặc phím mũi tên để đi · Shift đi nhanh", en: "W A S D or the arrow keys to walk · Shift to hurry" },
  lookHint: { vi: "Bấm vào cảnh để nhìn bằng chuột", en: "Click the scene to look with the mouse" },
  lockedHint: { vi: "Esc để thả chuột", en: "Esc to release the mouse" },
  touchHint: { vi: "Kéo trên cảnh để nhìn quanh", en: "Drag the scene to look around" },
  map: { vi: "Sơ đồ tầng", en: "Floor map" },
  you: { vi: "Bạn", en: "You" },
  pin: { vi: "Đi tới nhóm của {name}", en: "Walk to {name}'s team" },
  missionPin: { vi: "Đang làm bước hiện tại: {name}", en: "On the current step: {name}" },
  screenOf: { vi: "Màn hình của {name}", en: "{name}'s screen" },
  following: { vi: "Đi theo phiếu công việc tới {name}", en: "Following the work item to {name}" },
  walkingTo: { vi: "Đang đi tới {name}", en: "Walking to {name}" },
  riding: { vi: "Thang máy đang đưa bạn tới {floor}", en: "The lift is taking you to {floor}" },
  stop: { vi: "Dừng lại", en: "Stop" },
});

export const FLOOR_NAME: Record<FloorIndex, Message> = defineMessages({
  0: { vi: "Tầng trệt", en: "Ground floor" },
  1: { vi: "Tầng 1", en: "Floor 1" },
  2: { vi: "Tầng 2", en: "Floor 2" },
});

/** Short label on the floor switcher buttons. */
export const FLOOR_SHORT: Record<FloorIndex, Message> = defineMessages({
  0: { vi: "Trệt", en: "G" },
  1: { vi: "1", en: "1" },
  2: { vi: "2", en: "2" },
});
