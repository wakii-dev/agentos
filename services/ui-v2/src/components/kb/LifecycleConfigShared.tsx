/**
 * Mảnh dùng chung của tab "Cấu hình vòng đời" và "Chỉ số AI" (spec kb-doc-faq-lifecycle
 * D-5, D-7, R-19): khung một mục cấu hình, ô chọn, thông báo đã lưu, danh sách phòng ban.
 *
 * Phòng ban lấy từ dữ liệu thật: `owner_department_slug` của danh mục (`/kb/categories`,
 * cùng query key với tab Danh mục) — không có danh sách cứng ở FE.
 */
import { useEffect, useState, type ReactNode, type SelectHTMLAttributes } from "react";
import { useQuery } from "@tanstack/react-query";
import { kbApi, type KbCategoryWithOwner } from "@/lib/kbApi";
import { faqErrorCode, faqErrorMessage } from "@/lib/kbFaqApi";
import { isPermissionDenied } from "@/lib/http";
import { useCapability } from "@/lib/useCapability";
import { Card } from "@/components/ui";
import { cn } from "@/lib/format";
import { configReadOnlyText } from "@/lib/kbQualityLabels";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  noConfig: { id: "kb.lifecycle-config-shared.no-config", defaultMessage: "Anh chị chưa có quyền cấu hình vòng đời (kb.config) — chỉ xem được, không lưu được.", description: "Lỗi quyền" },
  noAdmin: { id: "kb.lifecycle-config-shared.no-admin", defaultMessage: "Anh chị chưa có quyền quản trị kho văn bản (kb.admin) — chỉ xem được, không lưu được.", description: "Lỗi quyền" },
  selfGrant: { id: "kb.lifecycle-config-shared.self-grant", defaultMessage: "Không thể tự cấp hoặc đổi quyền cho chính mình — nhờ quản trị khác thực hiện.", description: "Lỗi" },
  refused: { id: "kb.lifecycle-config-shared.refused", defaultMessage: "Anh chị không có quyền xem {what}. Cần quyền quản trị kho văn bản (kb.admin).", description: "Từ chối xem; {what} = tên dữ liệu" },
  loadError: { id: "kb.lifecycle-config-shared.load-error", defaultMessage: "Không tải được {what}.", description: "Lỗi tải; {what} = tên dữ liệu" },
});

export const SELECT_CLS =
  "rounded-xl border border-line-field bg-card px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

/** ASCII kebab-case — cùng CHECK của backend cho `department_slug`. */
export const DEPT_RE = /^[a-z0-9]+(-[a-z0-9]+)*$/;

