/**
 * The cowork-sheet-row-enrich cards as a person sees them (spec §Design
 * "Registry thẻ"): ExcelPreview, TaskPlan, PermissionRequest, ErrorRecovery,
 * TaskResult (diff + summary + "Tải bản đã cập nhật"), TaskProgress (x/N).
 *
 * The host door is mocked at its module (`ipcSiteGrant`, `artifactDownloadUrl`)
 * — what is asserted is what THIS side sends and draws.
 */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  ChatCard,
  ErrorRecoveryCard,
  PermissionRequestCard,
  RunResultCard,
  SheetPreviewCard,
  WorkPlanCard,
} from "../cards";
import type { MapView } from "../runLive";
import { SAMPLES } from "../test/samples";
import { CardView } from "./CardView";
import { MapProgressLine } from "./RunLivePanel";
import { RunResultView } from "./RunResultView";
import type { CoworkChat } from "./useCoworkChat";
import { openItems, planConfirm } from "./WorkPlanView";

type Decided = { requestId: string; origin: string; granted: boolean };

const host = vi.hoisted(() => ({
  listeners: new Set<(e: { requestId: string; origin: string; granted: boolean }) => void>(),
  review: vi.fn((_args: { requestId: string; origin: string }) => Promise.resolve()),
  download: vi.fn((_id: number) => Promise.resolve()),
}));

vi.mock("../ipcSiteGrant", () => ({
  siteGrantReview: host.review,
  onSiteGrantDecided: (cb: (e: Decided) => void) => {
    host.listeners.add(cb);
    return Promise.resolve(() => host.listeners.delete(cb));
  },
}));

vi.mock("../ipc", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../ipc")>()),
  artifactDownloadUrl: host.download,
}));

const win = window as unknown as Record<string, unknown>;

beforeEach(() => {
  win.isTauri = true;
});

afterEach(() => {
  cleanup();
  delete win.isTauri;
  host.listeners.clear();
  vi.clearAllMocks();
});

function fakeChat(): CoworkChat {
  return {
    turns: [], runs: {}, runOrigin: {}, late: {}, decisions: {}, settleRun: vi.fn(), busy: false, conversationId: () => "conv_test",
    ask: vi.fn(), attach: vi.fn(), pickChip: vi.fn(), submitForm: vi.fn(), confirm: vi.fn(),
    resumeRun: vi.fn(), openLink: vi.fn(), reset: vi.fn(),
    activeConversation: "conv_000000000000", hasOlder: false, oldestSeq: null, restore: vi.fn(), prependOlder: vi.fn(),
  };
}

const show = (card: ChatCard, chat = fakeChat(), onOpenRun?: (id: string) => void) => {
  render(<CardView card={card} chat={chat} onReview={vi.fn()} onOpenRun={onOpenRun} />);
  return chat;
};

async function decide(event: Decided) {
  await act(async () => {
    for (const cb of [...host.listeners]) cb(event);
  });
}

const PLAN = SAMPLES.work_plan as WorkPlanCard;
const FB = "https://www.facebook.com";

describe("SheetPreviewView (sheet_preview)", () => {
  it("says file, sheet, row count and marks the link column in a header-scoped table", () => {
    show(SAMPLES.sheet_preview);
    const card = screen.getByTestId("card-sheet_preview");
    expect(card.textContent).toContain("List - Social post.xlsx");
    expect(screen.getByTestId("sheet-preview-rows").textContent).toContain("3 dòng");
    expect(screen.getByTestId("sheet-preview-link-column").textContent).toContain("Link");
    const table = within(card).getByRole("table");
    const headers = within(table).getAllByRole("columnheader");
    expect(headers).toHaveLength(4);
    const link = headers.find((h) => h.getAttribute("data-link-column") === "true");
    expect(link?.textContent).toContain("Đường link");
    expect(within(table).getAllByRole("row")).toHaveLength(3); // header + 2 sample rows
    expect(card.textContent).toContain("… và 1 dòng nữa.");
  });

  it("draws no link line and no highlighted column when the sheet has no link column", () => {
    show({ ...(SAMPLES.sheet_preview as SheetPreviewCard), link_column: null });
    expect(screen.queryByTestId("sheet-preview-link-column")).toBeNull();
    expect(screen.getByRole("table").querySelector("[data-link-column]")).toBeNull();
  });
});

