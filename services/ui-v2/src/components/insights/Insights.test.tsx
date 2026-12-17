import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { InsightsPage } from "@/pages/Insights";
import {
  TREND_METRICS, insightsApi, type DiagnosisResult, type Objective, type ObjectivesResult,
  type ValueBreakdown, type ValueSummary, type ValueTrend,
} from "@/lib/insightsApi";
import { insightsTicketsApi, type TicketSummary } from "@/lib/insightsTicketsApi";
import { ApiError } from "@/lib/http";

// `null` = chưa biết quyền (fail-open, như `useCapabilitySet` khi /auth/me chưa trả); mảng = đúng các quyền đó.
const caps = vi.hoisted(() => ({ list: null as string[] | null }));
vi.mock("@/lib/useCapability", () => {
  const can = (p: string) => caps.list === null || caps.list.includes(p);
  return {
    useCapabilitySet: () => ({ can, resolved: caps.list !== null, loading: false }),
    useCapability: (p: string) => ({ allowed: can(p), resolved: caps.list !== null, loading: false }),
  };
});

// Cột "Quy trình" tra tên qua api.listWorkflows (useWorkflowNames) — các test cũ không cần tên.
vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: { ...actual.api, listWorkflows: vi.fn(async () => ({ items: [], page: 1, page_size: 100, total: 0 })) } };
});

vi.mock("@/lib/insightsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsApi")>();
  return {
    ...actual,
    insightsApi: {
      valueSummary: vi.fn(), valueTrend: vi.fn(), valueBreakdown: vi.fn(), valueDefinitions: vi.fn(),
      putAssumptions: vi.fn(), bottlenecks: vi.fn(), bottleneckEvidence: vi.fn(), refreshDiagnosis: vi.fn(),
      listGoals: vi.fn(), trackableMetrics: vi.fn(), goalSeries: vi.fn(), createGoal: vi.fn(),
      updateGoal: vi.fn(), createGoalFromBottleneck: vi.fn(),
    },
  };
});
vi.mock("@/lib/insightsTicketsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/insightsTicketsApi")>();
  return { ...actual, insightsTicketsApi: { departments: vi.fn(), summary: vi.fn(), items: vi.fn(), exportBlob: vi.fn() } };
});

const TICKETS: TicketSummary = {
  department: "ams", window: "7", as_of: "2026-12-17T02:40:00Z",
  period: { from: "2026-12-11", to: "2026-12-17" }, previous: { from: "2026-12-04", to: "2026-12-10" },
  status: null, projects: null, request_types: null, reminders: null,
  approvals: { auto: 0, human: 0, previous: { auto: 0, human: 0 } },
};

const SUMMARY: ValueSummary = {
  tenant_id: "ho", window: { from: "2026-09-17T00:00:00Z", to: "2026-10-17T00:00:00Z" }, workflow_id: null,
  automation: { auto_steps: 8, decision_steps: 10, rate: 0.8 },
  escalation: { approvals_raised: 2, decision_steps: 10, rate: 0.2, approved: 1, rejected: 0, pending: 1, avg_time_to_decide_ms: 7200000 },
  cycle_time: { count: 12, p50_seconds: 540, p90_seconds: 900, p95_seconds: 960, mean_seconds: 600, baseline_seconds: 1800, baseline_tier: "explicit", reduction: 0.7 },
  cost_value: { cost_usd: 1.25, input_tokens: 1000, output_tokens: 500, hours_saved: 4, value_usd: 120, net_value_usd: 118.75, roi_ratio: 95 },
  assumptions: { manual_minutes_per_step: 15, loaded_labor_rate_usd: 30, token_price_per_1k_usd: 0.002, configured: true, note: "theo khai báo của đơn vị" },
  warning_codes: [],
};

const TREND: ValueTrend = {
  metric: "automation_rate", bucket: "day", tenant_id: "ho", workflow_id: null,
  series: [{ bucket: "2026-10-15", value: 0.5 }, { bucket: "2026-10-16", value: null }, { bucket: "2026-10-17", value: 0.8 }],
};

const BREAKDOWN: ValueBreakdown = {
  tenant_id: "ho", group_by: "workflow_id",
  // Số khác hẳn summary để bài test phân biệt được thẻ KPI với dòng bảng tách.
  groups: [{ group: "wf-doi-soat", automation_rate: 0.65, escalation_rate: 0.11, cycle_time_p50_seconds: 480, net_value_usd: 100, cost_usd: 1.2 }],
};

