/**
 * RunNew characterization (MR !394 Package 2A.3).
 *
 * Locks the CURRENT observable behavior of the run form across the seams introduced by
 * the RunNew.tsx split: wizard step order/gating, the inverted-date-range guard, the
 * missing-session gate, canonical vs dead-session error rendering, the run-start guard
 * ORDER, the upload→object-key substitution and the offline mapping flow.
 *
 * These assertions describe behavior as it exists BEFORE Stage 13 (typed session
 * outcome / remediation) — they are intentionally a snapshot of today's contract.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import viMessages from "@/i18n/vi.json";
import { ApiError } from "@/lib/api-errors";
import { acceptAttr, enumOptions } from "@/pages-next/runNew/runNewInputs";
import RunNew from "@/pages-next/RunNew";
import { useRunNewController } from "@/pages-next/runNew/useRunNewController";

// Animation is presentation, not part of this wizard contract. Rendering motion elements
// as ordinary DOM keeps user-event visibility/pointer checks deterministic and prevents an
// aborted animation from leaking scheduled work into the next test.
vi.mock("framer-motion", async () => {
  const React = await import("react");
  const motionProps = new Set(["variants", "initial", "animate", "exit", "transition", "layout", "layoutId"]);
  const passthrough = (tag: string) => ({ children, ...rest }: Record<string, unknown>) => {
    const domProps = Object.fromEntries(Object.entries(rest).filter(([key]) => !motionProps.has(key)));
    return React.createElement(tag, domProps, children as React.ReactNode);
  };
  return { motion: new Proxy({}, { get: (_target, tag: string) => passthrough(tag) }) };
});

// ─── Mocks ───────────────────────────────────────────────────────────────────

const navigateSpy = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return { ...actual, useNavigate: () => navigateSpy };
});

const startRunSpy = vi.fn<(id: string, inputs: Record<string, unknown>) => Promise<{ run_id: string }>>(
  () => Promise.resolve({ run_id: "run_777" }),
);
const workflowSpy = vi.fn<(id: string) => Promise<unknown>>();
const listSessionsSpy = vi.fn<() => Promise<unknown[]>>(() => Promise.resolve([]));
const portalCatalogSpy = vi.fn(() => Promise.resolve([
  { source_system: "cqt_portal", display_name: "CQT", login_url: "https://example.test/cqt", entities: ["HNI", "HCM", "DAG"] },
  { source_system: "bi_report", display_name: "BI", login_url: "https://example.test/bi", entities: [] },
]));
const uploadSpy = vi.fn((file: File) => Promise.resolve({ path: `/tmp/${file.name}`, key: `objkey-${file.name}` }));
const previewUploadsSpy = vi.fn(() => Promise.resolve({
  suggested_mapping: { cqt: { ma_so_thue: "MST" }, bi: {} },
  detected: { cqt_files: [{ columns: ["MST", "So_hoa_don"] }] },
  targets: { cqt: ["ma_so_thue", "so_hoa_don"] },
}));

vi.mock("@/lib/api", () => ({
  api: {
    workflow: (id: string) => workflowSpy(id),
    listSessions: () => listSessionsSpy(),
    portalCatalog: () => portalCatalogSpy(),
    startRun: (id: string, inputs: Record<string, unknown>) => startRunSpy(id, inputs),
    upload: (file: File) => uploadSpy(file),
    previewUploads: () => previewUploadsSpy(),
  },
}));

const emitSpanSpy = vi.fn();
vi.mock("@/lib/telemetry", () => ({ emitSpan: (...args: unknown[]) => emitSpanSpy(...args), tenantId: () => "default" }));

const toastErrorSpy = vi.fn();
vi.mock("sonner", () => ({ toast: { error: (...a: unknown[]) => toastErrorSpy(...a), success: vi.fn() } }));

// ─── Fixtures ─────────────────────────────────────────────────────────────────

/** Session-gated workflow WITH upload inputs → exercises the 4-step offline wizard. */
const TAX_UPLOAD_WF = {
  id: "finance.recon.v1",
  name: "Đối soát",
  description: "",
  inputs: [
    { name: "tu_ngay", type: "date", required: true },
    { name: "den_ngay", type: "date", required: true },
    { name: "cqt_files", type: "file[]", required: true, description: "CQT files" },
  ],
  required_sessions: [{ source_system: "bi_report" }],
};

