import { type ComponentProps } from "react";
import { cn } from "@/lib/format";

/** `ComponentProps` (React 19) để nhận `ref` như prop thường — không cần forwardRef. */
export function TextInput({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      className={cn(
        "rounded-xl border border-line-field bg-card px-3 py-2 text-sm text-ink transition duration-200 placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent focus-visible:shadow-[var(--glow-ai)]",
        className,
      )}
      {...props}
    />
  );
}
