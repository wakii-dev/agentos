import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import type { CompanyMapData } from "@/lib/companyTypes";

vi.mock("@/lib/session", () => ({
  fetchMe: vi.fn().mockResolvedValue({ email: "b@x.local", role: "admin" }),
  login: vi.fn(),
  logout: vi.fn().mockResolvedValue(undefined),
  fetchGates: vi.fn().mockResolvedValue({ gates: [], count: 0 }),
  fetchChatHistory: vi.fn().mockResolvedValue([]),
  fetchBotTasks: vi.fn().mockResolvedValue([]),
  getChat: vi.fn().mockResolvedValue(null),
  sendChat: vi.fn().mockResolvedValue({ ok: true }),
  fetchOrgs: vi.fn().mockResolvedValue([]),
  createOrg: vi.fn(),
  fetchWatchdog: vi.fn().mockResolvedValue([]),
  fetchCompanyTasks: vi.fn().mockResolvedValue([]),
  fetchTicketBoard: vi.fn().mockResolvedValue([]),
  dispatchTask: vi.fn().mockResolvedValue({ ok: true }),
  retryTask: vi.fn().mockResolvedValue({ ok: true }),
  forceDispatchTask: vi.fn().mockResolvedValue({ ok: true }),
  cancelTask: vi.fn().mockResolvedValue({ ok: true }),
  updateTask: vi.fn().mockResolvedValue({ ok: true }),
  resolveGate: vi.fn().mockResolvedValue({ ok: true }),
  seedOnboardingSample: vi.fn().mockResolvedValue({
    ok: true,
    orgId: "org-1",
    ticketsCount: 2,
    gatesCount: 1,
  }),
  fetchGitCommitFeed: vi.fn().mockResolvedValue({
    available: false,
    repoPath: "",
    repoName: "",
    branch: "main",
    dirtyCount: 0,
    repos: [],
    commits: [],
  }),
  loginWithFirebaseIdToken: vi.fn().mockResolvedValue({ email: "b@x.local", role: "admin" }),
  sendChatStream: vi.fn().mockResolvedValue({ ok: true, mode: "orca" }),
  hydrateWorkspace: vi.fn().mockResolvedValue({ ok: true }),
  fetchGateAudit: vi.fn().mockResolvedValue({ decisions: [], pendingCount: 0 }),
  fetchGitLabNotifications: vi.fn().mockResolvedValue({ ok: true, notifications: [] }),
}));

vi.mock("@/lib/useCompanySnapshot", () => ({
  useCompanySnapshot: vi.fn(),
}));

import { useCompanySnapshot } from "@/lib/useCompanySnapshot";

const DATA: CompanyMapData = {
  ts: 0,
  source: "orca",
  degraded: "repos 401",
  bots: [
    { id: "w1", name: "Weaver", kind: "chat", repo: "wakii", status: "working" },
    { id: "v1", name: "Dev 1", kind: "terminal", repo: "vinext", status: "blocked" },
    { id: "m1", name: "Mason", kind: "chat", repo: "docs", status: "waiting" },
  ],
};

function renderApp(data: CompanyMapData = DATA) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  vi.mocked(useCompanySnapshot).mockReturnValue({
    data,
  } as ReturnType<typeof useCompanySnapshot>);
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

async function renderMapView(data: CompanyMapData = DATA) {
  renderApp(data);
  const opsTrigger = await screen.findByTestId("ops-nav-trigger");
  await userEvent.click(opsTrigger);
  const mapBtn = await screen.findByTestId("map-nav-btn");
  await userEvent.click(mapBtn);
}

