import { render, screen } from "@testing-library/react";
import { axe } from "jest-axe";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { describe, it, expect, vi, beforeEach } from "vitest";
import viMessages from "@/i18n/vi.json";

// Mock api module
vi.mock("@/lib/api", () => ({
  api: {
    adminListUsers: vi.fn().mockResolvedValue([
      {
        id: "1",
        username: "nguyenvana",
        name: "Nguyen Van A",
        email: "nguyenvana@example.com",
        department: "Operations",
        chain: "fptshop",
        roles: ["platform.admin"],
        enabled: true,
      },
    ]),
    adminCreateUser: vi.fn().mockResolvedValue({ id: "2" }),
    adminSetUserRoles: vi.fn().mockResolvedValue({ ok: true }),
    adminSetUserEnabled: vi.fn().mockResolvedValue({ ok: true }),
    adminListRoles: vi.fn().mockResolvedValue(["platform.admin", "finance.tax_lead"]),
    adminListPolicies: vi.fn().mockResolvedValue({
      auto_approve_below: 500000,
      escalation_threshold: 5000000,
      max_approvers: 3,
    }),
    adminSavePolicy: vi.fn().mockResolvedValue({}),
    adminListDepartments: vi.fn().mockResolvedValue([
      { slug: "marketing", name: "Marketing", domain: "general", domain_filters: [] },
    ]),
    adminCreateDepartment: vi.fn().mockResolvedValue({}),
  },
}));

function createWrapper() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
        <MemoryRouter>{children}</MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

describe("A11y: Admin Users", () => {
  let Users: any;
  beforeEach(async () => {
    Users = (await import("@/pages-next/admin/Users")).default;
  });

  it("has no WCAG 2.1 AA violations", async () => {
    const { container } = render(<Users />, { wrapper: createWrapper() });
    // Wait for the async query to settle AND React to commit the loaded state,
    // polled inside act() — replaces a fixed setTimeout(100) race that left the
    // post-load state update outside act() (the act() warning + load-dependent flake
    // source). findByText resolves only once the loaded row is in the DOM.
    await screen.findByText("Nguyen Van A");
    const results = await axe(container);
    expect(results).toHaveNoViolations();
  });
});

describe("A11y: Admin Policies", () => {
  let Policies: any;
  beforeEach(async () => {
    Policies = (await import("@/pages-next/admin/Policies")).default;
  });

  it("has no WCAG 2.1 AA violations", async () => {
    const { container } = render(<Policies />, { wrapper: createWrapper() });
    // Deterministic settle: the auto-approve input value is set by the post-load
    // useEffect (NOT just when the skeleton clears), so waiting for the value lands
    // AFTER every state update has committed inside act() — no fixed-timer race / act() warning.
    await screen.findByDisplayValue("500000");
    const results = await axe(container);
    expect(results).toHaveNoViolations();
  });
});

describe("A11y: Admin Departments", () => {
  let Departments: any;
  beforeEach(async () => {
    Departments = (await import("@/pages-next/admin/Departments")).default;
  });

  it("has no WCAG 2.1 AA violations", async () => {
    const { container } = render(<Departments />, { wrapper: createWrapper() });
    // Deterministic settle (this is the DepartmentsV2 act() warning P6c-FE flagged):
    // findByText resolves only once the loaded table row is committed inside act(),
    // replacing the fixed setTimeout(100) that let the data-load update fire outside act().
    await screen.findByText("Marketing");
    const results = await axe(container);
    expect(results).toHaveNoViolations();
  });
});
