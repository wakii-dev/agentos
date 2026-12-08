import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocumentMetaForm } from "@/components/kb/DocumentMetaForm";
import { kbApi } from "@/lib/kbApi";
import { kbAudienceApi } from "@/lib/kbAudienceApi";
import { ApiError } from "@/lib/http";
import type { KbAudienceEntry, KbDocument } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", () => ({ kbApi: { patchDocument: vi.fn() } }));
vi.mock("@/lib/kbAudienceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbAudienceApi")>();
  return { ...actual, kbAudienceApi: { audienceOptions: vi.fn() } };
});

function makeDoc(audience: KbAudienceEntry[]): KbDocument {
  return { id: 5, category_id: null, allow_download: false, external_url: null, audience } as unknown as KbDocument;
}

function renderForm(audience: KbAudienceEntry[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(
    <QueryClientProvider client={client}>
      <DocumentMetaForm doc={makeDoc(audience)} categories={[]} />
    </QueryClientProvider>,
  );
  return { invalidate };
}

const save = () => fireEvent.click(screen.getByRole("button", { name: "Lưu thay đổi" }));

describe("DocumentMetaForm — Quyền xem (#2737 R-8)", () => {
  beforeEach(() => {
    vi.mocked(kbApi.patchDocument).mockReset();
    vi.mocked(kbApi.patchDocument).mockResolvedValue({} as never);
    vi.mocked(kbAudienceApi.audienceOptions).mockReset();
    vi.mocked(kbAudienceApi.audienceOptions).mockResolvedValue({
      groups: [{ value: "/kb/hr/lead", label: "/kb/hr/lead" }], roles: [],
    });
  });

  it("không đổi Quyền xem ⇒ body PATCH không có khoá audience", async () => {
    renderForm([{ kind: "all" }]);
    save();
    await waitFor(() => expect(kbApi.patchDocument).toHaveBeenCalledTimes(1));
    const body = vi.mocked(kbApi.patchDocument).mock.calls[0][1];
    expect(body).not.toHaveProperty("audience");
  });

  it("đổi Quyền xem ⇒ body PATCH có audience, và làm tươi cảnh báo", async () => {
    const { invalidate } = renderForm([{ kind: "all" }]);
    fireEvent.click(screen.getByLabelText("Giới hạn theo nhóm / vai trò"));
    await screen.findByRole("option", { name: "/kb/hr/lead" });
    fireEvent.change(screen.getByLabelText("Tên nhóm / vai trò 1"), { target: { value: "/kb/hr/lead" } });
    save();
    await waitFor(() => expect(kbApi.patchDocument).toHaveBeenCalledTimes(1));
    expect(vi.mocked(kbApi.patchDocument).mock.calls[0][0]).toBe(5);
    expect(vi.mocked(kbApi.patchDocument).mock.calls[0][1]).toMatchObject({
      audience: [{ kind: "group", value: "/kb/hr/lead" }],
    });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["kb", "warnings"] }));
  });

  it("dòng giới hạn chưa chọn gì ⇒ chặn gửi và báo lỗi dưới khối Quyền xem", async () => {
    renderForm([{ kind: "all" }]);
    fireEvent.click(screen.getByLabelText("Giới hạn theo nhóm / vai trò"));
    await screen.findByRole("option", { name: "/kb/hr/lead" });
    save();
    expect(await screen.findByText(/Quyền xem còn dòng chưa chọn/)).toBeTruthy();
    expect(kbApi.patchDocument).not.toHaveBeenCalled();
  });

  it("422 fields.audience hiện dưới khối Quyền xem", async () => {
    vi.mocked(kbApi.patchDocument).mockRejectedValue(
      new ApiError(422, "Unprocessable", JSON.stringify({
        detail: { error: "VALIDATION_ERROR", fields: { audience: "Nhóm «x» không có trong danh bạ" } },
      })),
    );
    renderForm([{ kind: "group", value: "/kb/hr/lead" }]);
    save();
    const msg = await screen.findByText("Nhóm «x» không có trong danh bạ");
    const block = screen.getByRole("group", { name: "Quyền xem" });
    expect(block.compareDocumentPosition(msg) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByText("Không lưu được thay đổi — vui lòng thử lại.")).toBeNull();
  });

  it("lỗi khác vẫn hiện ErrorNote chung", async () => {
    vi.mocked(kbApi.patchDocument).mockRejectedValue(new ApiError(500, "Server Error", ""));
    renderForm([{ kind: "all" }]);
    save();
    expect(await screen.findByText("Không lưu được thay đổi — vui lòng thử lại.")).toBeTruthy();
  });
});

describe("DocumentMetaForm — quyền xem rỗng (#2751)", () => {
  beforeEach(() => {
    vi.mocked(kbApi.patchDocument).mockReset();
    vi.mocked(kbApi.patchDocument).mockResolvedValue({} as never);
    vi.mocked(kbAudienceApi.audienceOptions).mockReset();
    vi.mocked(kbAudienceApi.audienceOptions).mockResolvedValue({ groups: [], roles: [] });
  });

  it("văn bản audience [] hiện Chưa ai được xem, không hiện là Tất cả trong tenant", () => {
    renderForm([]);
    expect(screen.getByRole("alert").textContent).toMatch(/Chưa ai được xem/);
    expect(screen.getByLabelText(/^Tất cả trong tenant/)).toHaveProperty("checked", false);
  });

  it("audience [] ⇒ chặn lưu tới khi người dùng chọn quyền xem", async () => {
    renderForm([]);
    save();
    expect(await screen.findByText(/Chọn quyền xem: “Tất cả trong tenant”/)).toBeTruthy();
    expect(kbApi.patchDocument).not.toHaveBeenCalled();
  });

  it("audience [] ⇒ chọn Tất cả rồi lưu ⇒ PATCH gửi audience [{kind:all}]", async () => {
    renderForm([]);
    fireEvent.click(screen.getByLabelText(/^Tất cả trong tenant/));
    save();
    await waitFor(() => expect(kbApi.patchDocument).toHaveBeenCalledTimes(1));
    expect(vi.mocked(kbApi.patchDocument).mock.calls[0][1]).toMatchObject({ audience: [{ kind: "all" }] });
  });

  it("xoá dòng giới hạn cuối cùng ⇒ không lưu ngầm [] mà báo phải chọn", async () => {
    vi.mocked(kbAudienceApi.audienceOptions).mockResolvedValue({
      groups: [{ value: "/kb/hr/lead", label: "/kb/hr/lead" }], roles: [],
    });
    renderForm([{ kind: "group", value: "/kb/hr/lead" }]);
    fireEvent.click(screen.getByRole("button", { name: "Xóa dòng quyền xem 1" }));
    expect(screen.getByRole("alert").textContent).toMatch(/Chưa ai được xem/);
    save();
    expect(await screen.findByText(/Chọn quyền xem: “Tất cả trong tenant”/)).toBeTruthy();
    expect(kbApi.patchDocument).not.toHaveBeenCalled();
  });
});
