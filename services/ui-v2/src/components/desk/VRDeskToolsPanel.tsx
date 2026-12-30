/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState, type FormEvent } from "react";
import { formatCountdown, type DeskTodoItem } from "./vrDeskTools";
import type { FocusSoundId } from "./vrFocusAudio";

interface VRDeskToolsPanelProps {
  timerSeconds: number;
  timerRunning: boolean;
  timerDurationMin: number;
  onSelectDuration: (minutes: number) => void;
  onToggleTimer: () => void;
  onResetTimer: () => void;
  focusSound: FocusSoundId;
  focusVolume: number;
  chimeEnabled: boolean;
  onChangeFocusSound: (sound: FocusSoundId) => void;
  onChangeFocusVolume: (volume: number) => void;
  onToggleChime: () => void;
  onTestChime: () => void;
  breakIntervalMin: number;
  breakRemainingMin: number;
  onChangeBreakInterval: (min: number) => void;
  onStartBreakNow: () => void;
  onOpenPromptLibrary: () => void;
  onOpenBriefing: () => void;
  todos: DeskTodoItem[];
  onAddTodo: (text: string) => void;
  onToggleTodo: (id: string) => void;
  onDeleteTodo: (id: string) => void;
  onClearDoneTodos: () => void;
  notes: string;
  onChangeNotes: (text: string) => void;
}

const TIMER_PRESETS = [25, 50, 15, 5];
const SOUND_OPTIONS: Array<{ id: FocusSoundId; label: string }> = [
  { id: "off", label: "Tắt" },
  { id: "rain", label: "Mưa" },
  { id: "brown", label: "Êm sâu" },
  { id: "breeze", label: "Gió nhẹ" },
];

const SHORTCUTS = [
  { keys: "Ctrl + K / /", desc: "Tìm nhanh bot, task, ticket & lệnh" },
  { keys: "Alt + 1 / 2 / 3", desc: "Mở hoặc thu gọn cửa sổ trái / giữa / phải" },
  { keys: "M", desc: "Bật / tắt chế độ im lặng tập trung" },
  { keys: "L", desc: "Bật / tắt bố cục kéo thả tự do" },
  { keys: "F", desc: "Phóng to hoặc thu nhỏ màn hình chính" },
  { keys: "H", desc: "Ẩn / hiện thanh điều khiển dưới" },
  { keys: "Esc", desc: "Đóng hộp thoại hoặc thoát phóng to" },
];

