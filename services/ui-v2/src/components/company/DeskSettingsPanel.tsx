import { useRef, useState, useMemo } from "react";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import type { BotBubble } from "@/lib/companyTypes";
import {
  toggleDeskPin,
  type DeskLayoutPreset,
  type DeskState,
} from "@/lib/devDesk";

import {
  exportDeskProfileBackup,
  importDeskProfileBackup,
  type DeskUserPreferences,
} from "@/components/desk/vrDeskTools";

const msgs = defineMessages({
  title: { id: "shell.deskcfg.title", defaultMessage: "Desk OS & Công việc hằng ngày", description: "Tiêu đề mục cài đặt Bàn làm việc Dev" },
  subtitle: { id: "shell.deskcfg.subtitle", defaultMessage: "Gom các tuỳ chọn phạm vi, nhắc nhở cá nhân, bot/repo ghim và phím tắt để giữ không gian làm việc gọn cho công việc hằng ngày.", description: "Mô tả ngắn mục cài đặt Bàn làm việc Dev" },
  prefsTitle: { id: "shell.deskcfg.prefs-title", defaultMessage: "Cá nhân hoá & Cảnh báo SLA", description: "Tiêu đề nhóm tùy chọn hiển thị, SLA Gate và nhắc nghỉ mắt" },
  displayNameLabel: { id: "shell.deskcfg.display-name", defaultMessage: "Tên hiển thị trên Desk OS", description: "Nhãn tên hiển thị lời chào Home" },
  displayNamePlaceholder: { id: "shell.deskcfg.display-name-ph", defaultMessage: "Để trống sẽ dùng tên từ email", description: "Placeholder tên hiển thị" },
  gateWarnLabel: { id: "shell.deskcfg.gate-warn", defaultMessage: "Cảnh báo vàng Gate (phút)", description: "Nhãn ngưỡng cảnh báo Gate" },
  gateSlaLabel: { id: "shell.deskcfg.gate-sla", defaultMessage: "Quá hạn SLA Gate (phút)", description: "Nhãn ngưỡng SLA quá hạn Gate" },
  breakLabel: { id: "shell.deskcfg.break-interval", defaultMessage: "Nhắc nghỉ mắt sau (phút)", description: "Nhãn chu kỳ nhắc nghỉ mắt" },
  chimeLabel: { id: "shell.deskcfg.chime-label", defaultMessage: "Chuông báo Gate mới & Focus", description: "Nhãn công tắc chuông báo Desk OS" },
  chimeOn: { id: "shell.deskcfg.chime-on", defaultMessage: "Đang bật chuông", description: "Trạng thái chuông bật" },
  chimeOff: { id: "shell.deskcfg.chime-off", defaultMessage: "Đã tắt chuông", description: "Trạng thái chuông tắt" },
  scopeTitle: { id: "shell.deskcfg.scope-title", defaultMessage: "Phạm vi danh sách mặc định", description: "Tiêu đề nhóm phạm vi mặc định" },
  scopePersonal: { id: "shell.desk.scope-personal", defaultMessage: "Của tôi + Đã ghim", description: "Chế độ lọc theo task tự tạo và bot/repo đã ghim" },
  scopeAll: { id: "shell.desk.scope-all", defaultMessage: "Toàn dự án", description: "Chế độ lọc toàn bộ dự án" },
  pinsTitle: { id: "shell.deskcfg.pins-title", defaultMessage: "Bot & Repo đã ghim", description: "Tiêu đề nhóm bot và repo ghim mặc định" },
  pinsBotsLabel: { id: "shell.deskcfg.pins-bots", defaultMessage: "Bot ghim", description: "Nhãn danh sách bot có thể ghim" },
  pinsReposLabel: { id: "shell.deskcfg.pins-repos", defaultMessage: "Repo ghim", description: "Nhãn danh sách repo có thể ghim" },
  pinsEmpty: { id: "shell.deskcfg.pins-empty", defaultMessage: "Chưa có dữ liệu bot/repo trực tuyến.", description: "Trạng thái trống khi chưa có bot/repo" },
  shortcutsTitle: { id: "shell.deskcfg.shortcuts-title", defaultMessage: "Phím tắt Desk OS", description: "Tiêu đề bảng tham chiếu phím tắt" },
  shortcutSearch: { id: "shell.deskcfg.sc-search", defaultMessage: "Mở tìm nhanh (Command Palette)", description: "Mô tả phím tắt Ctrl+K" },
  shortcutEsc: { id: "shell.deskcfg.sc-esc", defaultMessage: "Đóng menu, thu gọn khung đang phóng to", description: "Mô tả phím tắt Esc" },
  shortcutSwitch: { id: "shell.deskcfg.sc-switch", defaultMessage: "Mở / thu gọn bảng lệnh nhanh hàng loạt", description: "Mô tả phím tắt Alt+B" },
  shortcutClose: { id: "shell.deskcfg.sc-close", defaultMessage: "Mở nhanh Kho Widget cá nhân", description: "Mô tả phím tắt Alt+W" },
  shortcutGrid: { id: "shell.deskcfg.sc-grid", defaultMessage: "Phóng to / thu gọn khung Task Chat 1–6", description: "Mô tả phím tắt Alt+1..6" },
  backupTitle: { id: "shell.deskcfg.backup-title", defaultMessage: "Sao lưu & Khôi phục cấu hình (JSON)", description: "Tiêu đề mục sao lưu cấu hình Desk OS" },
  backupDesc: { id: "shell.deskcfg.backup-desc", defaultMessage: "Xuất toàn bộ tùy chọn, widget, ghi chú, lệnh mẫu, tab chat và preset thành file JSON, hoặc nhập lại để khôi phục ngay.", description: "Mô tả mục sao lưu JSON Desk OS" },
  backupExportBtn: { id: "shell.deskcfg.backup-export", defaultMessage: "Xuất file JSON", description: "Nút tải xuống file JSON sao lưu" },
  backupImportBtn: { id: "shell.deskcfg.backup-import", defaultMessage: "Nhập file JSON", description: "Nút chọn file JSON để khôi phục" },
  backupExportOk: { id: "shell.deskcfg.backup-export-ok", defaultMessage: "Đã xuất tệp sao lưu {file}.", description: "Thông báo xuất JSON thành công" },
  backupImportOk: { id: "shell.deskcfg.backup-import-ok", defaultMessage: "Đã khôi phục cấu hình Desk OS thành công.", description: "Thông báo nhập JSON thành công" },
  backupImportErrJson: { id: "shell.deskcfg.backup-err-json", defaultMessage: "Tệp JSON không hợp lệ hoặc bị hỏng.", description: "Lỗi cú pháp JSON khi khôi phục" },
  backupImportErrVersion: { id: "shell.deskcfg.backup-err-ver", defaultMessage: "Phiên bản tệp sao lưu không được hỗ trợ (cần version 1).", description: "Lỗi sai phiên bản file backup" },
  backupImportErrPayload: { id: "shell.deskcfg.backup-err-payload", defaultMessage: "Cấu trúc tệp sao lưu không đúng định dạng Desk OS.", description: "Lỗi cấu trúc payload file backup" },
});

