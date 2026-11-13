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
import { defineMessages, t } from "@/lib/i18n";
import { NAV_ITEMS } from "@/lib/nav";
import { taskTypeLabel, type HumanTask, type TaskAction } from "@/lib/approvalsApi";
import { credentialKeys, mcpCredentialsApi, type OwnerSecretServer } from "@/lib/mcpCredentialsApi";

const MSG = defineMessages({
  createdAt: { id: "work.tasks.card.created-at", defaultMessage: "Tạo lúc {time}", description: "Thời điểm tạo việc; {time} đã định dạng" },
  expiresAt: { id: "work.tasks.card.expires-at", defaultMessage: "Hết hạn {time}", description: "Thời điểm hết hạn việc; {time} đã định dạng" },
  registerPat: { id: "work.tasks.card.register-pat", defaultMessage: "Đăng ký PAT {system}", description: "Nút dẫn tới đăng ký PAT; {system} = tên hệ thống" },
  openPage: { id: "work.tasks.card.open-nav", defaultMessage: "Mở {name}", description: "Nút mở một trang trong Portal; {name} = tên mục điều hướng" },
  expiredBadge: { id: "work.tasks.card.expired-badge", defaultMessage: "Đã hết hạn", description: "Nhãn việc chờ đã quá hạn" },
  expiredNote: { id: "work.tasks.card.expired-note", defaultMessage: "Việc này đã hết hạn nên không thể gửi nữa. Hãy chạy lại quy trình hoặc tạo lại yêu cầu từ nơi bạn bắt đầu.", description: "Giải thích việc chờ đã hết hạn, không còn nút gửi" },
  openFallback: { id: "work.tasks.card.open-fallback", defaultMessage: "Mở trang để làm tiếp", description: "Nút mở trang khi không biết tên mục điều hướng" },
});

/** Việc có hạn đã qua ⇒ không còn gửi / mở tiếp được (server vẫn là nơi quyết định cuối). */
export function isTaskExpired(task: HumanTask, now: number = Date.now()): boolean {
  if (!task.expires_at) return false;
  const at = Date.parse(task.expires_at);
  return !Number.isNaN(at) && at <= now;
}

/** Thay cho form / nút hành động của việc đã hết hạn: nói rõ vì sao và cách làm lại. */
export function TaskExpiredNote() {
  return (
    <p className="mt-4 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="status">
      {t(MSG.expiredNote)}
    </p>
  );
}

export function TaskHeader({ task }: { task: HumanTask }) {
  const expired = isTaskExpired(task);
  return (
    <div className="flex items-start gap-3">
      <Clock className="mt-0.5 h-5 w-5 shrink-0 text-status-warn" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <h2 className="font-semibold text-ink" data-i18n="user-content">{task.title}</h2>
        {task.description && <p className="mt-1 text-sm leading-6 text-muted" data-i18n="user-content">{task.description}</p>}
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
          <Badge className="bg-card-2 text-muted">{taskTypeLabel(task.task_type)}</Badge>
          {expired && <Badge className="bg-status-err-bg text-status-err">{t(MSG.expiredBadge)}</Badge>}
          <span>{t(MSG.createdAt, { time: fmtDateTime(task.created_at) })}</span>
          {task.expires_at && (
            <span className="inline-flex items-center gap-1 text-status-warn">
              <AlertCircle className="h-3 w-3" aria-hidden="true" />
              {t(MSG.expiresAt, { time: fmtDateTime(task.expires_at) })}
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
    return t(MSG.registerPat, { system: server?.display_name ?? action.system });
  }
  const path = action.to.split("?", 1)[0];
  const item = NAV_ITEMS.find((i) => i.to === path);
  return item ? t(MSG.openPage, { name: t(item.message) }) : t(MSG.openFallback);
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
      {isTaskExpired(task) ? <TaskExpiredNote /> : (
        <div className="mt-4">
          <Button type="button" onClick={() => navigate(action.to)}>
            {label}
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>
      )}
    </Card>
  );
}
