// #3245: video «Oshin số là gì» — một nguồn URL, một hộp phát cho thẻ Tổng quan và khối ở Kể việc.
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { OSHIN_INTRO_VIDEO_URL, VideoTeaser } from "@/components/workIntake/VideoTeaser";
import { WorkIntakeOverview } from "@/components/workIntake/WorkIntakeOverview";

const video = () => document.querySelector("video");

describe("#3245 video Oshin số là gì", () => {
  it("Tổng quan: chưa bấm ⇒ không tải video; bấm «Phát video» ⇒ hộp phát đúng URL; Đóng ⇒ gỡ video", () => {
    render(<MemoryRouter><WorkIntakeOverview /></MemoryRouter>);
    expect(video()).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Phát video" }));
    const dlg = screen.getByRole("dialog", { name: "Oshin số là gì" });
    expect(dlg).toBeTruthy();
    expect(video()?.getAttribute("src")).toBe(OSHIN_INTRO_VIDEO_URL);
    expect(video()?.hasAttribute("controls")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Đóng" }));
    expect(video()).toBeNull();
  });

  it("Kể việc: khối video là nút, bấm ⇒ cùng hộp phát, cùng URL", () => {
    render(<VideoTeaser />);
    fireEvent.click(screen.getByRole("button", { name: /Oshin số là gì và hợp với việc nào\?/ }));
    expect(screen.getByRole("dialog", { name: "Oshin số là gì" })).toBeTruthy();
    expect(video()?.getAttribute("src")).toBe(OSHIN_INTRO_VIDEO_URL);
  });
});
