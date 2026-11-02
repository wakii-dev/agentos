/**
 * Viên số đếm trên một tab (Phiếu duyệt, Quản trị kho văn bản…). MỘT nơi chọn cặp màu theo
 * trạng thái tab: tab đang chọn nằm trên nền gradient xanh `bg-gradient-ai`, cặp cảnh báo
 * (cam) không đạt 4.5:1 ở đó (~1,05:1 light, ~2,8:1 dark — #1658, #1730) ⇒ viên trắng cố định
 * + mực `on-ai-action` (6,08:1); tab không chọn nằm trên nền thẻ ⇒ cặp warn (đạt, #1646).
 */
import type { ComponentProps } from "react";
import { cn } from "@/lib/format";

export function TabCountBadge({
  active,
  className,
  children,
  ...rest
}: ComponentProps<"span"> & { active: boolean }) {
  return (
    <span
      {...rest}
      className={cn(
        "ml-2 inline-flex min-w-[1.25rem] items-center justify-center rounded-full px-1.5 py-0.5 text-xs font-semibold",
        active ? "bg-on-ai text-on-ai-action" : "bg-status-warn-bg text-status-warn",
        className,
      )}
    >
      {children}
    </span>
  );
}
