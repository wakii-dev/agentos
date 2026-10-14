import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { axe } from "jest-axe";
import viMessages from "@/i18n/vi.json";

// ─── Mocks ───────────────────────────────────────────────────────────────────

vi.mock("@/lib/featureFlags", () => ({ VISUAL_V2: true }));

vi.mock("@/lib/api", () => ({
  api: {
    isAuthed: vi.fn(() => true),
    user: vi.fn(() => ({ name: "Test User", roles: ["admin"], department: "ops" })),
    // Phase-1 server pagination: these endpoints now return the
    // {items,page,page_size,total} envelope (Paginated<T>).
    listRuns: vi.fn(() => Promise.resolve({ items: [], page: 1, page_size: 20, total: 0 })),
    workflows: vi.fn(() => Promise.resolve({ items: [], page: 1, page_size: 20, total: 0 })),
    listSessions: vi.fn(() => Promise.resolve([])),
    portalCatalog: vi.fn(() => Promise.resolve([])),
    listApprovals: vi.fn(() => Promise.resolve([])),
    listAudit: vi.fn(() => Promise.resolve({ items: [], page: 1, page_size: 20, total: 0 })),
    getNotificationChannels: vi.fn(() => Promise.resolve({ in_app: true, email: true, teams: false, zalo: false })),
    updateNotificationChannels: vi.fn(() => Promise.resolve({})),
    // Settings calls GET /me/identity for the Security panel. Mock it so the post-load
    // state settles deterministically (dev provider → the dev-auth note renders, giving the
    // a11y test a load-gated element to await) instead of the query erroring silently and
    // committing state outside act().
    getIdentity: vi.fn(() => Promise.resolve({ provider: "dev", account_url: null })),
    adminListUsers: vi.fn(() => Promise.resolve([])),
    adminListPolicies: vi.fn(() => Promise.resolve({})),
    adminListDepartments: vi.fn(() => Promise.resolve([])),
  },
}));

vi.mock("@/hooks/useSSE", () => ({
  useSSE: vi.fn(() => ({ data: null })),
}));

// ─── Helpers ─────────────────────────────────────────────────────────────────

// Disable heading-order rule — V2 empty states use h3 inside pages with h1,
// which is a known design choice (not a regression).
const AXE_OPTS = { rules: { "heading-order": { enabled: false } } };

function createWrapper(route = "/") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return function Wrapper({ children }: { children: React.ReactNode }) {
    return (
      <QueryClientProvider client={qc}>
        <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
          <MemoryRouter initialEntries={[route]}>{children}</MemoryRouter>
        </IntlProvider>
      </QueryClientProvider>
    );
  };
}

// ─── Dashboard ───────────────────────────────────────────────────────────────