export function DeskSettingsPanel({
  deskState,
  onChangeDeskState,
  userPrefs,
  onChangeUserPrefs,
  bots,
  userKey,
  onBackupRestored,
}: {
  deskState: DeskState;
  onChangeDeskState: (updater: (prev: DeskState) => DeskState) => void;
  userPrefs?: DeskUserPreferences;
  onChangeUserPrefs?: (updater: (prev: DeskUserPreferences) => DeskUserPreferences) => void;
  bots: BotBubble[];
  userKey?: string | null;
  onApplyPreset?: (preset: DeskLayoutPreset) => void;
  onBackupRestored?: () => void;
}) {
  useLocale();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [backupStatus, setBackupStatus] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const allRepos = useMemo(() => {
    const set = new Set<string>();
    for (const b of bots) {
      if (b.repo) set.add(b.repo);
    }
    for (const r of deskState.pinnedRepos) set.add(r);
    return Array.from(set).sort();
  }, [bots, deskState.pinnedRepos]);

  return (
    <div className="flex flex-col gap-5" data-testid="desk-settings-panel">
      <div>
        <h2 className="text-base font-semibold bbgo-text">{t(msgs.title)}</h2>
        <p className="mt-1 text-xs bbgo-muted">{t(msgs.subtitle)}</p>
      </div>

      {/* Personal Display, SLA Gate & Break Preferences */}
      {userPrefs && onChangeUserPrefs && (
        <section className="bbgo-card p-5" data-testid="settings-desk-prefs-section">
          <div className="bbgo-card-head">
            <h3 className="bbgo-text">{t(msgs.prefsTitle)}</h3>
          </div>
          <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label htmlFor="desk-pref-display-name" className="mb-1.5 block text-xs bbgo-muted">
                {t(msgs.displayNameLabel)}
              </label>
              <input
                id="desk-pref-display-name"
                type="text"
                maxLength={60}
                value={userPrefs.displayName}
                placeholder={t(msgs.displayNamePlaceholder)}
                onChange={(e) =>
                  onChangeUserPrefs((prev) => ({
                    ...prev,
                    displayName: e.target.value.slice(0, 60),
                  }))
                }
                className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text outline-none focus:border-sky-400/60"
                data-testid="settings-desk-display-name"
              />
            </div>

            <div>
              <label htmlFor="desk-pref-gate-warn" className="mb-1.5 block text-xs bbgo-muted">
                {t(msgs.gateWarnLabel)}
              </label>
              <input
                id="desk-pref-gate-warn"
                type="number"
                min={1}
                max={240}
                value={userPrefs.gateWarnMin}
                onChange={(e) => {
                  const val = Number.parseInt(e.target.value, 10);
                  if (!Number.isFinite(val)) return;
                  onChangeUserPrefs((prev) => ({
                    ...prev,
                    gateWarnMin: Math.max(1, Math.min(240, val)),
                  }));
                }}
                className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 font-mono text-sm tabular-nums bbgo-text outline-none focus:border-sky-400/60"
                data-testid="settings-desk-gate-warn"
              />
            </div>

            <div>
              <label htmlFor="desk-pref-gate-sla" className="mb-1.5 block text-xs bbgo-muted">
                {t(msgs.gateSlaLabel)}
              </label>
              <input
                id="desk-pref-gate-sla"
                type="number"
                min={5}
                max={480}
                value={userPrefs.gateSlaMin}
                onChange={(e) => {
                  const val = Number.parseInt(e.target.value, 10);
                  if (!Number.isFinite(val)) return;
                  onChangeUserPrefs((prev) => ({
                    ...prev,
                    gateSlaMin: Math.max(5, Math.min(480, val)),
                  }));
                }}
                className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 font-mono text-sm tabular-nums bbgo-text outline-none focus:border-sky-400/60"
                data-testid="settings-desk-gate-sla"
              />
            </div>

            <div>
              <label htmlFor="desk-pref-break-min" className="mb-1.5 block text-xs bbgo-muted">
                {t(msgs.breakLabel)}
              </label>
              <input
                id="desk-pref-break-min"
                type="number"
                min={15}
                max={180}
                value={userPrefs.breakIntervalMin}
                onChange={(e) => {
                  const val = Number.parseInt(e.target.value, 10);
                  if (!Number.isFinite(val)) return;
                  onChangeUserPrefs((prev) => ({
                    ...prev,
                    breakIntervalMin: Math.max(15, Math.min(180, val)),
                  }));
                }}
                className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 font-mono text-sm tabular-nums bbgo-text outline-none focus:border-sky-400/60"
                data-testid="settings-desk-break-min"
              />
            </div>

            <div className="flex flex-col justify-end">
              <span className="mb-1.5 block text-xs bbgo-muted">{t(msgs.chimeLabel)}</span>
              <button
                type="button"
                onClick={() =>
                  onChangeUserPrefs((prev) => ({
                    ...prev,
                    chimeEnabled: !prev.chimeEnabled,
                  }))
                }
                className={`bbgo-chip cursor-pointer self-start ${userPrefs.chimeEnabled ? "is-active" : ""}`}
                data-testid="settings-desk-chime-toggle"
              >
                {t(userPrefs.chimeEnabled ? msgs.chimeOn : msgs.chimeOff)}
              </button>
            </div>
          </div>
        </section>
      )}

      {/* Default Scope */}
      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h3 className="bbgo-text">{t(msgs.scopeTitle)}</h3>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onChangeDeskState((prev) => ({ ...prev, scope: "personal" }))}
            className={`bbgo-chip cursor-pointer ${deskState.scope === "personal" ? "is-active" : ""}`}
            data-testid="settings-desk-scope-personal"
          >
            {t(msgs.scopePersonal)}
          </button>
          <button
            type="button"
            onClick={() => onChangeDeskState((prev) => ({ ...prev, scope: "all" }))}
            className={`bbgo-chip cursor-pointer ${deskState.scope === "all" ? "is-active" : ""}`}
            data-testid="settings-desk-scope-all"
          >
            {t(msgs.scopeAll)}
          </button>
        </div>
      </section>

      {/* Pinned Bots & Repos */}
      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h3 className="bbgo-text">{t(msgs.pinsTitle)}</h3>
        </div>
        {bots.length === 0 && allRepos.length === 0 ? (
          <p className="mt-2 text-xs bbgo-muted">{t(msgs.pinsEmpty)}</p>
        ) : (
          <div className="mt-3 flex flex-col gap-4">
            {bots.length > 0 && (
              <div>
                <span className="mb-2 block text-xs bbgo-muted">{t(msgs.pinsBotsLabel)}</span>
                <div className="flex flex-wrap gap-1.5">
                  {bots.map((b) => {
                    const pinned = deskState.pinnedBotIds.includes(b.id);
                    return (
                      <button
                        key={b.id}
                        type="button"
                        onClick={() =>
                          onChangeDeskState((prev) => ({
                            ...prev,
                            pinnedBotIds: toggleDeskPin(prev.pinnedBotIds, b.id),
                          }))
                        }
                        className={`bbgo-chip cursor-pointer ${pinned ? "is-active" : ""}`}
                        data-testid={`settings-desk-pin-bot-${b.id}`}
                      >
                        {pinned ? `★ ${b.name}` : `☆ ${b.name}`}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
            {allRepos.length > 0 && (
              <div>
                <span className="mb-2 block text-xs bbgo-muted">{t(msgs.pinsReposLabel)}</span>
                <div className="flex flex-wrap gap-1.5">
                  {allRepos.map((repo) => {
                    const pinned = deskState.pinnedRepos.includes(repo);
                    return (
                      <button
                        key={repo}
                        type="button"
                        onClick={() =>
                          onChangeDeskState((prev) => ({
                            ...prev,
                            pinnedRepos: toggleDeskPin(prev.pinnedRepos, repo),
                          }))
                        }
                        className={`bbgo-chip cursor-pointer font-mono ${pinned ? "is-active" : ""}`}
                        data-testid={`settings-desk-pin-repo-${repo}`}
                      >
                        {pinned ? `★ ${repo}` : `☆ ${repo}`}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Desk OS Keyboard Shortcuts Reference */}
      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h3 className="bbgo-text">{t(msgs.shortcutsTitle)}</h3>
        </div>
        <dl className="mt-3 divide-y divide-white/8 text-xs">
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutSearch)}</dt>
            <dd>
              {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Ctrl+K</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutEsc)}</dt>
            <dd>
              {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Esc</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutSwitch)}</dt>
            <dd>
              {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Alt+B</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutClose)}</dt>
            <dd>
              {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Alt+W</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutGrid)}</dt>
            <dd>
              {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Alt+1..6</kbd>
            </dd>
          </div>
        </dl>
      </section>

      {/* JSON Backup & Restore */}
      <section className="bbgo-card p-5" data-testid="settings-desk-backup-section">
        <div className="bbgo-card-head">
          <h3 className="bbgo-text">{t(msgs.backupTitle)}</h3>
        </div>
        <p className="mt-1 text-xs bbgo-muted">{t(msgs.backupDesc)}</p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              const bundle = exportDeskProfileBackup(userKey);
              const datePart = new Date().toISOString().slice(0, 10);
              const fileName = `desk-os-backup-${datePart}.json`;
              const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
              const url = URL.createObjectURL(blob);
              const link = document.createElement("a");
              link.href = url;
              link.download = fileName;
              document.body.appendChild(link);
              link.click();
              link.remove();
              URL.revokeObjectURL(url);
              setBackupStatus({ kind: "ok", text: t(msgs.backupExportOk, { file: fileName }) });
            }}
            className="bbgo-chip cursor-pointer"
            data-testid="settings-desk-export-json"
          >
            {t(msgs.backupExportBtn)}
          </button>

          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="bbgo-chip cursor-pointer"
            data-testid="settings-desk-import-btn"
          >
            {t(msgs.backupImportBtn)}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept="application/json,.json"
            className="hidden"
            data-testid="settings-desk-import-json"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (!file) return;
              void file.text().then((raw) => {
                const res = importDeskProfileBackup(userKey, raw);
                if (!res.ok) {
                  const errMsg =
                    res.error === "invalid_version"
                      ? msgs.backupImportErrVersion
                      : res.error === "invalid_payload"
                        ? msgs.backupImportErrPayload
                        : msgs.backupImportErrJson;
                  setBackupStatus({ kind: "err", text: t(errMsg) });
                  return;
                }
                setBackupStatus({ kind: "ok", text: t(msgs.backupImportOk) });
                onBackupRestored?.();
              });
            }}
          />
        </div>
        {backupStatus && (
          <p
            role={backupStatus.kind === "err" ? "alert" : "status"}
            className={`mt-2.5 text-xs ${backupStatus.kind === "err" ? "text-rose-300" : "text-emerald-300"}`}
            data-testid="settings-desk-backup-status"
          >
            {backupStatus.text}
          </p>
        )}
      </section>
    </div>
  );
}
