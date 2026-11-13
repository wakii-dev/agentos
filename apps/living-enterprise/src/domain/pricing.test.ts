import { describe, expect, it } from "vitest";
import { MODEL_PRICING, addTokens, pricingFor, tokenCostUsd, totalTokens } from "./pricing";
import { ZERO_TOKENS } from "./types";

const SONNET = "claude-sonnet-5-5";

describe("tokenCostUsd", () => {
  it("carves cached tokens out of input so they are billed once, at the cached rate", () => {
    const p = MODEL_PRICING[SONNET];
    const cost = tokenCostUsd(SONNET, { input: 10_000, output: 1_000, cached: 4_000 });
    const expected = (6_000 * p.inputPer1M + 4_000 * p.cachedInputPer1M + 1_000 * p.outputPer1M) / 1e6;
    expect(cost).toBeCloseTo(expected, 12);
    const naive = (10_000 * p.inputPer1M + 4_000 * p.cachedInputPer1M + 1_000 * p.outputPer1M) / 1e6;
    expect(cost).toBeLessThan(naive);
  });

  it("uses the cached rate (cheaper than fresh input)", () => {
    const fresh = tokenCostUsd(SONNET, { input: 10_000, output: 0, cached: 0 });
    const cached = tokenCostUsd(SONNET, { input: 10_000, output: 0, cached: 10_000 });
    expect(cached).toBeLessThan(fresh);
    expect(cached).toBeCloseTo((10_000 * MODEL_PRICING[SONNET].cachedInputPer1M) / 1e6, 12);
  });

  it("reasoning tokens live inside output and are never billed again", () => {
    const a = tokenCostUsd(SONNET, { input: 1_000, output: 500, cached: 0 });
    const b = tokenCostUsd(SONNET, { input: 1_000, output: 500, cached: 0, reasoning: 200 });
    expect(b).toBe(a);
  });

  it("self-hosted models cost 0 tokens but are still known models", () => {
    for (const model of ["gemma-4-26b", "gemma-4-e4b-guard"]) {
      expect(MODEL_PRICING[model].kind).toBe("self-hosted");
      expect(tokenCostUsd(model, { input: 500_000, output: 80_000, cached: 100_000 })).toBe(0);
    }
  });

  it("throws on an unknown model (no silent $0)", () => {
    expect(() => tokenCostUsd("gpt-unknown", { input: 1, output: 1, cached: 0 })).toThrow(/unknown model/);
    expect(() => pricingFor("")).toThrow();
  });

  it("throws when cached exceeds input", () => {
    expect(() => tokenCostUsd(SONNET, { input: 100, output: 0, cached: 101 })).toThrow(/cached/);
  });

  it("zero usage costs zero", () => {
    expect(tokenCostUsd(SONNET, ZERO_TOKENS)).toBe(0);
  });

  it("haiku is cheaper than sonnet for the same usage", () => {
    const u = { input: 50_000, output: 5_000, cached: 10_000 };
    expect(tokenCostUsd("claude-haiku-5-5", u)).toBeLessThan(tokenCostUsd(SONNET, u));
  });
});

describe("addTokens / totalTokens", () => {
  it("adds every component and only reports reasoning when present", () => {
    const sum = addTokens({ input: 10, output: 5, cached: 2 }, { input: 1, output: 1, cached: 1, reasoning: 3 });
    expect(sum).toEqual({ input: 11, output: 6, cached: 3, reasoning: 3 });
    expect(addTokens(ZERO_TOKENS, { input: 1, output: 1, cached: 0 })).toEqual({ input: 1, output: 1, cached: 0 });
    expect("reasoning" in addTokens(ZERO_TOKENS, ZERO_TOKENS)).toBe(false);
  });

  it("totalTokens = input + output (cached ⊂ input, reasoning ⊂ output)", () => {
    expect(totalTokens({ input: 100, output: 20, cached: 60, reasoning: 5 })).toBe(120);
    expect(totalTokens(ZERO_TOKENS)).toBe(0);
  });

  it("does not mutate its inputs", () => {
    const a = { input: 1, output: 1, cached: 0 };
    addTokens(a, a);
    expect(a).toEqual({ input: 1, output: 1, cached: 0 });
  });
});
