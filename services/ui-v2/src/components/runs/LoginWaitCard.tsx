/**
 * Một ô "chờ đăng nhập" của lượt chạy (R-8 · R-13 · R-16 · R-20): nhãn dòng
 * ("Đăng nhập cho: Đà Nẵng"), hồ sơ trình duyệt, và hai việc của CHỦ MÁY:
 *   • "Mở trang đăng nhập trên máy" — kiểm phiên (`POST /devices/probes`) rồi mở trang
 *     đăng nhập đúng hồ sơ (`POST /devices/probes/{id}/open-login`);
 *   • "Tôi đã đăng nhập" — đưa job đang chờ về hàng đợi (`POST /devices/jobs/{id}/retry`).
 * Cowork thấy cùng ô này qua cùng stream; bấm ở bên nào thì bên kia cập nhật theo sự kiện.
 */
import { useMutation } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { Button } from "@/components/ui";
import { ApiError } from "@/lib/http";
import { formatApiError } from "@/lib/teachErrors";
import { deviceProbesApi, probeForWait } from "@/lib/deviceProbesApi";
import type { AwaitingLoginEvent } from "@/components/runs/runLiveModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  notOwner: { id: "work.runs.login-wait.not-owner", defaultMessage: "Chỉ chủ máy chạy bước này mới làm được thao tác này.", description: "Lỗi 404: người bấm không phải chủ máy chạy bước" },
  offline: { id: "work.runs.login-wait.offline", defaultMessage: "Máy đang ngoại tuyến — mở Cowork trên máy rồi thử lại.", description: "Lỗi 409: máy ngoại tuyến" },
  noProbe: { id: "work.runs.login-wait.no-probe", defaultMessage: "Máy chạy bước này đang ngoại tuyến hoặc không còn bước nào cần trang này.", description: "Không tìm được phiên kiểm đăng nhập phù hợp" },
  openFailed: { id: "work.runs.login-wait.open-failed", defaultMessage: "Không mở được trang đăng nhập.", description: "Lỗi chung khi mở trang đăng nhập trên máy" },
  groupLabel: { id: "work.runs.login-wait.group-label", defaultMessage: "Chờ đăng nhập {target}", description: "aria-label của ô chờ đăng nhập; {target} = nhãn dòng hoặc origin" },
  loginFor: { id: "work.runs.login-wait.login-for", defaultMessage: "Đăng nhập cho: {row}", description: "Tiêu đề ô chờ đăng nhập; {row} = nhãn dòng dữ liệu" },
  needLogin: { id: "work.runs.login-wait.need-login", defaultMessage: "Cần đăng nhập để chạy tiếp", description: "Tiêu đề ô chờ đăng nhập khi không có nhãn dòng" },
  body: { id: "work.runs.login-wait.body", defaultMessage: "Trang {origin} — {profile}. Bạn tự đăng nhập trên máy; hệ thống không lưu mật khẩu.", description: "Giải thích ô chờ đăng nhập; {origin} = trang web, {profile} = loại hồ sơ trình duyệt" },
  profileIsolated: { id: "work.runs.login-wait.profile-isolated", defaultMessage: "hồ sơ trình duyệt riêng của dòng này", description: "Loại hồ sơ: hồ sơ riêng cho dòng (chèn vào câu body)" },
  profileShared: { id: "work.runs.login-wait.profile-shared", defaultMessage: "cửa sổ Chrome thường của bạn", description: "Loại hồ sơ: Chrome thường của người dùng (chèn vào câu body)" },
  resumed: { id: "work.runs.login-wait.resumed", defaultMessage: "Đã báo — đang chạy tiếp", description: "Nút sau khi báo đã đăng nhập thành công" },
  sending: { id: "work.runs.login-wait.sending", defaultMessage: "Đang gửi…", description: "Nút đang gửi báo đã đăng nhập" },
  loggedIn: { id: "work.runs.login-wait.logged-in", defaultMessage: "Tôi đã đăng nhập", description: "Nút báo đã tự đăng nhập xong" },
  opening: { id: "work.runs.login-wait.opening", defaultMessage: "Đang mở…", description: "Nút đang mở trang đăng nhập" },
  openOnMachine: { id: "work.runs.login-wait.open-on-machine", defaultMessage: "Mở trang đăng nhập trên máy", description: "Nút mở trang đăng nhập trên máy của chủ máy" },
  opened: { id: "work.runs.login-wait.opened", defaultMessage: "Đã mở trang đăng nhập trên máy, đúng hồ sơ.", description: "Thông báo đã mở trang đăng nhập" },
  noJob: { id: "work.runs.login-wait.no-job", defaultMessage: "Bước chưa có việc trên máy để chạy tiếp — chờ máy nhận việc.", description: "Khi bước chưa có job trên máy" },
  sendFailed: { id: "work.runs.login-wait.send-failed", defaultMessage: "Không gửi được.", description: "Lỗi chung khi gửi báo đã đăng nhập" },
});

function actionError(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.status === 404) return t(MSG.notOwner);
  if (error instanceof ApiError && error.status === 409) return t(MSG.offline);
  return formatApiError(error, fallback);
}

/** No probe matches this wait (machine offline or nothing left to log in to). */
class NoProbeError extends Error {}

export function LoginWaitCard({ wait, workflowId }: { wait: AwaitingLoginEvent; workflowId: string | null }) {
  const resume = useMutation({ mutationFn: () => deviceProbesApi.retryJob(wait.job_id!) });
  const openLogin = useMutation({
    mutationFn: async () => {
      const { items } = await deviceProbesApi.create({ workflow_id: workflowId! });
      const probe = probeForWait(items, wait);
      if (!probe) throw new NoProbeError();
      return deviceProbesApi.openLogin(probe.probe_id);
    },
  });
  const openError = openLogin.error instanceof NoProbeError
    ? t(MSG.noProbe)
    : openLogin.isError ? actionError(openLogin.error, t(MSG.openFailed)) : null;

  return (
    <div className="flex flex-col gap-2 rounded-xl border border-line bg-status-warn-bg px-4 py-3" role="group"
      aria-label={t(MSG.groupLabel, { target: wait.row_label ?? wait.origin })}>
      <div className="flex items-start gap-2 text-sm text-status-warn">
        <KeyRound className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <div>
          <p className="font-semibold">{wait.row_label ? t(MSG.loginFor, { row: wait.row_label }) : t(MSG.needLogin)}</p>
          <p className="text-xs">
            {t(MSG.body, {
              origin: wait.origin,
              profile: t(wait.profile_mode === "isolated" ? MSG.profileIsolated : MSG.profileShared),
            })}
          </p>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => resume.mutate()} disabled={!wait.job_id || resume.isPending || resume.isSuccess}>
          {resume.isSuccess ? t(MSG.resumed) : resume.isPending ? t(MSG.sending) : t(MSG.loggedIn)}
        </Button>
        <Button variant="ghost" onClick={() => openLogin.mutate()} disabled={!workflowId || openLogin.isPending}>
          {openLogin.isPending ? t(MSG.opening) : t(MSG.openOnMachine)}
        </Button>
      </div>
      {openLogin.isSuccess && <p className="text-xs text-ink" role="status">{t(MSG.opened)}</p>}
      {!wait.job_id && <p className="text-xs text-muted">{t(MSG.noJob)}</p>}
      {resume.isError && <p className="text-xs text-status-err" role="alert">{actionError(resume.error, t(MSG.sendFailed))}</p>}
      {openError && <p className="text-xs text-status-err" role="alert">{openError}</p>}
    </div>
  );
}