describe("WorkPlanView (work_plan)", () => {
  it("draws one line per step with its plain-word label and the site", () => {
    show(PLAN);
    const steps = within(screen.getByRole("list", { name: "Các bước" })).getAllByRole("listitem");
    expect(steps).toHaveLength(4);
    expect(steps.map((s) => s.getAttribute("data-badge"))).toEqual(["self", "permission", "self", "self"]);
    expect(steps[0]!.textContent).toContain("Em tự làm");
    expect(steps[1]!.textContent).toContain("Cần anh chị cho phép");
    expect(screen.getByTestId("work-plan-origin-read_pages").textContent).toContain("www.facebook.com");
    expect(screen.getByTestId("work-plan-file").textContent).toContain("3 dòng");
  });

  it("keeps 'Chạy' disabled while readiness is missing, and says what is missing", () => {
    const chat = show(PLAN);
    expect(screen.getByTestId("work-plan-readiness").textContent).toContain("Còn 1 việc trước khi chạy: cho phép đọc");
    const run = screen.getByTestId("work-plan-run");
    expect(run).toHaveProperty("disabled", true);
    fireEvent.click(run);
    expect(chat.confirm).not.toHaveBeenCalled();
  });

  it("ticks the missing site when the host reports it granted, then 'Chạy' sends the confirm turn", async () => {
    const chat = show(PLAN);
    await decide({ requestId: "prq_x", origin: FB, granted: true });
    expect(screen.getByTestId("card-work_plan").getAttribute("data-ready")).toBe("true");
    expect(screen.getByTestId("work-plan-origin-read_pages").textContent).toContain("đã cho phép");
    fireEvent.click(screen.getByTestId("work-plan-run"));
    expect(chat.confirm).toHaveBeenCalledTimes(1);
    const [sent, decision] = vi.mocked(chat.confirm).mock.calls[0]!;
    expect(decision).toBe("approve");
    expect(sent).toMatchObject({ card: "confirm", turn_id: "turn_plan01", plan_hash: "sha256:plan01" });
  });

  it("a plan that was started says so instead of offering 'Chạy' again (#3300)", () => {
    const ready: WorkPlanCard = { ...PLAN, readiness: { ok: true, missing: [] } };
    show(ready, { ...fakeChat(), decisions: { [PLAN.plan_id]: "approve" } });
    expect(screen.queryByTestId("work-plan-run")).toBeNull();
    expect(screen.getByTestId("confirm-answered").textContent).toBe("Đã xác nhận");
  });

  it("a refused grant, or a grant for another site, does not open 'Chạy'", async () => {
    show(PLAN);
    await decide({ requestId: "prq_x", origin: FB, granted: false });
    await decide({ requestId: "prq_y", origin: "https://other.example", granted: true });
    expect(screen.getByTestId("work-plan-run")).toHaveProperty("disabled", true);
  });

  it("ready from the server ⇒ 'Chạy' enabled; no plan_hash ⇒ disabled with a plain note", () => {
    const ready: WorkPlanCard = { ...PLAN, readiness: { ok: true, missing: [] } };
    const chat = show(ready);
    fireEvent.click(screen.getByTestId("work-plan-run"));
    expect(chat.confirm).toHaveBeenCalledTimes(1);
    cleanup();
    const { plan_hash: _drop, ...noHash } = ready;
    show(noHash as WorkPlanCard);
    expect(screen.getByTestId("work-plan-run")).toHaveProperty("disabled", true);
  });

  it("not ok with nothing listed stays NOT ready (fail-closed)", () => {
    const odd: WorkPlanCard = { ...PLAN, readiness: { ok: false, missing: [] } };
    show(odd);
    expect(screen.getByTestId("work-plan-run")).toHaveProperty("disabled", true);
  });

  it("planConfirm / openItems are pure", () => {
    expect(planConfirm(PLAN)?.turn_id).toBe(PLAN.plan_id);
    expect(openItems(PLAN, new Set())).toHaveLength(1);
    expect(openItems(PLAN, new Set([FB]))).toHaveLength(0);
  });
});

