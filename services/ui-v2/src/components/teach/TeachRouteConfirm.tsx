/**
 * Chip "đang nói về C" + xác nhận định tuyến chủ đề (spec `teach-compose-v2` R-33 · R-31; D-35 ·
 * D-36). PRESENTATIONAL.
 *
 *   • Chip: lời sửa gõ trong hội thoại sẽ nhắm kỹ năng ở con trỏ — người dạy luôn thấy đó là bước nào.
 *   • `pending_route`: bộ phân loại ĐỀ XUẤT lượt vừa rồi nói về một bước khác; chưa áp gì. Người dạy
 *     chọn bước bằng nút ⇒ gửi vào hội thoại câu tham chiếu tất định ("Bước C"), server xác nhận.
 *   • `pending_unlock`: lời sửa nhắm một bước ĐÃ KHOÁ ⇒ chỉ cú bấm "Mở khoá" của người dạy mới mở
 *     (không bao giờ từ đầu ra model); server áp lời sửa đang chờ sau khi mở khoá.
 */
import { Lock, MessageSquare } from "lucide-react";
import { Button } from "@/components/ui";
import type { TeachLoopView, TeachSkillView } from "@/lib/teachLessonApi";
import { routeReplyText, skillById, skillLabel } from "@/components/teach/teachLessonModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  talkingAbout: { id: "teach.route-confirm.talking-about", defaultMessage: "Đang nói về {skill}", description: "Chip: lời sửa sẽ nhắm bước này; {skill} = nhãn bước" },
  proposed: { id: "teach.route-confirm.proposed", defaultMessage: "Em hiểu câu vừa rồi nói về bước {skill} — đúng không? Chưa chọn thì em chưa đổi gì.", description: "Hỏi xác nhận bước mà câu vừa rồi nói tới" },
  which: { id: "teach.route-confirm.which", defaultMessage: "Anh/chị đang nói về bước nào? Chưa chọn thì em chưa đổi gì.", description: "Hỏi người dạy đang nói về bước nào" },
  locked: { id: "teach.route-confirm.locked", defaultMessage: "Bước {skill} đã khoá. Mở khoá để em áp lời sửa vừa rồi? Không mở thì bước giữ nguyên.", description: "Hỏi mở khoá bước đã khoá để áp lời sửa" },
  unlock: { id: "teach.route-confirm.unlock", defaultMessage: "Mở khoá {letter}", description: "Nút mở khoá bước; {letter} = chữ cái bước" },
});

export interface TeachRouteConfirmProps {
  view: TeachLoopView;
  busy: boolean;
  /** Gửi một câu vào hội thoại (cùng đường với ô nhập — `POST /teach/{id}/chat`). */
  onSay: (text: string) => void;
  onUnlock: (elementId: string) => void;
}

export function TeachRouteConfirm({ view, busy, onSay, onUnlock }: TeachRouteConfirmProps) {
  const cursor = skillById(view, view.cursor);
  const route = view.pending_route;
  const proposed = route ? skillById(view, route.proposed) : undefined;
  const candidates = (route?.candidates ?? []).map((id) => skillById(view, id)).filter((skill): skill is TeachSkillView => skill !== undefined);
  const unlock = view.pending_unlock ? skillById(view, view.pending_unlock.element_id) : undefined;

  if (!cursor && !route && !unlock) return null;
  return (
    <div className="flex flex-col gap-2" data-testid="route-confirm">
      {cursor && (
        <p
          className="inline-flex items-center gap-1.5 self-start rounded-full bg-accent/10 px-3 py-1 text-xs font-semibold text-accent"
          data-testid="route-chip"
          data-cursor-letter={cursor.letter}
        >
          <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
          {t(MSG.talkingAbout, { skill: skillLabel(cursor) })}
        </p>
      )}
      {route && (
        <div className="rounded-xl border border-status-info/40 bg-status-info-bg p-3" role="group" aria-labelledby="teach-route-question" data-testid="pending-route">
          <p id="teach-route-question" className="text-xs leading-5 text-ink">
            {proposed
              ? t(MSG.proposed, { skill: skillLabel(proposed) })
              : t(MSG.which)}
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            {candidates.map((skill) => (
              <Button key={skill.element_id} variant="ghost" className="px-2 py-1 text-xs" disabled={busy} onClick={() => onSay(routeReplyText(skill))}>
                {skillLabel(skill)}
              </Button>
            ))}
          </div>
        </div>
      )}
      {unlock && (
        <div className="rounded-xl border border-status-warn/40 bg-status-warn-bg p-3" role="group" aria-labelledby="teach-unlock-question" data-testid="pending-unlock">
          <p id="teach-unlock-question" className="text-xs leading-5 text-ink">
            {t(MSG.locked, { skill: skillLabel(unlock) })}
          </p>
          <Button variant="ghost" className="mt-2 px-2 py-1 text-xs" disabled={busy} onClick={() => onUnlock(unlock.element_id)}>
            <Lock className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.unlock, { letter: unlock.letter })}
          </Button>
        </div>
      )}
    </div>
  );
}
