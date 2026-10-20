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
  deviceErrorMessage, devicesApi,
} from "@/lib/devicesApi";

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
    onError: (err) => setError(deviceErrorMessage(err, "Không phát được link liên kết.")),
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
      title={pairing ? "Mở link này trên máy cần liên kết" : "Liên kết máy mới"}
      footer={
        pairing ? (
          <Button onClick={onClose}>Xong</Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>Huỷ</Button>
            <Button disabled={!name.trim() || issue.isPending} onClick={() => issue.mutate()}>
              {issue.isPending ? "Đang phát link…" : "Phát link liên kết"}
            </Button>
          </>
        )
      }
    >
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}

      {pairing ? (
        <div className="flex flex-col gap-3">
          <p className="text-sm leading-6 text-muted">
            Mở link dưới đây <b className="text-ink">trên chính máy đó</b> — app Cowork sẽ
            nhận link và tự đăng ký khoá máy. Link dùng được MỘT lần và hết hạn lúc{" "}
            <b className="text-ink">{fmtDateTime(pairing.expires_at)}</b>; hết hạn thì phát link mới.
          </p>
          <Field label="Link liên kết" id="pairing-link">
            <TextInput
              id="pairing-link"
              readOnly
              value={pairing.deep_link}
              onFocus={(e) => e.currentTarget.select()}
            />
          </Field>
          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={copy}>
              <Copy className="h-4 w-4" aria-hidden="true" /> Copy link
            </Button>
            {copied && <span className="text-xs text-status-ok" role="status">Đã copy</span>}
          </div>
          <p className="text-xs text-muted">
            Máy sẽ hiện trong danh sách sau khi app Cowork trên máy hoàn tất đăng ký.
          </p>
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <Field
            label="Tên máy"
            id="device-name"
            hint="Tên để bạn nhận ra máy trong danh sách, ví dụ “Laptop công ty”."
          >
            <TextInput
              id="device-name"
              value={name}
              maxLength={128}
              placeholder="Laptop công ty"
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <fieldset className="flex flex-col gap-2">
            <legend className="text-sm font-medium text-ink">Máy được phép làm gì</legend>
            {Object.entries(CAPABILITY_LABELS).map(([key, label]) => (
              <label key={key} className="flex items-center gap-2 text-sm text-ink">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-accent"
                  checked={caps.includes(key)}
                  onChange={() => toggle(key)}
                />
                {label}
              </label>
            ))}
            <p className="text-xs text-muted">
              Đọc/ghi tệp còn cần cấp thư mục cụ thể ở bước “Cấp quyền thư mục” — bật ở đây là chưa đủ.
            </p>
            {caps.length === 0 && (
              /* Bỏ trống KHÔNG phải "không được làm gì": `normalise_capabilities`
                 coi mảng rỗng là "dùng mặc định" (một máy không có quyền nào thì
                 không chạy nổi việc web nó được liên kết để làm). Nói thẳng ra,
                 vì nếu im lặng thì người dùng tin mình vừa tạo một máy không có
                 quyền gì — trong khi máy vẫn được hai quyền web. */
              <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-xs text-status-warn">
                Không chọn gì thì nền tảng áp mặc định: <b>Ghi thao tác web</b> và{" "}
                <b>Chạy lại thao tác web</b>. Muốn máy không làm gì thì đừng liên kết máy.
              </p>
            )}
          </fieldset>
        </div>
      )}
    </Modal>
  );
}
