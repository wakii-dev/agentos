import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Linkify } from "@/components/kb/Linkify";

describe("Linkify — R-14 (link bấm được, mở tab mới)", () => {
  it("URL thành <a target=_blank rel=noopener noreferrer>", () => {
    render(<Linkify text="Quy định ở https://qms.example.com/quy-dinh." />);

    const a = screen.getByRole("link", { name: "https://qms.example.com/quy-dinh" });
    expect(a.getAttribute("href")).toBe("https://qms.example.com/quy-dinh");
    expect(a.getAttribute("target")).toBe("_blank");
    // noopener chống tab-nabbing; noreferrer để không rò đường dẫn nội bộ.
    expect(a.getAttribute("rel")).toBe("noopener noreferrer");
  });

  it("javascript: hiện thành CHỮ, không có thẻ link nào", () => {
    render(<Linkify text='Bấm javascript:alert("xss")' />);

    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText(/javascript:alert/)).toBeTruthy();
  });

  it("không render HTML thô: thẻ trong chữ hiện nguyên văn", () => {
    // Nếu ở đâu đó dùng dangerouslySetInnerHTML thì <b> sẽ thành thẻ thật và
    // `getByText` của chuỗi nguyên văn sẽ không tìm thấy.
    const { container } = render(<Linkify text="<b>đậm</b> và <img src=x onerror=alert(1)>" />);

    expect(container.querySelector("b")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toBe("<b>đậm</b> và <img src=x onerror=alert(1)>");
  });

  it("nhiều URL ⇒ nhiều thẻ link, chữ xen giữa giữ nguyên", () => {
    const { container } = render(
      <Linkify text="Xem https://a.vn/1 và https://b.vn/2 nhé" />,
    );

    expect(screen.getAllByRole("link")).toHaveLength(2);
    expect(container.textContent).toBe("Xem https://a.vn/1 và https://b.vn/2 nhé");
  });

  it("chữ rỗng/null ⇒ không render gì", () => {
    const { container } = render(<Linkify text={null} />);
    expect(container.textContent).toBe("");
  });
});
