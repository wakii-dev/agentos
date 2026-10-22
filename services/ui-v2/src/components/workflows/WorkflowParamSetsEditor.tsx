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
      <p className="text-xs text-muted">Bước lặp <span className="font-mono">{set.step_id}</span></p>
      <TeachParamSetTable idBase={`wf-ps-${set.step_id}`} params={params} value={draft} onChange={setDraft}
        note="Mỗi dòng là một lượt chạy bước này. Bấm “Lưu danh sách” để áp dụng cho các lượt chạy sau; dòng cũ giữ hồ sơ trình duyệt của nó." />
      <div className="flex items-center gap-2">
        <Button onClick={() => save.mutate()} disabled={problem !== "" || save.isPending}>
          {save.isPending ? "Đang lưu…" : "Lưu danh sách"}
        </Button>
        {save.isSuccess && <span className="text-xs text-status-ok" role="status">Đã lưu.</span>}
      </div>
      {save.isError && <p className="text-xs text-status-err" role="alert">{formatApiError(save.error, "Không lưu được danh sách.")}</p>}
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
      <h2 className="mb-3 font-semibold text-ink">Danh sách chạy lặp</h2>
      {failed && <p className="mb-2 text-xs text-status-err" role="alert">Không tải được danh sách của một số bước.</p>}
      <div className="flex flex-col gap-4">
        {sets.map((set) => <StepParamSet key={set.step_id} set={set} />)}
      </div>
    </Card>
  );
}
