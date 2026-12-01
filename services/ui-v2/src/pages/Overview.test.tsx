/** Test trang Giới thiệu chung (/overview): tiêu đề khu vực chính có dấu hai chấm, chữ khác giữ nguyên. */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { setLocale } from "@/lib/i18n";
import { OverviewPage } from "@/pages/Overview";

beforeEach(async () => {
  await setLocale("vi");
});

afterEach(async () => {
  await setLocale("vi");
});

function renderPage() {
  render(
    <MemoryRouter>
      <OverviewPage />
    </MemoryRouter>,
  );
}

describe("OverviewPage (vi)", () => {
  it("tiêu đề khung khu vực chính là “Bốn khu vực chính:”", () => {
    renderPage();
    const heading = screen.getByRole("heading", { level: 2, name: "Bốn khu vực chính:" });
    expect(heading.id).toBe("guide-heading");
    expect(screen.queryByText("Bốn khu vực chính")).toBeNull();
  });

  it("các chữ khác của trang giữ nguyên", () => {
    renderPage();
    expect(screen.getByText("Bắt đầu trong vài phút")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Việc bạn làm mỗi ngày,để AI làm cùng.");
    expect(screen.getByRole("heading", { level: 2, name: "Bạn muốn làm gì hôm nay?" })).toBeTruthy();
    expect(screen.getByText("Chọn tình huống gần nhất để đi thẳng tới đúng nơi.")).toBeTruthy();
    expect(screen.getByText("Hiểu nhanh công dụng; mở hướng dẫn khi bạn cần.")).toBeTruthy();
    expect(screen.getByText("Từ công việc thủ công đến tự động")).toBeTruthy();
  });
});
