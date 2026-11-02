/**
 * Hộp xác nhận cho thao tác phá huỷ / khó hoàn tác (#1667, #1728). MỘT đường chung trên
 * `Modal` (focus-trap, Esc, aria-modal): mọi nút "Xoá / Tắt / Vô hiệu hoá" gửi ghi ngay
 * phải mở hộp này thay vì mutate thẳng. Người gọi truyền chữ riêng của thao tác; nút Huỷ
 * dùng chung. Đóng hộp sau khi xác nhận là việc của hộp (đã gọi `onConfirm` đúng một lần).
 */
import type { ReactNode } from "react";
import { Button } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import { Modal } from "./Modal";

const MSG = defineMessages({
  cancel: { id: "work.sessions.confirm.cancel", defaultMessage: "Huỷ", description: "Nút huỷ trong hộp xác nhận thao tác phá huỷ" },
});

export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  pending = false,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  confirmLabel: string;
  pending?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button type="button" variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          <Button
            type="button"
            variant="danger"
            disabled={pending}
            onClick={() => {
              onConfirm();
              onClose();
            }}
          >
            {confirmLabel}
          </Button>
        </>
      }
    >
      <p className="text-sm text-ink">{children}</p>
    </Modal>
  );
}
