import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import viMessages from "@/i18n/vi.json";
import RunNew from "@/pages-next/RunNew";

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

const startRunSpy = vi.fn(
  (_id: string, _inputs: Record<string, unknown>) => Promise.resolve({ run_id: "run_123" }),
);
const workflowSpy = vi.fn<(id: string) => Promise<unknown>>();
const listSessionsSpy = vi.fn<() => Promise<unknown[]>>(() => Promise.resolve([]));
// The portal catalog (DB SoT) now drives the per-source_system entity expansion
// (cqt_portal → HNI/HCM/DAG). Default to the seeded curated systems so the
// session-readiness gate builds the same rows the page renders in prod.
const portalCatalogSpy = vi.fn(() => Promise.resolve([
  { source_system: "cqt_portal", display_name: "CQT", login_url: "https://hoadondientu.gdt.gov.vn", entities: ["HNI", "HCM", "DAG"] },
  { source_system: "bi_report", display_name: "BI", login_url: "https://bi.fptshop.com.vn", entities: [] },
  { source_system: "einvoice", display_name: "E-Invoice", login_url: "https://einvoice-app.frt.vn", entities: [] },
]));

vi.mock("@/lib/api", () => ({
  api: {
    workflow: (id: string) => workflowSpy(id),
    listSessions: () => listSessionsSpy(),
    portalCatalog: () => portalCatalogSpy(),
    startRun: (id: string, inputs: Record<string, unknown>) => startRunSpy(id, inputs),
    upload: vi.fn(() => Promise.resolve({ path: "p" })),
    previewUploads: vi.fn(() => Promise.resolve({})),
  },
}));

vi.mock("@/lib/telemetry", () => ({ emitSpan: vi.fn(), tenantId: () => "default" }));

// ─── Fixtures ─────────────────────────────────────────────────────────────────

// Generic team workflow: declares NO required sessions → must be runnable
// without any session gate, no live-mode toggle, no file/mapping steps.
const GENERIC_WF = {
  id: "ops.dmsp.download_report",
  name: "Tải báo cáo DMSP",
  description: "Generic report download",
  inputs: [{ name: "report_date", type: "date", required: true }],
  required_sessions: [],
};

// Upload workflow (generic): declares user file uploads. A single-file upload from the
// intake builder is typed "table" (its runtime frame shape) yet carries source:"upload"
// — the run form must render a FileDrop for BOTH a type:"file" input AND a source:"upload"
// (type "table") input, never a text field. Proves the boundary fix + FE defense.
const UPLOAD_WF = {
  id: "wf_upload_generic",
  name: "Tải tệp",
  description: "Generic upload",
  inputs: [
    // `accept` is a STRING glob here (exactly what the backend sends, e.g. from the
    // source match pattern). A bare `.join` on it crashed the run page — this fixture
    // now guards that regression.
    { name: "cqt_file", type: "file", required: true, description: "CQT file", accept: "*.xlsx,*.csv" },
    // Backend normally normalizes this to "file"; the raw "table"+source:"upload" here
    // exercises the FE defense (a stored def that predates the normalization).
    { name: "bi_file", type: "table", source: "upload", required: true, description: "BI file" },
    { name: "report_date", type: "date", required: true, description: "Report Date" },
  ],
  required_sessions: [],
};

// Tax-reconciliation workflow: declares the cqt/bi/einvoice sessions → keeps the
// existing session-gated flow (live-mode toggle + session-readiness panel).
const TAX_WF = {
  id: "finance.tax_reconciliation.v1",
  name: "Đối soát thuế",
  description: "Tax reconciliation",
  inputs: [
    { name: "tu_ngay", type: "date", required: true },
    { name: "den_ngay", type: "date", required: true },
  ],
  required_sessions: [
    { source_system: "cqt_portal" },
    { source_system: "bi_report" },
    { source_system: "einvoice" },
  ],
};

// Partial-session workflow: declares ONLY bi_report. The flow must gate on JUST
// bi (not demand CQT/einvoice logins it never uses), and once bi is ready must
// send only bi_session_key — never deref a missing cqt/einvoice session.
const BI_ONLY_WF = {
  id: "finance.bi_only.v1",
  name: "BI Only",
  description: "Needs only BI",
  inputs: [
    { name: "tu_ngay", type: "date", required: true },
    { name: "den_ngay", type: "date", required: true },
  ],
  required_sessions: [{ source_system: "bi_report" }],
};

