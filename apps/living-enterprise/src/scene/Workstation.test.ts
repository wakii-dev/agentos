/** The monitor's stand stands on its foot on the desk and ends inside the monitor's back, wherever the screen is. */
import { describe, expect, it } from "vitest";
import { WORKSTATION } from "./anchors";
import { monitorStand } from "./Workstation";

describe("the monitor stand", () => {
  it("runs from the foot's top on the desk into the monitor's frame, never through the desk top", () => {
    const { desk, screen } = WORKSTATION;
    const { h, y } = monitorStand();
    const bottom = y - h / 2;
    const top = y + h / 2;
    const deskTop = desk.topY + desk.thickness / 2;
    expect(bottom).toBeCloseTo(deskTop + 0.02, 6);
    const frameBottom = screen.y - (screen.h + 0.05) / 2;
    expect(top).toBeGreaterThan(frameBottom);
    expect(top).toBeLessThan(screen.y);
    expect(h).toBeGreaterThan(0.05);
  });
});
