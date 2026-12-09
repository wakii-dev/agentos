/**
 * Kích hoạt phải có nhân viên số chủ (spec v3-teach-byot O-1 · O-7).
 *
 * Test đỏ khi gỡ đúng luật: nếu bỏ điều kiện `ownerReady` trong
 * `TeachActivatePanel`, test đầu tiên đỏ (nút kích hoạt bật khi chưa chọn ai) —
 * đúng cái mà một quy trình vô chủ sẽ gây ra ở O-3/O-4.
 *
 * Harness dựng CHÍNH `teachReducer` (TD-0583): bảng kích hoạt không còn `useState`,
 * nó đọc `state.form` và ghi `FORM_CHANGED` — nên các test dưới đi qua writer thật,
 * giống trang Dạy việc.
 *
 * Từ spec `ui-ux-polish-wave-2` R-A4 nút "Kích hoạt quy trình" + dòng lý do khoá nằm ở thanh dưới
 * (`TeachStepActions`) chứ không trong bảng: Harness dựng cả hai trên CÙNG `state.form` (như
 * `TeachDraftSteps`), nên các khẳng định hành vi nút/lý do giữ nguyên, chỉ đổi chỗ dựng.
 */
import { useEffect, useReducer } from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { TeachActivatePanel, type TeachActivatePanelProps } from "@/components/teach/TeachActivatePanel";
import { TeachStepActions } from "@/components/teach/TeachStepActions";
import { groupOwnerCandidates, groupDomains, ownerSubtitle } from "@/components/teach/teachOwners";
import {
  initialTeachState, teachReducer, type TeachFormState, type TeachState,
} from "@/components/teach/teachReducer";
import type { ActivateInput } from "@/components/teach/useTeachSession";
import type { OwnerCandidates } from "@/components/wizard/ownerCandidates";
import type { TeachDraft, TeachTrialVerdict } from "@/lib/teachApi";
import type { Worker } from "@/lib/workforceApi";

function worker(partial: Partial<Worker> & { worker_id: string; display_name: string }): Worker {
  return {
    job_role: null, org_unit: null, owner_sub: null, manager_sub: null,
    visibility: "tenant", workplace: "cluster", delegation_level: 2, status: "active",
    workflows: [], usage: null, open_issues: 0, created_at: null, updated_at: null,
    ...partial,
  };
}

const AN_DOI_SOAT = worker({
  worker_id: "wk_1", display_name: "An Đối Soát",
  job_role: { id: "jr_1", name: "Chuyên viên đối soát" },
  org_unit: { id: "ou_1", slug: "finance-reconciliation", name: "Bộ phận Đối soát", path: ["Khối Tài chính"] },
});
const AN_KHO = worker({
  worker_id: "wk_2", display_name: "An Kho",
  org_unit: { id: "ou_2", slug: "retail-stores", name: "Phòng Vận hành cửa hàng", path: [] },
});
const AN_NGHI = worker({ worker_id: "wk_3", display_name: "An Đã Nghỉ", status: "archived" });

function owners(partial: Partial<OwnerCandidates> = {}): OwnerCandidates {
  return {
    candidates: [AN_DOI_SOAT, AN_KHO], viewerGroups: ["finance.tax_lead"], loading: false,
    error: null, truncated: false, query: "", setQuery: vi.fn(), ...partial,
  };
}

/** Bản nháp có 1 bước + chạy thử đạt ⇒ cổng `activationReadiness` mở; `trial: null` ⇒ "chưa chạy thử". */
const READY_DRAFT: TeachDraft = {
  session_id: "tsess_1", team_proposal: { skills: [{ id: "report_0", name: "Báo cáo", skill_type: "report" }] },
};
const PASS_TRIAL: TeachTrialVerdict = { overall_status: "pass", results: [] };

type HarnessProps = Partial<Omit<TeachActivatePanelProps, "form" | "onFormChange">> & {
  /** Kết quả chạy thử đưa cho thanh dưới (mặc định đạt). */
  trial?: TeachTrialVerdict | null;
  onActivate?: (input: ActivateInput) => void;
  /** Bản nháp server — đổi prop ⇒ `HYDRATE` (như `useTeachSession` làm khi query trả về). */
  draft?: TeachDraft;
  /** `state.form` ban đầu — vd lựa chọn đã làm ở bước 4 của biểu mẫu dự phòng. */
  initialForm?: Partial<TeachFormState>;
  onState?: (state: TeachState) => void;
};

const QUERY_CLIENT = new QueryClient({ defaultOptions: { queries: { retry: false } } });

