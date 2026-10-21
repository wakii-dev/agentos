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
import { Laptop } from "lucide-react";
import { Badge, Button, Card, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { deviceErrorMessage } from "@/lib/devicesApi";
import {
  PENDING_REFRESH_MS, type DeviceWriteConfirmation, confirmationStatusChip, deviceWriteApi,
  fieldDisplayValue,
} from "@/lib/deviceWriteApi";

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
        onDone("Đã huỷ — máy sẽ không gửi biểu mẫu này; bước dừng lại.");
      } else if (item.standing_allowed && standing) {
        queryClient.invalidateQueries({ queryKey: ["device-standing-approvals"] });
        onDone(
          "Đã xác nhận — máy đang gửi biểu mẫu. Các lần sau của bước này sẽ tự duyệt; bạn thu hồi được ở trang “Thiết bị”.",
        );
      } else {
        onDone("Đã xác nhận — máy đang gửi biểu mẫu.");
      }
    },
    onError: (err) => setError(deviceErrorMessage(err, "Không ghi được quyết định — vui lòng thử lại.")),
  });

  return (
    <li>
      <section aria-labelledby={headingId}>
        <Card className="flex flex-col gap-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h3 id={headingId} className="font-semibold text-ink">
                {s.workflow_name} · {s.step_name}
              </h3>
              <p className="mt-1 text-sm text-muted">
                Trang <span className="font-medium text-ink">{s.origin}</span>
                {" · "}
                <Laptop className="inline h-3.5 w-3.5 align-[-2px]" aria-hidden="true" />{" "}
                máy <span className="font-medium text-ink">{item.device_name || item.device_id}</span>
              </p>
              <p className="mt-0.5 text-xs text-muted">Hết giờ chờ lúc {fmtDateTime(item.expires_at)}</p>
            </div>
            <Badge className={chip.cls}>{chip.text}</Badge>
          </div>

          <table className="w-full text-left text-sm">
            <caption className="sr-only">Các ô máy đã điền trong biểu mẫu</caption>
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th scope="col" className="py-1.5 pr-3 font-medium">Ô</th>
                <th scope="col" className="py-1.5 font-medium">Giá trị đã điền</th>
              </tr>
            </thead>
            <tbody>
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
              Tự duyệt các lần sau cho quy trình này
            </label>
          )}
          {item.standing_allowed && standing && (
            <p className="text-xs text-muted">
              Lần sau bước này trên máy này sẽ tự gửi (vẫn lưu tóm tắt). Thu hồi bất cứ lúc nào ở trang “Thiết bị”;
              sửa quy trình hoặc biểu mẫu thì hệ thống hỏi lại.
            </p>
          )}

          {error && <ErrorNote message={error} />}

          <div className="flex flex-wrap gap-2">
            <Button
              disabled={decide.isPending}
              aria-label={`Xác nhận gửi biểu mẫu: ${s.workflow_name} · ${s.step_name}`}
              onClick={() => decide.mutate("confirm")}
            >
              Xác nhận
            </Button>
            <Button
              variant="ghost"
              disabled={decide.isPending}
              aria-label={`Huỷ gửi biểu mẫu: ${s.workflow_name} · ${s.step_name}`}
              onClick={() => decide.mutate("cancel")}
            >
              Huỷ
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

  return (
    <section aria-labelledby="dwc-heading" className="mb-8">
      <h2 id="dwc-heading" className="mb-1 text-base font-semibold text-ink">Xác nhận gửi biểu mẫu trên máy</h2>
      <p className="mb-4 text-sm text-muted">
        Nhân viên số đã điền xong biểu mẫu trên máy của bạn và đang dừng trước nút gửi. Kiểm tra từng ô rồi
        xác nhận hoặc huỷ — huỷ hoặc để hết giờ thì máy không gửi.
      </p>
      {notice && (
        <p className="mb-4 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">{notice}</p>
      )}
      {list.isLoading && <Spinner label="Đang tải biểu mẫu chờ xác nhận…" />}
      {list.isError && (
        <ErrorNote message={deviceErrorMessage(list.error, "Không tải được biểu mẫu chờ xác nhận.")} />
      )}
      {!list.isLoading && !list.isError && items.length === 0 && (
        <EmptyState
          title="Không có biểu mẫu nào đang chờ bạn xác nhận."
          hint="Khi một bước gửi biểu mẫu chạy trên máy của bạn, máy dừng trước nút gửi và hiện ở đây."
        />
      )}
      {items.length > 0 && (
        <ul className="flex flex-col gap-3">
          {items.map((c) => (
            <ConfirmationCard key={c.confirmation_id} item={c} onDone={setNotice} />
          ))}
        </ul>
      )}
    </section>
  );
}