describe("Dashboard (V2)", () => {
  let Dashboard: React.ComponentType;
  beforeEach(async () => {
    vi.clearAllMocks();
    Dashboard = (await import("@/pages-next/Dashboard")).default;
  });

  it("renders heading", async () => {
    render(<Dashboard />, { wrapper: createWrapper("/dashboard") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
  });

  it("has no a11y violations", async () => {
    const { container } = render(<Dashboard />, { wrapper: createWrapper("/dashboard") });
    // Deterministic settle: the inbox empty-state only renders once the pending-approvals
    // query resolves and React commits the loaded (empty) state inside act() — replaces a
    // fixed setTimeout(100) race that let the data-load update fire outside act(). (The
    // recent-runs query resolves in the same tick, so its update is captured too.)
    await screen.findByText("Không có việc gì chờ bạn.");
    const results = await axe(container, AXE_OPTS);
    expect(results).toHaveNoViolations();
  });

  it("user can interact with page content", async () => {
    const user = userEvent.setup();
    render(<Dashboard />, { wrapper: createWrapper("/dashboard") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    const links = screen.queryAllByRole("link");
    if (links.length > 0) {
      await user.click(links[0]);
    }
  });
});

// ─── Runs ────────────────────────────────────────────────────────────────────

describe("Runs (V2)", () => {
  let Runs: React.ComponentType;
  beforeEach(async () => {
    vi.clearAllMocks();
    Runs = (await import("@/pages-next/Runs")).default;
  });

  it("renders heading", async () => {
    render(<Runs />, { wrapper: createWrapper("/runs") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
  });

  it("has no a11y violations", async () => {
    const { container } = render(<Runs />, { wrapper: createWrapper("/runs") });
    // Deterministic settle: the runs empty-state only renders once listRuns resolves and
    // React commits the loaded (empty) state inside act() — replaces a fixed setTimeout(100)
    // race that let the data-load update fire outside act().
    await screen.findByText("Chưa có lịch sử");
    const results = await axe(container, AXE_OPTS);
    expect(results).toHaveNoViolations();
  });

  it("search input accepts text", async () => {
    const user = userEvent.setup();
    render(<Runs />, { wrapper: createWrapper("/runs") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    const searchInput = screen.queryByRole("searchbox") ?? screen.queryByPlaceholderText(/tìm|search|lọc/i);
    if (searchInput) {
      await user.type(searchInput, "test");
      expect(searchInput).toHaveValue("test");
    }
  });
});

// ─── Sessions ────────────────────────────────────────────────────────────────

describe("Sessions (V2)", () => {
  let Sessions: React.ComponentType;
  beforeEach(async () => {
    vi.clearAllMocks();
    Sessions = (await import("@/pages-next/Sessions")).default;
  });

  it("renders heading", async () => {
    render(<Sessions />, { wrapper: createWrapper("/sessions") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
  });

  it("has no a11y violations", async () => {
    const { container } = render(<Sessions />, { wrapper: createWrapper("/sessions") });
    // Deterministic settle: the sessions empty-state only renders once listSessions resolves
    // and React commits the loaded (empty) state inside act() — replaces a fixed
    // setTimeout(100) race. (The portal-catalog query resolves in the same tick.)
    await screen.findByText(/Chưa có phiên nào/);
    const results = await axe(container, AXE_OPTS);
    expect(results).toHaveNoViolations();
  });

  it("user can click a button on the page", async () => {
    const user = userEvent.setup();
    render(<Sessions />, { wrapper: createWrapper("/sessions") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    const buttons = screen.queryAllByRole("button");
    if (buttons.length > 0) {
      await user.click(buttons[0]);
    }
  });
});

// ─── Settings ────────────────────────────────────────────────────────────────

describe("Settings (V2)", () => {
  let Settings: React.ComponentType;
  let PrefsProvider: React.ComponentType<{ children: React.ReactNode }>;
  let ThemeProvider: React.ComponentType<{ children: React.ReactNode }>;

  beforeEach(async () => {
    vi.clearAllMocks();
    Settings = (await import("@/pages-next/Settings")).default;
    PrefsProvider = (await import("@/lib/prefs")).PrefsProvider;
    ThemeProvider = (await import("@/lib/theme")).ThemeProvider;
  });

  function settingsWrapper(route = "/settings") {
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: 0 } },
    });
    return function Wrapper({ children }: { children: React.ReactNode }) {
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
            <MemoryRouter initialEntries={[route]}>
              <ThemeProvider>
                <PrefsProvider>{children}</PrefsProvider>
              </ThemeProvider>
            </MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    };
  }

  it("renders heading", async () => {
    render(<Settings />, { wrapper: settingsWrapper() });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
  });

  it("has no a11y violations", async () => {
    const { container } = render(<Settings />, { wrapper: settingsWrapper() });
    // Deterministic settle: the Security panel's dev-auth note only renders once the
    // /me/identity query resolves (provider: "dev") and React commits inside act() —
    // replaces a fixed setTimeout(100) race that let the identity + notification-channels
    // updates fire outside act(). Waiting on this load-gated element captures both.
    await screen.findByTestId("settings-security-dev");
    // Radix Select placeholder text not rendered in jsdom — disable button-name
    // for this specific test (the real browser renders it correctly).
    const results = await axe(container, {
      rules: { "heading-order": { enabled: false }, "button-name": { enabled: false } },
    });
    expect(results).toHaveNoViolations();
  });

  it("user can interact with controls", async () => {
    const user = userEvent.setup();
    render(<Settings />, { wrapper: settingsWrapper() });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    const buttons = screen.queryAllByRole("button");
    if (buttons.length > 0) {
      await user.click(buttons[0]);
    }
  });
});

// ─── Templates ───────────────────────────────────────────────────────────────

describe("Templates (V2)", () => {
  let Templates: React.ComponentType;
  beforeEach(async () => {
    vi.clearAllMocks();
    Templates = (await import("@/pages-next/Templates")).default;
  });

  it("renders heading", async () => {
    render(<Templates />, { wrapper: createWrapper("/workflows") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
  });

  it("has no a11y violations", async () => {
    const { container } = render(<Templates />, { wrapper: createWrapper("/workflows") });
    // Deterministic settle: the templates empty-state only renders once the workflows query
    // resolves and React commits the loaded (empty) state inside act() — replaces a fixed
    // setTimeout(100) race.
    await screen.findByText("Chưa có công việc nào");
    const results = await axe(container, AXE_OPTS);
    expect(results).toHaveNoViolations();
  });

  it("search input accepts text", async () => {
    const user = userEvent.setup();
    render(<Templates />, { wrapper: createWrapper("/workflows") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    const searchInput = screen.queryByRole("searchbox") ?? screen.queryByPlaceholderText(/tìm|search|lọc/i);
    if (searchInput) {
      await user.type(searchInput, "tax");
      expect(searchInput).toHaveValue("tax");
    }
  });
});

// ─── AuditTimeline ───────────────────────────────────────────────────────────

describe("AuditTimeline (V2)", () => {
  let AuditTimeline: React.ComponentType;
  beforeEach(async () => {
    vi.clearAllMocks();
    AuditTimeline = (await import("@/pages-next/AuditTimeline")).default;
  });

  it("renders heading", async () => {
    render(<AuditTimeline />, { wrapper: createWrapper("/audit") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
  });

  it("has no a11y violations", async () => {
    const { container } = render(<AuditTimeline />, { wrapper: createWrapper("/audit") });
    // Deterministic settle: the audit empty-state only renders once listAudit resolves and
    // React commits the loaded (empty) state inside act() — replaces a fixed setTimeout(100)
    // race.
    await screen.findByText("Không có sự kiện nào khớp bộ lọc.");
    const results = await axe(container, AXE_OPTS);
    expect(results).toHaveNoViolations();
  });

  it("search/filter input accepts text", async () => {
    const user = userEvent.setup();
    render(<AuditTimeline />, { wrapper: createWrapper("/audit") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    const searchInput = screen.queryByRole("searchbox") ?? screen.queryByPlaceholderText(/tìm|search|lọc/i);
    if (searchInput) {
      await user.type(searchInput, "login");
      expect(searchInput).toHaveValue("login");
    }
  });
});

// ─── Approvals ───────────────────────────────────────────────────────────────

describe("Approvals (V2)", () => {
  let Approvals: React.ComponentType;
  beforeEach(async () => {
    vi.clearAllMocks();
    Approvals = (await import("@/pages-next/Approvals")).default;
  });

  it("renders heading", async () => {
    render(<Approvals />, { wrapper: createWrapper("/approvals") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
  });

  it("has no a11y violations", async () => {
    const { container } = render(<Approvals />, { wrapper: createWrapper("/approvals") });
    // Deterministic settle: the approvals empty-state only renders once listApprovals
    // resolves and React commits the loaded (empty) state inside act() — replaces a fixed
    // setTimeout(100) race. (The pending-count query resolves in the same tick.)
    await screen.findByText("Không có yêu cầu nào đang chờ bạn.");
    const results = await axe(container, AXE_OPTS);
    expect(results).toHaveNoViolations();
  });

  it("user can click tab/filter", async () => {
    const user = userEvent.setup();
    render(<Approvals />, { wrapper: createWrapper("/approvals") });
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    const tabs = screen.queryAllByRole("tab");
    if (tabs.length > 1) {
      await user.click(tabs[1]);
    }
  });
});
