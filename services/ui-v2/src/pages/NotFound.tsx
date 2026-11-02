/**
 * Trang "Không tìm thấy trang" — đích của route `*` trong `App.tsx` (#1736). Trước đây route lạ
 * (`/glossary`, `/value`, link cũ trong tài liệu) âm thầm chuyển sang `/workflows` như thể người
 * dùng chủ động mở danh sách quy trình. Nay báo rõ đường dẫn không có và cho hai lối đi: Giới
 * thiệu chung và Chạy quy trình (không là ngõ cụt — ux-design-system §6).
 */
import { Compass } from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";
import { Button } from "@/components/ui";
import { OVERVIEW_PATH, navLabel } from "@/lib/nav";
import { defineMessages, t } from "@/lib/i18n";

const WORKFLOWS_PATH = "/workflows";

const MSG = defineMessages({
  title: { id: "shell.not-found.title", defaultMessage: "Không tìm thấy trang", description: "Tiêu đề trang khi đường dẫn không tồn tại" },
  body: { id: "shell.not-found.body", defaultMessage: "Đường dẫn {path} không có trong hệ thống. Có thể liên kết đã cũ hoặc gõ nhầm.", description: "Giải thích trang không tồn tại; {path} = đường dẫn người dùng đã mở (mã, giữ nguyên)" },
  hint: { id: "shell.not-found.hint", defaultMessage: "Chọn một mục ở menu bên trái, hoặc quay về một trang dưới đây.", description: "Gợi ý lối đi trên trang không tìm thấy" },
  toOverview: { id: "shell.not-found.to-overview", defaultMessage: "Về {page}", description: "Nút về trang Giới thiệu chung; {page} = nhãn nav của trang đó" },
  toWorkflows: { id: "shell.not-found.to-workflows", defaultMessage: "Mở {page}", description: "Nút mở trang Chạy quy trình; {page} = nhãn nav của trang đó" },
});

export function NotFoundPage() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  return (
    <section
      aria-labelledby="not-found-title"
      data-testid="not-found"
      className="flex flex-col items-center rounded-2xl border border-dashed border-line bg-card-2 px-6 py-16 text-center"
    >
      <div className="grid h-12 w-12 place-items-center rounded-2xl bg-status-info-bg text-status-info">
        <Compass className="h-6 w-6" aria-hidden="true" />
      </div>
      <h1 id="not-found-title" className="mt-4 text-base font-semibold text-ink">{t(MSG.title)}</h1>
      <p className="mt-1 max-w-md break-words text-sm leading-6 text-muted">
        {t(MSG.body, { path: pathname })}
      </p>
      <p className="mt-1 max-w-md text-sm leading-6 text-muted">{t(MSG.hint)}</p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        <Button onClick={() => navigate(OVERVIEW_PATH)}>
          {t(MSG.toOverview, { page: navLabel(OVERVIEW_PATH) })}
        </Button>
        <Button variant="ghost" onClick={() => navigate(WORKFLOWS_PATH)}>
          {t(MSG.toWorkflows, { page: navLabel(WORKFLOWS_PATH) })}
        </Button>
      </div>
    </section>
  );
}
