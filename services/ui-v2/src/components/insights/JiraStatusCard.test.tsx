import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { JiraStatusCard } from "@/components/insights/JiraStatusCard";
import type { JiraStatusBlock } from "@/lib/insightsTicketsApi";

const BLOCK: JiraStatusBlock = {
  read_at: "2026-12-17T02:40:00Z",
  groups: [{ status: "Done", count: 400 }, { status: "In Progress", count: 200 }, { status: "To Do", count: 50 }],
  unread: 4,
};

describe("JiraStatusCard (R-17)", () => {
  it("vẽ MỘT thanh xếp chồng theo trạng thái Jira: đoạn rộng theo số ticket, có nhãn a11y; số chỉ in ở đoạn đủ rộng", () => {
    render(<JiraStatusCard block={BLOCK} onOpen={vi.fn()} />);
    const bar = screen.getByTestId("jira-bar");
    expect(bar.getAttribute("aria-label")).toBe("Tỉ lệ ticket theo trạng thái Jira");
    expect(screen.getByTestId("jira-seg-Done").style.flexGrow).toBe("400");
    expect(screen.getByTestId("jira-seg-Done").textContent).toBe("400");
    expect(screen.getByTestId("jira-seg-To Do").textContent).toBe("50");
    expect(screen.getByTestId("jira-seg-unread").textContent).toBe("");   // 4/654 < 6%: chỉ rê chuột
    expect(screen.getByTestId("jira-seg-unread").className).toContain("bg-muted");
    expect(screen.getByTestId("jira-seg-Done").getAttribute("aria-label")).toBe("Done · 400 ticket · 61,2%. Mở danh sách nguồn.");
  });

  it("bấm một đoạn của thanh ⇒ mở đúng danh sách như bấm dòng; unread = 0 ⇒ không vẽ đoạn nhưng dòng vẫn còn", () => {
    const onOpen = vi.fn();
    const { rerender } = render(<JiraStatusCard block={BLOCK} onOpen={onOpen} />);
    fireEvent.click(screen.getByTestId("jira-seg-In Progress"));
    fireEvent.click(screen.getByTestId("jira-seg-unread"));
    expect(onOpen.mock.calls.map((c) => c[0])).toEqual([
      { metric: "jira_status", value: "In Progress", period: "current" },
      { metric: "jira_status", value: "__unread__", period: "current" },
    ]);
    rerender(<JiraStatusCard block={{ ...BLOCK, unread: 0 }} onOpen={onOpen} />);
    expect(screen.queryByTestId("jira-seg-unread")).toBeNull();
    expect(screen.getByTestId("jira-unread")).toBeTruthy();
  });

  it("hiện số ticket theo từng trạng thái Jira, dòng 'Không đọc được' và giờ đọc HH:mm", () => {
    render(<JiraStatusCard block={BLOCK} onOpen={vi.fn()} />);
    expect(screen.getByTestId("jira-status-Done").textContent).toBe("Done400");
    expect(screen.getByTestId("jira-status-In Progress").textContent).toBe("In Progress200");
    expect(screen.getByTestId("jira-status-To Do").textContent).toBe("To Do50");
    expect(screen.getByTestId("jira-unread").textContent).toBe("Không đọc được4");
    expect(screen.getByTestId("jira-read-at").textContent).toMatch(/^Đọc lúc \d{2}:\d{2}$/);
  });

  it("bấm một trạng thái ⇒ mở metric jira_status với value là tên trạng thái; 'Không đọc được' ⇒ __unread__", () => {
    const onOpen = vi.fn();
    render(<JiraStatusCard block={BLOCK} onOpen={onOpen} />);
    fireEvent.click(screen.getByTestId("jira-status-In Progress"));
    fireEvent.click(screen.getByTestId("jira-unread"));
    expect(onOpen.mock.calls.map((c) => c[0])).toEqual([
      { metric: "jira_status", value: "In Progress", period: "current" },
      { metric: "jira_status", value: "__unread__", period: "current" },
    ]);
  });

  it("rê chuột hiện tooltip có số và tỉ lệ trên số ticket của kỳ (kể cả ticket không đọc được)", () => {
    render(<JiraStatusCard block={BLOCK} onOpen={vi.fn()} />);
    fireEvent.mouseEnter(screen.getByTestId("jira-status-Done"));
    expect(screen.getByRole("tooltip").textContent).toBe("Done · 400 ticket · 61,2%");
    expect(screen.getByTestId("jira-status-Done").getAttribute("aria-label")).toBe("Done · 400 ticket · 61,2%. Mở danh sách nguồn.");
    fireEvent.mouseLeave(screen.getByTestId("jira-status-Done"));
    fireEvent.mouseEnter(screen.getByTestId("jira-unread"));
    expect(screen.getByRole("tooltip").textContent).toBe("Không đọc được · 4 ticket · 0,6%");
  });

  it("đọc được hết (unread = 0) vẫn có dòng 'Không đọc được 0' bấm được — không giấu", () => {
    const onOpen = vi.fn();
    render(<JiraStatusCard block={{ ...BLOCK, unread: 0 }} onOpen={onOpen} />);
    expect(screen.getByTestId("jira-unread").textContent).toBe("Không đọc được0");
    fireEvent.click(screen.getByTestId("jira-unread"));
    expect(onOpen).toHaveBeenCalledWith({ metric: "jira_status", value: "__unread__", period: "current" });
  });

  it("Jira lỗi hết ⇒ chỉ còn dòng 'Không đọc được' với số thật, không hiện 0 ở trạng thái nào", () => {
    render(<JiraStatusCard block={{ read_at: "2026-12-17T02:40:00Z", groups: [], unread: 654 }} onOpen={vi.fn()} />);
    expect(screen.getByTestId("jira-unread").textContent).toBe("Không đọc được654");
    expect(screen.queryByTestId("jira-status-Done")).toBeNull();
  });

  it("kỳ không có ticket ⇒ nói rõ; null hoặc thiếu ⇒ 'Chưa cấu hình'", () => {
    const { rerender } = render(<JiraStatusCard block={{ read_at: null, groups: [], unread: 0 }} onOpen={vi.fn()} />);
    expect(screen.getByText("Chưa có ticket nào trong kỳ này.")).toBeTruthy();
    expect(screen.queryByTestId("jira-bar")).toBeNull();
    expect(screen.queryByTestId("jira-read-at")).toBeNull();
    rerender(<JiraStatusCard block={null} onOpen={vi.fn()} />);
    expect(screen.getByText("Chưa cấu hình")).toBeTruthy();
    rerender(<JiraStatusCard block={undefined} onOpen={vi.fn()} />);
    expect(screen.getByText("Chưa cấu hình")).toBeTruthy();
  });
});
