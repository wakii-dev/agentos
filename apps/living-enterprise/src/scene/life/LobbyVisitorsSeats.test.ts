// @vitest-environment node
/**
 * The waiting visitors' seats (./LobbyVisitorsSeats.ts, density-2): two a sofa, on the lobby's own sofas, facing the way each
 * sofa faces, mates side by side, clear of every other piece of the ground floor; and as many sofas as demo/lobby.ts is given.
 */
import { describe, expect, it } from "vitest";
import { fixtureRect, fixturesOn, FOOTPRINT, rectContains } from "../building/plan";
import { LOBBY_WAIT_SOFAS, zonesOn } from "../building/zones";
import { LOBBY_WAIT_SEATS } from "./LobbyVisitorsSeats";

describe("the lobby's waiting seats", () => {
  it("are two on each waiting sofa, on its cushions, facing its way", () => {
    expect(LOBBY_WAIT_SOFAS.length).toBeGreaterThanOrEqual(3);
    expect(LOBBY_WAIT_SEATS).toHaveLength(2 * LOBBY_WAIT_SOFAS.length);
    LOBBY_WAIT_SOFAS.forEach((s, k) => {
      const seats = [LOBBY_WAIT_SEATS[2 * k], LOBBY_WAIT_SEATS[2 * k + 1]];
      for (const seat of seats) {
        expect(seat.yaw).toBe(s.ry);
        expect(rectContains(fixtureRect(s), seat.x, seat.z)).toBe(true);
      }
      // Side by side along the sofa, about a cushion and a half apart.
      expect(Math.hypot(seats[0].x - seats[1].x, seats[0].z - seats[1].z)).toBeCloseTo(1.54, 6);
      expect(seats[0].mate).toBe(2 * k + 1);
      expect(seats[1].mate).toBe(2 * k);
    });
  });

  it("sit inside the lobby, on no other piece of furniture", () => {
    const lobby = zonesOn(0).filter((z) => z.kind === "lobby");
    const others = fixturesOn(0).filter((f) => !LOBBY_WAIT_SOFAS.includes(f));
    for (const seat of LOBBY_WAIT_SEATS) {
      expect(lobby.some((z) => Math.abs(seat.x - z.x) <= z.w / 2 && Math.abs(seat.z - z.z) <= z.d / 2)).toBe(true);
      expect(others.filter((f) => rectContains(fixtureRect(f), seat.x, seat.z)).map((f) => f.kind)).toEqual([]);
    }
    expect(FOOTPRINT.sofa[0]).toBeGreaterThan(0.77 + 0.3);
  });
});
