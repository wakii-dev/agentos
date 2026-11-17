/**
 * Khung vàng "người phụ trách ticket chưa đăng ký PAT" trong hộp quyết định phiếu (#2156,
 * spec ams-w1-02-aegis D-6.3 / R-13).
 *
 * Dữ liệu: `actor_readiness` của dòng `GET /approvals` (server tính lại mỗi lần đọc —
 * `lib/approvalActorReadiness.ts`). `ready=false` ⇒ nêu từng người + hệ thống còn thiếu PAT
 * kèm đồng ý tự động ghi, cách đăng ký (link nội bộ «Kết nối của tôi» qua router, chọn sẵn hệ
 * thống), hoặc đổi người ở ô sửa của phiếu. Nút «Đồng ý duyệt» do hộp quyết định khoá; server
 * vẫn là cổng cuối (409 `APPROVAL_ACTOR_NOT_READY`). Khoá vắng hoặc `ready=true` ⇒ không render.
 * Màu chỉ qua token `status-warn` (cùng khung cảnh báo sửa phiếu của hộp quyết định).
 */
import { Link } from "react-router-dom";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { type Approval } from "@/lib/approvalsApi";
import { actorReadinessOf, connectionsPathFor } from "@/lib/approvalActorReadiness";

const ACTOR_READY_MSG = defineMessages({
  heading: {
    id: "work.approvals.actor-ready.heading",
    defaultMessage: "Chưa duyệt được — người phụ trách ticket chưa đăng ký PAT",
    description: "Tiêu đề khung vàng: người đứng tên các lần ghi (vd Monitor) chưa có PAT dùng được",
  },
  missing: {
    id: "work.approvals.actor-ready.missing",
    defaultMessage: "<b>{actor}</b> chưa có PAT {system} kèm đồng ý tự động ghi. Nhờ người đó vào <link>Kết nối của tôi</link> → {system}, đăng ký PAT và tick ô đồng ý tự động ghi.",
    description: "Một người còn thiếu PAT; {actor} = tên người phụ trách (in đậm qua <b>), {system} = tên hệ thống; <link> = liên kết tới trang Kết nối của tôi",
  },
  after: {
    id: "work.approvals.actor-ready.after",
    defaultMessage: "Phiếu vẫn ở «Chờ duyệt». Người đó đăng ký xong thì khung này tự tắt và nút Đồng ý duyệt mở lại. Hoặc đổi người phụ trách ở ô sửa bên dưới (nếu phiếu có) rồi duyệt.",
    description: "Câu cuối khung vàng: phiếu giữ ở tab Chờ duyệt, tự hết khi đăng ký PAT, hoặc đổi người ở ô sửa",
  },
  unknown: {
    id: "work.approvals.actor-ready.unknown",
    defaultMessage: "Người phụ trách của một lần ghi chưa có PAT dùng được. Nhờ họ vào <link>Kết nối của tôi</link> để đăng ký.",
    description: "Khi server báo chưa sẵn sàng nhưng không nêu được ai; <link> = liên kết tới trang Kết nối của tôi",
  },
});

const LINK_CLASS =
  "font-medium underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded";

export function ApprovalActorReadiness({ approval }: { approval: Approval }) {
  const readiness = actorReadinessOf(approval);
  if (!readiness || readiness.ready) return null;
  return (
    <section
      data-testid="actor-readiness"
      role="alert"
      className="rounded-xl border border-status-warn bg-status-warn-bg px-4 py-3 text-sm leading-6 text-status-warn"
    >
      <h3 className="mb-1 font-semibold">{t(ACTOR_READY_MSG.heading)}</h3>
      {readiness.missing.length > 0 ? (
        <ul className="flex list-disc flex-col gap-1 pl-5">
          {readiness.missing.map((gap) => (
            <li key={`${gap.actor}|${gap.system}`} data-i18n="user-content">
              {tNode(ACTOR_READY_MSG.missing, {
                actor: gap.actor,
                system: gap.system_label,
                b: (chunks) => <strong className="font-semibold">{chunks}</strong>,
                link: (chunks) => (
                  <Link to={connectionsPathFor(gap.system)} className={LINK_CLASS}>{chunks}</Link>
                ),
              })}
            </li>
          ))}
        </ul>
      ) : (
        <p>
          {tNode(ACTOR_READY_MSG.unknown, {
            link: (chunks) => <Link to={connectionsPathFor("")} className={LINK_CLASS}>{chunks}</Link>,
          })}
        </p>
      )}
      <p className="mt-1">{t(ACTOR_READY_MSG.after)}</p>
    </section>
  );
}