const BI_SESSION = {
  session_id: "sess_bi_live",
  source_system: "bi_report",
  entity: null,
  status: "captured",
  expires_in_days: 5,
};

// BUG #2: a recording-based template whose run-inputs are the recording's runtime
// params (from_Date/to_Date) PLUS one param with NO i18n key (branch_code) — used to
// prove the humanized display fallback (never a raw "runNew.hint.branch_code" key).
const RECORDING_WF = {
  id: "wf_e5277286c1a2",
  name: "Tải báo cáo từ cổng",
  description: "",
  inputs: [
    { name: "from_Date", type: "date", required: true, description: "From Date" },
    { name: "to_Date", type: "date", required: true, description: "To Date" },
    { name: "branch_code", type: "string", required: true, description: "Branch Code" },
  ],
  required_sessions: [],
};

// Bugfix-v2 (wf_fc501dcd01c5 "FS_L_DSTax_Bi_L2"): a fetch-recording template whose
// browser-recording is NOT YET taught. The BE corrects the inputs to from_Date/to_Date
// (type "date", NO garbage `table` upload input) and surfaces the untaught recording in
// `pending_recordings`. The run form must (a) render date pickers, (b) show the teach
// banner + "Dạy ngay" CTA, and (c) gate the Run button until the recording is taught.
const PENDING_RECORDING_WF = {
  id: "wf_fc501dcd01c5",
  name: "FS_L_DSTax_Bi_L2",
  description: "",
  inputs: [
    { name: "from_Date", type: "date", required: true, description: "From Date" },
    { name: "to_Date", type: "date", required: true, description: "To Date" },
  ],
  required_sessions: [],
  pending_recordings: [
    { step_id: "agent_fetch", agent_id: "an_khai", recording_id: "rec_pending_agent_fetch" },
  ],
};

// ─── Helpers ─────────────────────────────────────────────────────────────────

function renderRunNew(RunNew: React.ComponentType) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
        <MemoryRouter initialEntries={["/workflows/wf_1/run"]}>
          <Routes>
            <Route path="/workflows/:id/run" element={<RunNew />} />
          </Routes>
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

// ─── Tests ───────────────────────────────────────────────────────────────────

describe("RunNew — generic (no required sessions) workflow", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    workflowSpy.mockResolvedValue(GENERIC_WF);
  });

  it("renders a runnable form without the session gate, then runs with plain inputs", async () => {
    const user = userEvent.setup();
    renderRunNew(RunNew);

    // Heading present.
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });

    // No session-readiness panel, no live-mode toggle (those are tax-specific).
    expect(screen.queryByText(viMessages["runNew.sessions.title"])).not.toBeInTheDocument();
    expect(screen.queryByText(viMessages["runNew.liveMode.title"])).not.toBeInTheDocument();
    // The generic "no external sessions" note is shown instead.
    expect(screen.getByText(viMessages["runNew.v2.noSessions"])).toBeInTheDocument();

    // Fill the required run-level input (report_date is a required date field the
    // form now surfaces) — d0de165 made run-level inputs first-class, so the start
    // button stays disabled until every required input is provided. BUG #2: the label
    // is now HUMANIZED ("Report Date") not the raw id; match the humanized label.
    const dateInput = screen.getByLabelText(/Report Date/);
    await user.type(dateInput, "15/03/2026");
    await user.tab(); // blur → commits the value into the form

    // Advance to confirm (params → confirm only) and run.
    await user.click(screen.getByRole("button", { name: viMessages["runNew.action.next"] }));
    const startBtn = await screen.findByRole("button", { name: viMessages["runNew.action.start"] });
    expect(startBtn).toBeEnabled();
    await user.click(startBtn);

    await waitFor(() => expect(startRunSpy).toHaveBeenCalledTimes(1));
    const [, inputs] = startRunSpy.mock.calls[0];
    // Plain inputs only — no tax-specific cqt/bi/einvoice payload.
    expect(inputs).not.toHaveProperty("cqt_session_keys");
    expect(inputs).not.toHaveProperty("bi_session_key");
    expect(inputs).not.toHaveProperty("einvoice_session_key");
    expect(navigateSpy).toHaveBeenCalledWith("/runs/run_123");
  });
});