describe("PermissionRequestView (permission_request)", () => {
  const card = SAMPLES.permission_request as PermissionRequestCard;

  it("says what and what not, and 'Xem và cho phép' asks the host window", () => {
    show(card);
    const node = screen.getByRole("region", { name: /Cho phép Cowork mở www.facebook.com/ });
    expect(node.textContent).toContain("Cho phép Cowork đọc www.facebook.com trên Chrome của anh chị?");
    expect(node.textContent).toContain("Em chỉ đọc, không bấm thích, bình luận hay đăng gì.");
    fireEvent.click(screen.getByRole("button", { name: "Xem và cho phép" }));
    expect(host.review).toHaveBeenCalledWith({ requestId: "prq_01", origin: FB });
  });

  it("shows 'Đã cho phép' after the host's event, 'chưa cho phép' after a refusal", async () => {
    show(card);
    await decide({ requestId: "prq_01", origin: FB, granted: false });
    expect(screen.getByTestId("permission-denied")).toBeTruthy();
    await decide({ requestId: "prq_01", origin: FB, granted: true });
    expect(screen.getByTestId("permission-granted").textContent).toContain("Đã cho phép");
    expect(screen.queryByRole("button", { name: "Xem và cho phép" })).toBeNull();
  });

  it("a host error opening the window is said, not swallowed", async () => {
    host.review.mockImplementationOnce(() => Promise.reject(new Error("no window")));
    show(card);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Xem và cho phép" }));
    });
    expect(screen.getByRole("alert").textContent).toContain("no window");
  });

  it("outside the desktop host the button is disabled with a note", () => {
    delete win.isTauri;
    show(card);
    expect(screen.getByRole("button", { name: "Xem và cho phép" })).toHaveProperty("disabled", true);
  });

  it("a write scope never offers the read-grant window (Q2 is asked per run)", () => {
    show({ ...card, level: "Q2", scope: "write" });
    expect(screen.queryByRole("button", { name: "Xem và cho phép" })).toBeNull();
  });
});

describe("ErrorRecoveryView (error_recovery)", () => {
  const card = SAMPLES.error_recovery as ErrorRecoveryCard;

  it("retry / reteach go back as chip turns carrying the action id", () => {
    const chat = show(card);
    expect(screen.getByRole("region", { name: card.title }).textContent).toContain("1 dòng chưa làm được");
    fireEvent.click(screen.getByTestId("recovery-retry_failed"));
    fireEvent.click(screen.getByTestId("recovery-reteach"));
    expect(chat.pickChip).toHaveBeenNthCalledWith(1, "retry", "Thử lại các dòng lỗi");
    expect(chat.pickChip).toHaveBeenNthCalledWith(2, "reteach", "Dạy lại bước này");
  });

  it("open_login opens the live run view when one is wired, else is disabled with a note", () => {
    const onOpenRun = vi.fn();
    show(card, fakeChat(), onOpenRun);
    fireEvent.click(screen.getByTestId("recovery-open_login"));
    expect(onOpenRun).toHaveBeenCalledWith("run_5d0e7a21");
    cleanup();
    show(card);
    expect(screen.getByTestId("recovery-open_login")).toHaveProperty("disabled", true);
    expect(screen.getByTestId("error-recovery-login-note")).toBeTruthy();
  });

  it("dismiss hides the card", () => {
    show(card);
    fireEvent.click(screen.getByTestId("recovery-dismiss"));
    expect(screen.queryByTestId("card-error_recovery")).toBeNull();
  });
});

