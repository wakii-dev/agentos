/**
 * Dialog thao tác phiên: Đổi tên · Chuyển chủ · Thu hồi. Bám logic v1
 * (SessionsDialogs) nhưng dựng bằng primitive v2 (Modal + Field + TextInput + Button).
 */
import { useState } from "react";
import { Button, Field, TextInput } from "@/components/ui";
import type { SessionItem } from "@/lib/types";
import { isSessionExpired } from "./sessionsModel";
import { Modal } from "./Modal";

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
      title="Đổi tên phiên"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={pending}>
            Hủy
          </Button>
          <Button onClick={submit} disabled={!value.trim() || pending}>
            Lưu
          </Button>
        </>
      }
    >
      <Field label="Tên phiên" id="rename-session-input" hint="Tên gợi nhớ để phân biệt các phiên.">
        <TextInput
          id="rename-session-input"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder="Ví dụ: Cổng CQT HNI · sáng"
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
      title="Chuyển chủ phiên"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={pending}>
            Hủy
          </Button>
          <Button onClick={submit} disabled={!value.trim() || pending}>
            Chuyển
          </Button>
        </>
      }
    >
      <Field
        label="Chủ mới (username)"
        id="transfer-owner-input"
        hint="Quyền sở hữu phiên sẽ chuyển sang người dùng này."
      >
        <TextInput
          id="transfer-owner-input"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder="vd: dieppnn"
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
      title={expired ? "Xóa phiên" : "Thu hồi phiên"}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={pending}>
            Hủy
          </Button>
          <Button variant="danger" onClick={onConfirm} disabled={pending}>
            {expired ? "Xóa" : "Thu hồi"}
          </Button>
        </>
      }
    >
      <p className="text-sm text-muted">
        {expired
          ? "Phiên đã hết hạn sẽ được dọn khỏi danh sách."
          : "Thu hồi sẽ vô hiệu phiên đăng nhập và gỡ các ràng buộc đang dùng nó. Thao tác không thể hoàn tác."}
      </p>
    </Modal>
  );
}
