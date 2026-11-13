/**
 * Hiện chữ có link bấm được, mở tab mới (spec kb-feedback-wave **R-14**).
 *
 * MỘT component dùng chung cho mọi nơi chữ có thể chứa URL: câu trả lời của Tím,
 * trích dẫn, nội dung FAQ, ghi chú đánh giá, nghĩa trong từ điển, màn quản trị.
 * Thêm chỗ thứ hai tự tách link = hai luật an toàn khác nhau (rules.md §13.1.3).
 *
 * An toàn (xem `lib/linkify.ts` cho luật + test):
 *  - chỉ `http(s)://` thành link — `javascript:`/`data:` không bao giờ;
 *  - tách chuỗi thành text + `<a>` bằng React, **KHÔNG** `dangerouslySetInnerHTML`;
 *  - `target="_blank"` luôn đi với `rel="noopener noreferrer"` (chặn tab-nabbing);
 *  - dấu câu cuối URL không bị nuốt vào link.
 */
import { type ReactNode } from "react";
import { linkifyTokens } from "@/lib/kbLinkify";

/**
 * Class của thẻ link. Semantic token (rules.md §3.7) + gạch chân: trong một khối
 * chữ dài, chỉ đổi màu thì người mù màu không thấy đây là link.
 */
const LINK_CLS =
  "text-accent underline decoration-accent/40 underline-offset-2 transition " +
  "hover:decoration-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent " +
  "break-words";

export function Linkify({
  text, className,
}: {
  /** Chữ thô. `null`/`undefined` ⇒ không render gì (nơi gọi không cần tự kiểm). */
  text: string | null | undefined;
  /** Class cho thẻ bọc; không truyền ⇒ render thẳng vào chỗ gọi (không thêm box). */
  className?: string;
}): ReactNode {
  const tokens = linkifyTokens(text ?? "");
  if (tokens.length === 0) return null;

  const body = tokens.map((t, i) =>
    t.kind === "link" ? (
      // key = vị trí trong chuỗi: token không có id tự nhiên, và thứ tự chính là
      // danh tính duy nhất của nó (danh sách này không bao giờ bị sắp lại).
      <a
        key={`l-${i}`}
        href={t.href}
        target="_blank"
        rel="noopener noreferrer"
        className={LINK_CLS}
      >
        {t.value}
      </a>
    ) : (
      <span key={`t-${i}`}>{t.value}</span>
    ),
  );

  return className ? <span className={className}>{body}</span> : <>{body}</>;
}
