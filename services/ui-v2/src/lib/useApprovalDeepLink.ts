/**
 * Deep-link `/approvals?id=<approval_id>` (spec portal-notifications R-3): thông báo "Phiếu duyệt
 * mới" mở thẳng phiếu đó. Khi danh sách của tab hiện tại đã về và có phiếu ⇒ mở hộp quyết định rồi
 * bỏ `id` khỏi URL (`replace` — đóng hộp không tự mở lại, tải lại trang không mở lại). Tab hiện tại
 * không có phiếu và chưa phải "Chờ duyệt" ⇒ chuyển sang "Chờ duyệt" (phiếu mới luôn ở đó). Đã ở
 * "Chờ duyệt" mà vẫn không thấy (đã có người quyết, hoặc không được xem) ⇒ bỏ `id`, để nguyên danh
 * sách (người dùng đổi tab sau đó không bị kéo về).
 */
import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import type { Approval } from "@/lib/approvalsApi";
import type { ApprovalTabId } from "@/lib/approvalFilters";

export const APPROVAL_ID_PARAM = "id";

export function useApprovalDeepLink({ items, tab, setTab, onOpen }: {
  /** Danh sách THẬT của tab hiện tại (`undefined` khi đang tải hoặc chỉ có dữ liệu giữ chỗ). */
  items: Approval[] | undefined;
  tab: ApprovalTabId;
  setTab: (tab: ApprovalTabId) => void;
  onOpen: (approval: Approval) => void;
}) {
  const [params, setParams] = useSearchParams();
  const id = params.get(APPROVAL_ID_PARAM);
  const onOpenRef = useRef(onOpen);
  useEffect(() => {
    onOpenRef.current = onOpen;
  }, [onOpen]);

  useEffect(() => {
    if (!id || items === undefined) return;
    const hit = items.find((approval) => approval.approval_id === id);
    if (!hit && tab !== "pending") {
      setTab("pending");
      return;
    }
    if (hit) onOpenRef.current(hit);
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      next.delete(APPROVAL_ID_PARAM);
      return next;
    }, { replace: true });
  }, [id, items, tab, setTab, setParams]);
}
