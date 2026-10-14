import type { SessionItem } from "@/lib/types";
import { Button, Card } from "@/components/ui";

export interface RecordingSetupPanelProps {
  targetUrl: string;
  setTargetUrl: (v: string) => void;
  /** "new" = tự đăng nhập trong lúc ghi (mặc định) · "reuse" = dùng phiên đã lưu. */
  loginMode: "new" | "reuse";
  setLoginMode: (m: "new" | "reuse") => void;
  sessionRef: string;
  setSessionRef: (v: string) => void;
  /** Danh sách phiên đăng nhập còn hiệu lực (dùng khi loginMode = "reuse"). */
  sessions: SessionItem[] | undefined;
  sessionsLoading: boolean;
  onStart: () => void;
}

/**
 * Màn cấu hình trước khi ghi (phase "init" của RecordingStudio) — tách khỏi studio để giữ
 * mỗi file component < 300 LOC (code-health guardrail). Presentational thuần: mọi state do
 * RecordingStudio sở hữu, panel chỉ render + phát callback.
 */
export function RecordingSetupPanel({
  targetUrl,
  setTargetUrl,
  loginMode,
  setLoginMode,
  sessionRef,
  setSessionRef,
  sessions,
  sessionsLoading,
  onStart,
}: RecordingSetupPanelProps) {
  const startDisabled = !targetUrl.trim() || (loginMode === "reuse" && !sessionRef);
  return (
    <Card className="max-w-xl">
      <div className="flex flex-col gap-4">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="rs-target-url" className="text-sm font-medium text-ink">URL cổng thông tin</label>
          <input
            id="rs-target-url"
            type="url"
            inputMode="url"
            autoFocus
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            placeholder="https://portal.example.vn/login"
            value={targetUrl}
            onChange={(e) => setTargetUrl(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && targetUrl.trim()) onStart(); }}
          />
          <p className="text-xs text-muted">Trình duyệt sẽ mở trang này và ghi lại từng thao tác.</p>
        </div>

        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium text-ink">Đăng nhập cổng</legend>
          <label className="flex items-start gap-2 text-sm text-ink">
            <input
              type="radio"
              name="rs-login-mode"
              className="mt-0.5 accent-accent"
              checked={loginMode === "new"}
              onChange={() => { setLoginMode("new"); setSessionRef(""); }}
            />
            <span>
              Đăng nhập mới trong lúc ghi
              <span className="block text-xs text-muted">Bạn tự đăng nhập cổng khi trình duyệt mở ra.</span>
            </span>
          </label>
          <label className="flex items-start gap-2 text-sm text-ink">
            <input
              type="radio"
              name="rs-login-mode"
              className="mt-0.5 accent-accent"
              checked={loginMode === "reuse"}
              onChange={() => setLoginMode("reuse")}
            />
            <span>
              Dùng phiên đã lưu
              <span className="block text-xs text-muted">Tái dùng phiên đăng nhập trước đó, bỏ qua bước đăng nhập.</span>
            </span>
          </label>

          {loginMode === "reuse" && (
            <div className="ml-6 mt-1">
              {sessionsLoading ? (
                <p className="text-xs text-muted">Đang tải danh sách phiên…</p>
              ) : (sessions?.length ?? 0) === 0 ? (
                <p className="text-xs text-muted">Chưa có phiên đăng nhập nào được lưu. Hãy chọn “Đăng nhập mới”.</p>
              ) : (
                <select
                  aria-label="Chọn phiên đăng nhập đã lưu"
                  className="w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  value={sessionRef}
                  onChange={(e) => setSessionRef(e.target.value)}
                >
                  <option value="">— Chọn phiên —</option>
                  {sessions?.map((s) => (
                    <option key={s.session_id} value={s.session_id}>
                      {(s.name || s.source_system || s.session_id)}
                      {s.status ? ` · ${s.status}` : ""}
                    </option>
                  ))}
                </select>
              )}
            </div>
          )}
        </fieldset>

        <div>
          <Button disabled={startDisabled} onClick={onStart}>Bắt đầu ghi</Button>
        </div>
      </div>
    </Card>
  );
}