/** Generic workflow with an upload input → exercises the object-key substitution. */
const GENERIC_UPLOAD_WF = {
  id: "wf_generic_upload",
  name: "Tải tệp",
  description: "",
  inputs: [{ name: "src_file", type: "file", required: true, description: "Source file" }],
  required_sessions: [],
};

/** Generic workflow whose defaults already satisfy the required inputs. */
const GENERIC_READY_WF = {
  id: "wf_generic_ready",
  name: "Báo cáo",
  description: "",
  inputs: [{ name: "report_date", type: "date", required: true, default: "2026-03-15", description: "Report Date" }],
  required_sessions: [],
};

/** Defaults form an INVERTED range (from > to) → date-range guard is armed at mount. */
const INVERTED_RANGE_WF = {
  id: "wf_inverted_range",
  name: "Kỳ báo cáo",
  description: "",
  inputs: [
    { name: "from_Date", type: "date", required: true, default: "2026-03-20", description: "From Date" },
    { name: "to_Date", type: "date", required: true, default: "2026-03-10", description: "To Date" },
  ],
  required_sessions: [],
};

/** Inverted range AND an untaught recording → proves which guard fires FIRST. */
const INVERTED_RANGE_PENDING_WF = {
  ...INVERTED_RANGE_WF,
  id: "wf_inverted_and_pending",
  pending_recordings: [{ step_id: "s1", agent_id: "an_khai", recording_id: "rec_pending_s1" }],
};

const CANONICAL_409 = {
  type: "/problems/session-expired",
  title: "Phiên đăng nhập đã hết hạn",
  status: 409,
  code: "SESSION_EXPIRED",
  category: "conflict",
  detail: "Phiên cqt_portal/HNI đã hết hạn.",
  instance: "/problem-instances/run-start-1",
  retryable: false,
  trace_id: "trace-abc-123",
  resolution: { detail: "Đăng nhập lại rồi chạy lại." },
};

// ─── Helpers ─────────────────────────────────────────────────────────────────

