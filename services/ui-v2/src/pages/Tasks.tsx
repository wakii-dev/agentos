/**
 * Trang "Việc chờ tôi" (`/tasks`) — parity v2 `pages-next/HumanTasks.tsx`.
 *
 * `GET /tasks/pending` + `POST /tasks/{id}/complete`. Đây là những việc nhân viên
 * số **không tự làm được** và phải nhờ người thật: nhập OTP, nhập thông tin đăng
 * nhập, giải captcha… Mỗi việc tự khai `input_fields` nên form dựng động theo dữ
 * liệu, không hardcode trường (rules.md §3: không per-case).
 *
 * Polling 5s giữ như v2: một việc chờ OTP mà hiện muộn vài phút thì ca làm đã hết
 * hạn. Trường `password` dùng `type="password"` để không hiện mã trên màn hình.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Clock } from "lucide-react";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, PageHeader, Spinner, TextInput } from "@/components/ui";
import { useCapability } from "@/lib/useCapability";
import { fmtDateTime } from "@/lib/format";
import {
  humanTasksApi,
  taskErrorMessage,
  taskTypeLabel,
  type HumanTask,
  type HumanTaskField,
} from "@/lib/approvalsApi";

const POLL_MS = 5000;

/** Trường lạ (thiếu `type`, hoặc `type:"string"`) vẫn nhập được dạng chữ — không chặn người dùng. */
function inputType(field: HumanTaskField): string {
  if (field.type === "password" || field.type === "number") return field.type;
  return "text";
}

/**
 * Giá trị ban đầu = `value` mà producer gửi kèm (con trỏ ngữ cảnh như `issue_id`),
 * còn lại để trống. Bỏ `value` sẽ biến ngữ cảnh thành ô trống vô nghĩa.
 */
function seedValues(fields: HumanTaskField[]): Record<string, string> {
  const seed: Record<string, string> = {};
  for (const f of fields) {
    if (f.value !== undefined && f.value !== null) seed[f.name] = String(f.value);
  }
  return seed;
}

function TaskCard({
  task,
  onComplete,
  submitting,
}: {
  task: HumanTask;
  onComplete: (id: string, data: Record<string, string>) => void;
  submitting: boolean;
}) {
  const fields = task.input_fields ?? [];
  const [values, setValues] = useState<Record<string, string>>(() => seedValues(fields));

  return (
    <Card>
      <div className="flex items-start gap-3">
        <Clock className="mt-0.5 h-5 w-5 shrink-0 text-status-warn" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <h2 className="font-semibold text-ink">{task.title}</h2>
          {task.description && <p className="mt-1 text-sm leading-6 text-muted">{task.description}</p>}
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
            <Badge className="bg-card-2 text-muted">{taskTypeLabel(task.task_type)}</Badge>
            <span>Tạo lúc {fmtDateTime(task.created_at)}</span>
            {task.expires_at && (
              <span className="inline-flex items-center gap-1 text-status-warn">
                <AlertCircle className="h-3 w-3" aria-hidden="true" />
                Hết hạn {fmtDateTime(task.expires_at)}
              </span>
            )}
          </div>
        </div>
      </div>

      <form
        className="mt-4 flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          onComplete(task.id, values);
        }}
      >
        {fields.map((field) => {
          const id = `task-${task.id}-${field.name}`;
          return (
            <Field
              key={field.name}
              id={id}
              label={`${field.label || field.name}${field.required ? " *" : ""}`}
            >
              <TextInput
                id={id}
                type={inputType(field)}
                required={!!field.required}
                value={values[field.name] ?? ""}
                onChange={(e) => setValues((prev) => ({ ...prev, [field.name]: e.target.value }))}
              />
            </Field>
          );
        })}
        <div>
          <Button type="submit" disabled={submitting}>
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
            {submitting ? "Đang gửi…" : "Gửi"}
          </Button>
        </div>
      </form>
    </Card>
  );
}

export function TasksPage() {
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const capability = useCapability("tasks.manage");
  const queryClient = useQueryClient();

  const query = useQuery({
    queryKey: ["human-tasks", "pending"],
    queryFn: () => humanTasksApi.listPending(),
    refetchInterval: POLL_MS,
  });

  const complete = useMutation({
    mutationFn: (vars: { id: string; data: Record<string, string> }) =>
      humanTasksApi.complete(vars.id, vars.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["human-tasks"] });
      setError("");
      setNotice("Đã gửi — nhân viên số sẽ làm tiếp.");
    },
    onError: (err) => {
      setNotice("");
      setError(taskErrorMessage(err));
    },
  });

  const tasks = query.data ?? [];

  return (
    <>
      <PageHeader
        title="Việc chờ tôi"
        desc="Những chỗ nhân viên số phải nhờ người thật: nhập mã OTP, nhập thông tin đăng nhập, giải captcha. Gửi xong là ca làm chạy tiếp ngay."
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message="Bạn chưa được cấp quyền xử lý việc chờ (tasks.manage). Liên hệ quản trị nền tảng — thao tác gửi sẽ bị từ chối." />
        </div>
      )}

      {notice && (
        <p className="mb-4 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
          {notice}
        </p>
      )}
      {error && (
        <div className="mb-4">
          <ErrorNote message={error} />
        </div>
      )}

      {query.isLoading && <Spinner label="Đang tải việc chờ…" />}
      {query.isError && <ErrorNote message={taskErrorMessage(query.error)} />}
      {!query.isLoading && !query.isError && tasks.length === 0 && (
        <EmptyState
          title="Không có việc nào đang chờ bạn"
          hint="Khi một nhân viên số gặp bước cần người thật (OTP, đăng nhập, captcha), việc sẽ xuất hiện ở đây."
        />
      )}

      {tasks.length > 0 && (
        <div className="flex flex-col gap-4">
          {tasks.map((task) => (
            <TaskCard
              key={task.id}
              task={task}
              submitting={complete.isPending && complete.variables?.id === task.id}
              onComplete={(id, data) => complete.mutate({ id, data })}
            />
          ))}
        </div>
      )}
    </>
  );
}
