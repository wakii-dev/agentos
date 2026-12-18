/**
 * Phản hồi mẫu của `GET /insights/platform/summary` cho test của dashboard nền tảng (đúng hợp đồng §Design của spec
 * platform-overview-dashboard). Số được chọn để cộng khớp nhau: 1.000 lượt = 710 trọn luồng + 220 có người + 38 đang
 * chạy + 32 lỗi; bốn phòng cộng đúng 1.000 lượt. Đây là dữ liệu minh hoạ, không phải số đo thật.
 */
import type { PlatformSummary } from "@/lib/insightsPlatformApi";

const BUCKETS = ["2026-12-12", "2026-12-13", "2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"];
const FULL_AUTO = [120, 130, 110, 125, 115, 60, 50];
const HUMAN = [40, 35, 30, 40, 35, 20, 20];
const RUNNING = [5, 5, 5, 5, 5, 5, 8];
const FAILED = [4, 5, 5, 5, 5, 4, 4];
const TOTALS = BUCKETS.map((_, i) => FULL_AUTO[i] + HUMAN[i] + RUNNING[i] + FAILED[i]);

export function platformSummary(over: Partial<PlatformSummary> = {}): PlatformSummary {
  return {
    period: { from: "2026-12-12", to: "2026-12-18" },
    previous: { from: "2026-12-05", to: "2026-12-11" },
    window: "7",
    tenant: null,
    tenants: [{ id: "fptshop", name: "FPTShop" }, { id: "longchau", name: "Long Châu" }],
    as_of: "2026-12-18T03:00:00Z",
    hourly: false,
    granularity: "day",
    buckets: BUCKETS,
    kpis: {
      workers_active: { current: 24, previous: 19, total: 31 },
      workflows: { published: 38, ran: 29, previous_ran: 22 },
      runs: { current: 1000, previous: 800, series: TOTALS },
      full_auto_rate: { current: 0.71, previous: 0.67, series: [0.71, 0.74, 0.73, 0.71, 0.72, 0.67, 0.61] },
      error_rate: { current: 0.032, previous: 0.026, series: [0.02, 0.03, 0.03, 0.03, 0.03, 0.04, 0.05] },
      duration_p50_s: { current: 250, previous: 285, machine: 110, wait: 140, series: [260, 250, null, 240, 250, 255, 250] },
    },
    outcomes: { full_auto: 710, human: 220, failed: 32, running: 38 },
    runs_by_bucket: BUCKETS.map((bucket, i) => ({
      bucket, full_auto: FULL_AUTO[i], human: HUMAN[i], failed: FAILED[i], running: RUNNING[i],
    })),
    timing_by_bucket: BUCKETS.map((bucket, i) => (
      i === 2
        ? { bucket, machine_p50_s: null, wait_p50_s: null, total_p90_s: null }
        : { bucket, machine_p50_s: 100 + i * 5, wait_p50_s: 130 + i * 5, total_p90_s: 700 + i * 10 }
    )),
    departments: [
      {
        id: "ams", name: "AMS", has_dashboard: true, tenants: ["fptshop", "longchau"], workers: 6, workflows: 11, runs: 600,
        full_auto: 468, human: 114, failed: 18, p50_s: 185, series: [100, 110, 100, 110, 100, 45, 35],
      },
      {
        id: "ketoan", name: "Kế toán", has_dashboard: false, tenants: ["longchau"], workers: 7, workflows: 9, runs: 300,
        full_auto: 240, human: 50, failed: 10, p50_s: 370, series: [50, 50, 45, 50, 45, 30, 30],
      },
      {
        id: "taichinh", name: "Tài chính", has_dashboard: false, tenants: ["fptshop"], workers: 4, workflows: 6, runs: 100,
        full_auto: 90, human: 8, failed: 2, p50_s: 40, series: [19, 15, 5, 15, 15, 14, 17],
      },
      {
        id: "hr", name: "HR", has_dashboard: false, tenants: [], workers: 2, workflows: 3, runs: 0,
        full_auto: 0, human: 0, failed: 0, p50_s: null, series: [0, 0, 0, 0, 0, 0, 0],
      },
    ],
    top_workflows: [
      {
        id: "wf-1", name: "Phân loại ticket", department: "ams", tenant: "fptshop", runs: 400,
        full_auto: 300, human: 80, failed: 20, machine_p50_s: 100, wait_p50_s: 40,
      },
      {
        id: "wf-2", name: "Đối soát ví điện tử", department: "ketoan", tenant: "longchau", runs: 250,
        full_auto: 200, human: 30, failed: 10, machine_p50_s: 190, wait_p50_s: 270,
      },
      {
        id: "wf-3", name: "Mail báo cáo ngày", department: "taichinh", tenant: "fptshop", runs: 100,
        full_auto: 90, human: 8, failed: 2, machine_p50_s: 30, wait_p50_s: null,
      },
    ],
    top_workflows_auto: [
      {
        id: "wf-1", name: "Phân loại ticket", department: "ams", tenant: "fptshop", runs: 320,
        full_auto: 260, human: 40, failed: 10, machine_p50_s: 100, wait_p50_s: 40,
      },
      {
        id: "wf-3", name: "Mail báo cáo ngày", department: "taichinh", tenant: "fptshop", runs: 100,
        full_auto: 90, human: 8, failed: 2, machine_p50_s: 30, wait_p50_s: null,
      },
    ],
    top_workflows_manual: [
      {
        id: "wf-2", name: "Đối soát ví điện tử", department: "ketoan", tenant: "longchau", runs: 250,
        full_auto: 200, human: 30, failed: 10, machine_p50_s: 190, wait_p50_s: 270,
      },
      {
        id: "wf-1", name: "Phân loại ticket", department: "ams", tenant: "fptshop", runs: 80,
        full_auto: 40, human: 40, failed: 10, machine_p50_s: 100, wait_p50_s: 40,
      },
      {
        id: "wf-5", name: "Rà soát hợp đồng", department: "hr", tenant: "longchau", runs: 20,
        full_auto: 10, human: 8, failed: 2, machine_p50_s: 60, wait_p50_s: 30,
      },
    ],
    growth: Array.from({ length: 12 }, (_, i) => ({
      month: `2026-${String(i + 1).padStart(2, "0")}`, workers: 8 + i * 2, workflows: 6 + i * 3,
    })),
    heatmap: Array.from({ length: 7 }, (_, d) => Array.from({ length: 24 }, (_, h) => (d < 5 && h >= 8 && h <= 18 ? 10 + h : 0))),
    attention: [
      { kind: "idle_workflow", id: "wf-9", name: "Tra cứu chính sách", value: null },
      { kind: "idle_workflow", id: "wf-10", name: "Gửi nhắc lịch", value: null },
      { kind: "idle_department", id: "hr", name: "HR", value: null },
      { kind: "high_error", id: "wf-7", name: "Đối chiếu hoá đơn NCC", value: 0.15 },
    ],
    ...over,
  };
}