function providers(children: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
        <MemoryRouter initialEntries={["/workflows/wf_1/run"]}>
          <Routes>
            <Route path="/workflows/:id/run" element={children} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

async function renderRunNew() {
  const utils = render(providers(<RunNew />));
  await screen.findByRole("heading", { level: 1 });
  return utils;
}

/** Mount the controller alone so the run-start guards can be invoked directly. */
function renderControllerHook() {
  return renderHook(() => useRunNewController(), {
    wrapper: ({ children }) => providers(children),
  });
}

function stepNav() {
  return screen.getByRole("navigation", { name: "Tiến trình" });
}

const next = () => screen.getByRole("button", { name: viMessages["runNew.action.next"] });
const startBtn = () => screen.findByRole("button", { name: viMessages["runNew.action.start"] });

beforeEach(() => {
  vi.clearAllMocks();
  listSessionsSpy.mockResolvedValue([]);
  startRunSpy.mockResolvedValue({ run_id: "run_777" });
});

// ─── Wizard step order + gating ───────────────────────────────────────────────

describe("RunNew — wizard step order and gating", () => {
  it("live mode exposes exactly params → confirm (no upload/mapping steps)", async () => {
    workflowSpy.mockResolvedValue(TAX_UPLOAD_WF);
    await renderRunNew();

    const nav = stepNav();
    expect(within(nav).getByText(viMessages["runNew.step.params"])).toBeInTheDocument();
    expect(within(nav).getByText(viMessages["runNew.step.confirm"])).toBeInTheDocument();
    expect(within(nav).queryByText(viMessages["runNew.step.files"])).not.toBeInTheDocument();
    expect(within(nav).queryByText(viMessages["runNew.step.mapping"])).not.toBeInTheDocument();
    // Two step buttons; the unreached one is gated.
    const buttons = within(nav).getAllByRole("button");
    expect(buttons).toHaveLength(2);
    expect(buttons[0]).toBeEnabled();
    expect(buttons[1]).toBeDisabled();
  });

  it("upload mode exposes params → files → mapping → confirm in order, forward steps gated", async () => {
    const user = userEvent.setup();
    workflowSpy.mockResolvedValue(TAX_UPLOAD_WF);
    await renderRunNew();

    await user.click(screen.getByRole("switch", { name: viMessages["runNew.liveMode.title"] }));

    const nav = stepNav();
    expect(within(nav).getAllByRole("button")).toHaveLength(4);
    expect(nav.textContent).toContain(viMessages["runNew.step.files"]);
    expect(nav.textContent).toContain(viMessages["runNew.step.mapping"]);
    // Order is params, files, mapping, confirm.
    const labels = [
      viMessages["runNew.step.params"],
      viMessages["runNew.step.files"],
      viMessages["runNew.step.mapping"],
      viMessages["runNew.step.confirm"],
    ];
    let cursor = -1;
    for (const label of labels) {
      const at = nav.textContent!.indexOf(label);
      expect(at).toBeGreaterThan(cursor);
      cursor = at;
    }
    // Only the current step (0) is reachable; 1..3 stay disabled until visited.
    const buttons = within(nav).getAllByRole("button");
    expect(buttons.slice(1).every((b) => (b as HTMLButtonElement).disabled)).toBe(true);
  });

  it("toggling the mode resets the wizard back to step 0", async () => {
    const user = userEvent.setup();
    workflowSpy.mockResolvedValue(TAX_UPLOAD_WF);
    await renderRunNew();

    await user.click(next()); // → confirm (live mode, index 1)
    expect(await startBtn()).toBeInTheDocument();

    await user.click(screen.getByRole("switch", { name: viMessages["runNew.liveMode.title"] }));
    // Back on step 0: the wizard marks the first step current and there is no Run button.
    // The wizard's aria-current remains the direct signal for its active step.
    expect(within(stepNav()).getAllByRole("button")[0]).toHaveAttribute("aria-current", "step");
    expect(screen.getByRole("button", { name: viMessages["runNew.action.next"] })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: viMessages["runNew.action.start"] })).not.toBeInTheDocument();
  });
});

// ─── Inverted date range ──────────────────────────────────────────────────────

describe("RunNew — inverted date range", () => {
  beforeEach(() => workflowSpy.mockResolvedValue(INVERTED_RANGE_WF));

  it("shows the inverted-range alert on the confirm step and disables Run", async () => {
    const user = userEvent.setup();
    await renderRunNew();
    await user.click(next());

    const alert = await screen.findByTestId("run-date-range-error");
    expect(alert).toHaveAttribute("role", "alert");
    expect(alert.textContent).toContain(viMessages["runNew.label.from_Date"]);
    expect(await startBtn()).toBeDisabled();
    expect(startRunSpy).not.toHaveBeenCalled();
  });

  it("associates the field-level range error with both date inputs", async () => {
    await renderRunNew();
    const from = await screen.findByLabelText(viMessages["runNew.label.from_Date"]);
    const to = screen.getByLabelText(viMessages["runNew.label.to_Date"]);

    for (const input of [from, to]) {
      expect(input).toHaveAttribute("aria-invalid", "true");
      const describedBy = input.getAttribute("aria-describedby")?.split(" ") ?? [];
      expect(describedBy).toHaveLength(2);
      expect(document.getElementById(describedBy[0])).toBeInTheDocument();
      expect(document.getElementById(describedBy[1])?.textContent).toContain("không được lớn hơn");
    }
  });

  it("hard guard refuses dispatch (and skips telemetry) when onStartRun is invoked directly", async () => {
    const { result } = await renderControllerHook();
    await waitFor(() => expect(result.current.dateRangeViolations.length).toBe(1));

    result.current.onStartRun();

    expect(startRunSpy).not.toHaveBeenCalled();
    expect(toastErrorSpy).toHaveBeenCalledTimes(1);
    expect(String(toastErrorSpy.mock.calls[0][0])).toContain("không được lớn hơn");
    // The guard returns BEFORE the run.trigger span is emitted.
    expect(emitSpanSpy.mock.calls.filter((c) => c[0] === "run.trigger")).toHaveLength(0);
  });

  it("untaught-recording guard fires BEFORE the date-range guard", async () => {
    workflowSpy.mockResolvedValue(INVERTED_RANGE_PENDING_WF);
    const { result } = await renderControllerHook();
    await waitFor(() => expect(result.current.hasPendingRecordings).toBe(true));
    expect(result.current.dateRangeViolations.length).toBe(1);

    result.current.onStartRun();

    expect(startRunSpy).not.toHaveBeenCalled();
    expect(toastErrorSpy).toHaveBeenCalledTimes(1);
    expect(toastErrorSpy.mock.calls[0][0]).toBe(viMessages["runNew.v2.pendingRecording.blocked"]);
    // …and it offers the teach action instead of the range message.
    expect(toastErrorSpy.mock.calls[0][1]).toMatchObject({
      action: { label: viMessages["runNew.v2.pendingRecording.teachNow"] },
    });
  });
});

