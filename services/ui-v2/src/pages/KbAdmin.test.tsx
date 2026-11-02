/**
 * Vỏ 9 tab của màn Quản trị kho văn bản (spec kb-doc-faq-lifecycle v2 R-48, R-36, R-41, T-24):
 * thứ tự tab, slug cũ chuyển hướng, `?section=` của Cấu hình, dải đỏ kill switch, và các liên
 * kết sâu giữa tab (`?tab=documents&doc=`, `?tab=quarantine&document_id=`) qua router thật.
 *
 * Nội dung từng tab có test riêng cạnh component — ở đây panel là stub đọc URL, trừ Cấu hình
 * (`LifecycleConfigTab` thật, sub-panel stub) và dải đỏ (`ChatSwitchBanner` thật).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Link, MemoryRouter, Route, Routes, useLocation, useSearchParams } from "react-router-dom";
import { KbAdminPage } from "@/pages/KbAdmin";
import { kbWorklistApi } from "@/lib/kbWorklistApi";
import { kbChatSwitchApi } from "@/lib/kbChatSwitchApi";
import type { KbChatSwitchState } from "@/lib/kbChatSwitchTypes";
import { useCapability } from "@/lib/useCapability";
import { kbQuarantineSearch } from "@/lib/kbDocLabels";
import { documentHref } from "@/components/kb/QualityDocumentList";

vi.mock("@/lib/useCapability", () => ({ useCapability: vi.fn() }));
vi.mock("@/lib/kbWorklistApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbWorklistApi")>();
  return { ...actual, kbWorklistApi: { ...actual.kbWorklistApi, counts: vi.fn() } };
});
vi.mock("@/lib/kbChatSwitchApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbChatSwitchApi")>();
  return { ...actual, kbChatSwitchApi: { ...actual.kbChatSwitchApi, getSwitch: vi.fn() } };
});

/** Stub panel: tên + tham số URL nó đọc (để kiểm liên kết sâu đến đúng tab). */
function stub(name: string, param?: string) {
  return function Stub() {
    const [p] = useSearchParams();
    return <p>{`Panel ${name}${param ? ` ${param}=${p.get(param) ?? "-"}` : ""}`}</p>;
  };
}
vi.mock("@/components/kb/DocumentsTab", () => ({
  DocumentsTab: () => {
    const Doc = stub("Văn bản", "doc");
    return <><Doc /><Link to={{ search: kbQuarantineSearch(5) }}>Xem Bảng bị giữ</Link></>;
  },
}));
vi.mock("@/components/kb/FaqTab", () => ({ FaqTab: stub("FAQ") }));
vi.mock("@/components/kb/FeedbackTab", () => ({ FeedbackTab: stub("Đánh giá") }));
vi.mock("@/components/kb/DictionaryTab", () => ({ DictionaryTab: stub("Từ điển") }));
vi.mock("@/components/kb/UnansweredTab", () => ({ UnansweredTab: stub("Câu chưa trả lời được") }));
vi.mock("@/components/kb/QuarantineTab", () => ({ QuarantineTab: stub("Bảng bị giữ", "document_id") }));
vi.mock("@/components/kb/GateLogTab", () => ({ GateLogTab: stub("Nhật ký cổng") }));
// Dashboard AI: chỉ giữ đúng liên kết nó sinh (`documentHref`, dùng thật).
vi.mock("@/components/kb/QualityTab", () => ({
  QualityTab: () => <Link to={documentHref(9)}>Văn bản AI kém</Link>,
}));
// Sub-panel của Cấu hình (vỏ `LifecycleConfigTab` là thật).
vi.mock("@/components/kb/ChatSwitchPanel", () => ({ ChatSwitchPanel: stub("Kill switch") }));
vi.mock("@/components/kb/CategoriesTab", () => ({ CategoriesTab: stub("Danh mục") }));
vi.mock("@/components/kb/ScopesTab", () => ({ ScopesTab: stub("Phạm vi") }));
vi.mock("@/components/kb/ApprovalStagesTab", () => ({ ApprovalStagesTab: stub("Chuỗi duyệt") }));
vi.mock("@/components/kb/CancelReasonSection", () => ({ CancelReasonSection: stub("Mã lý do huỷ") }));
vi.mock("@/components/kb/ThresholdSection", () => ({ ThresholdSection: stub("Ngưỡng") }));
vi.mock("@/components/kb/LifecycleSettingSection", () => ({ LifecycleSettingSection: stub("SLA") }));

function Probe() {
  const loc = useLocation();
  return <output data-testid="url">{loc.pathname + loc.search}</output>;
}

