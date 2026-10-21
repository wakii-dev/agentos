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

export function standingTitle(s: DeviceStandingApproval): string {
  return `${s.workflow_name || s.workflow_id} · ${s.step_name || s.step_id}`;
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
    onError: (err) => setError(deviceErrorMessage(err, "Không thu hồi được tự duyệt này.")),
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={`Thu hồi tự duyệt — ${standingTitle(standing)}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Huỷ</Button>
          <Button variant="danger" disabled={tooShort || revoke.isPending} onClick={() => revoke.mutate()}>
            {revoke.isPending ? "Đang thu hồi…" : "Thu hồi"}
          </Button>
        </>
      }
    >
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}
      <div className="flex flex-col gap-4">
        <p className="text-sm leading-6 text-muted">
          Lần chạy sau, bước này trên máy <b className="text-ink">{standing.device_name || standing.device_id}</b>{" "}
          sẽ dừng trước nút gửi và hỏi lại bạn.
        </p>
        <Field
          label="Lý do thu hồi"
          id="standing-revoke-reason"
          hint={`Ít nhất ${MIN_REVOKE_REASON} ký tự — ghi vào nhật ký để sau này tra lại.`}
        >
          <TextInput
            id="standing-revoke-reason"
            value={reason}
            maxLength={500}
            placeholder="Không muốn tự gửi nữa"
            onChange={(e) => setReason(e.target.value)}
          />
        </Field>
      </div>
    </Modal>
  );
}
