/**
 * The named person (demo/namedPeople.ts): only the owner's facts, on no roster, so no figure can see him; he sits still, has no words, is gone in Live Mode.
 */
import { afterEach, describe, expect, it } from "vitest";
import { selectHuman, useStore } from "@/engine/store";
import { floorOf } from "@/engine/levels";
import { peopleOf, displayName, findPerson } from "@/scene/people";
import { poseNow } from "@/scene/encounters";
import { blocked } from "@/scene/walk/physics";
import { staticObstacles } from "@/scene/building/plan";
import { setLocale } from "@/i18n";
import { DEMO_HUMANS } from "./humans";
import { DEMO_LOBBY_STAFF } from "./lobby";
import { DEMO_MISSIONS } from "./missions";
import { DEMO_PODS } from "./pods";
import { DEMO_WORKERS } from "./workers";
import { DEMO_NAMED_PEOPLE, HEAD_OF_TECH, HEAD_OF_TECH_ID } from "./namedPeople";

const store = () => useStore.getState();
afterEach(() => { store().setMode("demo"); setLocale("vi"); });

describe("the head of Systems and Technology", () => {
  it("says only what the owner gave, in both languages", () => {
    expect(HEAD_OF_TECH.name).toEqual({ vi: "Phạm Đăng Khôi", en: "Phạm Đăng Khôi" });
    expect(HEAD_OF_TECH.role).toEqual({ vi: "Giám đốc Công nghệ", en: "Chief Technology Officer" });
    expect(HEAD_OF_TECH.responsibility).toEqual({ vi: "Người xây dựng nền tảng AgentOS", en: "Built the AgentOS platform" });
    for (const m of [HEAD_OF_TECH.role, HEAD_OF_TECH.responsibility]) expect(`${m.vi} ${m.en}`.replace(/AgentOS/g, "")).not.toMatch(/\bagents?\b|trợ lý/i);
  });

  it("is on no roster: not among the people, the pods, or anyone's supervisor or mission", () => {
    expect(store().humans).toEqual([...DEMO_HUMANS, ...DEMO_LOBBY_STAFF]);
    expect(store().humans).toHaveLength(15);
    expect(store().workers).toHaveLength(86);
    expect(peopleOf(store()).map((p) => p.id)).not.toContain(HEAD_OF_TECH_ID);
    expect(DEMO_PODS.some((p) => p.headId === HEAD_OF_TECH_ID)).toBe(false);
    expect(DEMO_WORKERS.some((w) => w.supervisorId === HEAD_OF_TECH_ID)).toBe(false);
    for (const m of DEMO_MISSIONS) expect(JSON.stringify(m)).not.toContain(HEAD_OF_TECH_ID);
  });

  it("can be found and opened in Demo Mode, by his own name", () => {
    expect(selectHuman(store(), HEAD_OF_TECH_ID)).toBe(HEAD_OF_TECH);
    const p = findPerson(store(), HEAD_OF_TECH_ID)!;
    expect(displayName(p)).toBe("Phạm Đăng Khôi");
    expect(floorOf(p.workstation.position[1])).toBe(2);
  });

  it("sits at his place at any time of any mission, hands folded, with no words", () => {
    for (const m of DEMO_MISSIONS) for (const tMs of [0, m.durationMs / 2, m.durationMs]) {
      useStore.setState({ missionId: m.id, tMs });
      const pose = poseNow(store(), HEAD_OF_TECH_ID)!;
      expect([pose.x, pose.z]).toEqual([HEAD_OF_TECH.workstation.position[0], HEAD_OF_TECH.workstation.position[2]]);
      expect(pose).toMatchObject({ stand: 0, activity: "presiding", stride: null, speech: null, callPartner: null, carrying: false });
    }
    useStore.setState({ missionId: DEMO_MISSIONS[0].id, tMs: 0 });
  });

  it("is an obstacle where he sits, so nobody walks through him or his desk", () => {
    const [x, , z] = HEAD_OF_TECH.workstation.position;
    expect(blocked(x, z, { minX: -24, maxX: 24, minZ: -20, maxZ: 20 }, staticObstacles(2))).toBe(true);
    expect(blocked(x, z, { minX: -24, maxX: 24, minZ: -20, maxZ: 20 }, staticObstacles(1))).toBe(false);
  });

  it("is gone in Live Mode, and back in Demo Mode", () => {
    store().setMode("live");
    expect(store().namedPeople).toEqual([]);
    expect(findPerson(store(), HEAD_OF_TECH_ID)).toBeUndefined();
    expect(selectHuman(store(), HEAD_OF_TECH_ID)).toBeNull();
    expect(poseNow(store(), HEAD_OF_TECH_ID)).toBeNull();
    store().setMode("demo");
    expect(store().namedPeople).toBe(DEMO_NAMED_PEOPLE);
  });

  it("opens his card without moving the camera: the close-up shot is for someone at a desk", () => {
    const seq = store().camera.seq;
    store().focusWorker(HEAD_OF_TECH_ID);
    expect(store().selectedWorkerId).toBe(HEAD_OF_TECH_ID);
    expect(store().camera.seq).toBe(seq);
    store().setCameraPreset("worker-closeup");
    expect(store().camera.workerId).not.toBe(HEAD_OF_TECH_ID);
    store().setCameraPreset("executive-overview");
    store().selectWorker(null);
  });
});
