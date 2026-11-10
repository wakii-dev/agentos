/**
 * Focusing a department (store.focusDepartment; "Hỏi là bay tới" flies there, ASK handoff R3-2) fits
 * the camera to `departmentBox`. That box stood on the ground floor (y 0 … 3.2) for every department,
 * so a department upstairs (Finance on floor 2) was framed as an empty patch of the ground floor. The
 * box must hold every seat of the department's people on their own floor (liveAnchor.personFloor), and
 * a zone with no desks sits on its department's floor (floorplan.floorOfDepartment).
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { useStore } from "@/engine/store";
import { FLOORS, floorY } from "@/engine/levels";
import { departmentBox, HEAD_Y } from "./anchors";
import { floorView } from "./building/floorView";
import { floorOfDepartment } from "./floorplan";
import { personFloor } from "./liveAnchor";
import { peopleOf } from "./people";

const store = () => useStore.getState();

describe("a department's camera box is its people's floor and seats", () => {
  for (const d of store().departments) {
    it(`${d.id}: stands on its floor and holds every seat and head of its people`, () => {
      const box = departmentBox(d);
      // A seat with the role "reception" (the front desk) is a lobby seat, not a pod seat: it stands at the counter, outside every
      // department's zone, and the box frames the department's pods ("Hỏi là bay tới" to FPT Shop shows the shop team, not the lobby).
      const members = peopleOf(store()).filter((p) => p.department === d.id && !("seatRole" in p && p.seatRole === "reception"));
      const y0 = members.length ? personFloor(members[0]).floorY : floorY(floorOfDepartment(d));
      expect(box.min.y, "box floor").toBeCloseTo(y0, 6);
      const outside = members.flatMap((p) => {
        const [x, y, z] = p.workstation.position;
        return [new THREE.Vector3(x, y + 0.05, z), new THREE.Vector3(x, y + HEAD_Y[p.look.build], z)]
          .filter((v) => !box.containsPoint(v))
          .map((v) => `${p.id} (floor ${personFloor(p).floor}) at ${v.toArray().map((n) => n.toFixed(1)).join(",")}`);
      });
      expect(outside).toEqual([]);
    });

    it(`${d.id}: the building shows the department's floor in full when it is focused, nothing above it`, () => {
      const f = floorOfDepartment(d);
      const view = floorView({ viewFloor: null, mode: "orbit", preset: "isometric", intro: false, department: d.id });
      expect(view.focus).toBe(f);
      expect(view.show[f]).toBe("full");
      expect(FLOORS.filter((g) => g > f && view.show[g] !== "hidden")).toEqual([]);
    });
  }
});