describe("RunNew — tax-reconciliation (session-requiring) workflow", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    workflowSpy.mockResolvedValue(TAX_WF);
  });

  it("keeps the session-readiness gate and live-mode toggle", async () => {
    renderRunNew(RunNew);
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    // Session-gated flow stays active.
    expect(screen.getByText(viMessages["runNew.liveMode.title"])).toBeInTheDocument();
    expect(screen.getByText(viMessages["runNew.sessions.title"])).toBeInTheDocument();
    // No generic note for the tax flow.
    expect(screen.queryByText(viMessages["runNew.v2.noSessions"])).not.toBeInTheDocument();
  });
});

describe("RunNew — rerun-whole prefill from router state (issue #8 Fix 5)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    workflowSpy.mockResolvedValue(GENERIC_WF);
  });

  function renderWithState(state: Record<string, unknown>) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    return render(
      <QueryClientProvider client={qc}>
        <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
          <MemoryRouter initialEntries={[{ pathname: "/workflows/wf_1/run", state }]}>
            <Routes>
              <Route path="/workflows/:id/run" element={<RunNew />} />
            </Routes>
          </MemoryRouter>
        </IntlProvider>
      </QueryClientProvider>,
    );
  }

  it("prefills declared inputs from prefillInputs and strips internal wiring keys", async () => {
    const user = userEvent.setup();
    renderWithState({
      prefillInputs: {
        report_date: "2026-05-01",
        // Internal wiring keys MUST be stripped (not declared inputs anyway).
        _session_agent_map: { sess_x: "agent_y" },
        _run_chain: "fptshop",
        chain: "fptshop",
      },
    });

    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });

    // Running re-confirms through the gate; the started payload carries the
    // prefilled declared input but NOT the stripped internal keys (the server
    // re-derives the binding/chain). This proves prefillInputs hydrated `values`.
    await user.click(screen.getByRole("button", { name: viMessages["runNew.action.next"] }));
    const startBtn = await screen.findByRole("button", { name: viMessages["runNew.action.start"] });
    await user.click(startBtn);
    await waitFor(() => expect(startRunSpy).toHaveBeenCalledTimes(1));
    const [, inputs] = startRunSpy.mock.calls[0];
    expect(inputs).toHaveProperty("report_date", "2026-05-01");
    expect(inputs).not.toHaveProperty("_session_agent_map");
    expect(inputs).not.toHaveProperty("_run_chain");
    expect(inputs).not.toHaveProperty("chain");
  });
});

describe("RunNew — partial (BI-only) session-requiring workflow", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    workflowSpy.mockResolvedValue(BI_ONLY_WF);
    listSessionsSpy.mockResolvedValue([BI_SESSION]);
  });

  it("gates on only the declared session and sends only its key — no cqt/einvoice deref", async () => {
    const user = userEvent.setup();
    renderRunNew(RunNew);
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    // Session panel shows ONLY the BI row — not CQT (HNI/HCM/DAG) or einvoice.
    expect(screen.getByText(viMessages["sessions.system.bi_report"])).toBeInTheDocument();
    expect(screen.queryByText(viMessages["sessions.entity.HNI"])).not.toBeInTheDocument();
    expect(screen.queryByText(viMessages["sessions.system.einvoice"])).not.toBeInTheDocument();

    // BI is captured → gate satisfied → run (live mode: params → confirm).
    await user.click(screen.getByRole("button", { name: viMessages["runNew.action.next"] }));
    const startBtn = await screen.findByRole("button", { name: viMessages["runNew.action.start"] });
    expect(startBtn).toBeEnabled();
    await user.click(startBtn);

    await waitFor(() => expect(startRunSpy).toHaveBeenCalledTimes(1));
    const [, inputs] = startRunSpy.mock.calls[0];
    // Only the declared BI key — no cqt/einvoice payload for an undeclared portal.
    expect(inputs).toHaveProperty("bi_session_key", "sess_bi_live");
    expect(inputs).not.toHaveProperty("cqt_session_keys");
    expect(inputs).not.toHaveProperty("einvoice_session_key");
    expect(inputs).toHaveProperty("live_mode", true);
  });
});

