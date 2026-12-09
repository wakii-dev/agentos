/**
 * Vỏ cột trái trang Dạy việc: kéo file thả vào BẤT KỲ ĐÂU trong cột đều nạp làm file mẫu (spec
 * ui-ux-polish-wave-2 R-A5). Đang kéo ngang cột ⇒ viền đứt + nền báo. Chỉ giữ cờ `dragging` (giao diện thuần).
 */
import { useState, type ReactNode } from "react";
import { cn } from "@/lib/format";
export interface TeachDropShellProps {
  onFiles: (files: File[]) => void;
  className?: string;
  children: ReactNode;
}
export function TeachDropShell({ onFiles, className, children }: TeachDropShellProps) {
  const [dragging, setDragging] = useState(false);
  return (
    <div
      data-dragging={dragging}
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(event) => {
        // Rời sang phần tử con vẫn là còn trong cột.
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        const files = Array.from(event.dataTransfer?.files ?? []);
        if (files.length > 0) onFiles(files);
      }}
      className={cn("rounded-2xl transition", dragging && "bg-card-2 outline-2 outline-dashed outline-accent", className)}
    >
      {children}
    </div>
  );
}
