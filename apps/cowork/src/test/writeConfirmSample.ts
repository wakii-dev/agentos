/** A pending device write confirmation as the API returns it (R-13) — shared test fixture. */
export function apiRow(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    confirmation_id: "dwc_0a1b2c3d",
    job_id: "ej_1",
    run_id: "run_1",
    step_id: "step_submit",
    device_id: "dev_7c4ab9e1",
    device_name: "Laptop kế toán",
    user_sub: "finance.lead",
    workflow_id: "wf_tax",
    level: 3,
    status: "pending",
    mode: "manual",
    standing_id: null,
    summary: {
      workflow_id: "wf_tax",
      workflow_name: "Nộp tờ khai",
      step_name: "Gửi tờ khai",
      origin: "https://thuedientu.gdt.gov.vn",
      page_url: null,
      fields: [
        { seq: 1, label: "Mã số thuế", value: "0101234567", sensitive: false },
        { seq: 2, label: "Mật khẩu", value: null, sensitive: true },
        { seq: 3, label: "Ghi chú", value: "", sensitive: false },
      ],
    },
    summary_hash: "a".repeat(64),
    expires_at: "2026-10-21T09:05:00Z",
    created_at: "2026-10-21T09:00:00Z",
    standing_allowed: true,
    ...overrides,
  };
}