describe("RunNew — recording run-params surfaced (BUG #2)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    workflowSpy.mockResolvedValue(RECORDING_WF);
  });

  it("renders a field per required recording param", async () => {
    renderRunNew(RunNew);
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    // A labelled input field per param. from_Date/to_Date have i18n labels (vi);
    // branch_code has NO i18n key → it must still render, labelled by the humanized
    // name, NOT the raw id. getByLabelText resolves the <Label htmlFor> association;
    // match with a regex so the trailing required "*" doesn't break the lookup.
    expect(screen.getByLabelText(new RegExp(viMessages["runNew.label.from_Date"]))).toBeInTheDocument();
    expect(screen.getByLabelText(new RegExp(viMessages["runNew.label.to_Date"]))).toBeInTheDocument();
    expect(screen.getByLabelText(/Branch Code/)).toBeInTheDocument();
  });

  it("never shows a raw runNew.hint.* / runNew.label.* message key", async () => {
    const { container } = renderRunNew(RunNew);
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    // The whole rendered tree must not contain a leaked react-intl key id.
    expect(container.textContent).not.toMatch(/runNew\.hint\./);
    expect(container.textContent).not.toMatch(/runNew\.label\./);
    // And the param with no i18n key shows its HUMANIZED label, not the bare id.
    expect(container.textContent).toContain("Branch Code");
    expect(screen.queryByText("branch_code")).not.toBeInTheDocument();
  });
});

describe("RunNew — untaught fetch-recording template (Bugfix-v2, wf_fc501dcd01c5)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    workflowSpy.mockResolvedValue(PENDING_RECORDING_WF);
  });

  it("shows the untaught-recording banner with a Dạy ngay teach link", async () => {
    renderRunNew(RunNew);
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    // Banner present with the localized title + a humanized count in the body.
    const banner = screen.getByTestId("pending-recording-banner");
    expect(banner).toBeInTheDocument();
    expect(banner.textContent).toContain(viMessages["runNew.v2.pendingRecording.title"]);
    // Body interpolates n=1 → "1 tác nhân ghi-trình-duyệt" (plural-one branch).
    expect(banner.textContent).toContain("1 tác nhân ghi-trình-duyệt");
    // The teach CTA navigates to the recording studio for the untaught agent.
    const teachBtn = screen.getAllByRole("button", {
      name: viMessages["runNew.v2.pendingRecording.teachNow"],
    })[0];
    await userEvent.click(teachBtn);
    expect(navigateSpy).toHaveBeenCalledWith("/builder/agents/an_khai/recording-studio");
  });

  it("renders from_Date/to_Date as date pickers (not plain textboxes) and NO garbage table input", async () => {
    renderRunNew(RunNew);
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    // Each date input is a DatePicker: text input with the dd/MM/yyyy pattern + a
    // calendar-open button — NOT a bare textbox. The old garbage `table`/upload input
    // must be absent (no FileDrop, no upload affordance for a recording-fetch agent).
    const fromDate = screen.getByLabelText(new RegExp(viMessages["runNew.label.from_Date"]));
    const toDate = screen.getByLabelText(new RegExp(viMessages["runNew.label.to_Date"]));
    expect(fromDate).toHaveAttribute("pattern", "\\d{2}/\\d{2}/\\d{4}");
    expect(fromDate).toHaveAttribute("placeholder", "dd/MM/yyyy");
    expect(toDate).toHaveAttribute("pattern", "\\d{2}/\\d{2}/\\d{4}");
    // Two calendar-open buttons (one per date picker) confirm the date-picker render.
    expect(screen.getAllByRole("button", { name: "Mở lịch" })).toHaveLength(2);
    // No raw i18n key leaks anywhere in the rendered tree.
    expect(document.body.textContent).not.toMatch(/runNew\.v2\.pendingRecording\./);
    expect(document.body.textContent).not.toMatch(/runNew\.label\./);
  });

  it("gates the Run button while the recording is untaught", async () => {
    const user = userEvent.setup();
    renderRunNew(RunNew);
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    // Advance to the confirm step (params → confirm).
    await user.click(screen.getByRole("button", { name: viMessages["runNew.action.next"] }));
    const startBtn = await screen.findByRole("button", { name: viMessages["runNew.action.start"] });
    // Run is DISABLED — the untaught recording blocks the run.
    expect(startBtn).toBeDisabled();
    // The block reason is surfaced next to the disabled button.
    expect(screen.getByText(viMessages["runNew.v2.pendingRecording.blocked"])).toBeInTheDocument();
    // Clicking does nothing (no run dispatched) even if forced.
    await user.click(startBtn);
    expect(startRunSpy).not.toHaveBeenCalled();
  });
});