function Harness({ draft, initialForm, onState, trial = PASS_TRIAL, onActivate = vi.fn(), ...props }: HarnessProps) {
  const [state, dispatch] = useReducer(teachReducer, {
    ...initialTeachState, form: { ...initialTeachState.form, ...initialForm },
  });
  useEffect(() => {
    if (draft) dispatch({ type: "HYDRATE", draft });
  }, [draft]);
  useEffect(() => onState?.(state), [state, onState]);
  // Bộ chọn lịch dùng chung đọc xem trước bằng TanStack Query (tắt khi chưa có quy trình).
  return (
    <QueryClientProvider client={QUERY_CLIENT}>
    <TeachActivatePanel
      form={state.form}
      onFormChange={(patch) => dispatch({ type: "FORM_CHANGED", patch })}
      owners={owners()}
      activating={false}
      activateError={null}
      {...props}
    />
    <TeachStepActions
      step="activate" draft={READY_DRAFT} trial={trial} trialStale={false} trialRunning={false}
      activating={props.activating ?? false} form={state.form} onGo={vi.fn()} onRunTrial={vi.fn()} onActivate={onActivate}
    />
    </QueryClientProvider>
  );
}

const DRAFT: TeachDraft = { session_id: "tsess_1", name: "Đối soát sổ phụ MB" };

function renderPanel(overrides: HarnessProps = {}) {
  const onActivate = vi.fn();
  const view = render(<Harness draft={DRAFT} onActivate={onActivate} {...overrides} />);
  return { onActivate, ...view };
}

describe("TeachActivatePanel — chủ sở hữu là BẮT BUỘC", () => {
  it("chưa chọn nhân viên số ⇒ nút kích hoạt bị khoá và nói rõ lý do", () => {
    renderPanel();
    expect(screen.getByRole("button", { name: /Kích hoạt quy trình/ })).toHaveProperty("disabled", true);
    expect(screen.getByTestId("teach-activate-blocked").textContent).toContain(
      "Hãy chọn nhân viên số phụ trách",
    );
  });

  it("chọn xong ⇒ kích hoạt gửi đúng worker_id và chế độ chạy", async () => {
    const user = userEvent.setup();
    const { onActivate } = renderPanel();

    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    const activate = screen.getByRole("button", { name: /Kích hoạt quy trình/ });
    expect(activate).toHaveProperty("disabled", false);
    await user.click(activate);

    expect(onActivate).toHaveBeenCalledWith({
      worker_id: "wk_1",
      workflow_name: "Đối soát sổ phụ MB",
      schedule_mode: "manual",
    });
  });

  it("chọn tự chạy theo lịch ⇒ gửi kèm lịch là cron 5 trường (R-12)", async () => {
    const user = userEvent.setup();
    const { onActivate } = renderPanel();

    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    await user.click(screen.getByRole("radio", { name: "Tự chạy theo lịch" }));
    await user.click(screen.getByRole("button", { name: /Kích hoạt quy trình/ }));

    expect(onActivate).toHaveBeenCalledWith(
      expect.objectContaining({ schedule_mode: "auto", schedule: "0 7 * * *", timezone: "Asia/Ho_Chi_Minh" }),
    );
  });

  it("múi giờ chọn ở bộ lịch đi cùng lần kích hoạt (R-12, B-2)", async () => {
    const user = userEvent.setup();
    const { onActivate } = renderPanel();
    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    await user.click(screen.getByRole("radio", { name: "Tự chạy theo lịch" }));
    await user.selectOptions(screen.getByLabelText("Múi giờ"), "Asia/Tokyo");
    await user.click(screen.getByRole("button", { name: /Kích hoạt quy trình/ }));
    expect(onActivate).toHaveBeenLastCalledWith(expect.objectContaining({ schedule: "0 7 * * *", timezone: "Asia/Tokyo" }));
  });

  it("tên rỗng ⇒ khoá, và nói đúng việc còn thiếu", async () => {
    const user = userEvent.setup();
    renderPanel({ draft: { session_id: "tsess_1" } });
    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    expect(screen.getByRole("button", { name: /Kích hoạt quy trình/ })).toHaveProperty("disabled", true);
    expect(screen.getByTestId("teach-activate-blocked").textContent).toContain("đặt tên");
  });

  it("chưa đủ điều kiện (chưa chạy thử) ⇒ hiện đúng lý do từ cổng kích hoạt", async () => {
    const user = userEvent.setup();
    renderPanel({ trial: null });
    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    expect(screen.getByRole("button", { name: /Kích hoạt quy trình/ })).toHaveProperty("disabled", true);
    expect(screen.getByTestId("teach-activate-blocked").textContent).toContain("Hãy chạy thử một lần trước khi kích hoạt.");
  });

  it("không có nhân viên số nào ⇒ chỉ đường tạo, không để người dùng bế tắc", () => {
    renderPanel({ owners: owners({ candidates: [] }) });
    expect(screen.getByText(/Chưa có nhân viên số nào để giao/)).toBeTruthy();
  });

  it("nhân viên số đã lưu trữ KHÔNG xuất hiện trong danh sách chọn", () => {
    renderPanel({ owners: owners({ candidates: [AN_DOI_SOAT, AN_NGHI] }) });
    expect(screen.queryByRole("radio", { name: /An Đã Nghỉ/ })).toBeNull();
  });
});

