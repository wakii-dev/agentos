/**
 * Khung vàng "Monitor chưa đăng ký PAT" trong hộp quyết định phiếu (#2156 + #2259, specs
 * ams-w1-02-aegis D-6.3 / R-13 và ams-w1-02-single-card R-7).
 *
 * Dữ liệu: `actor_readiness` của dòng `GET /approvals` (server tính lại mỗi lần đọc theo
 * `actor_ref` đã lưu — `lib/approvalActorReadiness.ts`). `ready=false` ⇒ nêu từng Monitor + hệ
 * thống còn thiếu PAT kèm đồng ý tự động ghi, cách đăng ký (link nội bộ «Kết nối của tôi» qua
 * router, chọn sẵn hệ thống), hoặc đổi Monitor ở ô sửa của phiếu. Câu chữ theo cờ server
 * `reject_blocked`: true ⇒ nói «Đồng ý duyệt» VÀ «Từ chối» đều khoá (bước từ chối cũng ghi đứng
 * tên Monitor); false ⇒ chỉ «Đồng ý duyệt» khoá, vẫn từ chối được. Việc khoá nút nằm ở hộp quyết
 * định, cùng cờ này. Lúc quyết, server kiểm lại theo Monitor hiện tại và vẫn là cổng cuối (409
 * `APPROVAL_ACTOR_NOT_READY`). Khoá vắng hoặc `ready=true` ⇒ không render. Màu chỉ qua token
 * `status-warn` (cùng khung cảnh báo sửa phiếu của hộp quyết định).
 */
import { Link } from "react-router-dom";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { type Approval } from "@/lib/approvalsApi";
import { actorReadinessOf, connectionsPathFor } from "@/lib/approvalActorReadiness";

const ACTOR_READY_MSG = defineMessages({
  headingBoth: {
    id: "work.approvals.actor-ready.heading-both",
    defaultMessage: "Chưa duyệt hoặc từ chối được — Monitor chưa đăng ký PAT",
    description: "Tiêu đề khung vàng khi server báo reject_blocked=true: khoá cả Đồng ý lẫn Từ chối",
  },
  headingApprove: {
    id: "work.approvals.actor-ready.heading-approve",
    defaultMessage: "Chưa duyệt được — Monitor chưa đăng ký PAT",
    description: "Tiêu đề khung vàng khi server báo reject_blocked=false: chỉ khoá Đồng ý, vẫn Từ chối được",
  },
  missing: {
    id: "work.approvals.actor-ready.missing",
    defaultMessage: "Monitor <b>{actor}</b> chưa có PAT {system} kèm đồng ý tự động ghi. Nhờ người đó vào <link>Kết nối của tôi</link> → {system}, đăng ký PAT và tick ô đồng ý tự động ghi.",
    description: "Một Monitor còn thiếu PAT; {actor} = tên Monitor (in đậm qua <b>), {system} = tên hệ thống; <link> = liên kết tới trang Kết nối của tôi",
  },
  afterBoth: {
    id: "work.approvals.actor-ready.after-both",
    defaultMessage: "Phiếu vẫn ở «Chờ duyệt». Cả Đồng ý duyệt lẫn Từ chối đều bị khoá vì cả hai đều ghi lên ticket đứng tên Monitor. Monitor đăng ký xong thì khung này tự tắt và hai nút mở lại. Hoặc đổi Monitor ở ô sửa bên dưới (nếu phiếu có) rồi duyệt.",
    description: "Câu cuối khung vàng khi reject_blocked=true: phiếu giữ ở tab Chờ duyệt, khoá cả hai nút quyết định, tự hết khi đăng ký PAT, hoặc đổi Monitor ở ô sửa",
  },
  afterApprove: {
    id: "work.approvals.actor-ready.after-approve",
    defaultMessage: "Phiếu vẫn ở «Chờ duyệt». Đồng ý duyệt bị khoá vì duyệt sẽ ghi lên ticket đứng tên Monitor. Từ chối vẫn dùng được. Monitor đăng ký xong thì khung này tự tắt và nút Đồng ý mở lại. Hoặc đổi Monitor ở ô sửa bên dưới (nếu phiếu có) rồi duyệt.",
    description: "Câu cuối khung vàng khi reject_blocked=false: chỉ khoá Đồng ý, vẫn Từ chối được, tự hết khi đăng ký PAT, hoặc đổi Monitor ở ô sửa",
  },
  unknown: {
    id: "work.approvals.actor-ready.unknown",
    defaultMessage: "Monitor của một lần ghi chưa có PAT dùng được. Nhờ họ vào <link>Kết nối của tôi</link> để đăng ký.",
    description: "Khi server báo chưa sẵn sàng nhưng không nêu được ai; <link> = liên kết tới trang Kết nối của tôi",
  },
});

const LINK_CLASS =
  "font-medium underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded";

export function ApprovalActorReadiness({ approval }: { approval: Approval }) {
  const readiness = actorReadinessOf(approval);
  if (!readiness || readiness.ready) return null;
  // Câu chữ theo ĐÚNG cờ server (`reject_blocked`), cùng nguồn với việc khoá nút ở hộp quyết định.
  const rejectBlocked = readiness.reject_blocked;
  return (
    <section
      data-testid="actor-readiness"
      role="alert"
      className="rounded-xl border border-status-warn bg-status-warn-bg px-4 py-3 text-sm leading-6 text-status-warn"
    >
      <h3 className="mb-1 font-semibold">
        {t(rejectBlocked ? ACTOR_READY_MSG.headingBoth : ACTOR_READY_MSG.headingApprove)}
      </h3>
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
      <p className="mt-1">
        {t(rejectBlocked ? ACTOR_READY_MSG.afterBoth : ACTOR_READY_MSG.afterApprove)}
      </p>
    </section>
  );
}
