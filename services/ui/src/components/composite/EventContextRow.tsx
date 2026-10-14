/**
 * EventContextRow — render IP + parsed device for an audit event.
 *
 * UI Parity Pass-1 §7.2 (decision D-Audit-context): "Show IP + parsed
 * device on hover (popover)". Renders nothing when payload has no
 * client_ip / user_agent — graceful for events that never captured them
 * (most events don't; we currently only audit IP/UA on login).
 */
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { MonitorSmartphone } from "lucide-react";
import { parseUserAgent } from "@/lib/userAgentParser";

interface EventContextRowProps {
  payload?: Record<string, unknown> | null;
}

export function EventContextRow({ payload }: EventContextRowProps) {
  if (!payload) return null;

  const clientIp = typeof payload.client_ip === "string" ? payload.client_ip : "";
  const userAgent = typeof payload.user_agent === "string" ? payload.user_agent : "";
  if (!clientIp && !userAgent) return null;

  const parsed = parseUserAgent(userAgent);
  const summary =
    parsed && clientIp
      ? `${parsed.browser} · ${parsed.os} · ${clientIp}`
      : parsed
        ? `${parsed.browser} · ${parsed.os}`
        : clientIp;

  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] text-muted-foreground hover:bg-bg hover:text-ink-2 focus:outline-none focus:ring-1 focus:ring-accent"
          aria-label="Thông tin thiết bị và địa chỉ IP"
        >
          <MonitorSmartphone className="h-3 w-3" aria-hidden="true" />
          <span className="font-mono">{summary}</span>
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-80 text-xs">
        <dl className="space-y-2">
          {clientIp && (
            <div>
              <dt className="text-[11px] uppercase tracking-wider text-muted-foreground">
                Địa chỉ IP
              </dt>
              <dd className="font-mono text-ink">{clientIp}</dd>
            </div>
          )}
          {parsed && (
            <>
              <div>
                <dt className="text-[11px] uppercase tracking-wider text-muted-foreground">
                  Trình duyệt
                </dt>
                <dd className="text-ink">{parsed.browser}</dd>
              </div>
              <div>
                <dt className="text-[11px] uppercase tracking-wider text-muted-foreground">
                  Hệ điều hành
                </dt>
                <dd className="text-ink">{parsed.os}</dd>
              </div>
              <div>
                <dt className="text-[11px] uppercase tracking-wider text-muted-foreground">
                  User-Agent gốc
                </dt>
                <dd className="break-all font-mono text-[11px] text-muted-foreground">
                  {parsed.raw}
                </dd>
              </div>
            </>
          )}
          {!parsed && userAgent && (
            <div>
              <dt className="text-[11px] uppercase tracking-wider text-muted-foreground">
                User-Agent
              </dt>
              <dd className="break-all font-mono text-[11px] text-muted-foreground">
                {userAgent}
              </dd>
            </div>
          )}
        </dl>
      </PopoverContent>
    </Popover>
  );
}