describe("teachOwners — gợi ý theo bộ phận", () => {
  it("cùng khối chức năng với nhóm người dùng thì được xếp vào mục gợi ý", () => {
    const groups = groupOwnerCandidates([AN_DOI_SOAT, AN_KHO], ["finance.tax_lead"]);
    expect(groups[0]).toMatchObject({ kind: "suggested", label: "Gợi ý theo bộ phận của bạn" });
    expect(groups[0].workers.map((w) => w.worker_id)).toEqual(["wk_1"]);
    expect(groups[1].workers.map((w) => w.worker_id)).toEqual(["wk_2"]);
  });

  it("không khớp được thì vẫn hiện TẤT CẢ (heuristic không được làm mất lựa chọn)", () => {
    const groups = groupOwnerCandidates([AN_DOI_SOAT, AN_KHO], ["hr.operator"]);
    expect(groups).toHaveLength(1);
    expect(groups[0].kind).toBe("other");
    expect(groups[0].workers).toHaveLength(2);
  });

  it("nhóm được chuẩn hoá về khối chức năng, bỏ trùng và tiền tố /", () => {
    expect(groupDomains(["/finance.tax_lead", "finance.operator", "hr.lead", ""]))
      .toEqual(["finance", "hr"]);
    expect(groupDomains(undefined)).toEqual([]);
  });

  it("dòng mô tả bỏ phần trống, không để lại dấu phân cách lẻ", () => {
    expect(ownerSubtitle(AN_DOI_SOAT)).toBe("Chuyên viên đối soát · Bộ phận Đối soát");
    expect(ownerSubtitle(AN_KHO)).toBe("Phòng Vận hành cửa hàng");
  });
});

/**
 * Gợi ý tên quy trình tới SAU khi mount (bản nháp nạp bất đồng bộ).
 *
 * Trước TD-0583 bảng giữ `useState(defaultName)` + một đoạn đồng bộ tay; nay tên là
 * `state.form.name` và gợi ý tới qua `HYDRATE` (`hydratedForm`), field người dùng đã
 * sửa thì giữ (`formEdits.name`). E2E `e2e/teach.spec.ts` ("kích hoạt BẮT BUỘC chọn
 * nhân viên số chủ") bắt lỗi "ô tên mãi rỗng" trên cụm thật; test này chốt nhanh.
 */
describe("TeachActivatePanel — tên gợi ý đến sau khi mount", () => {
  const field = () => screen.getByLabelText("Tên quy trình") as HTMLInputElement;

  it("bản nháp nạp xong ⇒ ô tên nhận gợi ý", () => {
    const { rerender } = render(<Harness />);
    expect(field().value).toBe("");
    rerender(<Harness draft={{ session_id: "tsess_1", name: "Đối soát sổ phụ MB hằng ngày" }} />);
    expect(field().value).toBe("Đối soát sổ phụ MB hằng ngày");
  });

  it("người dùng đã tự đặt tên ⇒ gợi ý đến sau KHÔNG ghi đè", async () => {
    const { rerender } = render(<Harness />);
    await userEvent.type(field(), "Tên tôi tự đặt");
    rerender(<Harness draft={{ session_id: "tsess_1", name: "Gợi ý của hệ thống" }} />);
    expect(field().value).toBe("Tên tôi tự đặt");
  });
});

/**
 * TD-0583 — MỘT nguồn sự thật cho biểu mẫu kích hoạt (rules §3.4 INV-1).
 * Đỏ khi bảng quay lại giữ `useState` riêng: lựa chọn đã làm ở bước 4 của biểu mẫu
 * dự phòng (cùng `state.form`) không hiện ở đây, và chọn ở đây không về reducer.
 */
describe("TeachActivatePanel — đọc/ghi state.form của teachReducer", () => {
  it("nhân viên số đã chọn ở biểu mẫu dự phòng ⇒ bảng kích hoạt thấy ngay", () => {
    renderPanel({ initialForm: {
      workerId: "wk_2", scheduleMode: "auto", scheduleTime: "09:30",
      schedule: { cron: "30 9 * * *", timezone: "Asia/Ho_Chi_Minh" },
    } });
    expect((screen.getByRole("radio", { name: /An Kho/ }) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByRole("radio", { name: "Tự chạy theo lịch" }) as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText("Giờ chạy") as HTMLInputElement).value).toBe("09:30");
    expect(screen.getByRole("button", { name: /Kích hoạt quy trình/ })).toHaveProperty("disabled", false);
  });

  it("chọn ở bảng kích hoạt ⇒ ghi về reducer (FORM_CHANGED), không giữ bản sao", async () => {
    const user = userEvent.setup();
    let latest: TeachState | null = null;
    renderPanel({ onState: (state) => { latest = state; } });
    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    await user.click(screen.getByRole("radio", { name: "Tự chạy theo lịch" }));
    expect(latest!.form.workerId).toBe("wk_1");
    expect(latest!.form.scheduleMode).toBe("auto");
    expect(latest!.formEdits.schedule).toBe(true);
  });
});

