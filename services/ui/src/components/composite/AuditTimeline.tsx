import { cn } from "@/lib/utils";

export interface AuditEvent {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  detail?: string;
}

interface Props {
  events: AuditEvent[];
  className?: string;
}

export function AuditTimeline({ events, className }: Props) {
  if (!events.length) return <p className="text-sm text-muted-foreground">Không có sự kiện.</p>;

  return (
    <ol className={cn("relative border-l border-border pl-4 space-y-4", className)} aria-label="Dòng thời gian kiểm toán">
      {events.map((ev) => (
        <li key={ev.id} className="relative">
          <div className="absolute -left-[21px] top-1 h-3 w-3 rounded-full border-2 border-primary bg-background" />
          <time className="text-xs text-muted-foreground">{ev.timestamp}</time>
          <p className="text-sm font-medium">{ev.actor} — {ev.action}</p>
          {ev.detail && <p className="text-xs text-muted-foreground">{ev.detail}</p>}
        </li>
      ))}
    </ol>
  );
}
