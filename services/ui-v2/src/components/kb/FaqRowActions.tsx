/**
 * Cột "Thao tác" của MỘT hàng FAQ (tách khỏi `FaqTab.tsx` — rules.md §6.2 budget).
 *
 * **R-25 (wave-4): các nút của một hàng đến TỪ SERVER.** Mỗi hàng mang
 * `allowed_actions` do Governance tính (trạng thái vòng đời + chuỗi duyệt). Màn
 * **render đúng tập đó** và **không suy quyền từ `status`** — nên không còn cảnh
 * "bấm xong mới 422". `delete` (R-32) chỉ hiện khi server đưa vào tập này.
 *
 * Không đổi hành vi: nguyên văn khối `FaqRowActions` + hai helper của nó
 * (`rowActions`, `DirectAction`) chuyển sang đây; `FaqTab` import lại.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { faqActionLabel, faqErrorMessage, kbFaqApi } from "@/lib/kbFaqApi";
import type { KbFaq, KbFaqAction } from "@/lib/kbFaqTypes";
import { Button } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";

/**
 * Các thao tác mà hàng này cho phép, do SERVER quyết. Thiếu khoá (backend trước
 * wave-4) ⇒ **tập rỗng** = không hiện nút nào (fail-closed: không đoán quyền).
 */
function rowActions(row: KbFaq): KbFaqAction[] {
  return row.allowed_actions ?? [];
}

/** Thao tác chạy qua mutation (không phải mở hộp thoại) — ánh xạ mã → lời gọi lib. */
type DirectAction = "approve" | "retract" | "restore" | "acknowledge" | "delete";

export function FaqRowActions({
  row, onEdit, onRequestChanges,
}: {
  row: KbFaq;
  onEdit: (id: number) => void;
  onRequestChanges: (row: KbFaq) => void;
}) {
  const qc = useQueryClient();
  const [error, setError] = useState("");
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const actions = rowActions(row);

  // Câu tiếng Việt dự phòng khi backend KHÔNG kèm `message_vi`. "Duyệt" chạy LẠI
  // cổng, nên 422 ở đó là lý do thật (nguồn hết hiệu lực / lệch nguồn / mâu thuẫn)
  // — phải hiện nguyên văn.
  const FALLBACKS: Record<DirectAction, string> = {
    approve: "Không duyệt được FAQ.",
    retract: "Không gỡ được FAQ.",
    restore: "Không duyệt được FAQ.",
    acknowledge: "Không xác nhận được FAQ.",
    delete: "Không xoá được FAQ.",
  };

  const act = useMutation({
    mutationFn: (kind: DirectAction) => {
      switch (kind) {
        // "Duyệt" (R-6): hàng ĐANG trong chuỗi ⇒ duyệt theo bước; hàng ngoài chuỗi
        // ⇒ `restore` (chạy lại cổng) — phân biệt bằng TRƯỜNG của server
        // (`approval_stage_id`), KHÔNG bằng `status`.
        case "approve":
          return row.approval_stage_id != null
            ? kbFaqApi.approveFaq(row.id)
            : kbFaqApi.restoreFaq(row.id);
        case "retract": return kbFaqApi.retractFaq(row.id);
        case "restore": return kbFaqApi.restoreFaq(row.id);
        case "acknowledge": return kbFaqApi.acknowledgeFaq(row.id);
        case "delete": return kbFaqApi.deleteFaq(row.id);
      }
    },
    onMutate: () => setError(""),
    onSuccess: () => {
      setConfirmingDelete(false);
      qc.invalidateQueries({ queryKey: ["kb", "faq"] });
      qc.invalidateQueries({ queryKey: ["kb", "gate-log"] });
    },
    onError: (err, kind) => setError(faqErrorMessage(err, FALLBACKS[kind])),
  });

  const has = (a: KbFaqAction) => actions.includes(a);

  // Nút cho một thao tác chạy qua `act` (không mở hộp thoại). Là HÀM dựng JSX, không
  // phải một component khai trong render — mỗi nút mang key riêng ở nơi gọi.
  const directBtn = (kind: DirectAction, variant: "ghost" | "danger" = "ghost") => (
    <Button
      key={kind}
      variant={variant}
      className="px-2 py-1 text-xs"
      disabled={act.isPending}
      onClick={() => (kind === "delete" ? setConfirmingDelete(true) : act.mutate(kind))}
      aria-label={`${faqActionLabel(kind)} FAQ #${row.id}`}
      data-testid={`faq-action-${kind}-${row.id}`}
    >
      {faqActionLabel(kind)}
    </Button>
  );

  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap gap-1">
        {/* R-25: lặp theo TẬP của server, không theo `status`. Thứ tự nút cố định để
            màn ổn định; nút chỉ hiện khi mã của nó nằm trong `allowed_actions`. */}
        {has("edit") && (
          <Button
            variant="ghost"
            className="px-2 py-1 text-xs"
            onClick={() => onEdit(row.id)}
            aria-label={`Sửa FAQ #${row.id}`}
            data-testid={`faq-action-edit-${row.id}`}
          >
            {faqActionLabel("edit")}
          </Button>
        )}
        {has("approve") && directBtn("approve")}
        {has("request_changes") && (
          <Button
            variant="ghost"
            className="px-2 py-1 text-xs"
            onClick={() => onRequestChanges(row)}
            aria-label={`Yêu cầu chỉnh sửa FAQ #${row.id}`}
            data-testid={`faq-action-request_changes-${row.id}`}
          >
            {faqActionLabel("request_changes")}
          </Button>
        )}
        {has("retract") && directBtn("retract")}
        {has("restore") && directBtn("restore")}
        {has("acknowledge") && directBtn("acknowledge")}
        {/* R-32: xoá mềm — chỉ khi server cho phép. Phá huỷ + không hồi sinh ⇒ xác
            nhận trước, nút màu danger. */}
        {has("delete") && directBtn("delete", "danger")}
      </div>
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}

      <Modal
        open={confirmingDelete}
        onClose={() => setConfirmingDelete(false)}
        title={`Xoá FAQ #${row.id}?`}
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setConfirmingDelete(false)}>Huỷ</Button>
            <Button
              variant="danger"
              disabled={act.isPending}
              onClick={() => act.mutate("delete")}
            >
              Xoá
            </Button>
          </div>
        }
      >
        <p className="text-sm text-ink">
          FAQ này sẽ bị xoá khỏi danh sách và không còn được dùng để trả lời. Bản ghi vẫn
          lưu trong nhật ký cổng để truy vết, nhưng <strong>không khôi phục lại được</strong>.
        </p>
      </Modal>
    </div>
  );
}