describe("App — màn điều hành Desk OS mặc định & bản đồ bubble=bot", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ profile: null, threads: [], issues: [] }),
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("mở Desk OS làm màn hình mặc định sau đăng nhập", async () => {
    renderApp();
    expect(await screen.findByTestId("desk-nav-btn")).toBeTruthy();
    expect(screen.getByTestId("desk-nav-btn").className).toContain("is-active");
    expect(await screen.findByTestId("vr-desk-viewport")).toBeTruthy();
  });

  it("không hiện badge MOCK và hiển thị badge degraded khi nguồn lỗi", async () => {
    await renderMapView();
    expect(await screen.findByText("Orca không với tới")).toBeTruthy();
    expect(screen.queryByTestId("mock-badge")).toBeNull();
  });

  it("map render bubble bot; panel chỉ hiện khi chọn node", async () => {
    await renderMapView();
    expect(await screen.findByLabelText("company-map")).toBeTruthy();
    expect(screen.getByLabelText("bot-w1")).toBeTruthy();
    expect(screen.queryByText("Transcript")).toBeNull();
  });

  it("filter blocked KHÔNG xoá bubble — chỉ làm mờ bubble không khớp", async () => {
    await renderMapView();
    await screen.findByLabelText("company-map");
    await userEvent.click(screen.getByTestId("filter-button-blocked"));
    const mason = screen.getByLabelText("bot-m1").closest(".bbgo-island");
    expect(mason?.className).toContain("is-filtered");
    expect(screen.getByLabelText("bot-v1").closest(".bbgo-island")?.className).not.toContain("is-filtered");
  });

  it("chips hiển thị số bot theo trạng thái", async () => {
    await renderMapView();
    await screen.findByLabelText("company-map");
    expect(screen.getByTestId("filter-button-blocked").textContent).toContain("1");
  });

  it("nguồn orca thật → không hiện MOCK badge và hiển thị bubble thật", async () => {
    await renderMapView({
      ts: 0,
      source: "orca",
      bots: [
        { id: "c1", name: "captain", kind: "terminal", repo: "vinext", status: "working", bound: true },
      ],
    });
    expect(await screen.findByLabelText("bot-c1")).toBeTruthy();
    expect(screen.queryByTestId("mock-badge")).toBeNull();
  });

  it("click nền bubble → chọn bot → panel session mở", async () => {
    await renderMapView();
    const svg = await screen.findByLabelText("bot-w1");
    const bubble = svg.closest(".bbgo-island") as HTMLElement;
    fireEvent.click(bubble);
    expect(await screen.findByText("Transcript")).toBeTruthy();
  });

  it("không có bot → empty state, không MOCK badge", async () => {
    await renderMapView({ ts: 0, source: "db", bots: [] });
    expect(await screen.findByText("Chưa có digital worker nào")).toBeTruthy();
    expect(screen.queryByTestId("mock-badge")).toBeNull();
  });

  it("click Orca không với tới → mở modal hướng dẫn kết nối và điều hướng nhanh", async () => {
    await renderMapView();
    const orcaBtn = await screen.findByTestId("orca-status-btn");
    await userEvent.click(orcaBtn);
    expect(screen.getByTestId("orca-guide-modal")).toBeTruthy();
  });

  it("nút menu mobile mở popover điều hướng; ArrowLeft đơn lẻ không đổi màn hình, Alt+ArrowLeft quay lại", async () => {
    await renderMapView();
    expect(await screen.findByLabelText("company-map")).toBeTruthy();

    fireEvent.keyDown(window, { key: "ArrowLeft" });
    expect(screen.getByLabelText("company-map")).toBeTruthy();

    fireEvent.keyDown(window, { key: "ArrowLeft", altKey: true });
    expect(await screen.findByTestId("vr-desk-viewport")).toBeTruthy();

    await userEvent.click(screen.getByTestId("mobile-nav-trigger"));
    expect(screen.getByTestId("mobile-nav-popover")).toBeTruthy();
  });

  it("hiển thị trạng thái Orca ngoại tuyến khi aiMode=offline, nhóm công cụ trong menu Vận hành và mở Onboarding Wizard", async () => {
    renderApp({
      ...DATA,
      aiMode: "offline",
      degraded: "Orca runtime unreachable",
    });

    const badge = await screen.findByTestId("orca-status-btn");
    expect(badge.textContent).toBeTruthy();
    expect(badge.textContent).not.toContain("Gemini");

    await userEvent.click(screen.getByTestId("ops-nav-trigger"));
    expect(screen.getByTestId("ops-nav-popover")).toBeTruthy();
    expect(screen.getByTestId("map-nav-btn")).toBeTruthy();
    expect(screen.getByTestId("office-nav-btn")).toBeTruthy();
    expect(screen.getByTestId("analytics-nav-btn")).toBeTruthy();

    await userEvent.click(screen.getByTestId("nav-menu-trigger"));
    await userEvent.click(screen.getByTestId("open-onboarding-btn"));
    expect(await screen.findByTestId("onboarding-wizard-modal")).toBeTruthy();
    expect(screen.getByTestId("onboarding-orca-status")).toBeTruthy();
  });
});

