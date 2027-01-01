/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useMemo, useRef, useState } from "react";
import { onAuthStateChanged, type User } from "firebase/auth";
import { doc, getDoc } from "firebase/firestore";
import { auth, db, signInWithGoogleDesk } from "@/lib/firebase";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import type { BotBubble } from "@/lib/companyTypes";
import { loadBotDomainOverrides, saveBotDomainOverrides } from "@/lib/taskAutoAssign";
import {
  toggleDeskPin,
  type DeskLayoutPreset,
  type DeskState,
} from "@/lib/devDesk";
import {
  exportDeskProfileBackup,
  importDeskProfileBackup,
  saveCommandSnippets,
  saveDeskNotes,
  saveDeskTodos,
  saveQuickPrompts,
  saveStandupNotes,
  saveUserPreferences,
  type DeskUserPreferences,
} from "@/components/desk/vrDeskTools";
import {
  buildBackupHash,
  createUserDeskBackup,
  deleteUserDeskBackup,
  listUserDeskBackups,
  MAX_CLOUD_BACKUPS,
  parseRemoteDeskWorkspace,
  restoreDeskBackupToLocal,
  saveCloudBackupMeta,
  saveUserDeskWorkspace,
  type DeskWorkspaceBackupRecord,
  type SyncedDeskWorkspacePayload,
} from "@/components/desk/vrDeskWorkspaceSync";
import {
  loadHomeDesktopConfig,
  loadTaskChatPanels,
  loadTaskChatPresets,
  saveHomeDesktopConfig,
  saveTaskChatPanels,
  saveTaskChatPresets,
} from "@/components/desk/vrTaskChatGrid";
import { loadCustomWidgetDefs, saveCustomWidgetDefs } from "@/components/desk/vrWidgets";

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
  shortcutPresets: { id: "shell.deskcfg.sc-presets", defaultMessage: "Mở / đóng Bộ tab Task Chat mẫu (Presets)", description: "Mô tả phím tắt Alt+P" },
  shortcutFocus: { id: "shell.deskcfg.sc-focus", defaultMessage: "Bật / tắt chế độ Focus 1 task", description: "Mô tả phím tắt Alt+Z" },
  shortcutMinimize: { id: "shell.deskcfg.sc-minimize", defaultMessage: "Thu gọn khung Task Chat đang mở vào Dock", description: "Mô tả phím tắt Alt+M" },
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

  // Cloud Firestore Workspace Sync
  cloudTitle: { id: "shell.deskcfg.cloud-title", defaultMessage: "Đồng bộ đám mây Cloud Firestore", description: "Tiêu đề mục đồng bộ đám mây" },
  cloudDesc: { id: "shell.deskcfg.cloud-desc", defaultMessage: "Tự động sao lưu và đồng bộ toàn bộ layout màn hình Home, widget, lưới Task Chat, preset, ghi chú, checklist và cài đặt cá nhân trực tiếp lên Firestore theo tài khoản của bạn.", description: "Mô tả mục đồng bộ Firestore" },
  cloudAccount: { id: "shell.deskcfg.cloud-account", defaultMessage: "Tài khoản:", description: "Nhãn tài khoản cloud" },
  cloudStatus: { id: "shell.deskcfg.cloud-status", defaultMessage: "Trạng thái:", description: "Nhãn trạng thái cloud" },
  cloudSyncedBadge: { id: "shell.deskcfg.cloud-synced-badge", defaultMessage: "Đã kết nối & Đồng bộ", description: "Huy hiệu đã đồng bộ" },
  cloudOfflineBadge: { id: "shell.deskcfg.cloud-offline-badge", defaultMessage: "Chưa đăng nhập Firestore (chỉ lưu cục bộ)", description: "Huy hiệu chưa kết nối" },
  cloudSyncNowBtn: { id: "shell.deskcfg.cloud-sync-btn", defaultMessage: "Đồng bộ lên Cloud ngay", description: "Nút đẩy đồng bộ lên cloud" },
  cloudPullBtn: { id: "shell.deskcfg.cloud-pull-btn", defaultMessage: "Tải từ Cloud về", description: "Nút kéo dữ liệu từ cloud" },
  cloudSignInBtn: { id: "shell.deskcfg.cloud-signin-btn", defaultMessage: "Đăng nhập Google để đồng bộ", description: "Nút đăng nhập Google Firebase trong Cài đặt Desk OS" },
  cloudStatusOnline: { id: "shell.deskcfg.cloud-status-online", defaultMessage: "Cloud Firestore (Trực tuyến)", description: "Trạng thái Firestore trực tuyến" },
  cloudStatusOffline: { id: "shell.deskcfg.cloud-status-offline", defaultMessage: "Ngoại tuyến / Cục bộ", description: "Trạng thái Firestore ngoại tuyến" },
  cloudSyncOk: { id: "shell.deskcfg.cloud-sync-ok", defaultMessage: "Đã đồng bộ cấu hình Desk OS lên Firestore thành công.", description: "Thông báo đẩy lên cloud thành công" },
  cloudPullOk: { id: "shell.deskcfg.cloud-pull-ok", defaultMessage: "Đã tải lại cấu hình Desk OS mới nhất từ Firestore.", description: "Thông báo tải từ cloud thành công" },
  cloudEmptyDoc: { id: "shell.deskcfg.cloud-empty-doc", defaultMessage: "Chưa có bản sao lưu trên Cloud cho tài khoản này. Hãy bấm Đồng bộ lên Cloud trước.", description: "Thông báo khi chưa có dữ liệu trên Firestore" },
  cloudQuotaErr: { id: "shell.deskcfg.cloud-quota-err", defaultMessage: "Đã vượt giới hạn đồng bộ Firestore hôm nay. Dữ liệu vẫn được lưu cục bộ an toàn.", description: "Thông báo khi vượt hạn mức Firestore" },
  cloudErr: { id: "shell.deskcfg.cloud-err", defaultMessage: "Không thể kết nối Firestore. Vui lòng kiểm tra đăng nhập.", description: "Thông báo lỗi đồng bộ cloud" },
  backupHistTitle: { id: "shell.deskcfg.cloud-hist-title", defaultMessage: "Lịch sử bản sao lưu tự động (tối đa {max} bản)", description: "Tiêu đề lịch sử snapshot trên Cloud" },
  backupHistDesc: { id: "shell.deskcfg.cloud-hist-desc", defaultMessage: "Mỗi khi bạn thay đổi bộ tab Task Chat (Preset) hoặc cấu hình Desk OS, hệ thống tự tạo điểm khôi phục bất biến trên Firestore.", description: "Mô tả lịch sử sao lưu tự động" },
  backupHistCreateBtn: { id: "shell.deskcfg.cloud-hist-create", defaultMessage: "Tạo bản sao lưu ngay", description: "Nút tạo snapshot thủ công" },
  backupHistRefreshBtn: { id: "shell.deskcfg.cloud-hist-refresh", defaultMessage: "Tải lại", description: "Nút làm mới danh sách bản sao lưu" },
  backupHistEmpty: { id: "shell.deskcfg.cloud-hist-empty", defaultMessage: "Chưa có bản sao lưu tự động nào trên Cloud cho tài khoản này.", description: "Trạng thái trống danh sách sao lưu" },
  backupHistLoading: { id: "shell.deskcfg.cloud-hist-loading", defaultMessage: "Đang tải lịch sử sao lưu…", description: "Trạng thái đang tải lịch sử sao lưu" },
  backupHistMeta: { id: "shell.deskcfg.cloud-hist-meta", defaultMessage: "{presets} bộ tab · {widgets} widget · {panels} khung · {todos} việc", description: "Tóm tắt số lượng trong bản sao lưu" },
  backupReasonAuto: { id: "shell.deskcfg.cloud-reason-auto", defaultMessage: "Tự động", description: "Nhãn lý do sao lưu tự động" },
  backupReasonPreset: { id: "shell.deskcfg.cloud-reason-preset", defaultMessage: "Preset", description: "Nhãn lý do sao lưu khi đổi preset" },
  backupReasonManual: { id: "shell.deskcfg.cloud-reason-manual", defaultMessage: "Thủ công", description: "Nhãn lý do sao lưu thủ công" },
  backupRestoreFullBtn: { id: "shell.deskcfg.cloud-restore-full", defaultMessage: "Khôi phục toàn bộ", description: "Nút khôi phục toàn bộ Desk OS từ bản sao lưu" },
  backupRestorePresetsBtn: { id: "shell.deskcfg.cloud-restore-presets", defaultMessage: "Chỉ Preset", description: "Nút chỉ khôi phục preset từ bản sao lưu" },
  backupDeleteBtn: { id: "shell.deskcfg.cloud-delete-btn", defaultMessage: "Xoá", description: "Nút xoá bản sao lưu" },
  backupCreatedOk: { id: "shell.deskcfg.cloud-backup-created", defaultMessage: "Đã tạo điểm khôi phục Cloud mới (gồm {n} bộ tab mẫu).", description: "Thông báo tạo snapshot thành công" },
  backupRestoredFullOk: { id: "shell.deskcfg.cloud-restored-full", defaultMessage: "Đã khôi phục toàn bộ cấu hình Desk OS và {n} bộ tab mẫu.", description: "Thông báo khôi phục toàn bộ thành công" },
  backupRestoredPresetsOk: { id: "shell.deskcfg.cloud-restored-presets", defaultMessage: "Đã khôi phục {n} bộ tab Task Chat mẫu từ Cloud.", description: "Thông báo khôi phục preset thành công" },
  backupDeletedOk: { id: "shell.deskcfg.cloud-backup-deleted", defaultMessage: "Đã xoá bản sao lưu Cloud.", description: "Thông báo xoá bản sao lưu thành công" },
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
  const [fbUser, setFbUser] = useState<User | null>(() => auth.currentUser);
  const [cloudBusy, setCloudBusy] = useState(false);
  const [cloudStatus, setCloudStatus] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [backups, setBackups] = useState<DeskWorkspaceBackupRecord[]>([]);
  const [backupsLoading, setBackupsLoading] = useState(false);
  const [backupsLoadedForUid, setBackupsLoadedForUid] = useState<string | null>(null);

  useEffect(() => {
    const unsub = onAuthStateChanged(auth, (u) => setFbUser(u));
    return unsub;
  }, []);

  const formatCloudError = (err: unknown): string => {
    const msg = err instanceof Error ? err.message : String(err);
    return msg.toLowerCase().includes("quota exceeded") ? t(msgs.cloudQuotaErr) : t(msgs.cloudErr);
  };

  const buildLocalSyncPayload = (): SyncedDeskWorkspacePayload => {
    const bundle = exportDeskProfileBackup(userKey);
    return {
      homeConfig: bundle.homeConfig ?? loadHomeDesktopConfig(userKey),
      customWidgets: bundle.customWidgets ?? loadCustomWidgetDefs(userKey),
      panels: bundle.taskChatPanels ?? loadTaskChatPanels(userKey),
      taskChatPresets: bundle.taskChatPresets ?? loadTaskChatPresets(userKey),
      userPrefs: bundle.userPrefs,
      todos: bundle.todos,
      notes: bundle.notes,
      quickPrompts: bundle.quickPrompts,
      pinnedBotIds: deskState.pinnedBotIds,
      pinnedRepos: deskState.pinnedRepos,
      deskScope: deskState.scope,
      commandSnippets: bundle.commandSnippets ?? [],
      standupNotes: bundle.standupNotes,
      botDomainOverrides: loadBotDomainOverrides(),
    };
  };

  const loadBackupsList = async (uid: string) => {
    setBackupsLoading(true);
    try {
      const list = await listUserDeskBackups(uid, MAX_CLOUD_BACKUPS);
      setBackups(list);
      setBackupsLoadedForUid(uid);
    } catch (err) {
      setCloudStatus({ kind: "err", text: formatCloudError(err) });
    } finally {
      setBackupsLoading(false);
    }
  };

  useEffect(() => {
    if (!fbUser?.uid || !fbUser.emailVerified) {
      setBackups([]);
      setBackupsLoadedForUid(null);
      return;
    }
    if (backupsLoadedForUid === fbUser.uid) return;
    void loadBackupsList(fbUser.uid);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [backupsLoadedForUid, fbUser?.emailVerified, fbUser?.uid]);

  const handleCloudSignIn = async () => {
    setCloudBusy(true);
    setCloudStatus(null);
    try {
      const user = await signInWithGoogleDesk();
      setFbUser(user);
    } catch (err) {
      setCloudStatus({ kind: "err", text: formatCloudError(err) });
    } finally {
      setCloudBusy(false);
    }
  };

  const handleCloudSyncPush = async () => {
    if (!fbUser?.uid || !fbUser.emailVerified) {
      setCloudStatus({ kind: "err", text: t(msgs.cloudErr) });
      return;
    }
    setCloudBusy(true);
    setCloudStatus(null);
    try {
      const payload = buildLocalSyncPayload();
      const ok = await saveUserDeskWorkspace(fbUser, payload);
      if (ok) {
        const created = await createUserDeskBackup(fbUser, payload, "manual");
        if (created) {
          saveCloudBackupMeta(userKey, {
            lastHash: buildBackupHash(payload),
            lastBackupAtMs: Date.now(),
          });
          setBackups((prev) => [created, ...prev.filter((b) => b.id !== created.id)].slice(0, MAX_CLOUD_BACKUPS));
        }
        setCloudStatus({ kind: "ok", text: t(msgs.cloudSyncOk) });
      } else {
        setCloudStatus({ kind: "err", text: t(msgs.cloudErr) });
      }
    } catch (err) {
      setCloudStatus({ kind: "err", text: formatCloudError(err) });
    } finally {
      setCloudBusy(false);
    }
  };

  const handleCreateBackupOnly = async () => {
    if (!fbUser?.uid || !fbUser.emailVerified) {
      setCloudStatus({ kind: "err", text: t(msgs.cloudErr) });
      return;
    }
    setCloudBusy(true);
    setCloudStatus(null);
    try {
      const payload = buildLocalSyncPayload();
      const created = await createUserDeskBackup(fbUser, payload, "manual");
      if (created) {
        saveCloudBackupMeta(userKey, {
          lastHash: buildBackupHash(payload),
          lastBackupAtMs: Date.now(),
        });
        setBackups((prev) => [created, ...prev.filter((b) => b.id !== created.id)].slice(0, MAX_CLOUD_BACKUPS));
        setCloudStatus({
          kind: "ok",
          text: t(msgs.backupCreatedOk, { n: created.presetCount }),
        });
      }
    } catch (err) {
      setCloudStatus({ kind: "err", text: formatCloudError(err) });
    } finally {
      setCloudBusy(false);
    }
  };

  const handleRestoreFromBackup = async (record: DeskWorkspaceBackupRecord, mode: "full" | "presets") => {
    if (!fbUser?.uid || !fbUser.emailVerified) {
      setCloudStatus({ kind: "err", text: t(msgs.cloudErr) });
      return;
    }
    setCloudBusy(true);
    setCloudStatus(null);
    try {
      const restored = restoreDeskBackupToLocal(userKey, record.payload, mode);
      const nextPayload: SyncedDeskWorkspacePayload =
        mode === "full"
          ? restored
          : { ...buildLocalSyncPayload(), taskChatPresets: restored.taskChatPresets };
      if (mode === "full") {
        onChangeUserPrefs?.(() => restored.userPrefs);
        onChangeDeskState((prev) => ({
          ...prev,
          pinnedBotIds: restored.pinnedBotIds ?? prev.pinnedBotIds,
          pinnedRepos: restored.pinnedRepos ?? prev.pinnedRepos,
          scope: restored.deskScope ?? prev.scope,
        }));
      }
      await saveUserDeskWorkspace(fbUser, nextPayload);
      setCloudStatus({
        kind: "ok",
        text: t(mode === "full" ? msgs.backupRestoredFullOk : msgs.backupRestoredPresetsOk, {
          n: restored.taskChatPresets.length,
        }),
      });
      onBackupRestored?.();
    } catch (err) {
      setCloudStatus({ kind: "err", text: formatCloudError(err) });
    } finally {
      setCloudBusy(false);
    }
  };

  const handleDeleteBackup = async (backupId: string) => {
    if (!fbUser?.uid || !fbUser.emailVerified) return;
    setCloudBusy(true);
    setCloudStatus(null);
    try {
      const ok = await deleteUserDeskBackup(fbUser, backupId);
      if (ok) {
        setBackups((prev) => prev.filter((b) => b.id !== backupId));
        setCloudStatus({ kind: "ok", text: t(msgs.backupDeletedOk) });
      }
    } catch (err) {
      setCloudStatus({ kind: "err", text: formatCloudError(err) });
    } finally {
      setCloudBusy(false);
    }
  };

  const handleCloudSyncPull = async () => {
    if (!fbUser?.uid || !fbUser.emailVerified) {
      setCloudStatus({ kind: "err", text: t(msgs.cloudErr) });
      return;
    }
    setCloudBusy(true);
    setCloudStatus(null);
    try {
      const snap = await getDoc(doc(db, "users", fbUser.uid, "deskState", "workspace"));
      if (!snap.exists()) {
        setCloudStatus({ kind: "err", text: t(msgs.cloudEmptyDoc) });
        return;
      }
      const { payload, meta } = parseRemoteDeskWorkspace(snap.data());

      saveHomeDesktopConfig(userKey, payload.homeConfig);
      saveCustomWidgetDefs(userKey, payload.customWidgets);
      saveTaskChatPanels(userKey, payload.panels);
      if (meta.hasTaskChatPresets) {
        saveTaskChatPresets(userKey, payload.taskChatPresets);
      }
      if (meta.hasUserPrefs) {
        saveUserPreferences(userKey, payload.userPrefs);
        onChangeUserPrefs?.(() => payload.userPrefs);
      }
      if (meta.hasTodos) {
        saveDeskTodos(userKey, payload.todos);
      }
      if (meta.hasNotes) {
        saveDeskNotes(userKey, payload.notes);
      }
      if (meta.hasQuickPrompts) {
        saveQuickPrompts(userKey, payload.quickPrompts);
      }
      if (meta.hasCommandSnippets && payload.commandSnippets) {
        saveCommandSnippets(userKey, payload.commandSnippets);
      }
      if (meta.hasStandupNotes && payload.standupNotes) {
        saveStandupNotes(userKey, payload.standupNotes);
      }
      if (meta.hasBotDomainOverrides) {
        saveBotDomainOverrides(payload.botDomainOverrides ?? {});
      }

      if (meta.hasPinnedBotIds || meta.hasPinnedRepos || meta.hasDeskScope) {
        onChangeDeskState((prev) => ({
          ...prev,
          pinnedBotIds: meta.hasPinnedBotIds ? (payload.pinnedBotIds ?? []) : prev.pinnedBotIds,
          pinnedRepos: meta.hasPinnedRepos ? (payload.pinnedRepos ?? []) : prev.pinnedRepos,
          scope: meta.hasDeskScope ? (payload.deskScope ?? prev.scope) : prev.scope,
        }));
      }

      setCloudStatus({ kind: "ok", text: t(msgs.cloudPullOk) });
      onBackupRestored?.();
    } catch (err) {
      setCloudStatus({ kind: "err", text: formatCloudError(err) });
    } finally {
      setCloudBusy(false);
    }
  };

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
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Ctrl+K</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutEsc)}</dt>
            <dd>
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Esc</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutSwitch)}</dt>
            <dd>
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Alt+B</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutClose)}</dt>
            <dd>
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Alt+W</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutGrid)}</dt>
            <dd>
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Alt+1..6</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutPresets)}</dt>
            <dd>
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Alt+P</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutFocus)}</dt>
            <dd>
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Alt+Z</kbd>
            </dd>
          </div>
          <div className="flex items-center justify-between py-2">
            <dt className="bbgo-muted">{t(msgs.shortcutMinimize)}</dt>
            <dd>
              <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[11px] bbgo-text">Alt+M</kbd>
            </dd>
          </div>
        </dl>
      </section>

      {/* Cloud Firestore Workspace Sync */}
      <section className="bbgo-card p-5" data-testid="settings-desk-cloud-section">
        <div className="bbgo-card-head">
          <h3 className="bbgo-text">{t(msgs.cloudTitle)}</h3>
          <span
            className={`bbgo-chip text-xs ${
              fbUser ? "is-active text-emerald-300" : "bbgo-chip-mock"
            }`}
          >
            {t(fbUser ? msgs.cloudSyncedBadge : msgs.cloudOfflineBadge)}
          </span>
        </div>
        <p className="mt-1 text-xs bbgo-muted">{t(msgs.cloudDesc)}</p>

        <div className="mt-3 flex flex-col gap-2 rounded-lg border border-white/10 bg-white/5 p-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="bbgo-muted">{t(msgs.cloudAccount)}</span>
            <span className="font-mono text-slate-200">{fbUser?.email || userKey || "Local"}</span>
          </div>
          <div className="flex items-center justify-between">
            <span className="bbgo-muted">{t(msgs.cloudStatus)}</span>
            <span className={fbUser?.emailVerified ? "text-emerald-400" : "text-amber-400"}>
              {t(fbUser?.emailVerified ? msgs.cloudStatusOnline : msgs.cloudStatusOffline)}
            </span>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          {!fbUser?.emailVerified && (
            <button
              type="button"
              disabled={cloudBusy}
              onClick={() => void handleCloudSignIn()}
              className="bbgo-chip is-accent cursor-pointer disabled:opacity-50"
              data-testid="settings-desk-cloud-signin-btn"
            >
              {cloudBusy ? "…" : t(msgs.cloudSignInBtn)}
            </button>
          )}
          <button
            type="button"
            disabled={!fbUser?.emailVerified || cloudBusy}
            onClick={() => void handleCloudSyncPush()}
            className="bbgo-chip is-accent cursor-pointer disabled:opacity-50"
            data-testid="settings-desk-cloud-push-btn"
          >
            {cloudBusy ? "…" : t(msgs.cloudSyncNowBtn)}
          </button>
          <button
            type="button"
            disabled={!fbUser?.emailVerified || cloudBusy}
            onClick={() => void handleCloudSyncPull()}
            className="bbgo-chip cursor-pointer disabled:opacity-50"
            data-testid="settings-desk-cloud-pull-btn"
          >
            {cloudBusy ? "…" : t(msgs.cloudPullBtn)}
          </button>
        </div>

        {cloudStatus && (
          <p
            role={cloudStatus.kind === "err" ? "alert" : "status"}
            className={`mt-2.5 text-xs ${cloudStatus.kind === "err" ? "text-rose-300" : "text-emerald-300"}`}
            data-testid="settings-desk-cloud-status"
          >
            {cloudStatus.text}
          </p>
        )}

        {/* Automated Cloud Restore Points */}
        {fbUser?.emailVerified && (
          <div
            className="mt-4 border-t border-white/10 pt-4"
            data-testid="settings-desk-cloud-backups"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h4 className="text-xs font-semibold bbgo-text">
                  {t(msgs.backupHistTitle, { max: MAX_CLOUD_BACKUPS })}
                </h4>
                <p className="mt-0.5 text-[11px] bbgo-muted">{t(msgs.backupHistDesc)}</p>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={cloudBusy}
                  onClick={() => void handleCreateBackupOnly()}
                  className="bbgo-chip cursor-pointer text-[11px] disabled:opacity-50"
                  data-testid="settings-desk-cloud-backup-now-btn"
                >
                  {t(msgs.backupHistCreateBtn)}
                </button>
                <button
                  type="button"
                  disabled={backupsLoading || cloudBusy}
                  onClick={() => void loadBackupsList(fbUser.uid)}
                  className="bbgo-chip cursor-pointer text-[11px] disabled:opacity-50"
                  data-testid="settings-desk-cloud-backup-refresh-btn"
                >
                  {t(msgs.backupHistRefreshBtn)}
                </button>
              </div>
            </div>

            {backupsLoading ? (
              <p className="mt-3 text-xs bbgo-muted">{t(msgs.backupHistLoading)}</p>
            ) : backups.length === 0 ? (
              <p
                className="mt-3 text-xs bbgo-muted"
                data-testid="settings-desk-cloud-backups-empty"
              >
                {t(msgs.backupHistEmpty)}
              </p>
            ) : (
              <div className="mt-3 space-y-2">
                {backups.map((rec) => {
                  const reasonMsg =
                    rec.reason === "preset"
                      ? msgs.backupReasonPreset
                      : rec.reason === "manual"
                        ? msgs.backupReasonManual
                        : msgs.backupReasonAuto;
                  const timeLabel = new Date(rec.createdAtMs).toLocaleString();
                  return (
                    <div
                      key={rec.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/10 bg-white/[0.03] px-3 py-2 text-xs"
                      data-testid={`settings-desk-cloud-backup-row-${rec.id}`}
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-[11px] text-slate-200">{timeLabel}</span>
                          <span className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-medium text-sky-200">
                            {t(reasonMsg)}
                          </span>
                        </div>
                        <div className="mt-0.5 font-mono text-[11px] tabular-nums bbgo-muted">
                          {t(msgs.backupHistMeta, {
                            presets: rec.presetCount,
                            widgets: rec.widgetCount,
                            panels: rec.panelCount,
                            todos: rec.todoCount,
                          })}
                        </div>
                      </div>
                      <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          disabled={cloudBusy}
                          onClick={() => void handleRestoreFromBackup(rec, "full")}
                          className="bbgo-chip is-accent cursor-pointer text-[11px] disabled:opacity-50"
                          data-testid={`settings-desk-cloud-restore-full-${rec.id}`}
                        >
                          {t(msgs.backupRestoreFullBtn)}
                        </button>
                        <button
                          type="button"
                          disabled={cloudBusy || rec.presetCount === 0}
                          onClick={() => void handleRestoreFromBackup(rec, "presets")}
                          className="bbgo-chip cursor-pointer text-[11px] disabled:opacity-50"
                          data-testid={`settings-desk-cloud-restore-presets-${rec.id}`}
                        >
                          {t(msgs.backupRestorePresetsBtn)}
                        </button>
                        <button
                          type="button"
                          disabled={cloudBusy}
                          onClick={() => void handleDeleteBackup(rec.id)}
                          className="rounded border border-white/10 bg-white/[0.04] px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-500/20 disabled:opacity-50"
                          data-testid={`settings-desk-cloud-delete-${rec.id}`}
                        >
                          {t(msgs.backupDeleteBtn)}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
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
