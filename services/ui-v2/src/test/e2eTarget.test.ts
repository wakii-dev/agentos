// @vitest-environment node
/**
 * GitLab #2292: the Playwright twin of the E2E resolver (`e2e/helpers/target.ts`). The pre-prod
 * target has no kube context from the runner, so a lane step that needs the cluster must throw
 * (never pass without it); the dev EKS target keeps its one context.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { dialMode, kubeContext, pgInPod, target } from "../../e2e/helpers/target";

afterEach(() => vi.unstubAllEnvs());

describe("e2e target — kube context", () => {
  it("dev EKS is the default context", () => {
    vi.stubEnv("E2E_TARGET", "");
    vi.stubEnv("E2E_KCTX", "");
    expect(kubeContext()).toBe("eks-agentos-dev");
  });

  it("preprod refuses every kube step, even with a context in the env", () => {
    vi.stubEnv("E2E_TARGET", "preprod");
    vi.stubEnv("E2E_HOST", "preprod.example.vn");
    vi.stubEnv("E2E_CONFIRM_TARGET", "preprod.example.vn");
    vi.stubEnv("E2E_KCTX", "eks-agentos-dev");
    expect(() => kubeContext()).toThrow(/preprod has no kube context/);
    expect(() => pgInPod("psql", "-c", "select 1")).toThrow(/preprod has no kube context/);
  });

  it("an unknown context is still refused on dev EKS", () => {
    vi.stubEnv("E2E_TARGET", "eks");
    vi.stubEnv("E2E_KCTX", "kind-agentos");
    expect(() => kubeContext()).toThrow(/not the v3 sandbox/);
  });
});

describe("e2e target — preprod guard (same rules as the shell + Python twins)", () => {
  it("is refused without the confirming host, or with another one", () => {
    vi.stubEnv("E2E_TARGET", "preprod");
    vi.stubEnv("E2E_HOST", "preprod.example.vn");
    vi.stubEnv("E2E_CONFIRM_TARGET", "");
    expect(() => target()).toThrow(/must name the same host/);
    vi.stubEnv("E2E_CONFIRM_TARGET", "other.example.vn");
    expect(() => target()).toThrow(/must name the same host/);
    vi.stubEnv("E2E_CONFIRM_TARGET", "preprod.example.vn");
    expect(target()).toBe("preprod");
  });

  it("dials public only", () => {
    vi.stubEnv("E2E_TARGET", "preprod");
    vi.stubEnv("E2E_HOST", "preprod.example.vn");
    vi.stubEnv("E2E_CONFIRM_TARGET", "preprod.example.vn");
    vi.stubEnv("E2E_DIAL", "nginx");
    expect(() => dialMode()).toThrow(/dials public only/);
    vi.stubEnv("E2E_DIAL", "");
    expect(dialMode()).toBe("public");
  });

  it("an unknown target is refused", () => {
    vi.stubEnv("E2E_TARGET", "kind");
    expect(() => target()).toThrow(/must be eks or preprod/);
    expect(() => kubeContext()).toThrow(/must be eks or preprod/);
  });
});