/** TD-0566 — nút khoá phải đọc kèm LÝ DO (trình đọc màn hình). */
describe("TeachActivatePanel — aria-describedby", () => {
  it("nút khoá trỏ tới dòng lý do; đủ điều kiện thì bỏ", async () => {
    const user = userEvent.setup();
    renderPanel();
    const button = () => screen.getByRole("button", { name: /Kích hoạt quy trình/ });
    const describedBy = button().getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(describedBy ?? "")?.textContent).toContain("Hãy chọn nhân viên số phụ trách");

    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    expect(button().getAttribute("aria-describedby")).toBeNull();
  });
});

/**
 * TD-0533 — danh sách ứng viên KHÔNG được cắt im lặng. Đỏ khi gỡ nhánh `truncated`
 * khỏi `TeachOwnerPicker`: server báo còn nữa mà bộ chọn vẫn trông như đầy đủ.
 */
describe("TeachOwnerPicker — danh sách chưa đủ", () => {
  it("server báo has_more ⇒ nói rõ chưa hiện hết + mở ô tìm, gõ thì gửi lên hook", async () => {
    const setQuery = vi.fn();
    renderPanel({ owners: owners({ truncated: true, setQuery }) });
    expect(screen.getByTestId("teach-owner-truncated").textContent).toContain("chưa hiện hết");
    await userEvent.type(screen.getByLabelText("Tìm nhân viên số theo tên"), "A");
    expect(setQuery).toHaveBeenCalledWith("A");
  });

  it("danh sách đủ và không tìm ⇒ không có ô tìm, không có ghi chú", () => {
    renderPanel();
    expect(screen.queryByLabelText("Tìm nhân viên số theo tên")).toBeNull();
    expect(screen.queryByTestId("teach-owner-truncated")).toBeNull();
  });

  it("tìm không ra ai ⇒ nói không khớp, KHÔNG bảo đi tạo nhân viên số mới", () => {
    renderPanel({ owners: owners({ candidates: [], query: "zzz" }) });
    expect(screen.getByText(/Không tìm thấy nhân viên số nào khớp/)).toBeTruthy();
    expect(screen.queryByText(/Chưa có nhân viên số nào để giao/)).toBeNull();
  });
});

describe("TeachActivatePanel — người nhận FPT Chat (R-15)", () => {
  it("thêm người nhận ⇒ ghi về reducer (state.form.notifyExtras), không giữ bản sao", async () => {
    const user = userEvent.setup();
    let latest: TeachState | null = null;
    renderPanel({ onState: (state) => { latest = state; } });
    await user.type(screen.getByLabelText(/Thêm người nhận/), "ke.toan@congty.vn");
    await user.click(screen.getByRole("button", { name: "Thêm" }));
    expect(latest!.form.notifyExtras).toEqual(["ke.toan@congty.vn"]);
    expect(screen.getByTestId("teach-notify-l3")).toBeTruthy();
  });

  it("bản nháp không có bước gửi tin ⇒ không hiện mục người nhận", () => {
    renderPanel({ hasNotifyStep: false });
    expect(screen.queryByLabelText(/Thêm người nhận/)).toBeNull();
  });
});

describe("TeachActivatePanel — lịch là dữ liệu (R-12)", () => {
  it("mùng 3 hằng tháng 8 giờ ⇒ cron 0 8 3 * *, biểu mẫu dự phòng thấy tháng/08:00", async () => {
    const user = userEvent.setup();
    let latest: TeachState | null = null;
    const { onActivate } = renderPanel({ onState: (state) => { latest = state; } });
    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    await user.click(screen.getByRole("radio", { name: "Tự chạy theo lịch" }));
    const cron = screen.getByLabelText("Biểu thức cron");
    await user.clear(cron);
    await user.type(cron, "0 8 3 * *");
    expect(latest!.form.schedule.cron).toBe("0 8 3 * *");
    expect(latest!.form.scheduleFreq).toBe("monthly");
    expect(latest!.form.scheduleTime).toBe("08:00");
    await user.click(screen.getByRole("button", { name: /Kích hoạt quy trình/ }));
    expect(onActivate).toHaveBeenCalledWith(expect.objectContaining({ schedule: "0 8 3 * *" }));
  });
});