// ─── Missing session ──────────────────────────────────────────────────────────

describe("RunNew — missing session (live, session-gated)", () => {
  beforeEach(() => workflowSpy.mockResolvedValue(TAX_UPLOAD_WF));

  it("surfaces the unmet prerequisite and refuses to dispatch", async () => {
    const user = userEvent.setup();
    await renderRunNew();

    expect((await screen.findAllByText(viMessages["runNew.sessions.someMissing"])).length).toBeGreaterThan(0);
    expect(screen.getByText(viMessages["runNew.v2.sessions.missing"])).toBeInTheDocument();
    const sessionGroup = screen.getByRole("group", { name: viMessages["runNew.sessions.title"] });
    expect(sessionGroup).toHaveAttribute("aria-invalid", "true");
    expect(sessionGroup).toHaveAccessibleDescription(viMessages["runNew.sessions.someMissing"]);

    await user.click(next());
    await user.click(await startBtn());

    expect(startRunSpy).not.toHaveBeenCalled();
    expect(toastErrorSpy).toHaveBeenCalledWith(viMessages["runNew.error.sessionMissing"]);
  });

  it("the login CTA routes to the sessions page via the router", async () => {
    const user = userEvent.setup();
    await renderRunNew();
    await user.click(await screen.findByRole("button", { name: viMessages["runNew.sessions.loginCta"] }));
    expect(navigateSpy).toHaveBeenCalledWith("/sessions");
  });
});

// ─── Run-start error envelopes ────────────────────────────────────────────────

describe("RunNew — run-start failure surfaces", () => {
  beforeEach(() => workflowSpy.mockResolvedValue(GENERIC_READY_WF));

  async function failStartWith(body: Record<string, unknown>) {
    startRunSpy.mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify(body)));
    const user = userEvent.setup();
    await renderRunNew();
    await user.click(next());
    await user.click(await startBtn());
    await waitFor(() => expect(startRunSpy).toHaveBeenCalledTimes(1));
    return user;
  }

  it("renders the persistent canonical banner (title, detail, resolution, trace id) plus a toast", async () => {
    await failStartWith(CANONICAL_409);

    const banner = await screen.findByTestId("run-new-error-banner");
    expect(banner).toHaveAttribute("role", "alert");
    expect(banner.textContent).toContain(CANONICAL_409.title);
    expect(banner.textContent).toContain(CANONICAL_409.detail);
    expect(banner.textContent).toContain(CANONICAL_409.resolution.detail);
    expect(banner.textContent).toContain("trace-abc-123");
    // Secondary toast in addition to the persistent banner.
    expect(toastErrorSpy).toHaveBeenCalledTimes(1);
    expect(String(toastErrorSpy.mock.calls[0][0])).not.toContain("{");
    // Banner is persistent: still mounted after a re-render tick.
    expect(screen.getByTestId("run-new-error-banner")).toBeInTheDocument();
    expect(navigateSpy).not.toHaveBeenCalled();
  });

  it("renders the typed session-outcomes banner instead when the 409 carries session_outcomes", async () => {
    const user = await failStartWith({
      ...CANONICAL_409,
      code: "SESSION_EXPIRED",
      // Package 2B froze the run refusal: the REQUIRED top-level extension is
      // `session_outcomes[]` (ProbeOutcome + remediation_id + recommended_action). The
      // pre-2B `dead_sessions[]` shape (name/owner/bound_agents, no status) is gone.
      session_outcomes: [
        {
          session_key: "sess_bi", status: "dead", reason: "EXPIRED",
          checked_at: "2026-07-26T09:00:00+00:00", target_source: "catalog",
          evidence_kind: "metadata", remediation_id: "rem_bi",
          recommended_action: "relogin",
        },
      ],
    });

    expect(await screen.findByTestId("dead-sessions-banner")).toBeInTheDocument();
    expect(screen.queryByTestId("run-new-error-banner")).not.toBeInTheDocument();
    const row = screen.getByTestId("dead-session-row-sess_bi");
    expect(row).toHaveAttribute("data-action", "relogin");
    expect(screen.getByTestId("dead-session-action-sess_bi")).toHaveTextContent(/Repair session|Khôi phục phiên/i);

    // The rerun CTA carries the LAST ATTEMPTED inputs back into the form (mutation
    // variables → banner prop), which is how a rerun re-confirms through the gate.
    await user.click(screen.getByTestId("dead-sessions-rerun"));
    expect(navigateSpy).toHaveBeenCalledWith(
      "/workflows/wf_1/run",
      { state: { prefillInputs: { report_date: "2026-03-15" } } },
    );
  });
});

