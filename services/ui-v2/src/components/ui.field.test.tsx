import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Field, TextInput, fieldErrorProps } from "@/components/ui";

describe("Field.error (R-1)", () => {
  it("không có error ⇒ DOM như cũ: nhãn, ô, gợi ý, không có câu lỗi", () => {
    const { container } = render(
      <Field label="Mã" id="x" hint="Gợi ý"><TextInput id="x" {...fieldErrorProps("x")} /></Field>,
    );
    expect(container.querySelector("#x-error")).toBeNull();
    const input = screen.getByLabelText("Mã");
    expect(input.getAttribute("aria-invalid")).toBeNull();
    expect(input.getAttribute("aria-describedby")).toBeNull();
    expect(input.className).not.toContain("border-status-err");
    expect(screen.getByText("Gợi ý")).toBeTruthy();
  });

  it("có error ⇒ câu lỗi id=<id>-error dưới gợi ý; ô có aria-invalid + aria-describedby + viền lỗi", () => {
    render(
      <Field label="Mã" id="x" hint="Gợi ý" error="Nhập mã.">
        <TextInput id="x" {...fieldErrorProps("x", "Nhập mã.")} />
      </Field>,
    );
    const msg = screen.getByText("Nhập mã.");
    expect(msg.id).toBe("x-error");
    expect(msg.className).toContain("text-status-err");
    // Gợi ý vẫn còn và đứng trước câu lỗi.
    const hint = screen.getByText("Gợi ý");
    expect(hint.compareDocumentPosition(msg) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const input = screen.getByLabelText("Mã");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(input.getAttribute("aria-describedby")).toBe("x-error");
    expect(input.className).toContain("border-status-err");
    expect(input.className).not.toContain("border-line-field");
  });
});
