/**
 * Thẻ của một việc trong "Việc chờ tôi" (`pages/Tasks.tsx`):
 *   • `TaskHeader` — tiêu đề, câu giải thích, nhãn loại việc, mốc tạo / hết hạn (dùng chung
 *     cho thẻ form và thẻ hành động);
 *   • `TaskActionCard` — việc chỉ cần MỘT hành động trong Portal (`taskAction`), vd chờ
 *     đăng ký PAT: câu giải thích + một nút chính dẫn tới đúng trang, KHÔNG ô nhập, không mã
 *     máy (spec mcp-aegis-jira-confluence R-13). Đăng ký xong, ca làm tự chạy tiếp — việc
 *     tự đóng, không có gì để "Gửi".
 */
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { AlertCircle, ArrowRight, Clock } from "lucide-react";
import { Badge, Button, Card } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { NAV_ITEMS } from "@/lib/nav";
import { taskTypeLabel, type HumanTask, type TaskAction } from "@/lib/approvalsApi";
import { credentialKeys, mcpCredentialsApi, type OwnerSecretServer } from "@/lib/mcpCredentialsApi";

export function TaskHeader({ task }: { task: HumanTask }) {
  return (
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
  );
}

/**
 * Nhãn nút: chờ PAT ⇒ "Đăng ký PAT <tên hệ thống>" (tên hiển thị lấy từ danh sách hệ thống
 * của "Kết nối của tôi" — cùng nguồn với ô "Hệ thống" ở đó); việc khác ⇒ "Mở <tên mục nav>".
 */
export function taskActionLabel(action: TaskAction, servers: readonly OwnerSecretServer[] = []): string {
  if (action.system) {
    const server = servers.find((s) => s.credential_system === action.system || s.server_key === action.system);
    return `Đăng ký PAT ${server?.display_name ?? action.system}`;
  }
  const path = action.to.split("?", 1)[0];
  const item = NAV_ITEMS.find((i) => i.to === path);
  return item ? `Mở ${item.label}` : "Mở trang để làm tiếp";
}

export function TaskActionCard({ task, action }: { task: HumanTask; action: TaskAction }) {
  const navigate = useNavigate();
  // Cùng khoá với trang "Kết nối của tôi" ⇒ dùng chung cache, không gọi thêm khi đã có.
  const mine = useQuery({
    queryKey: credentialKeys.mine(),
    queryFn: () => mcpCredentialsApi.listMine(),
    enabled: action.system !== null,
  });
  const label = taskActionLabel(action, mine.data?.servers);
  return (
    <Card>
      <TaskHeader task={task} />
      <div className="mt-4">
        <Button type="button" onClick={() => navigate(action.to)}>
          {label}
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Button>
      </div>
    </Card>
  );
}
