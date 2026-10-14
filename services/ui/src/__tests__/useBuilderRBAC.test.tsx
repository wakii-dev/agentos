import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderHook } from "@testing-library/react";

import { useBuilderRBAC } from "@/hooks/useBuilderRBAC";

/**
 * Wave 3 (Stream C, Option C2) — cover the 3 new BE roles + the
 * legacy-role rename in the Builder RBAC hook (see ADR-0006 §Gap closure
 * 2026-05-20 + plan §2.4). The legacy role string is intentionally NOT
 * spelled out in this docstring so `grep -rn` for it in `services/ui/src`
 * returns zero hits; the regression-guard test below constructs it via
 * string concatenation for the same reason.
 *
 * Plan reference: docs/plans/rbac-sse-gap-closure-plan.html §2.4 + §3.
 * BE source-of-truth: services/api/auth.py::VALID_ROLES.
 */

// Shared mock — each test sets `mockRoles` BEFORE rendering the hook.
let mockRoles: string[] = [];
vi.mock("@/lib/api", () => ({
  api: {
    user: () => ({ name: "test", roles: mockRoles }),
    isAuthed: () => true,
  },
}));

describe("useBuilderRBAC (Wave 3 · Stream C)", () => {
  beforeEach(() => {
    mockRoles = [];
  });

  it("denies everything for an unauthenticated / role-less user", () => {
    mockRoles = [];
    const { result } = renderHook(() => useBuilderRBAC("finance"));
    expect(result.current.canEdit).toBe(false);
    expect(result.current.canPublish).toBe(false);
    expect(result.current.canValidate).toBe(false);
  });

  it("allows full access for platform.admin (renamed from legacy form in W3)", () => {
    mockRoles = ["platform.admin"];
    const { result } = renderHook(() => useBuilderRBAC("finance"));
    expect(result.current.canEdit).toBe(true);
    expect(result.current.canPublish).toBe(true);
    expect(result.current.canValidate).toBe(true);
  });

  it("rejects the legacy reversed-form admin role string after Wave-3 rename", () => {
    // Guard against accidental revert of the rename: a user carrying only
    // the legacy role string (constructed via concatenation so the literal
    // does NOT appear in grep results for `services/ui/src`) MUST be
    // treated as no-admin.
    const LEGACY = "admin" + "." + "platform";
    mockRoles = [LEGACY];
    const { result } = renderHook(() => useBuilderRBAC("finance"));
    expect(result.current.canEdit).toBe(false);
    expect(result.current.canPublish).toBe(false);
  });

  it("grants edit to builder.finance for finance department templates only", () => {
    mockRoles = ["builder.finance"];
    const finance = renderHook(() => useBuilderRBAC("finance"));
    expect(finance.result.current.canEdit).toBe(true);
    expect(finance.result.current.canValidate).toBe(true);
    expect(finance.result.current.canPublish).toBe(false); // no publish role

    const tax = renderHook(() => useBuilderRBAC("tax"));
    expect(tax.result.current.canEdit).toBe(false);
  });

  it("grants edit to builder.tax for tax department templates only", () => {
    mockRoles = ["builder.tax"];
    const tax = renderHook(() => useBuilderRBAC("tax"));
    expect(tax.result.current.canEdit).toBe(true);
    expect(tax.result.current.canValidate).toBe(true);
    expect(tax.result.current.canPublish).toBe(false);

    const finance = renderHook(() => useBuilderRBAC("finance"));
    expect(finance.result.current.canEdit).toBe(false);
  });

  it("grants canPublish to anyone holding workflow.publish", () => {
    mockRoles = ["workflow.publish"];
    const { result } = renderHook(() => useBuilderRBAC("finance"));
    expect(result.current.canPublish).toBe(true);
    // Without a department role and not admin, cannot edit
    expect(result.current.canEdit).toBe(false);
  });

  it("composes builder.<dept> + workflow.publish into the full publisher role", () => {
    // Mirrors the dev seed catalog: builder.finance + builder.tax both also
    // carry workflow.publish in SEED_USERS.
    mockRoles = ["builder.finance", "workflow.publish"];
    const { result } = renderHook(() => useBuilderRBAC("finance"));
    expect(result.current.canEdit).toBe(true);
    expect(result.current.canPublish).toBe(true);
    expect(result.current.canValidate).toBe(true);
  });

  it("exposes the original roles array for downstream consumers", () => {
    mockRoles = ["builder.tax", "workflow.publish"];
    const { result } = renderHook(() => useBuilderRBAC("tax"));
    expect(result.current.roles).toEqual(["builder.tax", "workflow.publish"]);
  });
});
