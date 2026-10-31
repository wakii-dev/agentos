/**
 * Bước Kích hoạt khi quy trình được GIỮ ở "đã kiểm" vì thiếu kết nối của chủ sở hữu
 * (GitLab #1585). Không dựng bề mặt gắn kết nối mới: dùng lại `WorkflowConnectionsPanel`
 * (cùng khung ở trang chi tiết quy trình) trên CHÍNH quy trình vừa lưu, rồi "Phát hành".
 *
 * PRESENTATIONAL: trạng thái giữ lại đến từ `teachReducer` (`state.held`), bấm phát hành
 * gọi callback của trang.
 */
import { Rocket } from "lucide-react";
import { Button, Spinner } from "@/components/ui";
import { WorkflowConnectionsPanel } from "@/components/connections/WorkflowConnectionsPanel";
import type { HeldActivation } from "@/lib/teachActivationApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  publish: { id: "teach.held-activation.publish", defaultMessage: "Phát hành quy trình", description: "Nút phát hành quy trình đang được giữ" },
  publishing: { id: "teach.held-activation.publishing", defaultMessage: "Đang phát hành…", description: "Spinner khi đang phát hành" },
  note: { id: "teach.held-activation.note", defaultMessage: "Quy trình đã được lưu với nhân viên số phụ trách; lịch tự chạy (nếu có) bật khi phát hành.", description: "Ghi chú dưới nút phát hành" },
});

export function TeachHeldActivation({ held, publishing, onPublish }: {
  held: HeldActivation;
  publishing: boolean;
  onPublish: () => void;
}) {
  return (
    <div className="flex flex-col gap-3" data-testid="teach-activation-held">
      <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-sm text-status-warn" role="status">
        {held.message}
      </p>
      {held.missing.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-ink">
          {held.missing.map((m) => (
            <li key={`${m.usage_id}-${m.server_key}`}>{m.message}</li>
          ))}
        </ul>
      )}
      <WorkflowConnectionsPanel workflowId={held.workflowId} />
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={publishing} onClick={onPublish}>
          <Rocket className="h-4 w-4" aria-hidden="true" /> {t(MSG.publish)}
        </Button>
        {publishing && <Spinner label={t(MSG.publishing)} />}
      </div>
      <p className="text-xs leading-5 text-muted">
        {t(MSG.note)}
      </p>
    </div>
  );
}
