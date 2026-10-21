import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { Button, Card, ErrorNote, Field, PageHeader, Spinner, TextInput } from "@/components/ui";
import { api } from "@/lib/api";
import { formatApiError } from "@/lib/teachErrors";
import type { WorkflowInput } from "@/lib/types";
import { acceptedFileTypes, isFileInput, isMultiFileInput, missingRequired, runInputPayload } from "@/pages/workflowRunInputs";

export function WorkflowRunPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [uploads, setUploads] = useState<Record<string, string | string[]>>({});
  const [uploading, setUploading] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const uploadGeneration = useRef<Record<string, number>>({});
  const { data, isLoading, error } = useQuery({ queryKey: ["workflow", id], queryFn: () => api.getWorkflow(id) });
  const run = useMutation({
    mutationFn: () => api.runWorkflow(id, runInputPayload(inputs, uploads)),
    onSuccess: (result) => {
      const runId = result.run_id ?? result.id;
      if (runId) navigate(`/runs/${runId}`);
    },
  });

  async function uploadFiles(input: WorkflowInput, selected: FileList | null): Promise<void> {
    const files = Array.from(selected ?? []);
    if (files.length === 0) return;
    const generation = (uploadGeneration.current[input.name] ?? 0) + 1;
    uploadGeneration.current[input.name] = generation;
    setUploads((current) => {
      const next = { ...current };
      delete next[input.name];
      return next;
    });
    setUploadError(null);
    setUploading(input.name);
    try {
      const keys: string[] = [];
      for (const file of files) {
        const result = await api.uploadRunFile(file);
        if (!result.key) {
          // Thiếu khoá kho là lỗi của CHÍNH màn này ⇒ câu riêng, không ném rồi đọc lại `message`.
          if (uploadGeneration.current[input.name] === generation) {
            setUploadError("Tệp chưa được lưu vào kho dùng cho ca làm.");
          }
          return;
        }
        keys.push(result.key);
      }
      if (uploadGeneration.current[input.name] === generation) {
        setUploads((current) => ({ ...current, [input.name]: isMultiFileInput(input) ? keys : keys[0] }));
      }
    } catch (error) {
      if (uploadGeneration.current[input.name] === generation) {
        setUploadError(formatApiError(error, "Không tải được tệp. Vui lòng thử lại."));
      }
    } finally {
      if (uploadGeneration.current[input.name] === generation) setUploading(null);
    }
  }

  if (isLoading) return <Spinner />;
  if (error || !data) return <ErrorNote message="Không tải được quy trình." />;

  return (
    <div className="ao-rise">
      <PageHeader
        title={`Chạy ${data.name}`}
        desc="Cung cấp dữ liệu cho ca làm này rồi xác nhận bắt đầu."
        actions={<Button variant="ghost" onClick={() => navigate(`/workflows/${encodeURIComponent(id)}`)}>← Về chi tiết</Button>}
      />
      <Card>
        <h2 className="font-semibold text-ink">Dữ liệu cho ca làm</h2>
        <p className="mt-1 text-sm text-muted">Thông tin tại đây chỉ áp dụng cho ca làm hiện tại.</p>
        {data.inputs.length === 0 ? (
          <p className="mt-4 rounded-xl bg-card-2 px-4 py-3 text-sm text-muted">Quy trình không yêu cầu thêm dữ liệu. Bạn có thể bắt đầu ngay.</p>
        ) : (
          <div className="mt-5 grid gap-4">
            {data.inputs.map((input: WorkflowInput) => (
              <Field key={input.name} id={`run-${input.name}`} label={input.label || input.name} hint={input.type}>
                {isFileInput(input) ? (
                  <div className="space-y-1">
                    <input
                      id={`run-${input.name}`}
                      type="file"
                      multiple={isMultiFileInput(input)}
                      accept={acceptedFileTypes(input)}
                      required={input.required && !uploads[input.name]}
                      disabled={uploading !== null || run.isPending}
                      onChange={(event) => {
                        void uploadFiles(input, event.target.files);
                        event.target.value = "";
                      }}
                      className="block w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink file:mr-3 file:rounded-lg file:border-0 file:bg-status-info-bg file:px-3 file:py-1 file:text-accent"
                    />
                    {uploading === input.name && <p className="text-xs text-muted">Đang tải tệp lên…</p>}
                    {uploads[input.name] && <p className="text-xs text-status-ok">Đã tải lên {Array.isArray(uploads[input.name]) ? uploads[input.name].length : 1} tệp.</p>}
                  </div>
                ) : (
                  <TextInput
                    id={`run-${input.name}`}
                    type={isDateInput(input) ? "date" : "text"}
                    required={input.required}
                    value={inputs[input.name] ?? ""}
                    onChange={(event) => setInputs((current) => ({ ...current, [input.name]: event.target.value }))}
                  />
                )}
              </Field>
            ))}
          </div>
        )}
        {uploadError && <div className="mt-4"><ErrorNote message={uploadError} /></div>}
        {run.isError && <div className="mt-4"><ErrorNote message="Không khởi chạy được. Kiểm tra dữ liệu đầu vào và thử lại." /></div>}
        <div className="mt-6 flex justify-end">
          <Button onClick={() => run.mutate()} disabled={run.isPending || uploading !== null || !!uploadError || missingRequired(data.inputs, inputs, uploads)}>
            {run.isPending ? "Đang khởi chạy…" : "Chạy"}
          </Button>
        </div>
      </Card>
    </div>
  );
}

function isDateInput(input: WorkflowInput): boolean {
  const type = (input.type || "").toLowerCase();
  const name = input.name.toLowerCase();
  return type === "date" || type === "datetime" || /^(date_from|date_to|from_date|to_date)$/.test(name);
}