function renderAt(entry: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <Routes><Route path="/kb-admin" element={<><KbAdminPage /><Probe /></>} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const url = () => screen.getByTestId("url").textContent;
const selected = (prefix = "kb-tab-") =>
  screen.getAllByRole("tab").find((t) => t.id.startsWith(prefix) && t.getAttribute("aria-selected") === "true")?.id;

const SWITCH_ON: KbChatSwitchState = {
  state: "on", message: "Tạm dừng", contact: "", reason: null, changed_by: null, changed_at: null,
  row_version: 1, seeded: true,
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(useCapability).mockReturnValue({ allowed: true, resolved: true, loading: false });
  vi.mocked(kbWorklistApi.counts).mockResolvedValue({});
  vi.mocked(kbChatSwitchApi.getSwitch).mockResolvedValue(SWITCH_ON);
});

describe("R-48 — 9 tab, đúng thứ tự", () => {
  it("Văn bản · FAQ · Đánh giá · Dashboard AI · Từ điển · Câu chưa trả lời được · Bảng bị giữ · Nhật ký cổng · Cấu hình", () => {
    renderAt("/kb-admin");
    const strip = screen.getByRole("tablist", { name: "Khu vực quản trị" });
    const tabs = Array.from(strip.querySelectorAll('[role="tab"]'));
    expect(tabs.map((t) => t.textContent)).toEqual([
      "Văn bản", "FAQ", "Đánh giá", "Dashboard AI", "Từ điển", "Câu chưa trả lời được",
      "Bảng bị giữ", "Nhật ký cổng", "Cấu hình",
    ]);
    // R-36: slug tiếng Anh; R-48: không còn Cảnh báo / Nguồn đồng bộ / tab cấu hình rời.
    expect(tabs.map((t) => t.id)).toEqual([
      "kb-tab-documents", "kb-tab-faq", "kb-tab-feedback", "kb-tab-ai-dashboard", "kb-tab-dictionary",
      "kb-tab-unanswered", "kb-tab-quarantine", "kb-tab-gate", "kb-tab-config",
    ]);
  });
});

describe("?tab= — tab nằm trên URL", () => {
  it("không có / id lạ ⇒ Văn bản", async () => {
    renderAt("/kb-admin?tab=khong-co");
    await waitFor(() => expect(selected()).toBe("kb-tab-documents"));
  });

  it("bấm tab khác ⇒ URL đổi theo (bỏ tham số của tab cũ)", async () => {
    renderAt("/kb-admin?tab=documents&doc=5");
    fireEvent.click(document.getElementById("kb-tab-faq") as HTMLElement);
    await waitFor(() => expect(url()).toBe("/kb-admin?tab=faq"));
    expect(selected()).toBe("kb-tab-faq");
    expect(screen.getByText("Panel FAQ")).toBeTruthy();
  });
});

describe("slug cũ ⇒ chuyển sang tab mới (liên kết cũ không chết)", () => {
  it.each([
    ["quality", "/kb-admin?tab=ai-dashboard", "kb-tab-ai-dashboard"],
    ["warnings", "/kb-admin?tab=documents", "kb-tab-documents"],
    ["sources", "/kb-admin?tab=documents", "kb-tab-documents"],
    ["lifecycle-config", "/kb-admin?tab=config", "kb-tab-config"],
    ["categories", "/kb-admin?tab=config&section=categories", "kb-tab-config"],
    ["scopes", "/kb-admin?tab=config&section=scopes", "kb-tab-config"],
    ["approval-stages", "/kb-admin?tab=config&section=approval-chain", "kb-tab-config"],
  ])("?tab=%s ⇒ %s", async (old, target, tabId) => {
    renderAt(`/kb-admin?tab=${old}`);
    expect(selected()).toBe(tabId); // ngay lần vẽ đầu, không nháy qua Văn bản
    await waitFor(() => expect(url()).toBe(target));
  });

  it("giữ tham số khác khi chuyển (vd ?doc=)", async () => {
    renderAt("/kb-admin?tab=warnings&doc=7");
    await waitFor(() => expect(url()).toBe("/kb-admin?tab=documents&doc=7"));
    expect(screen.getByText("Panel Văn bản doc=7")).toBeTruthy();
  });
});