describe("RunResultView — TaskResult (diff + summary)", () => {
  const base = SAMPLES.run_result as RunResultCard;
  const withDiff: RunResultCard = {
    ...base,
    summary: { ok: 2, partial: 0, failed: 1, total: 3 },
    diff: [
      { row_key: "r2", label: "Bài 1", field: "Lượt reaction", old: 120, new: 135, approx: false, note: "✅" },
      { row_key: "r3", label: "Bài 2", field: "Lượt reaction", old: "1,2K", new: 1300, approx: true, note: "⚠ số làm tròn" },
      { row_key: "r4", label: "Bài 3", field: "Lượt comment", old: 9, new: null, approx: false, note: "❌ trang yêu cầu đăng nhập" },
    ],
  };

  it("says how many rows changed and draws cũ → mới, '~' for approx, 'giữ nguyên' for unchanged", () => {
    render(<RunResultView card={withDiff} onDownload={vi.fn()} />);
    expect(screen.getByTestId("run-result-summary").textContent).toBe(
      "2/3 dòng đã cập nhật · 1 dòng không đọc được (xem lý do bên dưới)",
    );
    const rows = within(screen.getByTestId("run-result-diff")).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(3);
    expect(rows[0]!.textContent).toContain("120 → 135");
    expect(rows[1]!.textContent).toContain("~1.300");
    expect(rows[2]!.textContent).toContain("(giữ nguyên)");
    expect(screen.getByTestId("run-result-download").textContent).toBe("Tải bản đã cập nhật · ket-qua.xlsx");
  });

  it("a text new value (H11 §7) is drawn verbatim — no '~', no number format — cut by CSS, full in title", () => {
    const title = "Video dài: một tiêu đề rất dài 1300 lượt xem #xuhuong ".repeat(4).trim();
    const card: RunResultCard = {
      ...base,
      diff: [
        // approx: true on a text row must still not add '~' (text is never approximate).
        { row_key: "r2", label: "Video 1", field: "Tiêu đề", old: "cũ", new: title, approx: true, note: "✅" },
        { row_key: "r3", label: "Video 2", field: "Lượt xem", old: "1,2K", new: 1300, approx: true, note: "⚠" },
      ],
    };
    render(<RunResultView card={card} onDownload={vi.fn()} />);
    const rows = within(screen.getByTestId("run-result-diff")).getAllByRole("row").slice(1);
    const text = within(rows[0]!).getByTestId("run-result-diff-text");
    expect(text.textContent).toBe(title);
    expect(text.getAttribute("title")).toBe(title);
    expect(text.className).toContain("truncate");
    expect(rows[0]!.textContent).toContain(`cũ → ${title}`);
    expect(rows[0]!.textContent).not.toContain("~");
    expect(rows[1]!.textContent).toContain("~1.300");
    expect(within(rows[1]!).queryByTestId("run-result-diff-text")).toBeNull();
  });

  it("a long OLD text (an earlier title) is cut by CSS too, full in title — kept or replaced", () => {
    const before = "Tiêu đề cũ rất dài của video trước đây #xuhuong ".repeat(5).trim();
    const card: RunResultCard = {
      ...base,
      diff: [
        { row_key: "r2", label: "Tiêu đề", field: "title", old: before, new: "Mới", approx: false, note: "✅" },
        { row_key: "r3", label: "Tiêu đề", field: "title", old: before, new: null, approx: false, note: "⚠" },
        { row_key: "r4", label: "Lượt xem", field: "views", old: 12, new: 13, approx: false, note: "✅" },
      ],
    };
    render(<RunResultView card={card} onDownload={vi.fn()} />);
    const rows = within(screen.getByTestId("run-result-diff")).getAllByRole("row").slice(1);
    for (const row of rows.slice(0, 2)) {
      const old = within(row).getByTestId("run-result-diff-old-text");
      expect(old.textContent).toBe(before);
      expect(old.getAttribute("title")).toBe(before);
      expect(old.className).toContain("truncate");
    }
    expect(rows[1]!.textContent).toContain(`${before} (giữ nguyên)`);
    expect(within(rows[2]!).queryByTestId("run-result-diff-old-text")).toBeNull();
    expect(rows[2]!.textContent).toContain("12 → 13");
  });

  it("a long diff shows the first rows and a 'Xem tất cả' toggle", () => {
    const many = Array.from({ length: 8 }, (_, i) => ({
      row_key: `r${i + 2}`, label: `Dòng ${i + 1}`, field: "Số", old: i, new: i + 1, approx: false, note: "",
    }));
    render(<RunResultView card={{ ...base, diff: many }} />);
    const diff = screen.getByTestId("run-result-diff");
    expect(within(diff).getAllByRole("row")).toHaveLength(6);
    fireEvent.click(screen.getByTestId("run-result-diff-toggle"));
    expect(within(diff).getAllByRole("row")).toHaveLength(9);
  });

  it("in the chat, the artifact download goes through the host's artifact_download_url", () => {
    show(withDiff);
    fireEvent.click(screen.getByTestId("run-result-download"));
    expect(host.download).toHaveBeenCalledWith(41);
  });
});

describe("MapProgressLine — TaskProgress", () => {
  const t0 = Date.parse("2026-10-25T08:00:00Z");
  it("says the row being worked on, x/N, and a rough remaining time", () => {
    const map: MapView = {
      total: 200,
      items: { 0: { status: "ok", rowLabel: null }, 1: { status: "failed", rowLabel: null }, 2: { status: "running", rowLabel: null } },
      firstAt: t0,
      lastAt: t0 + 2 * 60_000,
    };
    render(<MapProgressLine map={map} />);
    const line = screen.getByRole("status");
    expect(line.textContent).toBe("Đang xử lý dòng 3/200 · còn khoảng 3 giờ 18 phút · 1 dòng chưa làm được");
    expect(screen.getByRole("progressbar", { name: "Tiến độ các dòng" }).getAttribute("aria-valuenow")).toBe("2");
  });

  it("all rows finished ⇒ 'Đã xong N/N dòng'", () => {
    render(<MapProgressLine map={{ total: 2, items: { 0: { status: "ok", rowLabel: null }, 1: { status: "ok", rowLabel: null } } }} />);
    expect(screen.getByRole("status").textContent).toBe("Đã xong 2/2 dòng");
  });
});
