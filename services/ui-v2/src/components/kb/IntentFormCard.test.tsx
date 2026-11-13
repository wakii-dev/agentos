/**
 * Thẻ form trong chat Portal (spec access-request-chat-self-service R-1/R-2). Mẫu thẻ
 * dùng chung với pytest: `lib/__fixtures__/kb-form-card.json` (hình do `chat_cards`
 * dựng) — đổi hợp đồng ở server mà quên FE thì test này đỏ.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import fixture from "@/lib/__fixtures__/kb-form-card.json";
import { IntentFormCard } from "@/components/kb/IntentFormCard";
import { DERIVED_NOTE, formSubmission, initialFormValues } from "@/components/kb/intentFormModel";
import type { KbFormCard } from "@/lib/kbTypes";

const CARD = fixture as KbFormCard;

function renderCard(card: KbFormCard, onSubmit = vi.fn()) {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <IntentFormCard card={card} onSubmit={onSubmit} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onSubmit;
}

describe("Thẻ form trong chat (R-1)", () => {
  it("mẫu dùng chung khớp hợp đồng thẻ của server", () => {
    expect(Object.keys(CARD).sort()).toEqual(
      ["advanced", "card", "fields", "form_id", "plan_hash", "submit_label", "title", "turn_id"]);
    for (const field of CARD.fields) {
      for (const key of ["name", "type", "label", "required", "value", "source"]) {
        expect(field).toHaveProperty(key);
      }
    }
  });

  it("vẽ đúng các ô server gửi và gửi {of_turn, form_id, values} kèm tiêu đề thẻ", () => {
    const onSubmit = renderCard(CARD);
    expect(screen.getAllByRole("textbox")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText(/^Tên đăng nhập/), { target: { value: "DatNM11" } });
    fireEvent.click(screen.getByRole("button", { name: /Tiếp tục/ }));
    expect(onSubmit).toHaveBeenCalledWith(CARD.title, {
      of_turn: CARD.turn_id, form_id: CARD.form_id, values: { username: "DatNM11" },
    });
    // gửi rồi ⇒ khoá, không gửi hai lần
    fireEvent.click(screen.getByRole("button", { name: /Tiếp tục/ }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("ô bắt buộc: sao đỏ (ẩn với trình đọc màn hình) + chữ '(bắt buộc)' + một dòng chú thích", () => {
    renderCard(CARD);
    const label = document.querySelector('label[for="run-username"]') as HTMLLabelElement;
    const star = label.querySelector('[aria-hidden="true"]') as HTMLElement;
    expect(star.textContent?.trim()).toBe("*");
    expect(star.className).toContain("text-status-err");
    expect(label.querySelector(".sr-only")?.textContent).toBe(" (bắt buộc)");
    expect(screen.getByRole("textbox", { name: /^Tên đăng nhập\s*\(bắt buộc\)$/ })).toBeTruthy();
    expect(document.querySelector("[data-required-legend]")?.textContent).toContain("là ô bắt buộc");
  });

  it("không có ô bắt buộc ⇒ không có dòng chú thích", () => {
    renderCard({ ...CARD, fields: CARD.fields.map((f) => ({ ...f, required: false })) });
    expect(document.querySelector("[data-required-legend]")).toBeNull();
    expect(document.querySelector('label[for="run-username"] [aria-hidden="true"]')).toBeNull();
  });

  it("ô bắt buộc trống ⇒ không gửi, báo ngay dưới ô", () => {
    const onSubmit = renderCard(CARD);
    fireEvent.click(screen.getByRole("button", { name: /Tiếp tục/ }));
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getAllByRole("alert").length).toBeGreaterThan(0);
  });

  it("form hỏi lại: hiện giá trị cũ + `note` lý do; ô suy ra có câu 'em suy ra'", () => {
    const card: KbFormCard = {
      ...CARD,
      fields: [
        { ...CARD.fields[0], value: "dat nm", source: "user",
          note: "«Tên đăng nhập» chưa đúng định dạng — anh chị kiểm tra rồi nhập lại giúp em." },
        { name: "jira_project", type: "text", label: "Project Jira", required: true,
          value: "TADS", source: "derived" },
      ],
    };
    renderCard(card);
    expect((screen.getByLabelText(/^Tên đăng nhập/) as HTMLInputElement).value).toBe("dat nm");
    expect(screen.getByText(/chưa đúng định dạng/)).toBeTruthy();
    expect((screen.getByLabelText(/^Project Jira/) as HTMLInputElement).value).toBe("TADS");
    expect(screen.getByText(DERIVED_NOTE)).toBeTruthy();
  });

  it("đổi kiểu như form chạy: số là số, công tắc là boolean, lựa chọn trong danh sách", () => {
    const card: KbFormCard = {
      ...CARD,
      fields: [
        { name: "days", type: "integer", label: "Số ngày", required: true, value: 2,
          source: "default", min: 1, max: 30 },
        { name: "urgent", type: "boolean", label: "Gấp", required: false, value: true, source: "default" },
        { name: "system", type: "enum", label: "Hệ thống", required: true, value: "jira",
          source: "default", values: ["jira", "confluence"] },
        { name: "note", type: "text", label: "Ghi chú", required: false, value: "", source: "default" },
      ],
    };
    const out = formSubmission(card, initialFormValues(card), {});
    expect(out.errors).toEqual({});
    expect(out.form?.values).toEqual({ days: 2, urgent: true, system: "jira" });
  });

  it("max_length của server được kiểm trước khi gửi", () => {
    const card: KbFormCard = { ...CARD, fields: [{ ...CARD.fields[0], max_length: 4 }] };
    const out = formSubmission(card, { username: "DatNM11" }, {});
    expect(out.form).toBeNull();
    expect(out.errors.username).toMatch(/Dài quá 4/);
  });

  it("ô tệp bắt buộc chưa tải ⇒ lỗi; đã có khoá kho ⇒ gửi khoá", () => {
    const card: KbFormCard = {
      ...CARD,
      fields: [{ name: "statement", type: "file", label: "Sao kê", required: true, value: null, source: "default" }],
    };
    expect(formSubmission(card, {}, {}).errors.statement).toBeTruthy();
    expect(formSubmission(card, {}, { statement: "uploads/u1/sao-ke.xlsx" }).form?.values)
      .toEqual({ statement: "uploads/u1/sao-ke.xlsx" });
  });

  it("bề mặt không gửi được (không có onSubmit) ⇒ không vẽ thẻ", () => {
    const client = new QueryClient();
    const { container } = render(
      <QueryClientProvider client={client}><IntentFormCard card={CARD} /></QueryClientProvider>,
    );
    expect(container.innerHTML).toBe("");
  });
});
