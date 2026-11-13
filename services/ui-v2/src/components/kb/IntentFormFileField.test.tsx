/**
 * Ô tệp của thẻ form chat — file mẫu (spec run-input-sample-file R-5): ô có `sample` ⇒ nút
 * "Tải file mẫu" kèm tên tệp, tải qua CÙNG route `?role=sample` với form chạy; file mẫu không
 * bao giờ thành giá trị của ô (ô vẫn đòi tải tệp lên).
 */
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { IntentFormFileField } from "@/components/kb/IntentFormFileField";
import { IntentFormCard } from "@/components/kb/IntentFormCard";
import { formSubmission } from "@/components/kb/intentFormModel";
import { call } from "@/lib/http";
import type { KbFormCard, KbFormField } from "@/lib/kbTypes";

vi.mock("@/lib/http", async (orig) => ({ ...(await orig<typeof import("@/lib/http")>()), call: vi.fn() }));

const SAMPLE = { workflow_id: "wf_1", input_name: "contract_list", version: 2, filename: "hr07a-mau-danh-sach-ky.xlsx" };
const FIELD: KbFormField = {
  name: "contract_list", type: "file", label: "Danh sách ký", required: true, value: null, source: "default",
  sample: SAMPLE,
};
const PLAIN: KbFormField = { ...FIELD, sample: undefined };
const LINK = "/workflows/wf_1/stored-templates/contract_list/versions/2/download-url?role=sample";

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}

function renderField(field: KbFormField, onUploaded = vi.fn()) {
  wrap(<IntentFormFileField field={field} uploaded="" error={null} onUploading={() => undefined} onUploaded={onUploaded} />);
  return onUploaded;
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(call).mockResolvedValue({ url: "https://files.test/sample?sig=1", filename: SAMPLE.filename });
});

describe("Ô tệp thẻ form chat — file mẫu (R-5)", () => {
  it("có sample ⇒ nút \"Tải file mẫu\" + tên tệp; bấm ⇒ xin link ở route sample, không điền ô", async () => {
    const tab = { location: { href: "" }, opener: {}, close: vi.fn() } as unknown as Window;
    const open = vi.spyOn(window, "open").mockReturnValue(tab);
    const user = userEvent.setup();
    const onUploaded = renderField(FIELD);
    expect(screen.getByText(SAMPLE.filename)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: `Tải file mẫu ${SAMPLE.filename}` }));
    await waitFor(() => expect(tab.location.href).toBe("https://files.test/sample?sig=1"));
    expect(call).toHaveBeenCalledWith(LINK);
    expect(onUploaded).not.toHaveBeenCalled();
    expect(screen.queryByText(/Đã tải lên|Đã có tệp/)).toBeNull();
    open.mockRestore();
  });

  it("không có sample ⇒ không có nút tải file mẫu", () => {
    renderField(PLAIN);
    expect(screen.queryByRole("button", { name: /Tải file mẫu/ })).toBeNull();
    expect(call).not.toHaveBeenCalled();
  });

  it("thẻ form có ô kèm sample ⇒ nút hiện trong thẻ; ô vẫn bắt buộc tải tệp lên", () => {
    const card: KbFormCard = {
      card: "form", form_id: "workflow:wf_1", turn_id: "t1", plan_hash: "h", title: "Chuẩn bị nhập hợp đồng",
      submit_label: "Gửi", fields: [FIELD], advanced: [],
    };
    wrap(<IntentFormCard card={card} onSubmit={vi.fn()} />);
    expect(screen.getByRole("button", { name: `Tải file mẫu ${SAMPLE.filename}` })).toBeTruthy();
    expect(formSubmission(card, {}, {}).errors.contract_list).toBeTruthy();
    expect(formSubmission(card, {}, { contract_list: "uploads/u1/ds.xlsx" }).form?.values)
      .toEqual({ contract_list: "uploads/u1/ds.xlsx" });
  });
});