describe("Cấu hình — sub-tab trên ?section=", () => {
  it("Kill switch là sub-tab đầu và mở mặc định", () => {
    renderAt("/kb-admin?tab=config");
    const subs = Array.from(screen.getByRole("tablist", { name: "Mục cấu hình" }).querySelectorAll('[role="tab"]'));
    expect(subs.map((t) => t.textContent)).toEqual([
      "⏻ Kill switch", "Danh mục", "Phạm vi", "Chuỗi duyệt", "Mã lý do huỷ", "Ngưỡng cảnh báo AI", "SLA & lịch job",
    ]);
    expect(selected("kb-config-tab-")).toBe("kb-config-tab-kill-switch");
    expect(screen.getByText("Panel Kill switch")).toBeTruthy();
  });

  it("đọc ?section= khi vào; bấm sub-tab khác ⇒ URL đổi, giữ tab=config", async () => {
    renderAt("/kb-admin?tab=config&section=scopes");
    expect(selected("kb-config-tab-")).toBe("kb-config-tab-scopes");
    expect(screen.getByText("Panel Phạm vi")).toBeTruthy();
    fireEvent.click(document.getElementById("kb-config-tab-approval-chain") as HTMLElement);
    await waitFor(() => expect(url()).toBe("/kb-admin?tab=config&section=approval-chain"));
    expect(screen.getByText("Panel Chuỗi duyệt")).toBeTruthy();
  });
});

describe("R-41 — dải đỏ kill switch trên mọi tab", () => {
  const OFF: KbChatSwitchState = {
    ...SWITCH_ON, state: "off", reason: "Sự cố", changed_by: "admin", changed_at: "2026-10-28T02:00:00Z",
  };

  it("đang bật ⇒ không có dải", async () => {
    renderAt("/kb-admin?tab=faq");
    await waitFor(() => expect(kbChatSwitchApi.getSwitch).toHaveBeenCalled());
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("đang tắt ⇒ dải hiện ở tab bất kỳ; nút mở Cấu hình → Kill switch", async () => {
    vi.mocked(kbChatSwitchApi.getSwitch).mockResolvedValue(OFF);
    renderAt("/kb-admin?tab=faq");
    expect(await screen.findByRole("alert")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Mở Kill switch để bật lại" }));
    await waitFor(() => expect(url()).toBe("/kb-admin?tab=config&section=kill-switch"));
    expect(selected()).toBe("kb-tab-config");
    expect(screen.getByText("Panel Kill switch")).toBeTruthy();
  });

  it("không có kb.admin ⇒ không đọc công tắc (dải tắt)", async () => {
    vi.mocked(useCapability).mockReturnValue({ allowed: false, resolved: true, loading: false });
    renderAt("/kb-admin?tab=faq");
    expect(await screen.findByText(/chưa được cấp quyền quản trị kho văn bản/)).toBeTruthy();
    expect(kbChatSwitchApi.getSwitch).not.toHaveBeenCalled();
  });
});

describe("liên kết sâu giữa các tab", () => {
  it("Dashboard AI → Văn bản (?tab=documents&doc=<id>)", async () => {
    renderAt("/kb-admin?tab=ai-dashboard");
    fireEvent.click(await screen.findByRole("link", { name: "Văn bản AI kém" }));
    await waitFor(() => expect(url()).toBe("/kb-admin?tab=documents&doc=9"));
    expect(selected()).toBe("kb-tab-documents");
    expect(screen.getByText("Panel Văn bản doc=9")).toBeTruthy();
  });

  it("Văn bản “Xem Bảng bị giữ” → Bảng bị giữ lọc theo văn bản (?document_id=)", async () => {
    renderAt("/kb-admin?tab=documents");
    fireEvent.click(screen.getByRole("link", { name: "Xem Bảng bị giữ" }));
    await waitFor(() => expect(url()).toBe("/kb-admin?tab=quarantine&document_id=5"));
    expect(selected()).toBe("kb-tab-quarantine");
    expect(screen.getByText("Panel Bảng bị giữ document_id=5")).toBeTruthy();
  });
});

describe("#1730 — số đếm trên tab đang chọn đủ tương phản", () => {
  it("tab Văn bản đang chọn: viên trắng + mực on-ai-action; tab khác: cặp warn", async () => {
    vi.mocked(kbWorklistApi.counts).mockResolvedValue({ documents: 10, faq: 3 });
    renderAt("/kb-admin");
    const active = await screen.findByLabelText(/10/, { selector: "span" });
    expect(active.textContent).toBe("10");
    expect(active.closest("[role=tab]")?.getAttribute("aria-selected")).toBe("true");
    expect(active.className).toContain("bg-on-ai");
    expect(active.className).toContain("text-on-ai-action");
    expect(active.className).not.toContain("text-status-warn");

    const idle = await screen.findByLabelText(/3/, { selector: "span" });
    expect(idle.closest("[role=tab]")?.getAttribute("aria-selected")).toBe("false");
    expect(idle.className).toContain("bg-status-warn-bg");
    expect(idle.className).toContain("text-status-warn");
  });
});
