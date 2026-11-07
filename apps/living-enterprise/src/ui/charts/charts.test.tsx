import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";

afterEach(cleanup);
import { BarChart } from "./BarChart";
import { StackedBar } from "./StackedBar";
import { Donut, foldSlices } from "./Donut";
import { LineChart } from "./LineChart";
import { Sparkline } from "./Sparkline";
import { costUsd, series, SERIES_SLOTS, usd as money } from "./messages";
import { setLocale } from "@/i18n";
import messagesSource from "./messages.ts?raw";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const usd = (v: number) => `$${v.toFixed(2)}`;

describe("series palette", () => {
  it("names every variable literally so Tailwind v4 keeps it in the build", () => {
    // Computed on purpose: a literal here would be scanned too and hide a regression in messages.ts.
    for (let n = 1; n <= SERIES_SLOTS; n++) expect(messagesSource).toContain(["--color", "series", String(n)].join("-"));
    expect(messagesSource).not.toMatch(/series-\$\{/);
  });
  it("defines exactly the validated slots in the stylesheet", () => {
    // Read from disk: vitest runs with css: false, which empties CSS modules even through ?raw.
    const stylesSource = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");
    const defined = stylesSource.match(new RegExp(["--color", "series", "\\d+:"].join("-"), "g")) ?? [];
    expect(defined).toHaveLength(SERIES_SLOTS);
  });
  it("returns fixed slots and refuses to invent a hue past the ceiling", () => {
    expect(series(1)).toBe(`var(${["--color", "series", "1"].join("-")})`);
    expect(() => series(SERIES_SLOTS + 1)).toThrow(/outside/);
    expect(() => series(0)).toThrow(/outside/);
  });
});

describe("BarChart", () => {
  it("renders bars with a legend only for ≥ 2 series and a table twin", () => {
    const { rerender } = render(<BarChart title="Cost" categories={["A", "B", "C"]} series={[{ id: "s1", label: "Cost", values: [11, 37, 23] }]} format={usd} />);
    expect(screen.queryByRole("list", { name: /chú giải|legend/i })).toBeNull();
    // selective label: only the max bar (37) carries a direct label; these values sit off the ticks
    const svg = document.querySelector("svg[role=group]") as unknown as HTMLElement;
    expect(within(svg).getAllByText("$37.00")).toHaveLength(1);
    expect(within(svg).queryByText("$11.00")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /xem dạng bảng|table view/i }));
    const table = screen.getByRole("table");
    expect(within(table).getByText("B")).toBeTruthy();
    expect(within(table).getByText("$37.00")).toBeTruthy();
    rerender(<BarChart title="Cost" categories={["A", "B"]} series={[{ id: "s1", label: "LLM", values: [1, 2] }, { id: "s2", label: "Infra", values: [3, 4] }]} format={usd} />);
    fireEvent.click(screen.getByRole("button", { name: /xem dạng biểu đồ|chart view/i }));
    expect(screen.getByRole("list", { name: /chú giải|legend/i })).toBeTruthy();
  });
  it("shows a per-mark tooltip on hover and on keyboard focus", () => {
    render(<BarChart categories={["A", "B"]} series={[{ id: "s1", label: "Cost", values: [10, 30] }]} format={usd} />);
    const hit = screen.getByRole("button", { name: "B: Cost $30.00" });
    fireEvent.pointerMove(hit, { clientX: 50, clientY: 50 });
    expect(screen.getByTestId("chart-tooltip").textContent).toContain("$30.00");
    fireEvent.pointerLeave(hit);
    expect(screen.queryByTestId("chart-tooltip")).toBeNull();
    fireEvent.focus(hit);
    expect(screen.getByTestId("chart-tooltip")).toBeTruthy();
  });
  it("renders the empty state when nothing is positive", () => {
    render(<BarChart title="x" categories={["A"]} series={[{ id: "s1", label: "v", values: [0] }]} format={usd} />);
    expect(screen.getByText(/chưa có dữ liệu|no data/i)).toBeTruthy();
  });
  it("supports vertical orientation and selection", () => {
    let picked = -1;
    render(<BarChart orientation="vertical" categories={["A", "B"]} series={[{ id: "s1", label: "v", values: [1, 2] }]} format={String} onSelect={(i) => { picked = i; }} />);
    fireEvent.click(screen.getByRole("button", { name: "A: v 1" }));
    expect(picked).toBe(0);
  });
});

