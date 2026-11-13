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
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  step: { id: "work.workflows.notify.step", defaultMessage: "Bước <code>{step}</code>", description: "Nhãn bước gửi tin khi quy trình có nhiều bước gửi; <code> bọc mã bước" },
  saveNote: { id: "work.workflows.notify.save-note", defaultMessage: "Bấm “Lưu người nhận” để áp dụng cho các lượt chạy sau (có ghi nhật ký).", description: "Ghi chú dưới ô người nhận: lưu áp dụng cho các ca làm sau" },
  saving: { id: "work.workflows.notify.saving", defaultMessage: "Đang lưu…", description: "Nút đang lưu người nhận" },
  save: { id: "work.workflows.notify.save", defaultMessage: "Lưu người nhận", description: "Nút lưu người nhận tin" },
  saved: { id: "work.workflows.notify.saved", defaultMessage: "Đã lưu.", description: "Thông báo đã lưu người nhận" },
  saveError: { id: "work.workflows.notify.save-error", defaultMessage: "Không lưu được người nhận.", description: "Lỗi chung khi lưu người nhận" },
  loadError: { id: "work.workflows.notify.load-error", defaultMessage: "Không tải được người nhận tin của quy trình.", description: "Lỗi tải người nhận tin" },
  title: { id: "work.workflows.notify.title", defaultMessage: "Người nhận tin FPT Chat", description: "Tiêu đề thẻ người nhận tin FPT Chat" },
});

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
      {multi && <p className="text-xs text-muted">{tNode(MSG.step, { step: stepId, code: (chunks) => <span className="font-mono">{chunks}</span> })}</p>}
      <TeachNotifyRecipients extras={extras} onChange={setExtras} idBase={`wf-notify-${stepId}`}
        saveNote={t(MSG.saveNote)} />
      <div className="flex items-center gap-2">
        <Button onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
          {save.isPending ? t(MSG.saving) : t(MSG.save)}
        </Button>
        {save.isSuccess && !dirty && <span className="text-xs text-status-ok" role="status">{t(MSG.saved)}</span>}
      </div>
      {save.isError && <p className="text-xs text-status-err" role="alert">{formatApiError(save.error, t(MSG.saveError))}</p>}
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
  if (q.isError) return <ErrorNote message={t(MSG.loadError)} />;
  const list = q.data;
  const steps = list ? notifyStepIds(list) : [];
  if (!list || steps.length === 0) return null;
  return (
    <Card className="mb-4">
      <h2 className="mb-3 font-semibold text-ink">{t(MSG.title)}</h2>
      <div className="flex flex-col gap-4">
        {steps.map((stepId) => (
          <StepRecipients key={stepId} workflowId={workflowId} stepId={stepId} list={list} multi={steps.length > 1} />
        ))}
      </div>
    </Card>
  );
}