describe("RunNew — file upload inputs render a FileDrop (not a text field)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    workflowSpy.mockResolvedValue(UPLOAD_WF);
  });

  it("renders a FileDrop for a type:file AND a source:upload (type table) input", async () => {
    const { container } = renderRunNew(RunNew);
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    // Both uploads render a FileDrop → two hidden <input type="file"> + two dropzone
    // placeholders. The single-file "table"+source:upload input is NOT drawn as text.
    expect(container.querySelectorAll('input[type="file"]')).toHaveLength(2);
    expect(screen.getAllByText(viMessages["filedrop.placeholder"])).toHaveLength(2);
    // The genuine non-upload input (date) is still a normal field, not a FileDrop.
    expect(screen.getByLabelText(/Report Date/)).toBeInTheDocument();
    // Neither upload name leaks as a plain textbox value control.
    expect(screen.queryByRole("textbox", { name: /CQT file/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /BI file/ })).not.toBeInTheDocument();
  });

  it("accepts a STRING accept glob without crashing and normalizes it to extensions", async () => {
    // Regression: backend sends accept as a string ("*.xlsx,*.csv"); a bare
    // accept.join() threw "accept.join is not a function" and crashed the page.
    const { container } = renderRunNew(RunNew);
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    // Page did NOT crash into the error boundary.
    expect(screen.queryByText(/Đã xảy ra lỗi khi tải trang/)).not.toBeInTheDocument();
    // The cqt_file input's accept glob "*.xlsx,*.csv" is normalized to ".xlsx,.csv".
    const cqtFileInput = container.querySelector('#file-cqt_file[type="file"]') as HTMLInputElement | null;
    expect(cqtFileInput).not.toBeNull();
    expect(cqtFileInput!.getAttribute("accept")).toBe(".xlsx,.csv");
  });

  it("associates a missing required upload error with the actual file input", async () => {
    const { container } = renderRunNew(RunNew);
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument());
    const cqtFileInput = container.querySelector('#file-cqt_file[type="file"]') as HTMLInputElement;
    expect(cqtFileInput).toHaveAttribute("aria-invalid", "true");
    const describedBy = cqtFileInput.getAttribute("aria-describedby")?.split(" ") ?? [];
    expect(describedBy).toHaveLength(2);
    expect(document.getElementById(describedBy[0])).toBeInTheDocument();
    expect(document.getElementById(describedBy[1])?.textContent).toBe(viMessages["runNew.v2.missingRequired"]);
  });
});

// Seam/contract: the agent_spec schema types enum `values` as an array with
// UNCONSTRAINED items. RunNew must render options WITHOUT crashing regardless of
// item shape (string, number, or object) — the same tolerant-consumer contract as
// `accept`. This guards the enum equivalent of the accept.join crash class.
describe("RunNew — enum values are rendered tolerantly (schema: array of anything)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  async function openParams() {
    renderRunNew(RunNew);
    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    });
    // Never crashes into the error boundary.
    expect(screen.queryByText(/Đã xảy ra lỗi khi tải trang/)).not.toBeInTheDocument();
  }

  it("renders string[] enum options (the normal template shape)", async () => {
    workflowSpy.mockResolvedValue({
      id: "wf_enum_str", name: "Enum string", description: "",
      inputs: [{ name: "chain", type: "enum", required: true, values: ["fptshop", "longchau"] }],
      required_sessions: [],
    });
    await openParams();
    const user = userEvent.setup();
    await user.click(screen.getByRole("combobox"));
    expect(await screen.findByRole("option", { name: "fptshop" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "longchau" })).toBeInTheDocument();
  });

  it("does NOT crash on non-string enum items (number/object) and coerces to strings", async () => {
    workflowSpy.mockResolvedValue({
      id: "wf_enum_mixed", name: "Enum mixed", description: "",
      inputs: [{
        name: "year", type: "enum", required: true,
        // number + object items — schema-permitted but previously would throw when
        // used as a React child/key. Objects coerce via their `value`/`label` field.
        values: [2024, { value: "2025", label: "Năm 2025" }, "auto"],
      }],
      required_sessions: [],
    });
    await openParams();
    const user = userEvent.setup();
    await user.click(screen.getByRole("combobox"));
    expect(await screen.findByRole("option", { name: "2024" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "2025" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "auto" })).toBeInTheDocument();
  });
});