export function SelectInput({ className, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={cn(SELECT_CLS, className)} {...props} />;
}

export function ConfigSection({
  id, title, desc, children,
}: { id: string; title: string; desc?: string; children: ReactNode }) {
  return (
    <Card>
      <section aria-labelledby={id} className="flex flex-col gap-4">
        <div>
          <h3 id={id} className="text-base font-semibold text-ink">{title}</h3>
          {desc && <p className="mt-1 text-xs leading-5 text-muted">{desc}</p>}
        </div>
        {children}
      </section>
    </Card>
  );
}

/** Thông báo "đã lưu" (role=status) tự ẩn sau vài giây — thay toast. */
export function SavedNote({ message, onDone }: { message: string; onDone: () => void }) {
  useEffect(() => {
    if (!message) return undefined;
    const t = window.setTimeout(onDone, 4000);
    return () => window.clearTimeout(t);
  }, [message, onDone]);
  if (!message) return null;
  return (
    <p className="rounded-xl bg-status-ok-bg px-3 py-2 text-sm text-status-ok" role="status">
      {message}
    </p>
  );
}

/** `useState` cho thông báo đã lưu + hàm xoá ổn định. */
export function useSavedNote(): [string, (m: string) => void, () => void] {
  const [msg, setMsg] = useState("");
  const [clear] = useState(() => () => setMsg(""));
  return [msg, setMsg, clear];
}

/** Quyền GHI cấu hình vòng đời (chuỗi duyệt, mã lý do, ngưỡng, SLA, phòng ban sở hữu danh
 * mục): `kb.config` — chỉ quản trị nền tảng (review pass 1, quyết định 1). Cấp 1 / Cấp 2 giữ
 * `kb.admin` để nạp và quyết trong chuỗi nhưng không tự nắn đường duyệt của mình. Cùng cơ
 * chế `capabilities` của `/auth/me` (fail-open khi chưa biết — backend vẫn chặn 403). */
export const CONFIG_PERMISSION = "kb.config";

export function useCanConfigure(): boolean {
  return useCapability(CONFIG_PERMISSION).allowed;
}

/** Câu "chỉ đọc" khi người dùng không có `kb.config` (v2 R-48: mọi sub-tab Cấu hình). */
export function ConfigReadOnlyNote() {
  return (
    <p className="rounded-xl bg-card-2 px-3 py-2 text-sm text-muted" role="note" data-testid="kb-config-read-only">
      {configReadOnlyText()}
    </p>
  );
}

/**
 * v2 R-48: vai không có `kb.config` vẫn THẤY biểu mẫu cấu hình nhưng mọi ô bị khoá. Một
 * `<fieldset disabled>` khoá cùng lúc mọi input / select / button con (chuẩn HTML) — ô mới
 * thêm vào biểu mẫu tự bị khoá, không phải nhớ gắn `disabled` từng ô. Nơi dùng vẫn chặn hàm
 * submit khi `locked` (không có đường gửi nào), server vẫn trả 403.
 */
export function ConfigLock({ locked, className, children }: {
  locked: boolean; className?: string; children: ReactNode;
}) {
  return (
    <fieldset disabled={locked} className={cn("m-0 min-w-0 border-0 p-0", className)}
      data-testid={locked ? "kb-config-locked" : undefined}>
      {children}
    </fieldset>
  );
}

/** API từ chối (403) ⇒ màn chỉ đọc. */
export function isRefused(err: unknown): boolean {
  if (isPermissionDenied(err)) return true;
  return (err as { status?: number } | null)?.status === 403;
}

/** Khoá quyền thiếu trong problem của cổng quyền (`permission`), nếu đọc được. */
function deniedKey(err: unknown): string {
  try {
    return String((JSON.parse((err as { body?: string }).body ?? "") as { permission?: unknown }).permission ?? "");
  } catch {
    return "";
  }
}

/** Câu lỗi cho người dùng: ưu tiên `message_vi` của server, rồi bảng mã. */
export function configErrorMessage(err: unknown, fallback: string): string {
  if (isPermissionDenied(err)) {
    return deniedKey(err) === CONFIG_PERMISSION
      ? t(MSG.noConfig)
      : t(MSG.noAdmin);
  }
  if (faqErrorCode(err) === "SELF_GRANT_FORBIDDEN") {
    return faqErrorMessage(err, t(MSG.selfGrant));
  }
  return faqErrorMessage(err, fallback);
}

/** Thông báo khi danh sách cấu hình không đọc được (403 ⇒ chỉ đọc / không có quyền). */
export function RefusedNote({ err, what }: { err: unknown; what: string }) {
  const text = isRefused(err)
    ? t(MSG.refused, { what })
    : configErrorMessage(err, t(MSG.loadError, { what }));
  return (
    <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-sm text-status-warn" role="alert">{text}</p>
  );
}

/** Danh sách slug phòng ban sở hữu danh mục (không trùng, sắp xếp). */
export function useDepartmentOptions(): string[] {
  const q = useQuery({ queryKey: ["kb", "categories"], queryFn: () => kbApi.listCategories() });
  const slugs = new Set<string>();
  for (const c of (q.data?.categories ?? []) as KbCategoryWithOwner[]) {
    if (c.owner_department_slug) slugs.add(c.owner_department_slug);
  }
  return [...slugs].sort();
}
