/**
 * Hai hộp thoại tác động lên MỘT máy đã liên kết (spec R-2, bước 2–3/3):
 * cấp quyền thư mục · thu hồi. "Liên kết máy mới" ở `DevicesPairDialog.tsx`
 * (tách file cho ngân sách 300 LOC/tsx — rules §6.2).
 *
 * Overlay dùng `Modal` dùng chung (focus-trap + Esc + aria-modal).
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { FolderPlus, Trash2 } from "lucide-react";
import { Button, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import {
  MAX_GRANTS, type Device, type DeviceGrant, type DeviceGrantsResult,
  deviceErrorMessage, devicesApi, grantModeLabel,
} from "@/lib/devicesApi";

const SELECT_CLASS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

/** Một dòng thư mục trong form. `key` cục bộ để React không remount khi sửa root. */
interface GrantRow {
  key: number;
  root: string;
  mode: DeviceGrant["mode"];
}

// ── Cấp quyền thư mục ───────────────────────────────────────────────────────

/**
 * `PUT .../grants` là **replace toàn bộ**, và backend KHÔNG có route đọc lại
 * danh sách đang cấp (`_devices_shapes.DEVICE_FIELDS` không mang `grants`).
 * Form này vì vậy mở ra rỗng và nói thẳng rằng những gì nhập vào sẽ thay thế
 * hết — hiện một danh sách rỗng mà không nói gì sẽ bị đọc thành "máy chưa được
 * cấp thư mục nào", tức là nói sai một trạng thái bảo mật.
 *
 * Không kiểm định dạng đường dẫn ở FE: luật (tuyệt đối, không `..`, không ký tự
 * điều khiển, hỗ trợ `C:\`) thuộc `routes_device_grants._clean_root` và trả câu
 * tiếng Việt; kiểm lại ở đây là hai bản luật rồi sẽ lệch.
 */