// ─── Successful start ─────────────────────────────────────────────────────────

describe("RunNew — successful start", () => {
  it("emits the run.trigger span, then dispatches and navigates to the new run", async () => {
    const user = userEvent.setup();
    workflowSpy.mockResolvedValue(GENERIC_READY_WF);
    await renderRunNew();
    await user.click(next());
    await user.click(await startBtn());

    await waitFor(() => expect(startRunSpy).toHaveBeenCalledTimes(1));
    const triggers = emitSpanSpy.mock.calls.filter((c) => c[0] === "run.trigger");
    expect(triggers).toHaveLength(1);
    expect(triggers[0][1]).toMatchObject({
      "workflow.id": "wf_1",
      "workflow.name": GENERIC_READY_WF.name,
      "run.mode": "live",
    });
    expect(startRunSpy.mock.calls[0][0]).toBe("wf_1");
    expect(startRunSpy.mock.calls[0][1]).toEqual({ report_date: "2026-03-15" });
    await waitFor(() => expect(navigateSpy).toHaveBeenCalledWith("/runs/run_777"));
  });

  it("generic mode substitutes each upload's object key for the API-pod path", async () => {
    const user = userEvent.setup();
    workflowSpy.mockResolvedValue(GENERIC_UPLOAD_WF);
    const { container } = await renderRunNew();

    const input = container.querySelector('#file-src_file[type="file"]') as HTMLInputElement;
    await user.upload(input, new File(["x"], "src.xlsx", { type: "application/vnd.ms-excel" }));
    await waitFor(() => expect(uploadSpy).toHaveBeenCalledTimes(1));
    expect(screen.getAllByText(/Đã tải/).length).toBeGreaterThan(0);

    await user.click(next());
    await user.click(await startBtn());
    await waitFor(() => expect(startRunSpy).toHaveBeenCalledTimes(1));
    // The run reads the file from object storage, so the KEY (not the local path) is sent.
    expect(startRunSpy.mock.calls[0][1]).toEqual({ src_file: "objkey-src.xlsx" });
  });
});

// ─── Offline upload + mapping flow ────────────────────────────────────────────

