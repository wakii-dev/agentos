/**
 * Khối "Sẽ gửi ra hãng ngoài" trong hộp quyết định (spec mcp-external-gateway R-6/R-7).
 *
 * Phiếu duyệt gắn với ĐÚNG nội dung sẽ gửi (mã nội dung = hash của server + tool +
 * tham số). Người duyệt phải thấy chính nội dung đó: gửi tới đâu (`server.tool`),
 * ai đọc được, và cờ "Nội dung từ bên ngoài" khi nội dung dựa trên dữ liệu không tin
 * cậy đọc từ hãng ngoài.
 *
 * An toàn hiển thị: mọi giá trị tham số render dưới dạng CHỮ (React escape) — không
 * bao giờ `dangerouslySetInnerHTML`; nội dung từ hãng ngoài có thể chứa markup độc.
 * Thuần trình bày — dữ liệu đến từ `payload.egress_bindings` qua `egressBindingsOf`.
 */
import { ExternalContentBadge } from "@/components/approvals/GovernanceBadges";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { enumLabel, enumTitle } from "@/lib/enumLabel";
import {
  EGRESS_AUDIENCE_LABELS,
  EXTERNAL_CONTENT_HINT,
  egressBindingsOf,
  shortContentHash,
  type Approval,
  type EgressBinding,
} from "@/lib/approvalsApi";

const MSG = defineMessages({
  bindingAria: { id: "work.approvals.egress.binding-aria", defaultMessage: "Lần gửi tới {target}", description: "aria-label một lần gửi ra ngoài; {target} = server.tool" },
  sendTo: { id: "work.approvals.egress.send-to", defaultMessage: "Gửi tới: <code>{target}</code>", description: "Đích gửi; {target} = server.tool trong thẻ <code>" },
  audience: { id: "work.approvals.egress.audience", defaultMessage: "Người nhận: <b>{audience}</b>", description: "Ai đọc được nội dung gửi; {audience} in đậm qua thẻ <b>" },
  noPreview: { id: "work.approvals.egress.no-preview", defaultMessage: "Phiếu này không kèm bản xem nội dung — chỉ có mã nội dung để đối chiếu.", description: "Phiếu không có bản xem tham số gửi ra ngoài" },
  noArgs: { id: "work.approvals.egress.no-args", defaultMessage: "(không có tham số)", description: "Lần gửi không có tham số" },
  truncated: { id: "work.approvals.egress.truncated", defaultMessage: "(đã rút gọn) — nội dung dài, chỉ hiện phần đầu.", description: "Tham số đã bị rút gọn vì quá dài" },
  hash: { id: "work.approvals.egress.hash", defaultMessage: "Mã nội dung: <code>{hash}</code>", description: "Mã băm nội dung (rút gọn) trong thẻ <code>" },
  heading: { id: "work.approvals.egress.heading", defaultMessage: "Nội dung sẽ gửi ra hãng ngoài", description: "Tiêu đề khối nội dung sẽ gửi ra hãng ngoài" },
  intro: { id: "work.approvals.egress.intro", defaultMessage: "Duyệt là đồng ý gửi ĐÚNG nội dung dưới đây. Nội dung đổi sau khi duyệt sẽ bị chặn.", description: "Giải thích phiếu gắn với đúng nội dung gửi" },
});

/** Chuỗi giữ nguyên; giá trị khác in JSON thụt lề để người duyệt đọc được cấu trúc. */
function valueText(value: unknown): string {
  if (typeof value === "string") return value;
  try {
    return JSON.stringify(value, null, 2) ?? String(value);
  } catch {
    return String(value);
  }
}

function BindingCard({ binding }: { binding: EgressBinding }) {
  const target = `${binding.server}.${binding.tool}`;
  const audience =
    binding.audience && binding.audience !== "none" ? enumLabel(EGRESS_AUDIENCE_LABELS, binding.audience, "EGRESS_AUDIENCE_LABELS") : undefined;
  const args = binding.arguments ? Object.entries(binding.arguments) : null;

  return (
    <li className="rounded-xl border border-line bg-card-2 px-4 py-3" aria-label={t(MSG.bindingAria, { target })}>
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span>
          {tNode(MSG.sendTo, { target, code: (chunks) => <code className="font-medium text-ink">{chunks}</code> })}
        </span>
        {audience && (
          <span title={enumTitle(binding.audience)}>
            {tNode(MSG.audience, { audience, b: (chunks) => <strong className="font-medium text-ink">{chunks}</strong> })}
          </span>
        )}
        {binding.external_content && <ExternalContentBadge />}
      </div>

      {binding.external_content && (
        <p className="mt-2 text-xs leading-5 text-status-err">
          {t(EXTERNAL_CONTENT_HINT)}
        </p>
      )}

      {args === null ? (
        <p className="mt-2 text-xs text-muted">
          {t(MSG.noPreview)}
        </p>
      ) : (
        <dl className="mt-2 flex flex-col gap-2" data-i18n="user-content">
          {args.map(([key, value]) => (
            <div key={key}>
              <dt className="text-xs font-semibold text-muted">{key}</dt>
              <dd className="mt-0.5 whitespace-pre-wrap break-words rounded-lg bg-card px-3 py-2 font-mono text-xs text-ink">
                {valueText(value)}
              </dd>
            </div>
          ))}
          {args.length === 0 && <p className="text-xs text-muted">{t(MSG.noArgs)}</p>}
        </dl>
      )}
      {binding.arguments_truncated && (
        <p className="mt-1 text-xs text-status-warn">{t(MSG.truncated)}</p>
      )}

      {binding.content_hash && (
        <p className="mt-2 text-xs text-muted">
          {tNode(MSG.hash, {
            hash: shortContentHash(binding.content_hash),
            code: (chunks) => <code title={binding.content_hash}>{chunks}</code>,
          })}
        </p>
      )}
    </li>
  );
}

/** Trả `null` khi phiếu không có lần gửi ra ngoài nào ⇒ phiếu thường trông y như trước. */
export function EgressBindingsPanel({ approval }: { approval: Approval }) {
  const bindings = egressBindingsOf(approval);
  if (bindings.length === 0) return null;
  return (
    <section aria-labelledby="egress-bindings-heading">
      <h3 id="egress-bindings-heading" className="mb-1 text-sm font-semibold text-ink">
        {t(MSG.heading)}
      </h3>
      <p className="mb-2 text-xs text-muted">
        {t(MSG.intro)}
      </p>
      <ul className="flex flex-col gap-2">
        {bindings.map((b, i) => (
          <BindingCard key={`${b.step_id}-${i}`} binding={b} />
        ))}
      </ul>
    </section>
  );
}
