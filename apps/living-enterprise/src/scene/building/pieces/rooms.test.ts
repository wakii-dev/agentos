// @vitest-environment node
/**
 * look-2: no lit bar hangs in a meeting room (its linear pendant crossed the wall display in the default view, and from every
 * view above the room's eye height): the only light parts of either room are none at all; the display is a screen, lit by itself.
 */
import { describe, expect, it } from "vitest";
import { Batch, pieceAt } from "../batch";
import { meetingRoom } from "./rooms";
import { glassRoom } from "./workplace";

describe("meeting rooms", () => {
  it("the back-centre room holds no light part (no pendant over the table)", () => {
    const b = new Batch();
    meetingRoom(b);
    const g = b.build();
    expect(g.glow).toBeUndefined();
    expect(g.screen).toBeDefined();
  });

  it("a zone's glass room holds no light part either", () => {
    const b = new Batch();
    glassRoom(pieceAt(b, 0, 0));
    const g = b.build();
    expect(g.glow).toBeUndefined();
    expect(g.screen).toBeDefined();
  });
});
