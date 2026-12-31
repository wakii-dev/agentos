import { useMemo } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { BotBubble } from "@/lib/companyTypes";
import {
  toggleDeskPin,
  type DeskLayoutPreset,
  type DeskState,
} from "@/lib/devDesk";

const msgs = defineMessages({
  title: { id: "shell.deskcfg.title", defaultMessage: "Desk OS & Công việc hằng ngày", description: "Tiêu đề mục cài đặt Bàn làm việc Dev" },
  subtitle: { id: "shell.deskcfg.subtitle", defaultMessage: "Gom các tuỳ chọn phạm vi, bot/repo ghim và phím tắt để giữ không gian làm việc gọn cho công việc hằng ngày.", description: "Mô tả ngắn mục cài đặt Bàn làm việc Dev" },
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
});

export function DeskSettingsPanel({
  deskState,
  onChangeDeskState,
  bots,
}: {
  deskState: DeskState;
  onChangeDeskState: (updater: (prev: DeskState) => DeskState) => void;
  bots: BotBubble[];
  onApplyPreset?: (preset: DeskLayoutPreset) => void;
}) {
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
        </dl>
      </section>
    </div>
  );
}
