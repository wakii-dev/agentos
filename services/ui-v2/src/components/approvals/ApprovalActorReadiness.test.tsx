/**
 * Khung vàng "người phụ trách chưa đăng ký PAT" (#2156, spec ams-w1-02-aegis R-13/R-14):
 * component, bộ đọc `actor_readiness`, và khoá nút Đồng ý trong hộp quyết định.
 */
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalActorReadiness } from "@/components/approvals/ApprovalActorReadiness";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { actorReadinessOf, connectionsPathFor, isWaitingForActor } from "@/lib/approvalActorReadiness";
import type { Approval } from "@/lib/approvalsApi";

const GAP = { actor: "anhhh30 (AnhHH30@fpt.com)", system: "jira", system_label: "Jira" };

function approvalWith(extra: Record<string, unknown>): Approval {
  return {
    approval_id: "ap_pat", run_id: "run_pat", step_id: "s05_approval", status: "pending",
    payload: { title: "Gắn Monitor TADS-1" }, ...extra,
  } as Approval;
}

const WAITING = approvalWith({ actor_readiness: { ready: false, missing: [GAP] } });

function withProviders(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>,
  );
}

describe("actorReadinessOf — đọc phòng thủ", () => {
  it("khoá vắng / sai kiểu ⇒ null (UI như cũ)", () => {
    expect(actorReadinessOf(approvalWith({}))).toBeNull();
    expect(actorReadinessOf(approvalWith({ actor_readiness: "no" }))).toBeNull();
    expect(actorReadinessOf(approvalWith({ actor_readiness: { missing: [GAP] } }))).toBeNull();
    expect(isWaitingForActor(approvalWith({}))).toBe(false);
  });

  it("bỏ phần tử sai hình dạng; thiếu nhãn hệ thống ⇒ dùng khoá hệ thống", () => {
    const got = actorReadinessOf(approvalWith({ actor_readiness: {
      ready: false, missing: [GAP, { actor: "" }, 7, { actor: "b", system: "conf" }],
    } }));
    expect(got).toEqual({ ready: false, missing: [GAP, { actor: "b", system: "conf", system_label: "conf" }] });
  });

  it("đích Kết nối của tôi chọn sẵn hệ thống", () => {
    expect(connectionsPathFor("jira")).toBe("/my-connections?system=jira");
    expect(connectionsPathFor("")).toBe("/my-connections");
  });
});

describe("ApprovalActorReadiness — khung vàng", () => {
  it("ready=false ⇒ khung vàng (token status-warn) nêu người + hệ thống + link đăng ký", () => {
    withProviders(<ApprovalActorReadiness approval={WAITING} />);
    const box = screen.getByTestId("actor-readiness");
    expect(box.getAttribute("role")).toBe("alert");
    expect(box.className).toContain("bg-status-warn-bg");
    expect(box.className).toContain("text-status-warn");
    expect(box.textContent).toContain("anhhh30 (AnhHH30@fpt.com)");
    expect(box.textContent).toContain("Jira");
    expect(box.textContent).toContain("«Chờ duyệt»");
    const link = screen.getByRole("link", { name: "Kết nối của tôi" });
    expect(link.getAttribute("href")).toBe("/my-connections?system=jira");
  });

  it("ready=false nhưng không nêu được ai ⇒ vẫn có câu hướng dẫn chung", () => {
    withProviders(<ApprovalActorReadiness approval={approvalWith({ actor_readiness: { ready: false, missing: [] } })} />);
    expect(screen.getByRole("link", { name: "Kết nối của tôi" }).getAttribute("href")).toBe("/my-connections");
  });

  it.each([
    ["ready=true", approvalWith({ actor_readiness: { ready: true, missing: [] } })],
    ["khoá vắng", approvalWith({})],
  ])("%s ⇒ không render", (_name, approval) => {
    const { container } = withProviders(<ApprovalActorReadiness approval={approval} />);
    expect(container.querySelector("[data-testid='actor-readiness']")).toBeNull();
  });
});

describe("Hộp quyết định — khoá Đồng ý khi chờ PAT", () => {
  function renderDialog(approval: Approval) {
    const onDecide = vi.fn();
    withProviders(<ApprovalDecisionDialog approval={approval} onClose={vi.fn()} onDecide={onDecide} />);
    return onDecide;
  }
  const approve = () => screen.getByRole("button", { name: "Đồng ý duyệt" }) as HTMLButtonElement;

  it("ready=false ⇒ Đồng ý disabled, Từ chối vẫn bấm được", () => {
    renderDialog(WAITING);
    expect(screen.getByTestId("actor-readiness")).toBeTruthy();
    expect(approve().disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Từ chối" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("ready=true / khoá vắng ⇒ Đồng ý như cũ", () => {
    const onDecide = renderDialog(approvalWith({ actor_readiness: { ready: true, missing: [] } }));
    expect(screen.queryByTestId("actor-readiness")).toBeNull();
    fireEvent.click(approve());
    expect(onDecide).toHaveBeenCalledWith("approved", "", undefined);
  });

  it("đổi người ở ô sửa ⇒ mở lại Đồng ý và gửi kèm ô đã đổi (AD-W2-14)", () => {
    const onDecide = renderDialog(approvalWith({
      actor_readiness: { ready: false, missing: [GAP] },
      editable_inputs: [{ name: "monitor", type: "text", label: "Monitor", required: false, value: "anhhh30" }],
    }));
    expect(approve().disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Monitor"), { target: { value: "nguoikhac" } });
    expect(approve().disabled).toBe(false);
    fireEvent.click(approve());
    expect(onDecide).toHaveBeenCalledWith("approved", "", { monitor: "nguoikhac" });
  });
});
