/**
 * Trang "Việc chờ tôi" (`/tasks`) — parity v2 `pages-next/HumanTasks.tsx`.
 *
 * `GET /tasks/pending` + `POST /tasks/{id}/complete`. Đây là những việc nhân viên
 * số **không tự làm được** và phải nhờ người thật: nhập OTP, nhập thông tin đăng
 * nhập, giải captcha… Mỗi việc tự khai `input_fields` nên form dựng động theo dữ
 * liệu, không hardcode trường (rules.md §3: không per-case).
 *
 * Việc có trường `session_login` trỏ vào một trang của Portal (vd chờ đăng ký PAT, nguồn
 * `mcp-pat:<hệ thống>`) KHÔNG có gì để gõ ⇒ thẻ hành động một nút (`TaskActionCard`).
 *
 * Polling 5s giữ như v2: một việc chờ OTP mà hiện muộn vài phút thì ca làm đã hết
 * hạn. Trường `password` dùng `type="password"` để không hiện mã trên màn hình.
 */
import { PageFrame } from "@/components/PageFrame";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2 } from "lucide-react";
import { Button, Card, EmptyState, ErrorNote, Field, PageHeader, Spinner, TextInput } from "@/components/ui";
import { TaskActionCard, TaskExpiredNote, TaskHeader, isTaskExpired } from "@/components/approvals/TaskActionCard";
import { useCapability } from "@/lib/useCapability";
import { fieldLabel } from "@/lib/labels";
import { defineMessages, t } from "@/lib/i18n";
import {
  humanTasksApi,
  taskAction,
  listLoadErrorMessage,
  taskErrorMessage,
  taskInputFields,
  type HumanTask,
  type HumanTaskField,
} from "@/lib/approvalsApi";

const POLL_MS = 5000;

const MSG = defineMessages({
  sending: { id: "work.tasks.page.sending", defaultMessage: "Đang gửi…", description: "Nút gửi khi đang gửi" },
  send: { id: "work.tasks.page.send", defaultMessage: "Gửi", description: "Nút gửi câu trả lời cho việc chờ" },
  sent: { id: "work.tasks.page.sent", defaultMessage: "Đã gửi — nhân viên số sẽ làm tiếp.", description: "Thông báo sau khi gửi việc chờ" },
  title: { id: "work.tasks.page.title", defaultMessage: "Việc chờ tôi", description: "Tiêu đề trang Việc chờ tôi" },
  desc: {
    id: "work.tasks.page.desc",
    defaultMessage: "Những chỗ nhân viên số phải nhờ người thật: nhập mã OTP, nhập thông tin đăng nhập, giải captcha. Gửi xong là ca làm chạy tiếp ngay.",
    description: "Mô tả trang Việc chờ tôi",
  },
  noManage: {
    id: "work.tasks.page.no-manage",
    defaultMessage: "Bạn chưa được cấp quyền xử lý việc chờ (tasks.manage). Liên hệ quản trị nền tảng — thao tác gửi sẽ bị từ chối.",
    description: "Cảnh báo khi thiếu quyền tasks.manage (giữ nguyên tên quyền)",
  },
  loading: { id: "work.tasks.page.loading", defaultMessage: "Đang tải việc chờ…", description: "Spinner khi tải việc chờ" },
  emptyTitle: { id: "work.tasks.page.empty-title", defaultMessage: "Không có việc nào đang chờ bạn", description: "Trống: không có việc chờ" },
  emptyHint: {
    id: "work.tasks.page.empty-hint",
    defaultMessage: "Khi một nhân viên số gặp bước cần người thật (OTP, đăng nhập, captcha), việc sẽ xuất hiện ở đây.",
    description: "Gợi ý khi không có việc chờ",
  },
});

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
  // Chỉ phần tử có `name` là ô nhập; phần còn lại là dữ liệu của producer (vd kế hoạch
  // của `chat_confirm`) — không dựng ô, không in nhãn "undefined".
  const fields = taskInputFields(task);
  const [values, setValues] = useState<Record<string, string>>(() => seedValues(fields));

  // Việc đã hết hạn: không mời gửi (#1656) — giải thích thay cho form.
  if (isTaskExpired(task)) {
    return (
      <Card>
        <TaskHeader task={task} />
        <TaskExpiredNote />
      </Card>
    );
  }

  return (
    <Card>
      <TaskHeader task={task} />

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
              label={`${fieldLabel(field)}${field.required ? " *" : ""}`}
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
            {submitting ? t(MSG.sending) : t(MSG.send)}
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
      setNotice(t(MSG.sent));
    },
    onError: (err) => {
      setNotice("");
      setError(taskErrorMessage(err));
    },
  });

  const tasks = query.data ?? [];

  return (
    <PageFrame head={(
      <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message={t(MSG.noManage)} />
        </div>
      )}
      </>
    )}>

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

      {query.isLoading && <Spinner label={t(MSG.loading)} />}
      {query.isError && <ErrorNote message={listLoadErrorMessage(query.error)} />}
      {!query.isLoading && !query.isError && tasks.length === 0 && (
        <EmptyState
          title={t(MSG.emptyTitle)}
          hint={t(MSG.emptyHint)}
        />
      )}

      {tasks.length > 0 && (
        <div className="flex flex-col gap-4">
          {tasks.map((task) => {
            const action = taskAction(task);
            if (action) return <TaskActionCard key={task.id} task={task} action={action} />;
            return (
              <TaskCard
                key={task.id}
                task={task}
                submitting={complete.isPending && complete.variables?.id === task.id}
                onComplete={(id, data) => complete.mutate({ id, data })}
              />
            );
          })}
        </div>
      )}
    </PageFrame>
  );
}
