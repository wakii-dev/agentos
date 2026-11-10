import { describe, expect, it } from "vitest";
import { MODEL_PRICING } from "@/domain/pricing";
import { allSelfHosted } from "./selfHosted";

const byKind = (kind: "api" | "self-hosted") => Object.values(MODEL_PRICING).filter((p) => p.kind === kind).map((p) => p.model);

describe("allSelfHosted", () => {
  it("is true when every model is self-hosted", () => {
    expect(allSelfHosted(byKind("self-hosted"))).toBe(true);
  });
  it("is false as soon as one model is billed per token", () => {
    expect(allSelfHosted([...byKind("self-hosted"), ...byKind("api").slice(0, 1)])).toBe(false);
  });
  it("does not claim anything without models or for an unknown one", () => {
    expect(allSelfHosted([])).toBe(false);
    expect(allSelfHosted(["no-such-model"])).toBe(false);
  });
});
