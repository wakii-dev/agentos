import { useMemo, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { BotBubble } from "@/lib/companyTypes";
import { LayoutModeIcon } from "@/components/company/DeskIcons";
import {
  MAX_DESK_PANELS,
  applyLayoutPreset,
  defaultSplitRatioForMode,
  deleteLayoutPreset,
  saveLayoutPreset,
  toggleDefaultLayoutPreset,
  toggleDeskPin,
  type DeskLayoutMode,
  type DeskLayoutPreset,
  type DeskState,
} from "@/lib/devDesk";

const msgs = defineMessages({
  title: { id: "shell.deskcfg.title", defaultMessage: "Bàn làm việc Dev", description: "Tiêu đề mục cài đặt Bàn làm việc Dev" },
  subtitle: { id: "shell.deskcfg.subtitle", defaultMessage: "Gom các tuỳ chọn bố cục, phạm vi, bot/repo ghim và phím tắt để giữ Bàn làm việc gọn cho công việc hằng ngày.", description: "Mô tả ngắn mục cài đặt Bàn làm việc Dev" },
  scopeTitle: { id: "shell.deskcfg.scope-title", defaultMessage: "Phạm vi danh sách mặc định", description: "Tiêu đề nhóm phạm vi mặc định" },
  scopePersonal: { id: "shell.desk.scope-personal", defaultMessage: "Của tôi + Đã ghim", description: "Chế độ lọc theo task tự tạo và bot/repo đã ghim" },
  scopeAll: { id: "shell.desk.scope-all", defaultMessage: "Toàn dự án", description: "Chế độ lọc toàn bộ dự án" },
  layoutTitle: { id: "shell.deskcfg.layout-title", defaultMessage: "Bố cục & độ rộng cột", description: "Tiêu đề nhóm bố cục mặc định" },
  layout1: { id: "shell.desk.layout-1", defaultMessage: "1 cột", description: "Bố cục 1 cột" },
  layout2: { id: "shell.desk.layout-2", defaultMessage: "2 cột dọc", description: "Bố cục 2 cột dọc song song" },
  layout3: { id: "shell.desk.layout-3", defaultMessage: "Lưới 3", description: "Bố cục lưới 3 panel (1 chính + 2 phụ)" },
  layout4: { id: "shell.desk.layout-4", defaultMessage: "Lưới 4", description: "Bố cục lưới 4 panel (2×2)" },
  resetSplit: { id: "shell.deskcfg.reset-split", defaultMessage: "Đặt lại tỷ lệ cột", description: "Nút đặt lại tỷ lệ chia cột mặc định" },
  presetsTitle: { id: "shell.deskcfg.presets-title", defaultMessage: "Preset bố cục đã lưu", description: "Tiêu đề nhóm quản lý preset bố cục" },
  presetNamePh: { id: "shell.desk.preset-name-ph", defaultMessage: "Tên preset (ví dụ: Debug 2 cột)…", description: "Placeholder nhập tên preset bố cục" },
  presetSaveCustom: { id: "shell.desk.preset-save-custom", defaultMessage: "Lưu", description: "Nút lưu preset với tên tự đặt" },
  presetEmpty: { id: "shell.desk.preset-empty", defaultMessage: "Chưa có preset nào được lưu.", description: "Trạng thái trống danh sách preset bố cục" },
  presetDefaultBadge: { id: "shell.desk.preset-default", defaultMessage: "Mặc định", description: "Nhãn preset tự động khôi phục khi mở phiên mới" },
  presetApply: { id: "shell.desk.preset-apply", defaultMessage: "Áp dụng", description: "Nút áp dụng preset bố cục" },
  presetSetDefault: { id: "shell.desk.preset-set-default", defaultMessage: "Đặt mặc định", description: "Đặt preset tự khôi phục ở phiên sau" },
  presetUnsetDefault: { id: "shell.desk.preset-unset-default", defaultMessage: "Bỏ mặc định", description: "Bỏ tự khôi phục preset ở phiên sau" },
  presetDelete: { id: "shell.desk.preset-delete", defaultMessage: "Xoá", description: "Xoá preset bố cục đã lưu" },
  pinsTitle: { id: "shell.deskcfg.pins-title", defaultMessage: "Bot & Repo đã ghim", description: "Tiêu đề nhóm bot và repo ghim mặc định" },
  pinsBotsLabel: { id: "shell.deskcfg.pins-bots", defaultMessage: "Bot ghim", description: "Nhãn danh sách bot có thể ghim" },
  pinsReposLabel: { id: "shell.deskcfg.pins-repos", defaultMessage: "Repo ghim", description: "Nhãn danh sách repo có thể ghim" },
  pinsEmpty: { id: "shell.deskcfg.pins-empty", defaultMessage: "Chưa có dữ liệu bot/repo trực tuyến.", description: "Trạng thái trống khi chưa có bot/repo" },
  shortcutsTitle: { id: "shell.deskcfg.shortcuts-title", defaultMessage: "Phím tắt Bàn làm việc", description: "Tiêu đề bảng tham chiếu phím tắt" },
  shortcutSearch: { id: "shell.deskcfg.sc-search", defaultMessage: "Đưa con trỏ vào ô tìm kiếm", description: "Mô tả phím tắt /" },
  shortcutEsc: { id: "shell.deskcfg.sc-esc", defaultMessage: "Đóng menu, xoá tìm kiếm hoặc thu nhỏ khung", description: "Mô tả phím tắt Esc" },
  shortcutSwitch: { id: "shell.deskcfg.sc-switch", defaultMessage: "Chuyển nhanh giữa các khung 1–4", description: "Mô tả phím tắt Alt+1..4" },
  shortcutClose: { id: "shell.deskcfg.sc-close", defaultMessage: "Đóng khung đang chọn", description: "Mô tả phím tắt Shift+Alt+W" },
});

const LAYOUT_MODES: DeskLayoutMode[] = ["1", "2", "3", "4"];

export function DeskSettingsPanel({
  deskState,
  onChangeDeskState,
  bots,
  onApplyPreset,
}: {
  deskState: DeskState;
  onChangeDeskState: (updater: (prev: DeskState) => DeskState) => void;
  bots: BotBubble[];
  onApplyPreset?: (preset: DeskLayoutPreset) => void;
}) {
  const [presetName, setPresetName] = useState("");

  const layoutLabelFor = (mode: DeskLayoutMode) => {
    if (mode === "1") return t(msgs.layout1);
    if (mode === "2") return t(msgs.layout2);
    if (mode === "3") return t(msgs.layout3);
    return t(msgs.layout4);
  };

  const allRepos = useMemo(() => {
    const set = new Set<string>();
    for (const b of bots) {
      if (b.repo) set.add(b.repo);
    }
    for (const r of deskState.pinnedRepos) set.add(r);
    return Array.from(set).sort();
  }, [bots, deskState.pinnedRepos]);

  const splitPct = Math.round((deskState.splitRatio ?? defaultSplitRatioForMode(deskState.layoutMode)) * 100);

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

      {/* Default Layout & Split Ratio */}
      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h3 className="bbgo-text">{t(msgs.layoutTitle)}</h3>
          <span className="font-mono text-xs tabular-nums bbgo-muted">{`${splitPct}% / ${100 - splitPct}%`}</span>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {LAYOUT_MODES.map((mode) => {
            const active = deskState.layoutMode === mode;
            return (
              <button
                key={mode}
                type="button"
                onClick={() => onChangeDeskState((prev) => ({ ...prev, layoutMode: mode, maximizedPanelId: null }))}
                className={`bbgo-chip inline-flex cursor-pointer items-center gap-1.5 ${active ? "is-active" : ""}`}
                data-testid={`settings-desk-layout-${mode}`}
              >
                <LayoutModeIcon mode={mode} />
                <span>{layoutLabelFor(mode)}</span>
              </button>
            );
          })}
          <button
            type="button"
            onClick={() =>
              onChangeDeskState((prev) => ({
                ...prev,
                splitRatio: defaultSplitRatioForMode(prev.layoutMode),
              }))
            }
            className="bbgo-task-mini-btn ml-auto"
            data-testid="settings-desk-reset-split"
          >
            {t(msgs.resetSplit)}
          </button>
        </div>
      </section>

      {/* Layout Presets */}
      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h3 className="bbgo-text">{t(msgs.presetsTitle)}</h3>
          <span className="bbgo-count-chip">{deskState.layoutPresets?.length ?? 0}</span>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const clean = presetName.trim() || layoutLabelFor(deskState.layoutMode);
            onChangeDeskState((prev) => saveLayoutPreset(prev, clean, true).state);
            setPresetName("");
          }}
          className="mt-3 flex items-center gap-2"
        >
          <input
            value={presetName}
            onChange={(e) => setPresetName(e.target.value)}
            placeholder={t(msgs.presetNamePh)}
            className="min-w-0 flex-1 rounded-lg border border-white/12 bg-white/5 px-3 py-1.5 text-xs bbgo-text outline-none focus:border-cyan-300/60"
            data-testid="settings-desk-preset-input"
          />
          <button
            type="submit"
            className="bbgo-task-mini-btn is-accent shrink-0 whitespace-nowrap"
            data-testid="settings-desk-preset-save"
          >
            {t(msgs.presetSaveCustom)}
          </button>
        </form>
        <div className="mt-3 divide-y divide-white/8">
          {(deskState.layoutPresets ?? []).length === 0 ? (
            <p className="py-2 text-xs bbgo-muted">{t(msgs.presetEmpty)}</p>
          ) : (
            (deskState.layoutPresets ?? []).map((preset) => {
              const isDefault = deskState.defaultLayoutPresetId === preset.id;
              return (
                <div key={preset.id} className="flex flex-wrap items-center gap-2 py-2.5 text-xs">
                  <LayoutModeIcon mode={preset.layoutMode} />
                  <span className="font-semibold bbgo-text">{preset.name}</span>
                  <span className="font-mono text-[11px] tabular-nums bbgo-muted">
                    {`${preset.panels.length}/${MAX_DESK_PANELS}`}
                  </span>
                  {isDefault && (
                    <span className="font-mono text-[10px] text-amber-300">
                      {t(msgs.presetDefaultBadge)}
                    </span>
                  )}
                  <div className="ml-auto flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        if (onApplyPreset) {
                          onApplyPreset(preset);
                        } else {
                          onChangeDeskState((prev) => applyLayoutPreset(prev, preset));
                        }
                      }}
                      className="bbgo-task-mini-btn is-accent whitespace-nowrap"
                    >
                      {t(msgs.presetApply)}
                    </button>
                    <button
                      type="button"
                      onClick={() => onChangeDeskState((prev) => toggleDefaultLayoutPreset(prev, preset.id))}
                      className="bbgo-task-mini-btn whitespace-nowrap"
                    >
                      {isDefault ? t(msgs.presetUnsetDefault) : t(msgs.presetSetDefault)}
                    </button>
                    <button
                      type="button"
                      onClick={() => onChangeDeskState((prev) => deleteLayoutPreset(prev, preset.id))}
                      className="bbgo-task-mini-btn whitespace-nowrap text-rose-300"
                    >
                      {t(msgs.presetDelete)}
                    </button>
                  </div>
                </div>
              );
            })
          )}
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

      {/* Keyboard Shortcuts Reference */}
      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h3 className="bbgo-text">{t(msgs.shortcutsTitle)}</h3>
        </div>
        <dl className="mt-3 divide-y divide-white/8 text-xs">
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutSearch)}</dt>
            <dd>
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">/</kbd>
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
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Alt+1..4</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutClose)}</dt>
            <dd>
              {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Shift+Alt+W</kbd>
            </dd>
          </div>
        </dl>
      </section>
    </div>
  );
}
