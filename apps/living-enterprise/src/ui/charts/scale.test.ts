import { describe, expect, it } from "vitest";
import { arcPath, barPath, charsFor, ellipsize, labelWidth, linearScale, maxOf, nearestIndex, niceDomain, niceTicks, stackTotals, tickStep } from "./scale";

describe("linearScale", () => {
  it("maps domain to range and inverts", () => {
    const s = linearScale([0, 100], [0, 200]);
    expect(s(50)).toBe(100);
    expect(s.invert(100)).toBe(50);
    expect(s(0)).toBe(0);
    expect(s(100)).toBe(200);
  });
  it("handles a reversed range (SVG y axis) and a zero span", () => {
    const s = linearScale([0, 10], [120, 0]);
    expect(s(0)).toBe(120);
    expect(s(10)).toBe(0);
    expect(s.invert(60)).toBe(5);
    const z = linearScale([5, 5], [0, 100]);
    expect(z(5)).toBe(0);
  });
});

describe("tickStep / niceTicks", () => {
  it("picks 1-2-5 steps", () => {
    expect(tickStep(0, 100, 5)).toBe(20);
    expect(tickStep(0, 7, 5)).toBe(1);
    expect(tickStep(0, 0.9, 5)).toBe(0.2);
    expect(tickStep(0, 3_400_000, 4)).toBe(1_000_000);
  });
  it("covers the domain with round ticks", () => {
    expect(niceTicks(0, 100, 5)).toEqual([0, 20, 40, 60, 80, 100]);
    expect(niceTicks(0, 87, 5)).toEqual([0, 20, 40, 60, 80, 100]);
    expect(niceTicks(0, 0.3, 5)).toEqual([0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3]);
  });
  it("degenerates gracefully", () => {
    expect(niceTicks(4, 4)).toEqual([4]);
    expect(niceTicks(Number.NaN, 3)).toEqual([0]);
    expect(niceDomain(0, 87)).toEqual([0, 100]);
  });
});

describe("helpers", () => {
  it("labelWidth grows with the names, within limits", () => {
    expect(labelWidth(["AI"], 360)).toBe(64);
    expect(labelWidth(["Vận hành CNTT"], 360)).toBe(84);
    expect(labelWidth(["An Điều Tra Đơn Hàng Thanh Toán và Đối Soát Dữ Liệu"], 360)).toBe(166);
  });
  it("ellipsize keeps short text and clips long text to the budget", () => {
    expect(ellipsize("abc", 5)).toBe("abc");
    expect(ellipsize("abcdefgh", 5)).toBe("abcd…");
    expect(charsFor(120, 10)).toBe(21);
    expect(charsFor(1, 10)).toBe(4);
  });
  it("maxOf ignores non-finite and negatives below zero baseline", () => {
    expect(maxOf([1, 5, Number.NaN, 3])).toBe(5);
    expect(maxOf([])).toBe(0);
  });
  it("stackTotals sums per index", () => {
    expect(stackTotals([[1, 2], [3, 4]], 2)).toEqual([4, 6]);
    expect(stackTotals([[1], [3, 4]], 2)).toEqual([4, 4]);
  });
  it("nearestIndex snaps to the closest x", () => {
    const xs = [0, 10, 20, 30];
    expect(nearestIndex(xs, -5)).toBe(0);
    expect(nearestIndex(xs, 14)).toBe(1);
    expect(nearestIndex(xs, 16)).toBe(2);
    expect(nearestIndex(xs, 99)).toBe(3);
    expect(nearestIndex([], 1)).toBe(-1);
  });
  it("barPath rounds the data end only and is empty for zero size", () => {
    expect(barPath(0, 0, 0, 10, "right")).toBe("");
    expect(barPath(0, 0, 40, 10, "right")).toMatch(/^M0,0 H36 Q40,0 40,4 V6 Q40,10 36,10 H0 Z$/);
    expect(barPath(0, 0, 10, 40, "up")).toMatch(/^M0,40 V4 Q0,0 4,0 H6 Q10,0 10,4 V40 Z$/);
  });
  it("arcPath uses the large-arc flag past 180°", () => {
    const small = arcPath(50, 50, 40, 20, 0, Math.PI / 2);
    const large = arcPath(50, 50, 40, 20, 0, Math.PI * 1.5);
    expect(small).toContain("0 0 1");
    expect(large).toContain("0 1 1");
  });
});