describe("RunNew — offline upload and column mapping", () => {
  it("blocks preview and exposes the required file error on the focusable input", async () => {
    const user = userEvent.setup();
    workflowSpy.mockResolvedValue(TAX_UPLOAD_WF);
    const { container } = await renderRunNew();

    await user.click(screen.getByRole("switch", { name: viMessages["runNew.liveMode.title"] }));
    await user.click(next());

    const input = container.querySelector('#file-cqt_files[type="file"]') as HTMLInputElement;
    const nextButton = next();
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input.getAttribute("aria-describedby")).toContain("inp-cqt_files-error");
    expect(document.getElementById("inp-cqt_files-error")).toHaveTextContent(viMessages["runNew.v2.missingRequired"]);
    expect(nextButton).toBeDisabled();
    await user.click(nextButton);
    expect(previewUploadsSpy).not.toHaveBeenCalled();
  });

  it("previews on Next, merges the suggested mapping, renders the matcher and sends live_mode:false", async () => {
    const user = userEvent.setup();
    workflowSpy.mockResolvedValue(TAX_UPLOAD_WF);
    const { container } = await renderRunNew();

    await user.click(screen.getByRole("switch", { name: viMessages["runNew.liveMode.title"] }));
    await user.click(next()); // params → files (step 1)
    expect(within(stepNav()).getAllByRole("button")[1]).toHaveAttribute("aria-current", "step");

    const input = container.querySelector('#file-cqt_files[type="file"]') as HTMLInputElement;
    expect(input.multiple).toBe(true);
    await user.upload(input, new File(["x"], "cqt1.xlsx"));
    await waitFor(() => expect(uploadSpy).toHaveBeenCalledTimes(1));

    await user.click(next()); // files → mapping (step 2) + preview
    await waitFor(() => expect(previewUploadsSpy).toHaveBeenCalledTimes(1));
    expect(within(stepNav()).getAllByRole("button")[2]).toHaveAttribute("aria-current", "step");
    // Matcher renders detected source columns and the mapping targets.
    expect(await screen.findByText("MST")).toBeInTheDocument();
    expect(screen.getByText("So_hoa_don")).toBeInTheDocument();
    expect(screen.getByText("ma_so_thue")).toBeInTheDocument();
    // Re-analyze is available and re-issues the preview.
    await user.click(screen.getByRole("button", { name: viMessages["runNew.v2.reanalyze"] }));
    await waitFor(() => expect(previewUploadsSpy).toHaveBeenCalledTimes(2));

    await user.click(next()); // mapping → confirm (step 3)
    expect(within(stepNav()).getAllByRole("button")[3]).toHaveAttribute("aria-current", "step");
    // The upload-mode label is shown in the review summary (the same string also labels
    // the live/upload toggle, hence getAllByText).
    expect(screen.getAllByText(viMessages["runNew.confirm.modeUpload"]).length).toBeGreaterThan(0);
    await user.click(await startBtn());

    await waitFor(() => expect(startRunSpy).toHaveBeenCalledTimes(1));
    const inputs = startRunSpy.mock.calls[0][1];
    expect(inputs).toMatchObject({ live_mode: false });
    // Suggested mapping merged into the submitted column_map…
    expect(inputs.column_map).toEqual({ cqt: { ma_so_thue: "MST" }, bi: {} });
    // …and the offline payload keeps the API-pod PATH (the preview/mapping read side),
    // unlike the generic path which substitutes the object key.
    expect(inputs.cqt_files).toBe("/tmp/cqt1.xlsx");
    expect(inputs).not.toHaveProperty("bi_session_key");
  });
});

// ─── Input facet edge cases (tolerant-consumer contracts) ─────────────────────

describe("RunNew — input facet normalization", () => {
  it("acceptAttr tolerates a string glob, an array and undefined", () => {
    expect(acceptAttr("*.xlsx,*.csv")).toBe(".xlsx,.csv");
    expect(acceptAttr([".xlsx", "*.csv"])).toBe(".xlsx,.csv");
    expect(acceptAttr(undefined)).toBe("");
    expect(acceptAttr(" *.xlsx , , *.pdf ")).toBe(".xlsx,.pdf");
  });

  it("enumOptions coerces, de-dupes and drops empties regardless of item shape", () => {
    expect(enumOptions(["a", "a", " b ", "", null, 7, { value: "v" }, { label: "l" }])).toEqual([
      "a", "b", "7", "v", "l",
    ]);
    expect(enumOptions("not-an-array")).toEqual([]);
    expect(enumOptions(undefined)).toEqual([]);
  });
});
