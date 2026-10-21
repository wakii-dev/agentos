import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { KbAdminPage } from "@/pages/KbAdmin";
import { kbWorklistApi } from "@/lib/kbWorklistApi";
import { useCapability } from "@/lib/useCapability";

// Mỗi tab con là một bề mặt riêng (có test riêng); ở đây chỉ cần stub để trang
// render. Factory của vi.mock bị hoist LÊN ĐẦU file, nên KHÔNG được tham chiếu
// biến module-scope — JSX phải viết thẳng trong từng factory.
vi.mock("@/components/kb/DocumentsTab", () => ({ DocumentsTab: () => <div data-testid="panel-documents" /> }));
vi.mock("@/components/kb/FaqTab", () => ({ FaqTab: () => <div data-testid="panel-faq" /> }));
vi.mock("@/components/kb/FeedbackTab", () => ({ FeedbackTab: () => <div data-testid="panel-feedback" /> }));
vi.mock("@/components/kb/DictionaryTab", () => ({ DictionaryTab: () => <div data-testid="panel-dictionary" /> }));
vi.mock("@/components/kb/CategoriesTab", () => ({ CategoriesTab: () => <div data-testid="panel-categories" /> }));
vi.mock("@/components/kb/ApprovalStagesTab", () => ({ ApprovalStagesTab: () => <div data-testid="panel-approval-stages" /> }));
vi.mock("@/components/kb/QuarantineTab", () => ({ QuarantineTab: () => <div data-testid="panel-quarantine" /> }));
vi.mock("@/components/kb/SourcesTab", () => ({ SourcesTab: () => <div data-testid="panel-sources" /> }));
vi.mock("@/components/kb/GateLogTab", () => ({ GateLogTab: () => <div data-testid="panel-gate" /> }));
vi.mock("@/components/kb/ScopesTab", () => ({ ScopesTab: () => <div data-testid="panel-scopes" /> }));
vi.mock("@/components/kb/UnansweredTab", () => ({ UnansweredTab: () => <div data-testid="panel-unanswered" /> }));

vi.mock("@/lib/useCapability", () => ({ useCapability: vi.fn() }));
vi.mock("@/lib/kbWorklistApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbWorklistApi")>();
  return { ...actual, kbWorklistApi: { ...actual.kbWorklistApi, counts: vi.fn(), quarantine: vi.fn() } };
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <KbAdminPage />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(useCapability).mockReturnValue({ allowed: true, resolved: true, loading: false });
});
afterEach(() => vi.restoreAllMocks());

describe("KbAdmin — R-27 badge việc-cần-làm + tab quarantine", () => {
  it("badge mỗi tab render từ counts[t.id] (một useQuery), tab không có tín hiệu ⇒ không badge", async () => {
    vi.mocked(kbWorklistApi.counts).mockResolvedValue({ faq: 3, quarantine: 4, documents: 0 });
    renderPage();

    // Badge của FAQ và quarantine hiện; documents=0 ⇒ không badge.
    await waitFor(() => expect(screen.getByLabelText("3 việc cần xử lý")).toBeTruthy());
    expect(screen.getByLabelText("4 việc cần xử lý")).toBeTruthy();
    // Chỉ gọi MỘT lần cho cả dải (one useQuery, R-27 a).
    expect(vi.mocked(kbWorklistApi.counts)).toHaveBeenCalledTimes(1);
  });

  it("tab 'Bảng bị giữ' có mặt và mở được panel quarantine (AD-4: là tab, không nav mới)", async () => {
    vi.mocked(kbWorklistApi.counts).mockResolvedValue({});
    renderPage();

    const tab = await screen.findByRole("tab", { name: /Bảng bị giữ/ });
    fireEvent.click(tab);
    expect(screen.getByTestId("panel-quarantine")).toBeTruthy();
  });

  it("thiếu quyền ⇒ không query counts (enabled=false) và không badge", async () => {
    vi.mocked(useCapability).mockReturnValue({ allowed: false, resolved: true, loading: false });
    renderPage();

    await screen.findByRole("tab", { name: "FAQ" });
    expect(vi.mocked(kbWorklistApi.counts)).not.toHaveBeenCalled();
    expect(screen.queryByLabelText(/việc cần xử lý/)).toBeNull();
  });
});