export function VRDeskToolsPanel({
  timerSeconds,
  timerRunning,
  timerDurationMin,
  onSelectDuration,
  onToggleTimer,
  onResetTimer,
  focusSound,
  focusVolume,
  chimeEnabled,
  onChangeFocusSound,
  onChangeFocusVolume,
  onToggleChime,
  onTestChime,
  breakIntervalMin,
  breakRemainingMin,
  onChangeBreakInterval,
  onStartBreakNow,
  onOpenPromptLibrary,
  onOpenBriefing,
  todos,
  onAddTodo,
  onToggleTodo,
  onDeleteTodo,
  onClearDoneTodos,
  notes,
  onChangeNotes,
}: VRDeskToolsPanelProps) {
  const [todoInput, setTodoInput] = useState("");
  const doneCount = todos.filter((x) => x.done).length;

  const handleSubmitTodo = (e: FormEvent) => {
    e.preventDefault();
    const clean = todoInput.trim();
    if (!clean) return;
    onAddTodo(clean);
    setTodoInput("");
  };

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto p-3 text-xs">
      {/* Quick Work Actions */}
      <div className="grid grid-cols-2 gap-1.5">
        <button
          type="button"
          onClick={onOpenPromptLibrary}
          className="rounded-xl border border-slate-200/12 bg-white/[0.04] px-2.5 py-2 text-[11px] font-medium text-slate-100 hover:border-sky-400/45 hover:bg-sky-500/14"
        >
          Thư viện lệnh mẫu
        </button>
        <button
          type="button"
          onClick={onOpenBriefing}
          className="rounded-xl border border-slate-200/12 bg-white/[0.04] px-2.5 py-2 text-[11px] font-medium text-slate-100 hover:border-sky-400/45 hover:bg-sky-500/14"
        >
          Tóm tắt ca trực
        </button>
      </div>

      {/* Focus Timer / Pomodoro + Break Reminder */}
      <div className="flex flex-col gap-2 rounded-xl border border-slate-200/10 bg-white/[0.035] p-2.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold text-slate-200">Hẹn giờ tập trung</span>
          <span className="font-mono text-base font-semibold tabular-nums text-sky-200" data-testid="vr-timer-display">
            {formatCountdown(timerSeconds)}
          </span>
        </div>
        <div className="grid grid-cols-4 gap-1">
          {TIMER_PRESETS.map((min) => (
            <button
              key={min}
              type="button"
              onClick={() => onSelectDuration(min)}
              className={`rounded-md border py-1 text-[10.5px] font-medium ${
                timerDurationMin === min
                  ? "border-sky-400/50 bg-sky-500/20 text-white"
                  : "border-slate-200/10 bg-white/[0.025] text-slate-300 hover:bg-white/10"
              }`}
            >
              {`${min}p`}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onToggleTimer}
            className="flex-1 rounded-md border border-sky-400/45 bg-sky-500/20 py-1 text-[11px] font-medium text-white hover:bg-sky-500/30"
            data-testid="vr-timer-toggle"
          >
            {timerRunning ? "Tạm dừng" : "Bắt đầu"}
          </button>
          <button
            type="button"
            onClick={onResetTimer}
            className="rounded-md border border-slate-200/12 bg-white/5 px-2.5 py-1 text-[11px] text-slate-300 hover:bg-white/10"
          >
            Đặt lại
          </button>
        </div>
        <div className="flex items-center justify-between gap-2 border-t border-slate-200/8 pt-2 text-[10.5px] text-slate-300">
          <div className="flex items-center gap-1.5">
            <span>Nhắc nghỉ:</span>
            <select
              value={breakIntervalMin}
              onChange={(e) => onChangeBreakInterval(Number(e.target.value))}
              className="rounded border border-slate-200/12 bg-[#0f172a] px-1.5 py-0.5 text-[10.5px] text-slate-100 outline-none"
            >
              <option value={30}>30p</option>
              <option value={50}>50p</option>
              <option value={90}>90p</option>
            </select>
            <span className="font-mono text-slate-400 tabular-nums">{`còn ${breakRemainingMin}p`}</span>
          </div>
          <button
            type="button"
            onClick={onStartBreakNow}
            className="rounded border border-slate-200/12 bg-white/[0.04] px-2 py-0.5 text-[10.5px] text-slate-200 hover:bg-white/10"
          >
            Nghỉ 5p
          </button>
        </div>
      </div>

      {/* Focus Ambient Soundscape */}
      <div className="flex flex-col gap-2 rounded-xl border border-slate-200/10 bg-white/[0.035] p-2.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold text-slate-200">Âm thanh tập trung</span>
          <span className="text-[10px] text-slate-400">
            {focusSound === "off" ? "Đang tắt" : `${Math.round(focusVolume * 100)}%`}
          </span>
        </div>
        <div className="grid grid-cols-4 gap-1">
          {SOUND_OPTIONS.map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => onChangeFocusSound(opt.id)}
              className={`rounded-md border py-1 text-[10.5px] font-medium ${
                focusSound === opt.id
                  ? "border-sky-400/50 bg-sky-500/20 text-white"
                  : "border-slate-200/10 bg-white/[0.025] text-slate-300 hover:bg-white/10"
              }`}
              data-testid={`vr-sound-${opt.id}`}
            >
              {opt.label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={focusVolume}
            onChange={(e) => onChangeFocusVolume(Number(e.target.value))}
            aria-label="Âm lượng nền tập trung"
            className="min-w-0 flex-1 accent-sky-400"
          />
          <button
            type="button"
            aria-pressed={chimeEnabled}
            onClick={onToggleChime}
            className={`rounded border px-2 py-0.5 text-[10px] font-medium ${
              chimeEnabled
                ? "border-sky-400/45 bg-sky-500/15 text-sky-100"
                : "border-slate-200/10 text-slate-400"
            }`}
          >
            {chimeEnabled ? "Chuông bật" : "Chuông tắt"}
          </button>
          <button
            type="button"
            onClick={onTestChime}
            className="rounded border border-slate-200/12 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-white/10"
          >
            Thử
          </button>
        </div>
      </div>

      {/* Daily Checklist */}
      <div className="flex flex-col gap-2 rounded-xl border border-slate-200/10 bg-white/[0.035] p-2.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold text-slate-200">
            {`Việc hôm nay (${doneCount}/${todos.length})`}
          </span>
          {doneCount > 0 && (
            <button
              type="button"
              onClick={onClearDoneTodos}
              className="text-[10.5px] text-slate-400 hover:text-slate-100"
            >
              Dọn mục xong
            </button>
          )}
        </div>
        <form onSubmit={handleSubmitTodo} className="flex items-center gap-1.5">
          <input
            value={todoInput}
            onChange={(e) => setTodoInput(e.target.value)}
            placeholder="Thêm việc cần làm…"
            className="min-w-0 flex-1 rounded-md border border-slate-200/12 bg-[#0f172a] px-2 py-1 text-[11px] text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
            data-testid="vr-todo-input"
          />
          <button
            type="submit"
            disabled={!todoInput.trim()}
            className="rounded-md border border-sky-400/40 bg-sky-500/18 px-2 py-1 text-[11px] font-medium text-white hover:bg-sky-500/28 disabled:opacity-45"
            data-testid="vr-todo-add"
          >
            Thêm
          </button>
        </form>
        {todos.length === 0 ? (
          <p className="py-1 text-center text-[10.5px] text-slate-500">Chưa có mục nào.</p>
        ) : (
          <ul className="flex max-h-36 flex-col gap-1 overflow-y-auto">
            {todos.map((item) => (
              <li
                key={item.id}
                className="flex items-center gap-2 rounded-md border border-white/6 bg-[#0c1324] px-2 py-1"
              >
                <input
                  type="checkbox"
                  checked={item.done}
                  onChange={() => onToggleTodo(item.id)}
                  className="h-3.5 w-3.5 shrink-0 accent-sky-400"
                />
                <span
                  className={`min-w-0 flex-1 truncate text-[11px] ${
                    item.done ? "text-slate-500 line-through" : "text-slate-100"
                  }`}
                >
                  {item.text}
                </span>
                <button
                  type="button"
                  onClick={() => onDeleteTodo(item.id)}
                  aria-label="Xóa mục"
                  className="rounded px-1 text-[11px] text-slate-500 hover:bg-white/10 hover:text-rose-300"
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Persistent Sticky Notes */}
      <div className="flex flex-col gap-1.5 rounded-xl border border-slate-200/10 bg-white/[0.035] p-2.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold text-slate-200">Ghi chú nhanh</span>
          <span className="text-[10px] text-slate-500">Tự động lưu theo tài khoản</span>
        </div>
        <textarea
          rows={4}
          value={notes}
          onChange={(e) => onChangeNotes(e.target.value)}
          placeholder="Ghi chú, link, ý tưởng trong ca làm việc…"
          className="resize-y rounded-md border border-slate-200/10 bg-[#0f172a] px-2.5 py-1.5 text-[11px] leading-relaxed text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
          data-testid="vr-notes-input"
        />
      </div>

      {/* Keyboard Shortcuts Reference */}
      <div className="flex flex-col gap-1.5 rounded-xl border border-slate-200/10 bg-white/[0.035] p-2.5">
        <span className="text-[11px] font-semibold text-slate-200">Phím tắt nhanh</span>
        <div className="flex flex-col gap-1">
          {SHORTCUTS.map((sc) => (
            <div key={sc.keys} className="flex items-center justify-between gap-2 text-[10.5px]">
              <span className="text-slate-400">{sc.desc}</span>
              <kbd className="shrink-0 rounded border border-slate-200/14 bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10px] text-slate-200">
                {sc.keys}
              </kbd>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
