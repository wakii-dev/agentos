/**
 * The one named person in the demo (owner decision 2026-11-09; the owner reports he agreed to appear): Phạm Đăng Khôi, who holds the
 * highest position in the Systems and Technology department. Everyone else on the floor is shown by role and is illustrative
 * (demo/humans.ts). Facts here are only what the owner gave: name, title, one line of responsibility. He has no words, no numbers
 * and no part in any mission.
 *
 * He is deliberately on no roster: not in `DEMO_HUMANS`, the store's `humans` or `peopleOf`, so no count, KPI, pod, seat plan,
 * mission, background work or office-life routine can see him, by construction. The existing team leads stay the supervisors of
 * their digital workers; he stands above them. The store holds him apart (`namedPeople`; empty in Live Mode). The scene draws him
 * (scene/NamedPeople.tsx), `findPerson` and the walk find him, and his card is ui/profile/NamedProfile.tsx.
 *
 * He sits at one place and never leaves it, at a large desk at the head of the department (building/plan.ts HEAD_OF_TECH_PLACE, drawn
 * by scene/building/pieces/executive.ts), his hands folded on it, facing the room (scene/humanRigPresiding.ts). No likeness.
 */
import type { HumanColleague } from "@/domain/types";
import { floorY } from "@/engine/levels";
import { HEAD_OF_TECH_PLACE, HEAD_OF_TECH_PLINTH } from "@/scene/building/plan";
import type { WorkerPose } from "@/scene/encounterPose";
import { FACING } from "./layout";

export const HEAD_OF_TECH_ID = "h_cto";

export const HEAD_OF_TECH: HumanColleague = {
  id: HEAD_OF_TECH_ID,
  name: { vi: "Phạm Đăng Khôi", en: "Phạm Đăng Khôi" },
  role: { vi: "Giám đốc Công nghệ", en: "Chief Technology Officer" },
  department: "it_ops",
  responsibility: { vi: "Người xây dựng nền tảng AgentOS", en: "Built the AgentOS platform" },
  look: { skin: "#dfb08c", hair: "#17120e", outfit: "#262c3a", accent: "#cbd5e1", build: "a" },
  attire: { jacket: "#262c3a", trousers: "#232732", shirt: "#e6e3dc", tie: true },
  workstation: { position: [HEAD_OF_TECH_PLACE.x, floorY(HEAD_OF_TECH_PLACE.floor), HEAD_OF_TECH_PLACE.z], rotationY: FACING },
  baseState: "IDLE",
  ownPlace: true,
};

export const DEMO_NAMED_PEOPLE: readonly HumanColleague[] = [HEAD_OF_TECH];

/** Their pose, which never changes: seated on the platform, hands folded, nobody to look at, no words. */
export const NAMED_POSES: ReadonlyMap<string, WorkerPose> = new Map(DEMO_NAMED_PEOPLE.map((p): [string, WorkerPose] => [p.id, {
  x: p.workstation.position[0], z: p.workstation.position[2], yaw: p.workstation.rotationY,
  stand: 0, stride: null, activity: "presiding", look: null, carrying: false, speech: null, callPartner: null, plinthY: HEAD_OF_TECH_PLINTH.y,
}]));
