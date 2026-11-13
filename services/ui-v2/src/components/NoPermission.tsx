/**
 * Khung "chưa có quyền" DÙNG CHUNG của Portal (spec v3-identity-access-layer R-5 / D-6).
 *
 * Người dùng ĐÃ có đơn vị (tenant) nhưng thiếu permission cho một màn ⇒ thay vì
 * render màn rồi để từng API trả 403 thành một dòng lỗi chung chung, Portal hiện
 * MỘT khung rõ ràng với câu chữ cố định (`NO_PERMISSION_MESSAGE`, cùng câu mà
 * `lib/http.ts` gắn cho lỗi 403 của cổng quyền). Người CHƯA có đơn vị không bao giờ
 * tới đây — họ dừng ở `/login` với `NO_TENANT_MESSAGE` (`pages/Login.tsx`).
 *
 * Đây chỉ là lớp hiển thị: quyết định truy cập vẫn ở backend (`require_permission`).
 * Một CTA về "Giới thiệu chung" để khung không là ngõ cụt (ux-design-system §6).
 */
import { ShieldOff } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui";
import { noPermissionMessage } from "@/lib/http";
import { navLabel, OVERVIEW_PATH } from "@/lib/nav";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "shell.no-permission.title", defaultMessage: "Chưa có quyền", description: "Tiêu đề khung thiếu quyền dùng chung" },
  capability: { id: "shell.no-permission.capability", defaultMessage: "Quyền cần có:", description: "Nhãn trước mã permission còn thiếu (mã hiển thị trong <code>)" },
  back: { id: "shell.no-permission.back", defaultMessage: "Về {page}", description: "Nút quay về trang; {page} = nhãn nav của trang Giới thiệu chung" },
});

export function NoPermission({ capability }: { capability?: string }) {
  const navigate = useNavigate();
  return (
    <section
      role="alert"
      aria-labelledby="no-permission-title"
      data-testid="no-permission"
      className="flex flex-col items-center rounded-2xl border border-dashed border-line bg-card-2 px-6 py-16 text-center"
    >
      <div className="grid h-12 w-12 place-items-center rounded-2xl bg-status-err-bg text-status-err">
        <ShieldOff className="h-6 w-6" aria-hidden="true" />
      </div>
      <h1 id="no-permission-title" className="mt-4 text-base font-semibold text-ink">
        {t(MSG.title)}
      </h1>
      <p data-testid="no-permission-message" className="mt-1 max-w-md text-sm leading-6 text-muted">
        {noPermissionMessage()}
      </p>
      {capability && (
        <p data-testid="no-permission-capability" className="mt-2 text-xs text-muted">
          {t(MSG.capability)} <code>{capability}</code>
        </p>
      )}
      <Button variant="ghost" className="mt-6" onClick={() => navigate(OVERVIEW_PATH)}>
        {t(MSG.back, { page: navLabel(OVERVIEW_PATH) })}
      </Button>
    </section>
  );
}
