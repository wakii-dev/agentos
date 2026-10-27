/**
 * "Cài tiện ích trình duyệt" — shown in Máy này while the extension is not
 * connected (spec cowork-extension-assist R-3).
 *
 * The browser does not let a program install an extension that is not on its
 * store, so this card does the rest: one button has the host lay the extension
 * out in a folder of its own and open the browser's extensions page, copies
 * that folder to the clipboard, and lists the two clicks left. The card goes
 * away by itself: the host reports `extension = true` once the loaded
 * extension connects (MachinePanel stops rendering it).
 */
import { useState } from "react";
import { Copy, Puzzle } from "lucide-react";

import { Button, Card, ErrorNote } from "@/components/ui";

import { type ExtensionSetup, extensionSetup } from "../ipcExtension";

const BROWSER_LABEL: Record<string, string> = { chrome: "Chrome", edge: "Edge" };

/** Turns a host error code into a sentence the person can act on. */
export function describeSetupError(raw: string): string {
  if (raw.includes("extension_not_bundled")) {
    return "Bản Cowork này không kèm tiện ích. Hãy cài bản Cowork mới nhất từ Portal.";
  }
  return `Chưa chuẩn bị được tiện ích (${raw}). Thử lại, hoặc báo bộ phận hỗ trợ.`;
}

/** The two clicks left in the browser, worded for this OS. */
export function setupSteps(isMac: boolean): string[] {
  return [
    "Ở trang Tiện ích vừa mở, bật “Chế độ dành cho nhà phát triển” (Developer mode, góc trên bên phải).",
    "Bấm “Tải tiện ích đã giải nén” (Load unpacked). Trong hộp chọn thư mục, " +
      (isMac
        ? "bấm vào thư mục nhà (biểu tượng ngôi nhà, tên tài khoản của anh chị) ở cột trái, mở thư mục “RAI”, chọn “Extension”, rồi bấm Chọn. Không thấy thì bấm ⌘⇧G, dán đường dẫn đã chép, Enter."
        : "mở thư mục C:\\Users\\<tên tài khoản>\\RAI, chọn “Extension”, rồi bấm Chọn thư mục. Hoặc dán đường dẫn đã chép vào ô địa chỉ, Enter."),
    "Quay lại Cowork: dòng trạng thái đổi sang “đã nối tiện ích trình duyệt” là xong.",
  ];
}

export function ExtensionSetupCard() {
  const [result, setResult] = useState<ExtensionSetup | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const isMac = typeof navigator !== "undefined" && /Mac/i.test(navigator.userAgent);

  const copy = async (path: string) => {
    try {
      await navigator.clipboard?.writeText(path);
      setCopied(true);
    } catch {
      // A webview may refuse the clipboard; the path stays on screen to copy by hand.
      setCopied(false);
    }
  };

  const start = () => {
    setBusy(true);
    setError("");
    void extensionSetup()
      .then(async (done) => {
        setResult(done);
        await copy(done.path);
      })
      .catch((e: unknown) => setError(describeSetupError(String(e))))
      .finally(() => setBusy(false));
  };

  return (
    <div data-testid="extension-setup">
      <Card>
        <div className="flex items-start gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-xl bg-accent/10 text-accent">
            <Puzzle className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="flex-1">
            <h3 className="text-sm font-semibold text-ink">Cài tiện ích trình duyệt</h3>
            <p className="mt-0.5 text-xs text-muted">
              Cowork cần tiện ích này để ghi và chạy lại thao tác trên Chrome hoặc Edge của anh chị.
            </p>
          </div>
        </div>
        <div className="mt-4">
          <Button data-testid="extension-setup-start" disabled={busy} onClick={start}>
            {result ? "Mở lại trang tiện ích" : "Cài tiện ích"}
          </Button>
        </div>
        {result && (
          <div className="mt-4 flex flex-col gap-3" data-testid="extension-setup-steps">
            <p className="text-xs text-muted" role="status">
              {result.browser
                ? `Đã mở trang Tiện ích của ${BROWSER_LABEL[result.browser] ?? result.browser}.`
                : "Chưa mở được trình duyệt. Hãy mở Chrome hoặc Edge, gõ chrome://extensions (Edge: edge://extensions)."}
              {copied ? " Đường dẫn thư mục đã được chép sẵn." : ""}
            </p>
            <ol className="list-decimal pl-5 text-sm text-ink">
              {setupSteps(isMac).map((step) => (
                <li key={step} className="mt-1">{step}</li>
              ))}
            </ol>
            <div className="flex items-center gap-2 rounded-xl border border-line bg-card-2 px-3 py-2">
              <code className="flex-1 break-all text-xs text-ink" data-testid="extension-setup-path">
                {result.path}
              </code>
              <Button variant="ghost" className="px-3 py-1 text-xs" aria-label="Chép đường dẫn thư mục"
                data-testid="extension-setup-copy" onClick={() => void copy(result.path)}>
                <Copy className="h-4 w-4" aria-hidden="true" />Chép
              </Button>
            </div>
          </div>
        )}
        {error && (
          <div className="mt-3">
            <ErrorNote message={error} />
          </div>
        )}
      </Card>
    </div>
  );
}
