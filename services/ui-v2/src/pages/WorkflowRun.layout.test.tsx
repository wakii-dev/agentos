/**
 * Bố cục form chạy (spec `hr-bhxh-worker-consolidation` R-9, T-4): định nghĩa khai
 * `form.columns: 2` ⇒ lưới 2 cột từ `md` (ô rộng chiếm cả dòng, thứ tự = thứ tự khai báo);
 * không khai ⇒ form một cột như cũ.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { WorkflowRunPage } from "@/pages/WorkflowRun";
import { api } from "@/lib/api";
import { workflowTemplatesApi } from "@/lib/workflowTemplatesApi";
import type { WorkflowDetail, WorkflowInput, WorkflowRunForm } from "@/lib/types";
import {
  formColumns, isWideInput, runFieldSpanClass, runFormGridClass,
} from "@/pages/workflowRunInputs";

vi.mock("@/lib/api", () => ({ api: { getWorkflow: vi.fn(), uploadRunFile: vi.fn(), runWorkflow: vi.fn() } }));
vi.mock("@/lib/workflowTemplatesApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workflowTemplatesApi")>();
  return { ...actual, workflowTemplatesApi: { list: vi.fn(), upload: vi.fn() } };
});

// Mẫu 12a/12b: hai ô ngày + hai ô tệp mẫu lưu sẵn; thêm một ô JSON (rộng) để kiểm span.
const INPUTS: WorkflowInput[] = [
  { name: "from_date", label: "Từ ngày", type: "date", required: true },
  { name: "to_date", label: "Đến ngày", type: "date", required: true },
  { name: "bhxh_template", label: "File mẫu D02-LT", type: "file", stored: true },
  { name: "bhxh_mapping", label: "File quy đổi BHXH", type: "file", stored: true },
  { name: "payload", label: "Dữ liệu thêm", type: "object" },
];

function workflow(form?: WorkflowRunForm): WorkflowDetail {
  return { id: "wf_1", name: "HR-12a", description: "", domain: "", status: "active", scheduled: false,
    schedule: null, steps: [], inputs: INPUTS, required_sessions: [], pending_recordings: [], updated_at: null,
    ...(form ? { form } : {}) };
}

function renderRun() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter([{ path: "/workflows/:id/run", element: <WorkflowRunPage /> }],
    { initialEntries: ["/workflows/wf_1/run"] });
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>);
}

/** Lưới form + ô lưới (con trực tiếp của lưới) chứa ô có nhãn `label`. */
function gridOf(el: HTMLElement): HTMLElement {
  const grid = el.closest("div.grid");
  if (!(grid instanceof HTMLElement)) throw new Error("no grid");
  return grid;
}
function cellOf(label: string): HTMLElement {
  let node: HTMLElement = screen.getByLabelText(label);
  const grid = gridOf(node);
  while (node.parentElement && node.parentElement !== grid) node = node.parentElement;
  return node;
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(workflowTemplatesApi.list).mockResolvedValue({ workflow_id: "wf_1", inputs: [] });
});

describe("run form layout helpers", () => {
  it("is two columns only when the definition declares columns: 2", () => {
    expect(formColumns({ form: { columns: 2 } })).toBe(2);
    expect(formColumns({ form: { columns: 1 } })).toBe(1);
    expect(formColumns({ form: {} })).toBe(1);
    expect(formColumns({})).toBe(1);
    expect(formColumns({ form: null })).toBe(1);
  });

  it("treats object/json/textarea and multi-file inputs as wide", () => {
    expect(isWideInput({ name: "a", type: "object" })).toBe(true);
    expect(isWideInput({ name: "a", type: "JSON" })).toBe(true);
    expect(isWideInput({ name: "a", type: "textarea" })).toBe(true);
    expect(isWideInput({ name: "a", type: "file[]" })).toBe(true);
    expect(isWideInput({ name: "a", type: "file" })).toBe(false);
    expect(isWideInput({ name: "a", type: "table", source: "upload" })).toBe(false);
    expect(isWideInput({ name: "a", type: "date" })).toBe(false);
    expect(isWideInput({ name: "a" })).toBe(false);
  });

  it("adds md grid/span classes only in two-column mode", () => {
    expect(runFormGridClass(1)).toBe("mt-5 grid gap-4");
    expect(runFormGridClass(2)).toBe("mt-5 grid gap-4 md:grid-cols-2");
    expect(runFieldSpanClass(2, { name: "a", type: "object" })).toBe("md:col-span-2");
    expect(runFieldSpanClass(2, { name: "a", type: "date" })).toBeUndefined();
    expect(runFieldSpanClass(1, { name: "a", type: "object" })).toBeUndefined();
  });
});

describe("run form grid", () => {
  it("lays inputs out in two md columns in declaration order, wide inputs spanning", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow({ columns: 2 }));
    renderRun();
    const from = await screen.findByLabelText("Từ ngày");
    const grid = gridOf(from);
    expect(grid.className).toBe("mt-5 grid gap-4 md:grid-cols-2");
    const cells = ["Từ ngày", "Đến ngày", "File mẫu D02-LT", "File quy đổi BHXH", "Dữ liệu thêm"].map(cellOf);
    expect(Array.from(grid.children)).toEqual(cells); // DOM/keyboard order = declaration order
    expect(cells.slice(0, 4).map((cell) => cell.className.includes("md:col-span-2"))).toEqual([false, false, false, false]);
    expect(cells[4].className).toContain("md:col-span-2");
    expect(grid.className).not.toMatch(/(^|\s)grid-cols-2/); // narrow screens stay one column
  });

  it("keeps the one-column form unchanged when no layout is declared", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow());
    renderRun();
    const grid = gridOf(await screen.findByLabelText("Từ ngày"));
    expect(grid.className).toBe("mt-5 grid gap-4");
    expect(grid.querySelector('[class*="col-span"]')).toBeNull();
    expect(grid.children).toHaveLength(INPUTS.length);
  });

  it("treats columns: 1 like no layout", async () => {
    vi.mocked(api.getWorkflow).mockResolvedValue(workflow({ columns: 1 }));
    renderRun();
    expect(gridOf(await screen.findByLabelText("Từ ngày")).className).toBe("mt-5 grid gap-4");
  });
});
