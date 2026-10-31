import type { SessionItem } from "@/lib/types";
import { Button, Card } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  urlLabel: { id: "teach.recording-setup-panel.url-label", defaultMessage: "URL cổng thông tin", description: "Nhãn ô URL cổng cần ghi thao tác" },
  urlHint: { id: "teach.recording-setup-panel.url-hint", defaultMessage: "Trình duyệt sẽ mở trang này và ghi lại từng thao tác.", description: "Gợi ý dưới ô URL" },
  loginLegend: { id: "teach.recording-setup-panel.login-legend", defaultMessage: "Đăng nhập cổng", description: "Nhóm lựa chọn cách đăng nhập cổng" },
  newLogin: { id: "teach.recording-setup-panel.new-login", defaultMessage: "Đăng nhập mới trong lúc ghi", description: "Lựa chọn tự đăng nhập khi ghi" },
  newLoginHint: { id: "teach.recording-setup-panel.new-login-hint", defaultMessage: "Bạn tự đăng nhập cổng khi trình duyệt mở ra.", description: "Giải thích đăng nhập mới" },
  reuse: { id: "teach.recording-setup-panel.reuse", defaultMessage: "Dùng phiên đã lưu", description: "Lựa chọn dùng phiên đăng nhập đã lưu" },
  reuseHint: { id: "teach.recording-setup-panel.reuse-hint", defaultMessage: "Tái dùng phiên đăng nhập trước đó, bỏ qua bước đăng nhập.", description: "Giải thích dùng phiên đã lưu" },
  loadingSessions: { id: "teach.recording-setup-panel.loading-sessions", defaultMessage: "Đang tải danh sách phiên…", description: "Đang tải phiên đăng nhập" },
  noSessions: { id: "teach.recording-setup-panel.no-sessions", defaultMessage: "Chưa có phiên đăng nhập nào được lưu. Hãy chọn “Đăng nhập mới”.", description: "Không có phiên đăng nhập đã lưu" },
  sessionAria: { id: "teach.recording-setup-panel.session-aria", defaultMessage: "Chọn phiên đăng nhập đã lưu", description: "aria-label ô chọn phiên đăng nhập" },
  pickSession: { id: "teach.recording-setup-panel.pick-session", defaultMessage: "— Chọn phiên —", description: "Lựa chọn trống trong ô chọn phiên" },
  start: { id: "teach.recording-setup-panel.start", defaultMessage: "Bắt đầu ghi", description: "Nút bắt đầu ghi thao tác" },
});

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
          <label htmlFor="rs-target-url" className="text-sm font-medium text-ink">{t(MSG.urlLabel)}</label>
          <input
            id="rs-target-url"
            type="url"
            inputMode="url"
            autoFocus
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            // eslint-disable-next-line formatjs/no-literal-string-in-jsx -- example URL, not copy
            placeholder="https://portal.example.vn/login"
            value={targetUrl}
            onChange={(e) => setTargetUrl(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && targetUrl.trim()) onStart(); }}
          />
          <p className="text-xs text-muted">{t(MSG.urlHint)}</p>
        </div>

        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium text-ink">{t(MSG.loginLegend)}</legend>
          <label className="flex items-start gap-2 text-sm text-ink">
            <input
              type="radio"
              name="rs-login-mode"
              className="mt-0.5 accent-accent"
              checked={loginMode === "new"}
              onChange={() => { setLoginMode("new"); setSessionRef(""); }}
            />
            <span>
              {t(MSG.newLogin)}
              <span className="block text-xs text-muted">{t(MSG.newLoginHint)}</span>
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
              {t(MSG.reuse)}
              <span className="block text-xs text-muted">{t(MSG.reuseHint)}</span>
            </span>
          </label>

          {loginMode === "reuse" && (
            <div className="ml-6 mt-1">
              {sessionsLoading ? (
                <p className="text-xs text-muted">{t(MSG.loadingSessions)}</p>
              ) : (sessions?.length ?? 0) === 0 ? (
                <p className="text-xs text-muted">{t(MSG.noSessions)}</p>
              ) : (
                <select
                  aria-label={t(MSG.sessionAria)}
                  className="w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  value={sessionRef}
                  onChange={(e) => setSessionRef(e.target.value)}
                >
                  <option value="">{t(MSG.pickSession)}</option>
                  {sessions?.map((s) => (
                    <option key={s.session_id} value={s.session_id} data-i18n="user-content">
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
          <Button disabled={startDisabled} onClick={onStart}>{t(MSG.start)}</Button>
        </div>
      </div>
    </Card>
  );
}