const DIAGNOSIS: DiagnosisResult = {
  scope: { tenant_id: "ho", domain: null, window: { from: "2026-09-17T00:00:00Z", to: "2026-10-17T00:00:00Z" } },
  run_count: 42, weights: { wait: 0.4, escalation: 0.3, retry: 0.2, blocked: 0.1 }, pending_sla_hours: 24,
  bottlenecks: [{
    kind: "gate", ref: "gate:approval:finance", label: "Cổng duyệt tài chính",
    signals: { p95_wait_ms: 7200000, p50_wait_ms: 3600000, max_wait_ms: 9000000, pending_n: 3, oldest_pending_ms: 86400000, escalation_density: 0.4, retry_rate: 0.1, blocked_blast_radius: 5, handoff_failure_rate: 0 },
    sample_n: 20, low_confidence: false, composite: 0.78, rank: 1,
    top_reasons: ["chờ người duyệt"], dominant_error_code: null,
    evidence: [{ run_id: "run-abcdef12", step_id: "step-3" }],
  }],
};

const OBJECTIVE: Objective = {
  objective_id: "obj_1", workspace: "ho", domain: "finance", title: "Giảm chờ duyệt",
  metric_key: "cycle_time_p50_seconds", direction: "decrease", baseline_value: 1800,
  baseline_at: "2026-10-01T00:00:00Z", target_value: 900, horizon_date: "2026-12-31",
  bottleneck_ref: { ref: "gate:approval:finance" }, created_by: "lead", created_at: "2026-10-01T00:00:00Z",
  updated_at: "2026-10-10T00:00:00Z", status: "at_risk", realized_value: 1500, trackable: true,
  progress_pct: 33.3, expected_value: 1400,
};
const GOALS: ObjectivesResult = { workspace: "ho", domain: null, objectives: [OBJECTIVE] };

function Where() {
  const loc = useLocation();
  return <p data-testid="where">{loc.pathname + loc.search}</p>;
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/insights" element={<><InsightsPage /><Where /></>} />
          <Route path="/insights/:tab" element={<><InsightsPage /><Where /></>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  caps.list = null;
  vi.mocked(insightsTicketsApi.departments).mockResolvedValue({ can_pick: false, items: [{ id: "ams", name: "AMS", configured: true }] });
  vi.mocked(insightsTicketsApi.summary).mockResolvedValue(TICKETS);
  vi.mocked(insightsApi.valueSummary).mockResolvedValue(SUMMARY);
  vi.mocked(insightsApi.valueTrend).mockResolvedValue(TREND);
  vi.mocked(insightsApi.valueBreakdown).mockResolvedValue(BREAKDOWN);
  vi.mocked(insightsApi.valueDefinitions).mockResolvedValue({
    metrics: [{ key: "automation_rate", unit: "ratio", direction: "up", description: "Tỷ lệ bước tự động." }],
    baseline_tiers: ["explicit"], cold_start_n: 5,
  });
  vi.mocked(insightsApi.bottlenecks).mockResolvedValue(DIAGNOSIS);
  vi.mocked(insightsApi.listGoals).mockResolvedValue(GOALS);
  vi.mocked(insightsApi.trackableMetrics).mockResolvedValue({ metrics: [{ key: "cycle_time_p50_seconds", unit: "seconds" }] });
});