describe("StackedBar", () => {
  it("lists every segment and the total in the tooltip and table", () => {
    render(<StackedBar title="Salary" categories={["W1"]} series={[{ id: "llm", label: "LLM", values: [2] }, { id: "infra", label: "Infra", values: [3] }]} format={usd} />);
    fireEvent.pointerMove(screen.getByRole("button", { name: "W1: $5.00" }), { clientX: 10, clientY: 10 });
    const tip = screen.getByTestId("chart-tooltip").textContent;
    expect(tip).toContain("$2.00");
    expect(tip).toContain("$5.00");
    fireEvent.click(screen.getByRole("button", { name: /xem dạng bảng|table view/i }));
    expect(within(screen.getByRole("table")).getAllByText("$5.00").length).toBeGreaterThan(0);
  });
});

describe("Donut", () => {
  it("folds the tail into Other and shows the hero number", () => {
    const slices = Array.from({ length: 8 }, (_, i) => ({ id: `s${i}`, label: `S${i}`, value: 8 - i }));
    expect(foldSlices(slices, "Other").map((s) => s.label)).toEqual(["S0", "S1", "S2", "Other"]);
    render(<Donut title="Cost by model" slices={slices} format={usd} hero={{ value: "$36", label: "total" }} />);
    expect(screen.getByText("$36")).toBeTruthy();
    expect(screen.getByRole("list", { name: /chú giải|legend/i }).textContent).toContain("Khác");
    fireEvent.pointerMove(screen.getByRole("button", { name: "S0: $8.00" }), { clientX: 10, clientY: 10 });
    expect(screen.getByTestId("chart-tooltip").textContent).toContain("22.2%");
  });
});

describe("money", () => {
  afterEach(() => setLocale("vi"));
  it("uses the active locale's number format, like every other figure", () => {
    expect(money(75188, 0)).toBe("$75.188");
    expect(money(31.28)).toBe("$31,28");
    expect(money(-5, 0)).toBe("-$5");
    expect(costUsd(0.0357)).toBe("$0,0357");
    setLocale("en");
    expect(money(75188, 0)).toBe("$75,188");
    expect(money(31.28)).toBe("$31.28");
  });
});

describe("axis numbers", () => {
  const texts = (c: HTMLElement) => [...c.querySelectorAll("svg[role=group] text")].map((x) => x.textContent ?? "");
  it("drops them when every bar carries its value, so a figure has one format", () => {
    const { container } = render(<BarChart title="x" labels="all" categories={["A", "B"]} series={[{ id: "s", label: "v", values: [11000, 500] }]} format={(v) => `$${v}`} />);
    expect(texts(container).filter((x) => x.startsWith("$"))).toEqual(["$11000", "$500"]);
  });
  it("otherwise uses the chart's own format, never a compact K beside it", () => {
    const { container } = render(<BarChart title="x" categories={["A", "B"]} series={[{ id: "s", label: "v", values: [11000, 500] }]} format={(v) => `$${v}`} />);
    expect(texts(container).filter((x) => /K$/.test(x))).toEqual([]);
    expect(texts(container).some((x) => x.startsWith("$"))).toBe(true);
  });
  it("a stack follows the same rule", () => {
    const { container } = render(<StackedBar title="x" labels="all" categories={["A"]} series={[{ id: "a", label: "a", values: [3000] }, { id: "b", label: "b", values: [2000] }]} format={(v) => `$${v}`} />);
    expect(texts(container).filter((x) => x.startsWith("$"))).toEqual(["$5000"]);
  });
});

describe("chips", () => {
  it("never wrap: one rule at the primitive's look", () => {
    const css = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf8");
    expect(css).toMatch(/\.inline-flex\.rounded-full \{[^}]*white-space: nowrap/);
  });
});

