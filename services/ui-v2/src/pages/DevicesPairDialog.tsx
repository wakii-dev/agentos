/**
 * "Liên kết máy mới" — hộp thoại phát deep link (spec R-2, bước 1/3).
 *
 * File riêng vì `pages/*.tsx` có ngân sách 300 LOC (rules §6.2); hai hộp thoại
 * còn lại (cấp thư mục / thu hồi) ở `DevicesDialogs.tsx`. Overlay dùng `Modal`
 * dùng chung (focus-trap + Esc + aria-modal) — không dựng cái thứ hai.
 *
 * Portal **chỉ phát link rồi dừng**: enrol cần khoá EdDSA sinh trong keychain
 * của máy và `proof` ký bằng khoá đó (`apps/cowork/src-tauri/src/device.rs`),
 * nên `POST /devices/enroll` là việc của app Cowork. Màn này nói rõ bước tiếp
 * theo xảy ra ở đâu thay vì để người dùng chờ một máy tự hiện trong danh sách.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Copy } from "lucide-react";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { fmtDateTime } from "@/lib/format";
import {
  CAPABILITY_LABELS, DEFAULT_CAPABILITIES, type DevicePairing,
  capabilityLabel, deviceErrorMessage, devicesApi,
} from "@/lib/devicesApi";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  error: { id: "work.devices.pair.error", defaultMessage: "Không phát được link liên kết.", description: "Lỗi khi phát link liên kết máy" },
  titleIssued: { id: "work.devices.pair.title-issued", defaultMessage: "Mở link này trên máy cần liên kết", description: "Tiêu đề hộp thoại sau khi đã phát link" },
  title: { id: "work.devices.pair.title", defaultMessage: "Liên kết máy mới", description: "Tiêu đề hộp thoại liên kết máy mới (cùng tên nút trên trang)" },
  done: { id: "work.devices.pair.done", defaultMessage: "Xong", description: "Nút đóng hộp thoại sau khi phát link" },
  cancel: { id: "work.devices.pair.cancel", defaultMessage: "Huỷ", description: "Nút huỷ hộp thoại" },
  issuing: { id: "work.devices.pair.issuing", defaultMessage: "Đang phát link…", description: "Nút phát link khi đang gửi" },
  issue: { id: "work.devices.pair.issue", defaultMessage: "Phát link liên kết", description: "Nút phát link liên kết máy" },
  instructions: { id: "work.devices.pair.instructions", defaultMessage: "Mở link dưới đây <b>trên chính máy đó</b> — app Cowork sẽ nhận link và tự đăng ký khoá máy. Link dùng được MỘT lần và hết hạn lúc <b>{expires}</b>; hết hạn thì phát link mới.", description: "Hướng dẫn mở deep link; {expires} = thời điểm hết hạn đã định dạng; <b> nhấn mạnh" },
  linkLabel: { id: "work.devices.pair.link-label", defaultMessage: "Link liên kết", description: "Nhãn ô deep link liên kết" },
  copy: { id: "work.devices.pair.copy", defaultMessage: "Copy link", description: "Nút copy deep link" },
  copied: { id: "work.devices.pair.copied", defaultMessage: "Đã copy", description: "Thông báo đã copy link" },
  appears: { id: "work.devices.pair.appears", defaultMessage: "Máy sẽ hiện trong danh sách sau khi app Cowork trên máy hoàn tất đăng ký.", description: "Giải thích khi nào máy hiện trong danh sách" },
  nameLabel: { id: "work.devices.pair.name-label", defaultMessage: "Tên máy", description: "Nhãn ô tên máy" },
  nameHint: { id: "work.devices.pair.name-hint", defaultMessage: "Tên để bạn nhận ra máy trong danh sách, ví dụ “Laptop công ty”.", description: "Gợi ý ô tên máy" },
  namePlaceholder: { id: "work.devices.pair.name-placeholder", defaultMessage: "Laptop công ty", description: "Placeholder ô tên máy" },
  capsLegend: { id: "work.devices.pair.caps-legend", defaultMessage: "Máy được phép làm gì", description: "Tiêu đề nhóm ô chọn quyền của máy" },
  capsNote: { id: "work.devices.pair.caps-note", defaultMessage: "Đọc/ghi tệp còn cần cấp thư mục cụ thể ở bước “Cấp quyền thư mục” — bật ở đây là chưa đủ.", description: "Ghi chú quyền đọc/ghi tệp cần cấp thư mục riêng; “Cấp quyền thư mục” là tên nút" },
  capsDefault: { id: "work.devices.pair.caps-default", defaultMessage: "Không chọn gì thì nền tảng áp mặc định: <b>{first}</b> và <b>{second}</b>. Muốn máy không làm gì thì đừng liên kết máy.", description: "Cảnh báo khi bỏ chọn hết quyền; {first}/{second} = nhãn hai quyền mặc định" },
});

export function DevicePairDialog({
  onClose, onPaired,
}: { onClose: () => void; onPaired: () => void }) {
  const [name, setName] = useState("");
  const [caps, setCaps] = useState<string[]>(DEFAULT_CAPABILITIES);
  const [pairing, setPairing] = useState<DevicePairing | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  const issue = useMutation({
    mutationFn: () =>
      devicesApi.createPairing({ display_name: name.trim(), requested_caps: caps }),
    onSuccess: (result) => {
      setError("");
      setPairing(result);
      onPaired();
    },
    onError: (err) => setError(deviceErrorMessage(err, t(MSG.error))),
  });

  const toggle = (key: string) =>
    setCaps((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]));

  const copy = async () => {
    if (!pairing) return;
    try {
      await navigator.clipboard?.writeText(pairing.deep_link);
      setCopied(true);
    } catch {
      // Không có quyền clipboard (hoặc không phải secure context): link vẫn hiện
      // nguyên văn trong ô bên dưới để người dùng tự chọn và copy.
      setCopied(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={pairing ? t(MSG.titleIssued) : t(MSG.title)}
      footer={
        pairing ? (
          <Button onClick={onClose}>{t(MSG.done)}</Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
            <Button disabled={!name.trim() || issue.isPending} onClick={() => issue.mutate()}>
              {issue.isPending ? t(MSG.issuing) : t(MSG.issue)}
            </Button>
          </>
        )
      }
    >
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}

      {pairing ? (
        <div className="flex flex-col gap-3">
          <p className="text-sm leading-6 text-muted">
            {tNode(MSG.instructions, {
              expires: fmtDateTime(pairing.expires_at),
              b: (chunks) => <b className="text-ink">{chunks}</b>,
            })}
          </p>
          <Field label={t(MSG.linkLabel)} id="pairing-link">
            <TextInput
              id="pairing-link"
              readOnly
              value={pairing.deep_link}
              onFocus={(e) => e.currentTarget.select()}
            />
          </Field>
          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={copy}>
              <Copy className="h-4 w-4" aria-hidden="true" /> {t(MSG.copy)}
            </Button>
            {copied && <span className="text-xs text-status-ok" role="status">{t(MSG.copied)}</span>}
          </div>
          <p className="text-xs text-muted">
            {t(MSG.appears)}
          </p>
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <Field
            label={t(MSG.nameLabel)}
            id="device-name"
            hint={t(MSG.nameHint)}
          >
            <TextInput
              id="device-name"
              value={name}
              maxLength={128}
              placeholder={t(MSG.namePlaceholder)}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <fieldset className="flex flex-col gap-2">
            <legend className="text-sm font-medium text-ink">{t(MSG.capsLegend)}</legend>
            {Object.entries(CAPABILITY_LABELS).map(([key, label]) => (
              <label key={key} className="flex items-center gap-2 text-sm text-ink">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-accent"
                  checked={caps.includes(key)}
                  onChange={() => toggle(key)}
                />
                {t(label)}
              </label>
            ))}
            <p className="text-xs text-muted">
              {t(MSG.capsNote)}
            </p>
            {caps.length === 0 && (
              /* Bỏ trống KHÔNG phải "không được làm gì": `normalise_capabilities`
                 coi mảng rỗng là "dùng mặc định" (một máy không có quyền nào thì
                 không chạy nổi việc web nó được liên kết để làm). Nói thẳng ra,
                 vì nếu im lặng thì người dùng tin mình vừa tạo một máy không có
                 quyền gì — trong khi máy vẫn được hai quyền web. */
              <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-xs text-status-warn">
                {tNode(MSG.capsDefault, {
                  first: capabilityLabel("record_web"),
                  second: capabilityLabel("replay_web"),
                  b: (chunks) => <b>{chunks}</b>,
                })}
              </p>
            )}
          </fieldset>
        </div>
      )}
    </Modal>
  );
}
