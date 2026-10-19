/**
 * Kích hoạt phải có nhân viên số chủ (spec v3-teach-byot O-1 · O-7).
 *
 * Test đỏ khi gỡ đúng luật: nếu bỏ điều kiện `ownerReady` trong
 * `TeachActivatePanel`, test đầu tiên đỏ (nút kích hoạt bật khi chưa chọn ai) —
 * đúng cái mà một quy trình vô chủ sẽ gây ra ở O-3/O-4.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TeachActivatePanel } from "@/components/teach/TeachActivatePanel";
import { groupOwnerCandidates, groupDomains, ownerSubtitle } from "@/components/teach/teachOwners";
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

function renderPanel(overrides: Partial<Parameters<typeof TeachActivatePanel>[0]> = {}) {
  const onActivate = vi.fn();
  render(
    <TeachActivatePanel
      defaultName="Đối soát sổ phụ MB"
      candidates={[AN_DOI_SOAT, AN_KHO]}
      viewerGroups={["finance.tax_lead"]}
      loadingCandidates={false}
      candidatesError={null}
      blockedReason=""
      activating={false}
      activateError={null}
      onActivate={onActivate}
      {...overrides}
    />,
  );
  return { onActivate };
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

  it("chọn tự chạy theo lịch ⇒ gửi kèm câu lịch tiếng Việt", async () => {
    const user = userEvent.setup();
    const { onActivate } = renderPanel();

    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    await user.click(screen.getByRole("radio", { name: "Tự chạy theo lịch" }));
    await user.click(screen.getByRole("button", { name: /Kích hoạt quy trình/ }));

    expect(onActivate).toHaveBeenCalledWith(
      expect.objectContaining({ schedule_mode: "auto", schedule: expect.stringContaining("7") }),
    );
  });

  it("tên rỗng ⇒ khoá, và nói đúng việc còn thiếu", async () => {
    const user = userEvent.setup();
    renderPanel({ defaultName: "" });
    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    expect(screen.getByRole("button", { name: /Kích hoạt quy trình/ })).toHaveProperty("disabled", true);
    expect(screen.getByTestId("teach-activate-blocked").textContent).toContain("đặt tên");
  });

  it("chưa đủ điều kiện (chưa chạy thử) ⇒ hiện đúng lý do từ cổng kích hoạt", async () => {
    const user = userEvent.setup();
    renderPanel({ blockedReason: "Hãy chạy thử một lần trước khi kích hoạt." });
    await user.click(screen.getByRole("radio", { name: /An Đối Soát/ }));
    expect(screen.getByRole("button", { name: /Kích hoạt quy trình/ })).toHaveProperty("disabled", true);
    expect(screen.getByTestId("teach-activate-blocked").textContent).toContain("chạy thử");
  });

  it("không có nhân viên số nào ⇒ chỉ đường tạo, không để người dùng bế tắc", () => {
    renderPanel({ candidates: [] });
    expect(screen.getByText(/Chưa có nhân viên số nào để giao/)).toBeTruthy();
  });

  it("nhân viên số đã lưu trữ KHÔNG xuất hiện trong danh sách chọn", () => {
    renderPanel({ candidates: [AN_DOI_SOAT, AN_NGHI] });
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
 * Test đỏ khi gỡ đoạn đồng bộ `suggestedName` trong `TeachActivatePanel`: khi đó
 * `useState(defaultName)` chỉ dùng giá trị khởi tạo (`""`) nên ô tên mãi rỗng và
 * người dùng phải tự nghĩ tên dù hệ thống đã có sẵn một cái. E2E
 * `e2e/teach.spec.ts` ("kích hoạt BẮT BUỘC chọn nhân viên số chủ") bắt đúng lỗi
 * này trên cụm thật; test này chốt lại cho nhanh và không cần cụm.
 */
describe("TeachActivatePanel — tên gợi ý đến sau khi mount", () => {
  it("bản nháp nạp xong ⇒ ô tên nhận gợi ý", () => {
    const { rerender } = render(
      <TeachActivatePanel
        defaultName=""
        candidates={[AN_DOI_SOAT]}
        viewerGroups={undefined}
        loadingCandidates={false}
        candidatesError={null}
        blockedReason=""
        activating={false}
        activateError={null}
        onActivate={vi.fn()}
      />,
    );
    const field = () => screen.getByLabelText("Tên quy trình") as HTMLInputElement;
    expect(field().value).toBe("");

    rerender(
      <TeachActivatePanel
        defaultName="Đối soát sổ phụ MB hằng ngày"
        candidates={[AN_DOI_SOAT]}
        viewerGroups={undefined}
        loadingCandidates={false}
        candidatesError={null}
        blockedReason=""
        activating={false}
        activateError={null}
        onActivate={vi.fn()}
      />,
    );
    expect(field().value).toBe("Đối soát sổ phụ MB hằng ngày");
  });

  it("người dùng đã tự đặt tên ⇒ gợi ý đến sau KHÔNG ghi đè", async () => {
    const props = {
      candidates: [AN_DOI_SOAT], viewerGroups: undefined, loadingCandidates: false,
      candidatesError: null, blockedReason: "", activating: false,
      activateError: null, onActivate: vi.fn(),
    };
    const { rerender } = render(<TeachActivatePanel defaultName="" {...props} />);
    const field = () => screen.getByLabelText("Tên quy trình") as HTMLInputElement;
    await userEvent.type(field(), "Tên tôi tự đặt");

    rerender(<TeachActivatePanel defaultName="Gợi ý của hệ thống" {...props} />);
    expect(field().value).toBe("Tên tôi tự đặt");
  });
});
