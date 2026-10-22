/**
 * "Gửi tóm tắt qua FPT Chat" sau kích hoạt (spec `teach-recorded-workflow-e2e` R-15 · D-12,
 * review UI-3): sửa người nhận THÊM của từng bước gửi tin ở trang cài đặt quy trình.
 * Cùng ô nhập với bảng kích hoạt (`TeachNotifyRecipients`); lưu = `PUT …/notify-recipients`
 * (server ghi nhật ký, kiểm miền email). Quy trình không có bước gửi tin ⇒ không hiện gì.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, ErrorNote } from "@/components/ui";
import { TeachNotifyRecipients } from "@/components/teach/TeachNotifyRecipients";
import { extraEmails } from "@/components/workflows/workflowSettingsModel";
import { formatApiError } from "@/lib/teachErrors";
import { notifyRecipientsApi, notifyStepIds, type NotifyRecipientList } from "@/lib/notifyRecipientsApi";

function StepRecipients({ workflowId, stepId, list, multi }: {
  workflowId: string; stepId: string; list: NotifyRecipientList; multi: boolean;
}) {
  const qc = useQueryClient();
  const saved = extraEmails(list.items, stepId);
  const [extras, setExtras] = useState(saved);
  const savedKey = saved.join(",");
  useEffect(() => setExtras(savedKey ? savedKey.split(",") : []), [savedKey]);
  const save = useMutation({
    mutationFn: () => notifyRecipientsApi.put(workflowId, stepId, extras),
    onSuccess: (next) => qc.setQueryData(["notify-recipients", workflowId], next),
  });
  const dirty = extras.join(",") !== savedKey;
  return (
    <div className="flex flex-col gap-2">
      {multi && <p className="text-xs text-muted">Bước <span className="font-mono">{stepId}</span></p>}
      <TeachNotifyRecipients extras={extras} onChange={setExtras} idBase={`wf-notify-${stepId}`}
        saveNote="Bấm “Lưu người nhận” để áp dụng cho các lượt chạy sau (có ghi nhật ký)." />
      <div className="flex items-center gap-2">
        <Button onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
          {save.isPending ? "Đang lưu…" : "Lưu người nhận"}
        </Button>
        {save.isSuccess && !dirty && <span className="text-xs text-status-ok" role="status">Đã lưu.</span>}
      </div>
      {save.isError && <p className="text-xs text-status-err" role="alert">{formatApiError(save.error, "Không lưu được người nhận.")}</p>}
    </div>
  );
}

export function WorkflowNotifyRecipientsEditor({ workflowId }: { workflowId: string }) {
  const q = useQuery({
    queryKey: ["notify-recipients", workflowId],
    queryFn: () => notifyRecipientsApi.get(workflowId),
    enabled: workflowId !== "",
  });
  if (q.isLoading) return null;
  if (q.isError) return <ErrorNote message="Không tải được người nhận tin của quy trình." />;
  const list = q.data;
  const steps = list ? notifyStepIds(list) : [];
  if (!list || steps.length === 0) return null;
  return (
    <Card className="mb-4">
      <h2 className="mb-3 font-semibold text-ink">Người nhận tin FPT Chat</h2>
      <div className="flex flex-col gap-4">
        {steps.map((stepId) => (
          <StepRecipients key={stepId} workflowId={workflowId} stepId={stepId} list={list} multi={steps.length > 1} />
        ))}
      </div>
    </Card>
  );
}
