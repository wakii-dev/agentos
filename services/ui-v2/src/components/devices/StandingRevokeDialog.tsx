/**
 * Hộp thoại "Thu hồi tự duyệt" (spec mcp-enablement R-13). Thu hồi là mềm (dòng
 * chuyển `revoked`, giữ để tra lại) và lần chạy sau của bước đó trên máy đó sẽ
 * hỏi lại. Lý do ≥ `MIN_REVOKE_REASON` ký tự (cùng quy ước admin MCP) — nút chỉ
 * bật khi đủ, backend vẫn là nơi kiểm cuối.
 *
 * Overlay dùng `Modal` dùng chung (focus-trap + Esc + aria-modal), như
 * `pages/DevicesDialogs.tsx`.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { deviceErrorMessage } from "@/lib/devicesApi";
import { MIN_REVOKE_REASON, type DeviceStandingApproval, deviceWriteApi } from "@/lib/deviceWriteApi";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";

const MSG = defineMessages({
  error: { id: "work.devices.standing-revoke.error", defaultMessage: "Không thu hồi được tự duyệt này.", description: "Lỗi khi thu hồi tự duyệt" },
  title: { id: "work.devices.standing-revoke.title", defaultMessage: "Thu hồi tự duyệt — {name}", description: "Tiêu đề hộp thoại thu hồi; {name} = quy trình · bước" },
  cancel: { id: "work.devices.standing-revoke.cancel", defaultMessage: "Huỷ", description: "Nút đóng hộp thoại" },
  revoking: { id: "work.devices.standing-revoke.revoking", defaultMessage: "Đang thu hồi…", description: "Nút thu hồi khi đang gửi" },
  revoke: { id: "work.devices.standing-revoke.revoke", defaultMessage: "Thu hồi", description: "Nút xác nhận thu hồi" },
  body: { id: "work.devices.standing-revoke.body", defaultMessage: "Lần chạy sau, bước này trên máy <b>{device}</b> sẽ dừng trước nút gửi và hỏi lại bạn.", description: "Giải thích hệ quả thu hồi; <b> bọc tên máy {device}" },
  reasonLabel: { id: "work.devices.standing-revoke.reason-label", defaultMessage: "Lý do thu hồi", description: "Nhãn ô lý do thu hồi" },
  reasonHint: { id: "work.devices.standing-revoke.reason-hint", defaultMessage: "Ít nhất {min} ký tự — ghi vào nhật ký để sau này tra lại.", description: "Gợi ý ô lý do; {min} = số ký tự tối thiểu" },
  reasonPlaceholder: { id: "work.devices.standing-revoke.reason-placeholder", defaultMessage: "Không muốn tự gửi nữa", description: "Placeholder ô lý do thu hồi" },
});

export function standingTitle(s: DeviceStandingApproval): string {
  return `${workflowDisplayName(s.workflow_name, s.workflow_id).text} · ${s.step_name || s.step_id}`;
}

export function StandingRevokeDialog({
  standing, onClose, onRevoked,
}: { standing: DeviceStandingApproval; onClose: () => void; onRevoked: () => void }) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const trimmed = reason.trim();
  const tooShort = trimmed.length < MIN_REVOKE_REASON;

  const revoke = useMutation({
    mutationFn: () => deviceWriteApi.revokeStanding(standing.standing_id, trimmed),
    onSuccess: () => {
      onRevoked();
      onClose();
    },
    onError: (err) => setError(deviceErrorMessage(err, t(MSG.error))),
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={t(MSG.title, { name: standingTitle(standing) })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          <Button variant="danger" disabled={tooShort || revoke.isPending} onClick={() => revoke.mutate()}>
            {revoke.isPending ? t(MSG.revoking) : t(MSG.revoke)}
          </Button>
        </>
      }
    >
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}
      <div className="flex flex-col gap-4">
        <p className="text-sm leading-6 text-muted">
          {tNode(MSG.body, {
            device: standing.device_name || standing.device_id,
            b: (chunks) => <b className="text-ink" data-i18n="user-content">{chunks}</b>,
          })}
        </p>
        <Field
          label={t(MSG.reasonLabel)}
          id="standing-revoke-reason"
          hint={t(MSG.reasonHint, { min: MIN_REVOKE_REASON })}
        >
          <TextInput
            id="standing-revoke-reason"
            value={reason}
            maxLength={500}
            placeholder={t(MSG.reasonPlaceholder)}
            onChange={(e) => setReason(e.target.value)}
          />
        </Field>
      </div>
    </Modal>
  );
}
