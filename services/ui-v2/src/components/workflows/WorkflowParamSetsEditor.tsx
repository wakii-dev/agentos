/**
 * "Chạy lặp theo danh sách" sau kích hoạt (spec `teach-recorded-workflow-e2e` R-7 · R-20,
 * review UI-3): sửa danh sách tham số của các bước lặp ở trang cài đặt quy trình. Cùng bảng
 * với lúc dạy (`TeachParamSetTable`); lưu = `PUT …/param-sets/{bước}` (một validator ở
 * server, `param_invalid` nêu khoá). Bước không có danh sách (404) ⇒ không hiện.
 */
import { useEffect, useState } from "react";
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import { Button, Card } from "@/components/ui";
import { TeachParamSetTable } from "@/components/teach/TeachParamSetTable";
import { paramSetProblem, type TeachParamSetDraft } from "@/components/teach/teachParamSetModel";
import { paramSetBody, paramSetColumns, paramSetDraft } from "@/components/workflows/workflowSettingsModel";
import { formatApiError } from "@/lib/teachErrors";
import { teachParamSetApi, type WorkflowParamSet } from "@/lib/teachParamSetApi";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  step: { id: "work.workflows.param-sets.step", defaultMessage: "Bước lặp <code>{step}</code>", description: "Nhãn bước lặp; <code> bọc mã bước" },
  note: { id: "work.workflows.param-sets.note", defaultMessage: "Mỗi dòng là một lượt chạy bước này. Bấm “Lưu danh sách” để áp dụng cho các lượt chạy sau; dòng cũ giữ hồ sơ trình duyệt của nó.", description: "Ghi chú dưới bảng danh sách chạy lặp" },
  saving: { id: "work.workflows.param-sets.saving", defaultMessage: "Đang lưu…", description: "Nút đang lưu danh sách" },
  save: { id: "work.workflows.param-sets.save", defaultMessage: "Lưu danh sách", description: "Nút lưu danh sách chạy lặp" },
  saved: { id: "work.workflows.param-sets.saved", defaultMessage: "Đã lưu.", description: "Thông báo đã lưu danh sách" },
  saveError: { id: "work.workflows.param-sets.save-error", defaultMessage: "Không lưu được danh sách.", description: "Lỗi chung khi lưu danh sách chạy lặp" },
  title: { id: "work.workflows.param-sets.title", defaultMessage: "Danh sách chạy lặp", description: "Tiêu đề thẻ danh sách chạy lặp" },
  loadError: { id: "work.workflows.param-sets.load-error", defaultMessage: "Không tải được danh sách của một số bước.", description: "Lỗi tải danh sách chạy lặp của một số bước" },
});

function StepParamSet({ set }: { set: WorkflowParamSet }) {
  const qc = useQueryClient();
  const params = paramSetColumns(set);
  const [draft, setDraft] = useState<TeachParamSetDraft>(() => paramSetDraft(set));
  useEffect(() => setDraft(paramSetDraft(set)), [set]);
  const save = useMutation({
    mutationFn: () => teachParamSetApi.put(set.workflow_id, set.step_id, paramSetBody(draft, params)),
    onSuccess: (next) => qc.setQueryData(["param-set", set.workflow_id, set.step_id], next),
  });
  const problem = paramSetProblem(draft, params);
  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-muted">{tNode(MSG.step, { step: set.step_id, code: (chunks) => <span className="font-mono">{chunks}</span> })}</p>
      <TeachParamSetTable idBase={`wf-ps-${set.step_id}`} params={params} value={draft} onChange={setDraft}
        note={t(MSG.note)} />
      <div className="flex items-center gap-2">
        <Button onClick={() => save.mutate()} disabled={problem !== "" || save.isPending}>
          {save.isPending ? t(MSG.saving) : t(MSG.save)}
        </Button>
        {save.isSuccess && <span className="text-xs text-status-ok" role="status">{t(MSG.saved)}</span>}
      </div>
      {save.isError && <p className="text-xs text-status-err" role="alert">{formatApiError(save.error, t(MSG.saveError))}</p>}
    </div>
  );
}

export function WorkflowParamSetsEditor({ workflowId, stepIds }: { workflowId: string; stepIds: string[] }) {
  const results = useQueries({
    queries: stepIds.map((stepId) => ({
      queryKey: ["param-set", workflowId, stepId],
      queryFn: () => teachParamSetApi.get(workflowId, stepId),
      retry: false,
    })),
  });
  const sets = results.map((r) => r.data).filter((s): s is WorkflowParamSet => !!s && s.status === "active");
  const failed = results.some((r) => r.isError);
  if (sets.length === 0 && !failed) return null;
  return (
    <Card className="mb-4">
      <h2 className="mb-3 font-semibold text-ink">{t(MSG.title)}</h2>
      {failed && <p className="mb-2 text-xs text-status-err" role="alert">{t(MSG.loadError)}</p>}
      <div className="flex flex-col gap-4">
        {sets.map((set) => <StepParamSet key={set.step_id} set={set} />)}
      </div>
    </Card>
  );
}