describe("zero and lone marks", () => {
  it("labels a zero bar, because it paints nothing else", () => {
    const { container } = render(<BarChart title="x" categories={["A", "B"]} series={[{ id: "s", label: "v", values: [5, 0] }]} format={usd} />);
    const svg = container.querySelector("svg[role=group]") as unknown as HTMLElement;
    expect(within(svg).getByText("$0.00")).toBeTruthy();
  });
  it("does not add zero labels when labels are off or series are grouped", () => {
    const off = render(<BarChart title="x" labels="none" categories={["A", "B"]} series={[{ id: "s", label: "v", values: [5, 0] }]} format={usd} />);
    expect(within(off.container.querySelector("svg[role=group]") as unknown as HTMLElement).queryByText("$0.00")).toBeNull();
    off.unmount();
    const grouped = render(<BarChart title="x" categories={["A"]} series={[{ id: "a", label: "a", values: [5] }, { id: "b", label: "b", values: [0] }]} format={usd} />);
    expect(within(grouped.container.querySelector("svg[role=group]") as unknown as HTMLElement).queryByText("$0.00")).toBeNull();
  });
  it("names a lone donut slice in the legend", () => {
    render(<Donut title="x" slices={[{ id: "a", label: "Model A", value: 5 }]} format={String} hero={{ value: "5", label: "t" }} />);
    expect(screen.getByRole("list", { name: /chú giải|legend/i }).textContent).toContain("Model A");
  });
});

describe("Donut arcs", () => {
  const paths = (container: HTMLElement) => Array.from(container.querySelectorAll("path[role=button]")).map((p) => p.getAttribute("d") ?? "");
  it("draws a lone slice (identical arc endpoints would render nothing)", () => {
    const { container } = render(<Donut title="x" slices={[{ id: "a", label: "A", value: 5 }]} format={String} hero={{ value: "5", label: "t" }} />);
    const start = paths(container)[0].match(/^M([\d.-]+),([\d.-]+) A/);
    const end = paths(container)[0].match(/ 1 1 ([\d.-]+),([\d.-]+) L/);
    expect(start).toBeTruthy();
    expect(end).toBeTruthy();
    expect(`${start?.[1]},${start?.[2]}`).not.toBe(`${end?.[1]},${end?.[2]}`);
  });
  it("keeps a sliver visible instead of swallowing it in the gap", () => {
    const { container } = render(<Donut title="x" slices={[{ id: "a", label: "A", value: 998 }, { id: "b", label: "B", value: 2 }]} format={String} hero={{ value: "1", label: "t" }} />);
    const [, sliver] = paths(container);
    const m = sliver.match(/^M([\d.-]+),([\d.-]+) A[\d.,]+ 0 0 1 ([\d.-]+),([\d.-]+) L/);
    expect(m).toBeTruthy();
    const dist = Math.hypot(Number(m?.[1]) - Number(m?.[3]), Number(m?.[2]) - Number(m?.[4]));
    expect(dist).toBeGreaterThan(1.5);
  });
});

describe("LineChart", () => {
  it("renders one axis, a crosshair readout with every series, and a table twin", () => {
    render(<LineChart title="Tokens" xLabels={["d1", "d2", "d3"]} series={[{ id: "in", label: "Input", values: [1, 2, 3] }, { id: "out", label: "Output", values: [3, 2, 1] }]} format={String} />);
    const point = screen.getByLabelText("d2: Input 2, Output 2");
    fireEvent.focus(point);
    const tip = screen.getByTestId("chart-tooltip").textContent;
    expect(tip).toContain("Input");
    expect(tip).toContain("Output");
    fireEvent.click(screen.getByRole("button", { name: /xem dạng bảng|table view/i }));
    expect(within(screen.getByRole("table")).getByText("d3")).toBeTruthy();
  });
});

describe("Sparkline", () => {
  it("renders with an accessible label and its own tooltip", () => {
    render(<Sparkline values={[1, 2, 3]} labels={["a", "b", "c"]} label="Trend" format={String} />);
    const svg = screen.getByRole("img", { name: "Trend: 3" });
    fireEvent.focus(svg);
    expect(screen.getByTestId("chart-tooltip").textContent).toContain("3");
  });
});
