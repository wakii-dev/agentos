/**
 * Dialog thao tác phiên: Đổi tên · Chuyển chủ · Thu hồi. Bám logic v1
 * (SessionsDialogs) nhưng dựng bằng primitive v2 (Modal + Field + TextInput + Button).
 */
import { useState } from "react";
import { Button, Field, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import type { SessionItem } from "@/lib/types";
import { isSessionExpired } from "./sessionsModel";
import { Modal } from "./Modal";

const MSG = defineMessages({
  cancel: { id: "work.sessions.dialog.cancel", defaultMessage: "Hủy", description: "Nút huỷ trong hộp thoại thao tác phiên" },
  renameTitle: { id: "work.sessions.dialog.rename-title", defaultMessage: "Đổi tên phiên", description: "Tiêu đề hộp thoại đổi tên phiên" },
  save: { id: "work.sessions.dialog.save", defaultMessage: "Lưu", description: "Nút lưu tên phiên" },
  nameLabel: { id: "work.sessions.dialog.name-label", defaultMessage: "Tên phiên", description: "Nhãn ô tên phiên" },
  nameHint: { id: "work.sessions.dialog.name-hint", defaultMessage: "Tên gợi nhớ để phân biệt các phiên.", description: "Gợi ý dưới ô tên phiên" },
  namePlaceholder: { id: "work.sessions.dialog.name-placeholder", defaultMessage: "Ví dụ: Cổng CQT HNI · sáng", description: "Ví dụ tên phiên trong ô nhập" },
  transferTitle: { id: "work.sessions.dialog.transfer-title", defaultMessage: "Chuyển chủ phiên", description: "Tiêu đề hộp thoại chuyển chủ phiên" },
  transfer: { id: "work.sessions.dialog.transfer", defaultMessage: "Chuyển", description: "Nút xác nhận chuyển chủ phiên" },
  ownerLabel: { id: "work.sessions.dialog.owner-label", defaultMessage: "Chủ mới (username)", description: "Nhãn ô nhập username chủ mới" },
  ownerHint: { id: "work.sessions.dialog.owner-hint", defaultMessage: "Quyền sở hữu phiên sẽ chuyển sang người dùng này.", description: "Gợi ý dưới ô chủ mới" },
  ownerPlaceholder: { id: "work.sessions.dialog.owner-placeholder", defaultMessage: "vd: dieppnn", description: "Ví dụ username trong ô chủ mới" },
  deleteTitle: { id: "work.sessions.dialog.delete-title", defaultMessage: "Xóa phiên", description: "Tiêu đề hộp thoại xoá phiên hết hạn" },
  revokeTitle: { id: "work.sessions.dialog.revoke-title", defaultMessage: "Thu hồi phiên", description: "Tiêu đề hộp thoại thu hồi phiên" },
  delete: { id: "work.sessions.dialog.delete", defaultMessage: "Xóa", description: "Nút xác nhận xoá phiên" },
  revoke: { id: "work.sessions.dialog.revoke", defaultMessage: "Thu hồi", description: "Nút xác nhận thu hồi phiên" },
  deleteBody: { id: "work.sessions.dialog.delete-body", defaultMessage: "Phiên đã hết hạn sẽ được dọn khỏi danh sách.", description: "Giải thích khi xoá phiên hết hạn" },
  revokeBody: { id: "work.sessions.dialog.revoke-body", defaultMessage: "Thu hồi sẽ vô hiệu phiên đăng nhập và gỡ các ràng buộc đang dùng nó. Thao tác không thể hoàn tác.", description: "Cảnh báo khi thu hồi phiên" },
});

export function RenameSessionDialog({
  target,
  pending,
  onClose,
  onConfirm,
}: {
  target: SessionItem | null;
  pending: boolean;
  onClose: () => void;
  onConfirm: (name: string) => void;
}) {
  const [value, setValue] = useState("");
  // Prefill tên hiện tại mỗi khi mở dialog cho một phiên khác (adjust-state-during-render,
  // bám prefillRef của v1 nhưng bằng state để không setState-trong-effect).
  const [prevKey, setPrevKey] = useState<string | null>(null);
  const key = target?.session_id ?? null;
  if (key !== prevKey) {
    setPrevKey(key);
    setValue(target?.name ?? "");
  }

  const submit = () => {
    const v = value.trim();
    if (v) onConfirm(v);
  };

  return (
    <Modal
      open={!!target}
      onClose={onClose}
      title={t(MSG.renameTitle)}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={pending}>
            {t(MSG.cancel)}
          </Button>
          <Button onClick={submit} disabled={!value.trim() || pending}>
            {t(MSG.save)}
          </Button>
        </>
      }
    >
      <Field label={t(MSG.nameLabel)} id="rename-session-input" hint={t(MSG.nameHint)}>
        <TextInput
          id="rename-session-input"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={t(MSG.namePlaceholder)}
          onKeyDown={(e) => {
            if (e.key === "Enter") submit();
          }}
          autoFocus
        />
      </Field>
    </Modal>
  );
}

export function TransferOwnerDialog({
  target,
  pending,
  onClose,
  onConfirm,
}: {
  target: SessionItem | null;
  pending: boolean;
  onClose: () => void;
  onConfirm: (newOwner: string) => void;
}) {
  const [value, setValue] = useState("");
  // Xoá ô nhập mỗi khi mở dialog cho một phiên khác (adjust-state-during-render).
  const [prevKey, setPrevKey] = useState<string | null>(null);
  const key = target?.session_id ?? null;
  if (key !== prevKey) {
    setPrevKey(key);
    setValue("");
  }

  const submit = () => {
    const v = value.trim();
    if (v) onConfirm(v);
  };

  return (
    <Modal
      open={!!target}
      onClose={onClose}
      title={t(MSG.transferTitle)}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={pending}>
            {t(MSG.cancel)}
          </Button>
          <Button onClick={submit} disabled={!value.trim() || pending}>
            {t(MSG.transfer)}
          </Button>
        </>
      }
    >
      <Field
        label={t(MSG.ownerLabel)}
        id="transfer-owner-input"
        hint={t(MSG.ownerHint)}
      >
        <TextInput
          id="transfer-owner-input"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={t(MSG.ownerPlaceholder)}
          onKeyDown={(e) => {
            if (e.key === "Enter") submit();
          }}
          autoFocus
        />
      </Field>
    </Modal>
  );
}

export function RevokeSessionDialog({
  target,
  pending,
  onClose,
  onConfirm,
}: {
  target: SessionItem | null;
  pending: boolean;
  onClose: () => void;
  onConfirm: () => void;
}) {
  // Phiên hết hạn → "xóa/dọn"; phiên còn hiệu lực → "thu hồi" (gỡ ràng buộc).
  const expired = target ? isSessionExpired(target) : false;
  return (
    <Modal
      open={!!target}
      onClose={onClose}
      title={t(expired ? MSG.deleteTitle : MSG.revokeTitle)}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={pending}>
            {t(MSG.cancel)}
          </Button>
          <Button variant="danger" onClick={onConfirm} disabled={pending}>
            {t(expired ? MSG.delete : MSG.revoke)}
          </Button>
        </>
      }
    >
      <p className="text-sm text-muted">
        {t(expired ? MSG.deleteBody : MSG.revokeBody)}
      </p>
    </Modal>
  );
}
