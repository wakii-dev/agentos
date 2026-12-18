/**
 * Khu "Xác nhận gửi biểu mẫu trên máy" trên trang Phiếu duyệt (spec mcp-enablement
 * R-13 · IA: không thêm mục nav — đây là thông báo trên Portal).
 *
 * Máy đã điền xong biểu mẫu và đang DỪNG trước nút gửi. Người dùng xem đủ tóm tắt
 * (quy trình, bước, trang, máy, mọi ô và giá trị) rồi Xác nhận hoặc Huỷ. Không có
 * gì tự gửi từ đây: Huỷ / hết giờ ⇒ bước dừng, máy không bấm gửi.
 *
 * Khác phiếu duyệt quy trình phía trên (người duyệt được giao, cấm tự duyệt): đây
 * là sự đồng ý của CHÍNH chủ máy cho một lần ghi trên máy của họ.
 *
 * Làm mới mỗi `PENDING_REFRESH_MS` vì máy đang chờ — người dùng mở trang rồi để đó
 * vẫn phải thấy lần hỏi mới.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Laptop } from "lucide-react";
import { Badge, Button, Card, ErrorNote, Spinner } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { deviceErrorMessage } from "@/lib/devicesApi";
import {
  PENDING_REFRESH_MS, type DeviceWriteConfirmation, confirmationStatusChip, deviceWriteApi,
  fieldDisplayValue,
} from "@/lib/deviceWriteApi";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";

const MSG = defineMessages({
  cancelled: { id: "work.devices.write.done-cancelled", defaultMessage: "Đã huỷ — máy sẽ không gửi biểu mẫu này; bước dừng lại.", description: "Thông báo sau khi huỷ gửi biểu mẫu" },
  confirmedStanding: { id: "work.devices.write.done-confirmed-standing", defaultMessage: "Đã xác nhận — máy đang gửi biểu mẫu. Các lần sau của bước này sẽ tự duyệt; bạn thu hồi được ở trang “Thiết bị”.", description: "Thông báo sau khi xác nhận kèm tự duyệt các lần sau" },
  confirmed: { id: "work.devices.write.done-confirmed", defaultMessage: "Đã xác nhận — máy đang gửi biểu mẫu.", description: "Thông báo sau khi xác nhận gửi biểu mẫu" },
  decideError: { id: "work.devices.write.decide-error", defaultMessage: "Không ghi được quyết định — vui lòng thử lại.", description: "Lỗi khi ghi quyết định xác nhận/huỷ" },
  where: { id: "work.devices.write.where", defaultMessage: "Trang <b>{origin}</b> · <icon></icon> máy <b>{device}</b>", description: "Dòng trang web + máy của biểu mẫu chờ xác nhận; <b> bọc giá trị, <icon></icon> là biểu tượng laptop" },
  expires: { id: "work.devices.write.expires", defaultMessage: "Hết giờ chờ lúc {time}", description: "Thời điểm hết giờ chờ xác nhận; {time} đã định dạng" },
  caption: { id: "work.devices.write.table-caption", defaultMessage: "Các ô máy đã điền trong biểu mẫu", description: "Caption (ẩn) của bảng ô đã điền" },
  colField: { id: "work.devices.write.col-field", defaultMessage: "Ô", description: "Cột tên ô biểu mẫu" },
  colValue: { id: "work.devices.write.col-value", defaultMessage: "Giá trị đã điền", description: "Cột giá trị máy đã điền" },
  standing: { id: "work.devices.write.standing", defaultMessage: "Tự duyệt các lần sau cho quy trình này", description: "Ô chọn tạo tự duyệt cho các lần sau" },
  standingNote: { id: "work.devices.write.standing-note", defaultMessage: "Lần sau bước này trên máy này sẽ tự gửi (vẫn lưu tóm tắt). Thu hồi bất cứ lúc nào ở trang “Thiết bị”; sửa quy trình hoặc biểu mẫu thì hệ thống hỏi lại.", description: "Giải thích khi chọn tự duyệt các lần sau" },
  confirmAria: { id: "work.devices.write.confirm-aria", defaultMessage: "Xác nhận gửi biểu mẫu: {name}", description: "aria-label nút xác nhận; {name} = quy trình · bước" },
  confirm: { id: "work.devices.write.confirm", defaultMessage: "Xác nhận", description: "Nút xác nhận gửi biểu mẫu" },
  cancelAria: { id: "work.devices.write.cancel-aria", defaultMessage: "Huỷ gửi biểu mẫu: {name}", description: "aria-label nút huỷ; {name} = quy trình · bước" },
  cancel: { id: "work.devices.write.cancel", defaultMessage: "Huỷ", description: "Nút huỷ gửi biểu mẫu" },
  heading: { id: "work.devices.write.heading", defaultMessage: "Xác nhận gửi biểu mẫu trên máy", description: "Tiêu đề khu xác nhận gửi biểu mẫu" },
  intro: { id: "work.devices.write.intro", defaultMessage: "Nhân viên số đã điền xong biểu mẫu trên máy của bạn và đang dừng trước nút gửi. Kiểm tra từng ô rồi xác nhận hoặc huỷ — huỷ hoặc để hết giờ thì máy không gửi.", description: "Giải thích khu xác nhận gửi biểu mẫu" },
  loading: { id: "work.devices.write.loading", defaultMessage: "Đang tải biểu mẫu chờ xác nhận…", description: "Spinner khi tải biểu mẫu chờ xác nhận" },
  loadError: { id: "work.devices.write.load-error", defaultMessage: "Không tải được biểu mẫu chờ xác nhận.", description: "Lỗi tải biểu mẫu chờ xác nhận" },
  expand: { id: "shell.write-confirmations.expand", defaultMessage: "Mở khu xác nhận gửi biểu mẫu trên máy", description: "aria-label nút mở khu xác nhận khi đang gập" },
  collapse: { id: "shell.write-confirmations.collapse", defaultMessage: "Gập khu xác nhận gửi biểu mẫu trên máy", description: "aria-label nút gập khu xác nhận khi đang mở" },
  emptyTitle: { id: "work.devices.write.empty-title", defaultMessage: "Không có biểu mẫu nào đang chờ bạn xác nhận.", description: "Trạng thái trống" },
});

const QUERY_KEY = ["device-write-confirmations", "pending"] as const;

function ConfirmationCard({
  item, onDone,
}: { item: DeviceWriteConfirmation; onDone: (message: string) => void }) {
  const queryClient = useQueryClient();
  const [standing, setStanding] = useState(false);
  const [error, setError] = useState("");
  const s = item.summary;
  const chip = confirmationStatusChip(item.status);
  const headingId = `dwc-${item.confirmation_id}-title`;
  const standingId = `dwc-${item.confirmation_id}-standing`;

  const decide = useMutation({
    mutationFn: (decision: "confirm" | "cancel") =>
      deviceWriteApi.decide(
        item.confirmation_id,
        decision === "confirm" ? { decision, standing: item.standing_allowed && standing } : { decision },
      ),
    onSuccess: (_result, decision) => {
      setError("");
      queryClient.invalidateQueries({ queryKey: ["device-write-confirmations"] });
      if (decision === "cancel") {
        onDone(t(MSG.cancelled));
      } else if (item.standing_allowed && standing) {
        queryClient.invalidateQueries({ queryKey: ["device-standing-approvals"] });
        onDone(t(MSG.confirmedStanding));
      } else {
        onDone(t(MSG.confirmed));
      }
    },
    onError: (err) => setError(deviceErrorMessage(err, t(MSG.decideError))),
  });

  return (
    <li>
      <section aria-labelledby={headingId}>
        <Card className="flex flex-col gap-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h3 id={headingId} className="font-semibold text-ink" data-i18n="user-content">
                {workflowDisplayName(s.workflow_name, s.workflow_id).text} · {s.step_name}
              </h3>
              <p className="mt-1 text-sm text-muted">
                {tNode(MSG.where, {
                  origin: s.origin,
                  device: item.device_name || item.device_id,
                  b: (chunks) => <span className="font-medium text-ink" data-i18n="user-content">{chunks}</span>,
                  icon: () => <Laptop className="inline h-3.5 w-3.5 align-[-2px]" aria-hidden="true" />,
                })}
              </p>
              <p className="mt-0.5 text-xs text-muted">{t(MSG.expires, { time: fmtDateTime(item.expires_at) })}</p>
            </div>
            <Badge className={chip.cls}>{chip.text}</Badge>
          </div>

          <table className="w-full text-left text-sm">
            <caption className="sr-only">{t(MSG.caption)}</caption>
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th scope="col" className="py-1.5 pr-3 font-medium">{t(MSG.colField)}</th>
                <th scope="col" className="py-1.5 font-medium">{t(MSG.colValue)}</th>
              </tr>
            </thead>
            <tbody data-i18n="user-content">
              {s.fields.map((f) => (
                <tr key={f.seq} className="border-b border-line-soft">
                  <th scope="row" className="py-1.5 pr-3 font-normal text-muted">{f.label}</th>
                  <td className={f.sensitive ? "py-1.5 text-muted" : "py-1.5 text-ink"}>{fieldDisplayValue(f)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {item.standing_allowed && (
            <label htmlFor={standingId} className="flex items-center gap-2 text-sm text-ink">
              <input
                id={standingId}
                type="checkbox"
                className="h-4 w-4 accent-accent"
                checked={standing}
                onChange={(e) => setStanding(e.target.checked)}
              />
              {t(MSG.standing)}
            </label>
          )}
          {item.standing_allowed && standing && (
            <p className="text-xs text-muted">
              {t(MSG.standingNote)}
            </p>
          )}

          {error && <ErrorNote message={error} />}

          <div className="flex flex-wrap gap-2">
            <Button
              disabled={decide.isPending}
              aria-label={t(MSG.confirmAria, { name: `${workflowDisplayName(s.workflow_name, s.workflow_id).text} · ${s.step_name}` })}
              onClick={() => decide.mutate("confirm")}
            >
              {t(MSG.confirm)}
            </Button>
            <Button
              variant="ghost"
              disabled={decide.isPending}
              aria-label={t(MSG.cancelAria, { name: `${workflowDisplayName(s.workflow_name, s.workflow_id).text} · ${s.step_name}` })}
              onClick={() => decide.mutate("cancel")}
            >
              {t(MSG.cancel)}
            </Button>
          </div>
        </Card>
      </section>
    </li>
  );
}

export function WriteConfirmationsSection() {
  const [notice, setNotice] = useState("");
  const list = useQuery({
    queryKey: QUERY_KEY,
    queryFn: () => deviceWriteApi.listConfirmations({ status: "pending", scope: "mine" }),
    refetchInterval: PENDING_REFRESH_MS,
  });
  const items = (list.data?.items ?? []).filter((c) => c.status === "pending");
  // Gập một dòng khi không có yêu cầu chờ, mở sẵn khi có (spec approval-ux-wave-3 B-2); người dùng bấm thì theo người dùng.
  const [manual, setManual] = useState<boolean | null>(null);
  const open = manual ?? (items.length > 0 || list.isError);
  const Chevron = open ? ChevronDown : ChevronRight;

  return (
    <section aria-labelledby="dwc-heading" className="mb-5">
      <h2 id="dwc-heading" className="mb-1 text-base font-semibold text-ink">
        <button
          type="button"
          aria-expanded={open}
          aria-controls="dwc-body"
          aria-label={t(open ? MSG.collapse : MSG.expand)}
          onClick={() => setManual(!open)}
          className="flex items-center gap-1.5 rounded-lg text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <Chevron className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
          {t(MSG.heading)}
        </button>
      </h2>
      {notice && (
        <p className="mb-4 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">{notice}</p>
      )}
      <div id="dwc-body" hidden={!open}>
      {(items.length > 0 || list.isLoading || list.isError) && (
        <p className="mb-4 text-sm text-muted">
          {t(MSG.intro)}
        </p>
      )}
      {list.isLoading && <Spinner label={t(MSG.loading)} />}
      {list.isError && (
        <ErrorNote message={deviceErrorMessage(list.error, t(MSG.loadError))} onRetry={() => { void list.refetch(); }} />
      )}
      {!list.isLoading && !list.isError && items.length === 0 && (
        <p className="text-sm text-muted">{t(MSG.emptyTitle)}</p>
      )}
      {items.length > 0 && (
        <ul className="flex flex-col gap-3">
          {items.map((c) => (
            <ConfirmationCard key={c.confirmation_id} item={c} onDone={setNotice} />
          ))}
        </ul>
      )}
      </div>
    </section>
  );
}
