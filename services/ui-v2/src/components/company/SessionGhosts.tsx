import type { BotBubble } from "@/lib/companyTypes";

/**
 * (tk_a28434b2eb) Bóng session bên trong quả cầu bot — mỗi bóng = chấm màu
 * theo status + nhãn session id ngắn #abcdef.
 */
export function SessionGhosts({ bot }: { bot: BotBubble }) {
  if ((bot.sessions?.length ?? 0) === 0) return null;
  return (
    <div className="bbgo-sessions" data-testid={`sessions-${bot.id}`}>
      {bot.sessions!.map((sess) => (
        <span key={sess.sessionId} className={`bbgo-session-dot st-${sess.status}`}
              title={`${sess.sessionId} · ${sess.status}`}>
          <i aria-hidden="true" />
          #{String(sess.sessionId ?? "").slice(-6)}
        </span>
      ))}
    </div>
  );
}
