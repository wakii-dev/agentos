/**
 * Ảnh đại diện của "Tím" — trợ lý tra quy định (R-32, T-25).
 *
 * Inline SVG, KHÔNG phụ thuộc gói ngoài và không tải ảnh: avatar xuất hiện trên
 * mọi bóng chat nên một request ảnh cho mỗi lượt là phí, còn emoji thì mỗi hệ
 * điều hành vẽ một kiểu.
 *
 * Màu lấy từ `currentColor` (lớp cha đặt `text-domain-people` — token tím duy
 * nhất trong bộ token), nên dark mode tự theo theme mà không có raw palette
 * (rules.md §3.7). Nét mặt dùng `--color-on-ai` (luôn sáng) để nổi trên nền tím
 * ở cả hai theme.
 *
 * A11y: `role="img"` + `aria-label` ⇒ screen reader đọc "Tím" thay vì bỏ qua;
 * các chi tiết bên trong là trang trí nên `aria-hidden` theo element gốc.
 */
import { cn } from "@/lib/format";
import { TIM } from "@/lib/kbLabels";

export function TimAvatar({ className, size = 28 }: { className?: string; size?: number }) {
  return (
    <span
      role="img"
      aria-label={TIM.name}
      title={TIM.name}
      className={cn(
        "inline-grid shrink-0 place-items-center text-domain-people",
        className,
      )}
      style={{ width: size, height: size }}
    >
      <svg viewBox="0 0 32 32" width={size} height={size} focusable="false">
        {/* Thân: khối tròn hơi lệch cho đỡ cứng, không phải hình tròn hoàn hảo. */}
        <path
          fill="currentColor"
          d="M16 2.6c7.2 0 12.8 4.8 12.8 12 0 7.6-5 13.4-12.8 13.4S3.2 22.2 3.2 14.6C3.2 7.4 8.8 2.6 16 2.6Z"
        />
        {/* Chùm tóc/ăng-ten — dấu hiệu "trợ lý", giữ nét mascot. */}
        <path
          fill="currentColor"
          d="M16 1.1c.8 0 1.4.6 1.4 1.4v2.2h-2.8V2.5c0-.8.6-1.4 1.4-1.4Z"
        />
        <circle cx="16" cy="1.1" r="1.9" fill="currentColor" />
        {/* Mắt + miệng cười: luôn màu sáng để tương phản trên nền tím. */}
        <circle cx="11.6" cy="14" r="2.1" fill="var(--color-on-ai)" />
        <circle cx="20.4" cy="14" r="2.1" fill="var(--color-on-ai)" />
        <path
          d="M12.2 19.6c1 1.5 2.3 2.2 3.8 2.2s2.8-.7 3.8-2.2"
          fill="none"
          stroke="var(--color-on-ai)"
          strokeWidth="1.8"
          strokeLinecap="round"
        />
        {/* Má hồng nhẹ — dùng chính currentColor pha loãng, không thêm token. */}
        <circle cx="7.4" cy="18" r="1.6" fill="var(--color-on-ai)" opacity="0.35" />
        <circle cx="24.6" cy="18" r="1.6" fill="var(--color-on-ai)" opacity="0.35" />
      </svg>
    </span>
  );
}
