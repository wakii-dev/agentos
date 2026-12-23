import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "@/App";
import type { CompanyMapData } from "@/lib/companyTypes";

vi.mock("@/lib/session", () => ({
  fetchMe: vi.fn().mockResolvedValue({ email: "b@x.local", role: "admin" }),
  login: vi.fn(),
  logout: vi.fn().mockResolvedValue(undefined),
  fetchGates: vi.fn().mockResolvedValue({ gates: [], count: 0 }),
  fetchChatHistory: vi.fn().mockResolvedValue([]),
  fetchOrgs: vi.fn().mockResolvedValue([]),
  fetchWatchdog: vi.fn().mockResolvedValue([]),
}));

vi.mock("@/lib/useCompanySnapshot", () => ({
  useCompanySnapshot: vi.fn(),
}));

import { useCompanySnapshot } from "@/lib/useCompanySnapshot";

const DATA: CompanyMapData = {
  ts: 0,
  source: "mock",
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

describe("App — màn điều hành bubble=bot", () => {
  it("badge MOCK hiện khi nguồn mock, kèm badge degraded; ORCA LIVE khi nguồn thật", async () => {
    renderApp();
    expect(await screen.findByTestId("mock-badge")).toBeTruthy();
    expect(screen.getByText("Orca không với tới")).toBeTruthy();
  });

  it("map render bubble bot; panel chỉ hiện khi chọn node", async () => {
    renderApp();
    expect(await screen.findByLabelText("company-map")).toBeTruthy();
    expect(screen.getByLabelText("bot-w1")).toBeTruthy();
    expect(screen.queryByText("Transcript")).toBeNull();
  });

  it("filter blocked KHÔNG xoá bubble — chỉ làm mờ bubble không khớp", async () => {
    renderApp();
    await screen.findByTestId("mock-badge");
    await userEvent.click(screen.getByTestId("filter-button-blocked"));
    const mason = screen.getByLabelText("bot-m1").closest(".bbgo-island");
    expect(mason?.className).toContain("is-filtered");
    expect(screen.getByLabelText("bot-v1").closest(".bbgo-island")?.className).not.toContain("is-filtered");
  });

  it("chips hiển thị số bot theo trạng thái", async () => {
    renderApp();
    await screen.findByTestId("mock-badge");
    expect(screen.getByTestId("filter-button-blocked").textContent).toContain("1");
  });

  it("nguồn orca thật → badge ORCA LIVE, không MOCK", async () => {
    renderApp({ ts: 0, source: "orca", bots: [
      { id: "c1", name: "captain", kind: "terminal", repo: "vinext", status: "working", bound: true },
    ] });
    expect(await screen.findByTestId("orca-badge")).toBeTruthy();
    expect(screen.queryByTestId("mock-badge")).toBeNull();
  });

  it("click nền bubble → chọn bot → panel session mở", async () => {
    renderApp();
    const svg = await screen.findByLabelText("bot-w1");
    const bubble = svg.closest(".bbgo-island") as HTMLElement;
    fireEvent.click(bubble);
    expect(await screen.findByText("Transcript")).toBeTruthy();
  });

  it("không có bot → empty state, không MOCK badge", async () => {
    renderApp({ ts: 0, source: "db", bots: [] });
    expect(await screen.findByText("Chưa có digital worker nào")).toBeTruthy();
    expect(screen.queryByTestId("mock-badge")).toBeNull();
  });
});