export function DeviceGrantsDialog({ device, onClose }: { device: Device; onClose: () => void }) {
  const [rows, setRows] = useState<GrantRow[]>([{ key: 0, root: "", mode: "read" }]);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState<DeviceGrantsResult | null>(null);

  const save = useMutation({
    mutationFn: () =>
      devicesApi.replaceGrants(
        device.device_id,
        rows.filter((r) => r.root.trim()).map((r) => ({ root: r.root.trim(), mode: r.mode })),
        reason.trim() || undefined,
      ),
    onSuccess: (result) => {
      setError("");
      setSaved(result);
    },
    onError: (err) => setError(deviceErrorMessage(err, "Không lưu được quyền thư mục.")),
  });

  const update = (key: number, patch: Partial<GrantRow>) =>
    setRows((prev) => prev.map((r) => (r.key === key ? { ...r, ...patch } : r)));

  return (
    <Modal
      open
      onClose={onClose}
      title={`Cấp quyền thư mục — ${device.display_name}`}
      footer={
        saved ? (
          <Button onClick={onClose}>Xong</Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>Huỷ</Button>
            <Button disabled={save.isPending} onClick={() => save.mutate()}>
              {save.isPending ? "Đang lưu…" : "Thay thế danh sách"}
            </Button>
          </>
        )
      }
    >
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}

      {saved ? (
        <div className="flex flex-col gap-2 text-sm text-ink">
          <p role="status">
            Đã lưu {saved.grants.length} thư mục · bản chính sách <b>v{saved.policy_version}</b>.
          </p>
          <ul className="flex flex-col gap-1">
            {saved.grants.map((g) => (
              <li key={`${g.mode}:${g.root}`} className="text-muted">
                <code className="text-ink">{g.root}</code> — {grantModeLabel(g.mode)}
              </li>
            ))}
          </ul>
          {saved.applies_on_reconnect && (
            <p className="text-xs text-status-warn">
              Máy đang kết nối vẫn dùng chính sách cũ cho tới khi nó kết nối lại.
            </p>
          )}
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <p className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn">
            Danh sách bạn nhập sẽ <b>thay thế toàn bộ</b> thư mục máy này đang được cấp.
            Portal chưa đọc lại được danh sách hiện có (backend chưa có route đọc), nên hãy
            nhập đầy đủ mọi thư mục máy cần — để trống hết là thu lại tất cả.
          </p>
          {rows.map((row, i) => (
            <div key={row.key} className="flex flex-wrap items-end gap-2">
              <Field label={`Thư mục ${i + 1}`} id={`grant-root-${row.key}`}>
                <TextInput
                  id={`grant-root-${row.key}`}
                  className="min-w-72"
                  placeholder="/Users/ten/Documents/bao-cao"
                  value={row.root}
                  maxLength={1024}
                  onChange={(e) => update(row.key, { root: e.target.value })}
                />
              </Field>
              <Field label={`Quyền cho thư mục ${i + 1}`} id={`grant-mode-${row.key}`}>
                <select
                  id={`grant-mode-${row.key}`}
                  className={SELECT_CLASS}
                  value={row.mode}
                  onChange={(e) => update(row.key, { mode: e.target.value as DeviceGrant["mode"] })}
                >
                  <option value="read">Chỉ đọc</option>
                  <option value="read_write">Đọc và ghi</option>
                </select>
              </Field>
              {rows.length > 1 && (
                <Button
                  variant="ghost"
                  aria-label={`Bỏ thư mục ${i + 1}`}
                  onClick={() => setRows((prev) => prev.filter((r) => r.key !== row.key))}
                >
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                </Button>
              )}
            </div>
          ))}
          {rows.length < MAX_GRANTS && (
            <Button
              variant="ghost"
              className="self-start"
              onClick={() => setRows((prev) => [...prev, { key: Date.now(), root: "", mode: "read" }])}
            >
              <FolderPlus className="h-4 w-4" aria-hidden="true" /> Thêm thư mục
            </Button>
          )}
          <Field label="Lý do (ghi vào nhật ký)" id="grant-reason">
            <TextInput
              id="grant-reason"
              value={reason}
              maxLength={512}
              placeholder="Cấp thư mục báo cáo tháng"
              onChange={(e) => setReason(e.target.value)}
            />
          </Field>
        </div>
      )}
    </Modal>
  );
}

// ── Thu hồi ─────────────────────────────────────────────────────────────────

/** Thu hồi là một chiều: mở lại = liên kết máy mới với khoá mới (ADR-0066 §5). */
export function DeviceRevokeDialog({
  device, onClose, onRevoked,
}: { device: Device; onClose: () => void; onRevoked: () => void }) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");

  const revoke = useMutation({
    mutationFn: () => devicesApi.revokeDevice(device.device_id, reason.trim()),
    onSuccess: () => {
      onRevoked();
      onClose();
    },
    onError: (err) => setError(deviceErrorMessage(err, "Không thu hồi được máy này.")),
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={`Thu hồi máy — ${device.display_name}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Huỷ</Button>
          <Button variant="danger" disabled={revoke.isPending} onClick={() => revoke.mutate()}>
            {revoke.isPending ? "Đang thu hồi…" : "Thu hồi máy"}
          </Button>
        </>
      }
    >
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}
      <div className="flex flex-col gap-4">
        <p className="text-sm leading-6 text-muted">
          Máy sẽ bị cắt khỏi nền tảng và{" "}
          <b className="text-ink">mọi việc đang chờ của máy bị huỷ</b>. Không mở lại được:
          muốn dùng lại thì phải liên kết như một máy mới.
        </p>
        <Field label="Lý do thu hồi" id="revoke-reason" hint="Ghi vào nhật ký để sau này tra lại.">
          <TextInput
            id="revoke-reason"
            value={reason}
            maxLength={512}
            placeholder="Máy bị mất / đổi máy mới"
            onChange={(e) => setReason(e.target.value)}
          />
        </Field>
        {revoke.isPending && <Spinner label="Đang thu hồi và huỷ việc đang chờ…" />}
      </div>
    </Modal>
  );
}