describe("tab Tổng quan — quyền và kỳ (spec insights-ticket-dashboard §Design 1, 1b, 7)", () => {
  const tabNames = () => screen.getAllByRole("tab").map((tb) => tb.textContent);

  it("có insights.view_domain: /insights mở Tổng quan đứng đầu, kỳ mặc định 7 ngày", async () => {
    caps.list = ["insights.view_domain", "metrics.read"];
    renderAt("/insights");
    expect(tabNames()).toEqual(["Tổng quan", "Giá trị", "Điểm nghẽn", "Mục tiêu"]);
    expect(screen.getAllByRole("tab")[0].getAttribute("aria-selected")).toBe("true");
    await screen.findByTestId("overview-panel");
    expect(insightsTicketsApi.summary).toHaveBeenCalledWith({ department: "ams", window: "7" });
    expect(screen.getByRole("button", { name: "7 ngày" }).getAttribute("aria-pressed")).toBe("true");
    expect(insightsApi.valueSummary).not.toHaveBeenCalled();
  });

  it("chỉ có metrics.read: không có tab Tổng quan, /insights vào thẳng tab Giá trị", async () => {
    caps.list = ["metrics.read"];
    renderAt("/insights");
    expect(tabNames()).toEqual(["Giá trị", "Điểm nghẽn", "Mục tiêu"]);
    expect(await screen.findByText("80,0%")).toBeTruthy();
    expect(insightsTicketsApi.departments).not.toHaveBeenCalled();
  });

  it("chỉ có metrics.read mở /insights/overview ⇒ trạng thái thiếu quyền, không gọi API", async () => {
    caps.list = ["metrics.read"];
    renderAt("/insights/overview");
    expect(await screen.findByText("Bạn chưa có quyền xem tab Tổng quan")).toBeTruthy();
    expect(insightsTicketsApi.departments).not.toHaveBeenCalled();
    expect(insightsTicketsApi.summary).not.toHaveBeenCalled();
  });

  it("chỉ có insights.view_domain: vẫn thấy ba tab kia (backend chặn số liệu bằng metrics.read)", () => {
    caps.list = ["insights.view_domain"];
    renderAt("/insights/overview");
    expect(tabNames()).toEqual(["Tổng quan", "Giá trị", "Điểm nghẽn", "Mục tiêu"]);
  });

  it("'Hôm nay' chỉ ở Tổng quan; chọn Hôm nay rồi sang tab khác ⇒ về 7 ngày, kỳ nằm trên URL", async () => {
    renderAt("/insights/overview");
    await screen.findByTestId("overview-panel");
    fireEvent.click(screen.getByRole("button", { name: "Hôm nay" }));
    await waitFor(() => expect(insightsTicketsApi.summary).toHaveBeenLastCalledWith({ department: "ams", window: "today" }));
    expect(screen.getByTestId("where").textContent).toBe("/insights/overview?window=today");
    fireEvent.click(screen.getByRole("tab", { name: "Giá trị" }));
    expect(screen.getByTestId("where").textContent).toBe("/insights/value?window=7");
    expect(screen.queryByRole("button", { name: "Hôm nay" })).toBeNull();
    expect(screen.getByRole("button", { name: "7 ngày" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("F5 giữ kỳ trên URL: /insights/overview?window=90 gọi summary 90 ngày", async () => {
    renderAt("/insights/overview?window=90");
    await waitFor(() => expect(insightsTicketsApi.summary).toHaveBeenCalledWith({ department: "ams", window: "90" }));
  });

  it("ba tab cũ giữ đường dẫn và mặc định 30 ngày của mình", async () => {
    renderAt("/insights/bottlenecks");
    expect(await screen.findByText("Cổng duyệt tài chính")).toBeTruthy();
    expect(screen.getByRole("button", { name: "30 ngày" }).getAttribute("aria-pressed")).toBe("true");
    expect(insightsTicketsApi.summary).not.toHaveBeenCalled();
  });
});
describe("hợp đồng số đo", () => {
  // Backend chỉ nhận đúng tập `_TREND_METRICS`; gửi key khác ⇒ 400 BAD_PARAM.
  it("chỉ đưa ra các số đo backend vẽ được xu hướng", () => {
    expect([...TREND_METRICS]).toEqual([
      "automation_rate", "escalation_rate", "cycle_time_p50_seconds", "net_value_usd", "value_usd", "cost_usd",
    ]);
  });
});

describe("tab Giá trị", () => {
  it("hiện 4 số đo tổng từ summary", async () => {
    renderAt("/insights/value");
    expect(await screen.findByText("80,0%")).toBeTruthy();          // tỷ lệ tự động
    expect(screen.getByText("9 phút")).toBeTruthy();                // p50 540s
    expect(screen.getByText("20,0%")).toBeTruthy();                 // tỷ lệ xin duyệt
    expect(screen.getByText("118,75 USD")).toBeTruthy();            // giá trị ròng
    expect(screen.getByText("65,0%")).toBeTruthy();                 // bảng tách — số riêng, không lẫn KPI
  });

  it("bảng Tách theo: ô số/tiền và tiêu đề cột số không bẻ dòng (#1720)", async () => {
    renderAt("/insights/value");
    const cost = (await screen.findByText("1,20 USD")).closest("td");
    const row = cost?.closest("tr");
    expect(row).toBeTruthy();
    // 5 ô số (tự động, xin duyệt, p50, chi phí, giá trị ròng) — cột đầu (tên quy trình) vẫn được bẻ.
    const cells = [...row!.querySelectorAll("td")];
    expect(cells).toHaveLength(6);
    expect(cells[0].className).not.toContain("whitespace-nowrap");
    for (const td of cells.slice(1)) expect(td.className).toContain("whitespace-nowrap");
    const heads = [...row!.closest("table")!.querySelectorAll("th")];
    expect(heads).toHaveLength(6);
    for (const th of heads.slice(1)) expect(th.className).toContain("whitespace-nowrap");
  });

  it("thời gian xử lý tăng (reduction < 0) ⇒ nói 'chậm hơn' với số dương, không 'nhanh hơn -x%'", async () => {
    vi.mocked(insightsApi.valueSummary).mockResolvedValue({
      ...SUMMARY, cycle_time: { ...SUMMARY.cycle_time, reduction: -0.07 },
    });
    renderAt("/insights/value");
    expect(await screen.findByText(/Chậm hơn 7,0% so với/)).toBeTruthy();
    expect(screen.queryByText(/Nhanh hơn/)).toBeNull();
    expect(screen.queryByText(/-7,0%/)).toBeNull();
  });

  it("thời gian xử lý giảm (reduction > 0) ⇒ vẫn 'nhanh hơn'", async () => {
    renderAt("/insights/value");
    expect(await screen.findByText(/Nhanh hơn 70,0% so với/)).toBeTruthy();
  });

  it("đổi số đo xu hướng gọi lại API với metric mới", async () => {
    renderAt("/insights/value");
    await screen.findByText("80,0%");
    fireEvent.change(screen.getByLabelText("Chọn số đo cho đường xu hướng"), { target: { value: "cost_usd" } });
    await waitFor(() =>
      expect(insightsApi.valueTrend).toHaveBeenCalledWith(expect.objectContaining({ metric: "cost_usd" })));
  });

  it("đổi khoảng thời gian gọi lại summary với cửa sổ mới", async () => {
    renderAt("/insights/value");
    await screen.findByText("80,0%");
    const firstFrom = vi.mocked(insightsApi.valueSummary).mock.calls[0][0].from;
    fireEvent.click(screen.getByRole("button", { name: "7 ngày" }));
    await waitFor(() => {
      const calls = vi.mocked(insightsApi.valueSummary).mock.calls;
      expect(calls[calls.length - 1][0].from).not.toBe(firstFrom);
    });
  });

  it("kỳ không đổi ⇒ `to` giữ nguyên dù trang vẽ lại; đổi kỳ ⇒ chốt `to` mới (không fetch lại vô hạn)", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      vi.setSystemTime(new Date("2026-12-17T02:00:00Z"));
      renderAt("/insights/value");
      await screen.findByText("80,0%");
      vi.setSystemTime(new Date("2026-12-17T03:00:00Z"));
      // Vẫn 30 ngày (mặc định) nhưng URL đổi ⇒ trang vẽ lại với cùng số ngày.
      fireEvent.click(screen.getByRole("button", { name: "30 ngày" }));
      await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/insights/value?window=30"));
      const tos = new Set(vi.mocked(insightsApi.valueSummary).mock.calls.map((c) => c[0].to));
      expect([...tos]).toEqual(["2026-12-17T02:00:00.000Z"]);
      fireEvent.click(screen.getByRole("button", { name: "7 ngày" }));
      await waitFor(() => expect(vi.mocked(insightsApi.valueSummary).mock.lastCall?.[0].to).toBe("2026-12-17T03:00:00.000Z"));
    } finally {
      vi.useRealTimers();
    }
  });

  it("cảnh báo máy của backend không bị in nguyên: câu đã có băng riêng thì ẩn, câu lạ thành câu trung tính", async () => {
    vi.mocked(insightsApi.valueSummary).mockResolvedValue({
      ...SUMMARY,
      assumptions: { ...SUMMARY.assumptions, configured: false },
      cost_value: { ...SUMMARY.cost_value, net_value_usd: null },
      warning_codes: ["assumptions_not_configured", "some_new_backend_warning"],
    });
    renderAt("/insights/value");
    expect(await screen.findByText(/Chưa khai giả định quy đổi tiền/)).toBeTruthy();
    expect(screen.queryByText(/assumptions[ _]not[ _]configured/)).toBeNull();
    expect(screen.queryByText("some_new_backend_warning")).toBeNull();
    expect(screen.getByText("Hệ thống có thêm một lưu ý chưa có bản dịch.")).toBeTruthy();
  });

  it("#1700 bước 5: chỉ đọc warning_codes — câu EN trong `warnings` bị bỏ qua, không còn dự phòng theo câu", async () => {
    vi.mocked(insightsApi.valueSummary).mockResolvedValue({
      ...SUMMARY,
      assumptions: { ...SUMMARY.assumptions, configured: false },
      cost_value: { ...SUMMARY.cost_value, net_value_usd: null },
      warning_codes: undefined, // bản backend cũ: chỉ có câu EN — FE không còn suy mã từ câu
      warnings: ["assumptions not configured", "some new backend warning"],
    } as never);
    renderAt("/insights/value");
    expect(await screen.findByText(/Chưa khai giả định quy đổi tiền/)).toBeTruthy(); // băng riêng do `configured`, không do cảnh báo
    expect(screen.queryByText("assumptions not configured")).toBeNull();
    expect(screen.queryByText("some new backend warning")).toBeNull();
    expect(screen.queryByText("Hệ thống có thêm một lưu ý chưa có bản dịch.")).toBeNull();
  });

  it("chưa khai giả định ⇒ nói rõ số tiền là '—', không hiện 0", async () => {
    vi.mocked(insightsApi.valueSummary).mockResolvedValue({
      ...SUMMARY,
      assumptions: { ...SUMMARY.assumptions, configured: false },
      cost_value: { ...SUMMARY.cost_value, net_value_usd: null },
    });
    renderAt("/insights/value");
    expect(await screen.findByText(/Chưa khai giả định quy đổi tiền/)).toBeTruthy();
    expect(screen.getByText("—")).toBeTruthy();
  });

  it("403 ⇒ nói thiếu quyền metrics.read", async () => {
    vi.mocked(insightsApi.valueSummary).mockRejectedValue(new ApiError(403, "Forbidden", ""));
    renderAt("/insights/value");
    expect(await screen.findByText(/chưa được cấp quyền metrics.read/)).toBeTruthy();
  });
});

describe("tab Điểm nghẽn", () => {
  it("mở theo URL và xếp hạng điểm nghẽn kèm số mẫu", async () => {
    renderAt("/insights/bottlenecks");
    expect(await screen.findByText("Cổng duyệt tài chính")).toBeTruthy();
    expect(screen.getByText("#1")).toBeTruthy();
    expect(screen.getByText("20 mẫu")).toBeTruthy();
    expect(screen.getByText(/Dựa trên 42 ca làm trong 30 ngày/)).toBeTruthy();
  });

  it("xem bằng chứng gọi API với ref của điểm nghẽn", async () => {
    vi.mocked(insightsApi.bottleneckEvidence).mockResolvedValue({
      ref: "gate:approval:finance", kind: "gate", label: "Cổng duyệt tài chính",
      evidence: [{ run_id: "run-abcdef12" }], signals: DIAGNOSIS.bottlenecks[0].signals,
    });
    renderAt("/insights/bottlenecks");
    fireEvent.click(await screen.findByRole("button", { name: "Xem bằng chứng" }));
    await waitFor(() =>
      expect(insightsApi.bottleneckEvidence).toHaveBeenCalledWith("gate:approval:finance", { window_days: 30 }));
    expect(await screen.findByText(/Ca làm run-abcd/)).toBeTruthy();
  });

  it("ít mẫu ⇒ gắn nhãn 'chỉ là dấu hiệu'", async () => {
    vi.mocked(insightsApi.bottlenecks).mockResolvedValue({
      ...DIAGNOSIS,
      bottlenecks: [{ ...DIAGNOSIS.bottlenecks[0], low_confidence: true, sample_n: 2 }],
    });
    renderAt("/insights/bottlenecks");
    expect(await screen.findByText("Ít mẫu — chỉ là dấu hiệu")).toBeTruthy();
  });

  // jsdom không đo layout: khoá lớp xuống dòng để chuỗi ref/nhãn dài không làm trang cuộn ngang ở mobile (#1663).
  it("chuỗi ref và nhãn dài được phép xuống dòng (không tràn khung mobile)", async () => {
    const longRef = "platform.admin::s05_jira_add_comment_notice_approval_extra_long_identifier";
    vi.mocked(insightsApi.bottlenecks).mockResolvedValue({
      ...DIAGNOSIS,
      bottlenecks: [{ ...DIAGNOSIS.bottlenecks[0], ref: longRef, label: longRef }],
    });
    renderAt("/insights/bottlenecks");
    const refLine = (await screen.findAllByText(longRef)).find((el) => el.tagName === "P");
    expect(refLine?.className).toContain("break-all");
    const heading = screen.getByRole("heading", { level: 3, name: longRef });
    expect(heading.className).toContain("break-words");
  });

  it("lý do điểm nghẽn là mã máy ⇒ hiện nhãn dịch; câu người viết giữ nguyên", async () => {
    vi.mocked(insightsApi.bottlenecks).mockResolvedValue({
      ...DIAGNOSIS,
      bottlenecks: [{ ...DIAGNOSIS.bottlenecks[0], top_reasons: ["chờ người duyệt", "pending_over_sla", "brand_new_code"] }],
    });
    renderAt("/insights/bottlenecks");
    expect(await screen.findByText(/Lý do nổi bật:/)).toBeTruthy();
    expect(screen.getByText(/chờ người duyệt · Còn yêu cầu duyệt chờ quá hạn · Lý do khác của hệ thống/)).toBeTruthy();
    expect(screen.queryByText(/pending_over_sla|brand_new_code/)).toBeNull();
  });

  it("bấm 'Đặt mục tiêu' chuyển sang tab Mục tiêu với form điền sẵn tên điểm nghẽn", async () => {
    renderAt("/insights/bottlenecks");
    fireEvent.click(await screen.findByRole("button", { name: "Đặt mục tiêu" }));
    expect(await screen.findByText("Mục tiêu cho điểm nghẽn: Cổng duyệt tài chính")).toBeTruthy();
  });
});

describe("tab Mục tiêu", () => {
  it("hiện tiến độ do backend tính, không tự tính lại", async () => {
    renderAt("/insights/goals");
    expect(await screen.findByText("Giảm chờ duyệt")).toBeTruthy();
    expect(screen.getByText("33%")).toBeTruthy();
    expect(screen.getByText("Có rủi ro")).toBeTruthy();
  });

  it("chưa đo được số ⇒ nói rõ thay vì 0%", async () => {
    vi.mocked(insightsApi.listGoals).mockResolvedValue({
      ...GOALS,
      objectives: [{ ...OBJECTIVE, trackable: false, progress_pct: null, realized_value: null }],
    });
    renderAt("/insights/goals");
    expect(await screen.findByText("Chưa đo được số này")).toBeTruthy();
  });

  it("lỗi validate 400 của backend hiện đúng ô bị sai", async () => {
    vi.mocked(insightsApi.createGoal).mockRejectedValue(
      new ApiError(400, "Bad Request", JSON.stringify({
        detail: { error: "VALIDATION", field: "target_value", message: "decrease objective requires target < baseline" },
      })),
    );
    renderAt("/insights/goals");
    fireEvent.click(await screen.findByRole("button", { name: "Thêm mục tiêu" }));
    fireEvent.change(screen.getByLabelText("Tên mục tiêu"), { target: { value: "Thử" } });
    fireEvent.change(screen.getByLabelText("Mốc hiện tại"), { target: { value: "100" } });
    fireEvent.change(screen.getByLabelText("Đích cần đạt"), { target: { value: "200" } });
    fireEvent.change(screen.getByLabelText("Hạn đạt mục tiêu"), { target: { value: "2026-12-31" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu mục tiêu" }));
    expect(await screen.findByText("decrease objective requires target < baseline")).toBeTruthy();
  });
});
