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
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  grantError: { id: "work.devices.grants.error", defaultMessage: "Không lưu được quyền thư mục.", description: "Lỗi khi lưu quyền thư mục" },
  grantTitle: { id: "work.devices.grants.title", defaultMessage: "Cấp quyền thư mục — {name}", description: "Tiêu đề hộp thoại cấp quyền thư mục; {name} = tên máy" },
  done: { id: "work.devices.grants.done", defaultMessage: "Xong", description: "Nút đóng sau khi đã lưu" },
  cancel: { id: "work.devices.dialog.cancel", defaultMessage: "Huỷ", description: "Nút huỷ hộp thoại" },
  saving: { id: "work.devices.grants.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang gửi" },
  replace: { id: "work.devices.grants.replace", defaultMessage: "Thay thế danh sách", description: "Nút lưu: thay thế toàn bộ danh sách thư mục" },
  saved: { id: "work.devices.grants.saved", defaultMessage: "Đã lưu {n, plural, other {# thư mục}} · bản chính sách <b>v{version}</b>.", description: "Kết quả lưu; {n} = số thư mục, {version} = số bản chính sách (in đậm qua <b>)" },
  reconnect: { id: "work.devices.grants.reconnect", defaultMessage: "Máy đang kết nối vẫn dùng chính sách cũ cho tới khi nó kết nối lại.", description: "Cảnh báo chính sách mới chỉ áp khi máy kết nối lại" },
  replaceWarn: { id: "work.devices.grants.replace-warn", defaultMessage: "Danh sách bạn nhập sẽ <b>thay thế toàn bộ</b> thư mục máy này đang được cấp. Portal chưa đọc lại được danh sách hiện có (backend chưa có route đọc), nên hãy nhập đầy đủ mọi thư mục máy cần — để trống hết là thu lại tất cả.", description: "Cảnh báo form thay thế toàn bộ thư mục được cấp; <b> nhấn mạnh" },
  folder: { id: "work.devices.grants.folder", defaultMessage: "Thư mục {n}", description: "Nhãn ô đường dẫn thư mục thứ {n}" },
  folderMode: { id: "work.devices.grants.folder-mode", defaultMessage: "Quyền cho thư mục {n}", description: "Nhãn ô chọn quyền cho thư mục thứ {n}" },
  removeFolder: { id: "work.devices.grants.remove-folder", defaultMessage: "Bỏ thư mục {n}", description: "aria-label nút bỏ thư mục thứ {n}" },
  addFolder: { id: "work.devices.grants.add-folder", defaultMessage: "Thêm thư mục", description: "Nút thêm một dòng thư mục" },
  grantReason: { id: "work.devices.grants.reason", defaultMessage: "Lý do (ghi vào nhật ký)", description: "Nhãn ô lý do cấp quyền" },
  grantReasonPlaceholder: { id: "work.devices.grants.reason-placeholder", defaultMessage: "Cấp thư mục báo cáo tháng", description: "Placeholder ô lý do cấp quyền" },
  revokeError: { id: "work.devices.revoke.error", defaultMessage: "Không thu hồi được máy này.", description: "Lỗi khi thu hồi máy" },
  revokeTitle: { id: "work.devices.revoke.title", defaultMessage: "Thu hồi máy — {name}", description: "Tiêu đề hộp thoại thu hồi máy; {name} = tên máy" },
  revoking: { id: "work.devices.revoke.revoking", defaultMessage: "Đang thu hồi…", description: "Nút thu hồi khi đang gửi" },
  revoke: { id: "work.devices.revoke.submit", defaultMessage: "Thu hồi máy", description: "Nút xác nhận thu hồi máy" },
  revokeBody: { id: "work.devices.revoke.body", defaultMessage: "Máy sẽ bị cắt khỏi nền tảng và <b>mọi việc đang chờ của máy bị huỷ</b>. Không mở lại được: muốn dùng lại thì phải liên kết như một máy mới.", description: "Giải thích hệ quả thu hồi máy; <b> nhấn mạnh" },
  revokeReason: { id: "work.devices.revoke.reason", defaultMessage: "Lý do thu hồi", description: "Nhãn ô lý do thu hồi máy" },
  revokeReasonHint: { id: "work.devices.revoke.reason-hint", defaultMessage: "Ghi vào nhật ký để sau này tra lại.", description: "Gợi ý ô lý do thu hồi" },
  revokeReasonPlaceholder: { id: "work.devices.revoke.reason-placeholder", defaultMessage: "Máy bị mất / đổi máy mới", description: "Placeholder ô lý do thu hồi máy" },
  revokePending: { id: "work.devices.revoke.pending", defaultMessage: "Đang thu hồi và huỷ việc đang chờ…", description: "Spinner khi đang thu hồi máy" },
});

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
    onError: (err) => setError(deviceErrorMessage(err, t(MSG.grantError))),
  });

  const update = (key: number, patch: Partial<GrantRow>) =>
    setRows((prev) => prev.map((r) => (r.key === key ? { ...r, ...patch } : r)));

  return (
    <Modal
      open
      onClose={onClose}
      title={t(MSG.grantTitle, { name: device.display_name })}
      footer={
        saved ? (
          <Button onClick={onClose}>{t(MSG.done)}</Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
            <Button disabled={save.isPending} onClick={() => save.mutate()}>
              {save.isPending ? t(MSG.saving) : t(MSG.replace)}
            </Button>
          </>
        )
      }
    >
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}

      {saved ? (
        <div className="flex flex-col gap-2 text-sm text-ink">
          <p role="status">
            {tNode(MSG.saved, {
              n: saved.grants.length,
              version: saved.policy_version,
              b: (chunks) => <b>{chunks}</b>,
            })}
          </p>
          <ul className="flex flex-col gap-1">
            {saved.grants.map((g) => (
              <li key={`${g.mode}:${g.root}`} className="text-muted">
                <code className="text-ink" data-i18n="user-content">{g.root}</code> — {grantModeLabel(g.mode)}
              </li>
            ))}
          </ul>
          {saved.applies_on_reconnect && (
            <p className="text-xs text-status-warn">
              {t(MSG.reconnect)}
            </p>
          )}
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <p className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn">
            {tNode(MSG.replaceWarn, { b: (chunks) => <b>{chunks}</b> })}
          </p>
          {rows.map((row, i) => (
            <div key={row.key} className="flex flex-wrap items-end gap-2">
              <Field label={t(MSG.folder, { n: i + 1 })} id={`grant-root-${row.key}`}>
                <TextInput
                  id={`grant-root-${row.key}`}
                  className="min-w-72"
                  placeholder="/Users/ten/Documents/bao-cao"
                  value={row.root}
                  maxLength={1024}
                  onChange={(e) => update(row.key, { root: e.target.value })}
                />
              </Field>
              <Field label={t(MSG.folderMode, { n: i + 1 })} id={`grant-mode-${row.key}`}>
                <select
                  id={`grant-mode-${row.key}`}
                  className={SELECT_CLASS}
                  value={row.mode}
                  onChange={(e) => update(row.key, { mode: e.target.value as DeviceGrant["mode"] })}
                >
                  <option value="read">{grantModeLabel("read")}</option>
                  <option value="read_write">{grantModeLabel("read_write")}</option>
                </select>
              </Field>
              {rows.length > 1 && (
                <Button
                  variant="ghost"
                  aria-label={t(MSG.removeFolder, { n: i + 1 })}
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
              <FolderPlus className="h-4 w-4" aria-hidden="true" /> {t(MSG.addFolder)}
            </Button>
          )}
          <Field label={t(MSG.grantReason)} id="grant-reason">
            <TextInput
              id="grant-reason"
              value={reason}
              maxLength={512}
              placeholder={t(MSG.grantReasonPlaceholder)}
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
    onError: (err) => setError(deviceErrorMessage(err, t(MSG.revokeError))),
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={t(MSG.revokeTitle, { name: device.display_name })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          <Button variant="danger" disabled={revoke.isPending} onClick={() => revoke.mutate()}>
            {revoke.isPending ? t(MSG.revoking) : t(MSG.revoke)}
          </Button>
        </>
      }
    >
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}
      <div className="flex flex-col gap-4">
        <p className="text-sm leading-6 text-muted">
          {tNode(MSG.revokeBody, { b: (chunks) => <b className="text-ink">{chunks}</b> })}
        </p>
        <Field label={t(MSG.revokeReason)} id="revoke-reason" hint={t(MSG.revokeReasonHint)}>
          <TextInput
            id="revoke-reason"
            value={reason}
            maxLength={512}
            placeholder={t(MSG.revokeReasonPlaceholder)}
            onChange={(e) => setReason(e.target.value)}
          />
        </Field>
        {revoke.isPending && <Spinner label={t(MSG.revokePending)} />}
      </div>
    </Modal>
  );
}
