/**
 * Khung vàng "Monitor chưa đăng ký PAT" (#2156 + #2259, specs ams-w1-02-aegis R-13/R-14 và
 * ams-w1-02-single-card R-7): component, bộ đọc `actor_readiness`, và khoá cả nút Đồng ý lẫn
 * Từ chối trong hộp quyết định.
 */
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalActorReadiness } from "@/components/approvals/ApprovalActorReadiness";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { actorReadinessOf, connectionsPathFor, isRejectBlocked, isWaitingForActor } from "@/lib/approvalActorReadiness";
import type { Approval } from "@/lib/approvalsApi";

const GAP = { actor: "anhhh30 (AnhHH30@fpt.com)", system: "jira", system_label: "Jira" };

function approvalWith(extra: Record<string, unknown>): Approval {
  return {
    approval_id: "ap_pat", run_id: "run_pat", step_id: "s05_approval", status: "pending",
    payload: { title: "Gắn Monitor TADS-1" }, ...extra,
  } as Approval;
}

const WAITING = approvalWith({ actor_readiness: { ready: false, missing: [GAP] } });
/** Server báo: bước từ chối của phiếu ghi đứng tên Monitor ⇒ Từ chối cũng bị chặn (P2-4). */
const WAITING_REJECT = approvalWith({ actor_readiness: { ready: false, missing: [GAP], reject_blocked: true } });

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
    expect(got).toEqual({
      ready: false, reject_blocked: false,
      missing: [GAP, { actor: "b", system: "conf", system_label: "conf" }],
    });
  });

  it("reject_blocked chỉ true khi server ghi đúng true; không suy từ ready", () => {
    expect(isRejectBlocked(WAITING)).toBe(false);
    expect(isRejectBlocked(WAITING_REJECT)).toBe(true);
    expect(isRejectBlocked(approvalWith({ actor_readiness: { ready: false, missing: [GAP], reject_blocked: "yes" } })))
      .toBe(false);
    expect(isRejectBlocked(approvalWith({}))).toBe(false);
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

  it("reject_blocked=true ⇒ câu chữ nói cả «Đồng ý» lẫn «Từ chối» đang khoá, vẫn nêu người + hệ thống + link", () => {
    withProviders(<ApprovalActorReadiness approval={WAITING_REJECT} />);
    const box = screen.getByTestId("actor-readiness");
    expect(screen.getByRole("heading").textContent).toBe("Chưa duyệt hoặc từ chối được — Monitor chưa đăng ký PAT");
    expect(box.textContent).toContain("Cả Đồng ý duyệt lẫn Từ chối đều bị khoá");
    expect(box.textContent).not.toContain("Từ chối vẫn dùng được");
    expect(box.textContent).toContain("anhhh30 (AnhHH30@fpt.com)");
    expect(box.textContent).toContain("Jira");
    expect(screen.getByRole("link", { name: "Kết nối của tôi" }).getAttribute("href"))
      .toBe("/my-connections?system=jira");
  });

  it("reject_blocked=false ⇒ câu chữ chỉ khoá «Đồng ý», nói Từ chối vẫn dùng được, vẫn nêu người + hệ thống + link", () => {
    withProviders(<ApprovalActorReadiness approval={WAITING} />);
    const box = screen.getByTestId("actor-readiness");
    expect(screen.getByRole("heading").textContent).toBe("Chưa duyệt được — Monitor chưa đăng ký PAT");
    expect(box.textContent).toContain("Đồng ý duyệt bị khoá");
    expect(box.textContent).toContain("Từ chối vẫn dùng được");
    expect(box.textContent).not.toContain("Cả Đồng ý duyệt lẫn Từ chối");
    expect(box.textContent).not.toContain("hai nút");
    expect(box.textContent).toContain("anhhh30 (AnhHH30@fpt.com)");
    expect(box.textContent).toContain("Jira");
    expect(screen.getByRole("link", { name: "Kết nối của tôi" }).getAttribute("href"))
      .toBe("/my-connections?system=jira");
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

describe("Hộp quyết định — khoá Đồng ý và Từ chối khi Monitor chờ PAT", () => {
  function renderDialog(approval: Approval) {
    const onDecide = vi.fn();
    withProviders(<ApprovalDecisionDialog approval={approval} onClose={vi.fn()} onDecide={onDecide} />);
    return onDecide;
  }
  const approve = () => screen.getByRole("button", { name: "Đồng ý duyệt" }) as HTMLButtonElement;
  const reject = () => screen.getByRole("button", { name: "Từ chối" }) as HTMLButtonElement;

  it("ready=false + reject_blocked ⇒ cả Đồng ý lẫn Từ chối disabled (bước từ chối ghi đứng tên Monitor)", () => {
    const onDecide = renderDialog(WAITING_REJECT);
    expect(screen.getByTestId("actor-readiness").textContent).toContain("Monitor anhhh30");
    expect(approve().disabled).toBe(true);
    expect(reject().disabled).toBe(true);
    fireEvent.click(reject());
    expect(onDecide).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog", { name: "Từ chối phiếu" })).toBeNull(); // nút khoá ⇒ hộp ghi chú không mở
  });

  it("ready=false nhưng server không chặn từ chối ⇒ Đồng ý khoá, Từ chối vẫn bấm được (P2-4)", () => {
    const onDecide = renderDialog(WAITING);
    expect(approve().disabled).toBe(true);
    expect(reject().disabled).toBe(false);
    expect(screen.getByTestId("actor-readiness").textContent).toContain("Từ chối vẫn dùng được");
    fireEvent.click(reject());
    expect(screen.getByRole("dialog", { name: "Từ chối phiếu" })).toBeTruthy(); // mở hộp ghi chú, chưa gửi gì
    expect(onDecide).not.toHaveBeenCalled();
  });

  it("ready=true / khoá vắng ⇒ Đồng ý và Từ chối như cũ", () => {
    const onDecide = renderDialog(approvalWith({ actor_readiness: { ready: true, missing: [] } }));
    expect(screen.queryByTestId("actor-readiness")).toBeNull();
    expect(reject().disabled).toBe(false);
    fireEvent.click(approve());
    expect(onDecide).toHaveBeenCalledWith("approved", "", undefined);
  });

  it("đổi Monitor ở ô sửa ⇒ mở lại Đồng ý (gửi kèm ô đã đổi), Từ chối vẫn khoá theo server", () => {
    const onDecide = renderDialog(approvalWith({
      actor_readiness: { ready: false, missing: [GAP], reject_blocked: true },
      editable_inputs: [{ name: "monitor", type: "text", label: "Monitor", required: false, value: "anhhh30" }],
    }));
    expect(approve().disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Monitor"), { target: { value: "nguoikhac" } });
    expect(approve().disabled).toBe(false);
    expect(reject().disabled).toBe(true);
    fireEvent.click(approve());
    expect(onDecide).toHaveBeenCalledWith("approved", "", { monitor: "nguoikhac" });
  });
});
