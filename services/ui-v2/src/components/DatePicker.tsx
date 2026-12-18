/**
 * DatePicker design-system cho Portal (spec run-form-options-datepicker R-4). Ô text hiển thị
 * `dd/MM/yyyy`, giá trị ra/vào là ISO `yyyy-MM-dd` (hoặc ""). Nút lịch mở popover
 * `role="dialog"` với lưới tháng `role="grid"` (tuần bắt đầu Thứ 2), điều hướng bàn phím
 * theo APG date-picker, focus trap, Esc/click ngoài đóng. Logic ngày thuần ở
 * `datePickerModel.ts`; component chỉ giữ state UI. Mọi màu qua token (rules §3.7).
 */
import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { Calendar } from "lucide-react";
import { cn } from "@/lib/format";
import { TextInput } from "./TextInput";
import { DatePickerHeader } from "./DatePickerHeader";
import {
  WEEKDAY_SHORT, addMonths, clampIso, dayAriaLabel, formatDisplay, initialFocus, isOutOfRange,
  maskDisplayWithCaret, monthGrid, navigateKey, parseDisplay, todayIso,
} from "./datePickerModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  open: { id: "shell.date-picker.open", defaultMessage: "Mở lịch", description: "aria-label nút mở lịch chọn ngày" },
  dialog: { id: "shell.date-picker.dialog", defaultMessage: "Chọn ngày", description: "aria-label hộp thoại lịch" },
});

const FOCUSABLE = 'button:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

export interface DatePickerProps {
  id: string;
  /** ISO `yyyy-MM-dd` hoặc "". */
  value: string;
  onChange(next: string): void;
  onBlur?(): void;
  min?: string;
  max?: string;
  disabled?: boolean;
  required?: boolean;
  "aria-invalid"?: boolean;
  "aria-describedby"?: string;
}

export function DatePicker({
  id, value, onChange, onBlur, min, max, disabled, required,
  "aria-invalid": ariaInvalid, "aria-describedby": ariaDescribedBy,
}: DatePickerProps) {
  const [text, setText] = useState(() => formatDisplay(value));
  const [open, setOpen] = useState(false);
  const [focusIso, setFocusIso] = useState(() => initialFocus(value, todayIso(), min, max));
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const toggleRef = useRef<HTMLButtonElement | null>(null);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  // Chỉ kéo focus vào ô ngày khi mở lịch / điều hướng phím — bấm tháng trước/sau giữ focus
  // trên nút (APG), nên không focus ô theo mọi lần đổi focusIso.
  const focusCellRef = useRef(false);
  // Vị trí con trỏ cần đặt lại sau khi React ghi giá trị đã mặt nạ vào ô text (handleText).
  const pendingCaretRef = useRef<{ el: HTMLInputElement; pos: number } | null>(null);
  const headingId = useId();

  useLayoutEffect(() => {
    const p = pendingCaretRef.current;
    if (!p) return;
    pendingCaretRef.current = null;
    if (document.activeElement === p.el) p.el.setSelectionRange(p.pos, p.pos);
  });

  // Đồng bộ ô text khi `value` đổi từ ngoài (adjust-state-during-render, bám
  // SessionDialogs). Không ghi đè khi text đang gõ đã khớp value (vd "1/2/2026").
  const [prevValue, setPrevValue] = useState(value);
  if (value !== prevValue) {
    setPrevValue(value);
    if ((parseDisplay(text) ?? "") !== value) setText(formatDisplay(value));
  }

  const close = (focusTarget: "toggle" | "input" | "none") => {
    setOpen(false);
    if (focusTarget === "toggle") toggleRef.current?.focus();
    // TextInput không nhận ref (ui.tsx chỉ re-export) ⇒ tìm ô text trong wrapper.
    else if (focusTarget === "input") wrapRef.current?.querySelector("input")?.focus();
  };

  const openCalendar = () => {
    setFocusIso(initialFocus(value, todayIso(), min, max));
    focusCellRef.current = true;
    setOpen(true);
  };

  useEffect(() => {
    if (!open || !focusCellRef.current) return;
    focusCellRef.current = false;
    dialogRef.current?.querySelector<HTMLElement>(`[data-iso="${focusIso}"]`)?.focus();
  }, [open, focusIso]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const handleText = (el: HTMLInputElement) => {
    const next = el.value;
    if (next.trim() === "") {
      pendingCaretRef.current = null;
      setText(next);
      if (value !== "") onChange("");
      return;
    }
    // Mặt nạ dd/mm/yyyy: gõ "18122026" ⇒ "18/12/2026"; ký tự lạ bị bỏ (rỗng ⇒ giữ giá trị cũ).
    // Con trỏ tính theo phần đứng trước nó trong chuỗi vừa gõ, rồi đặt lại SAU khi React ghi giá
    // trị đã mặt nạ (ghi value lập trình đẩy con trỏ về cuối ⇒ gõ/sửa giữa chuỗi bị lệch chữ số).
    const { text: masked, caret } = maskDisplayWithCaret(next, el.selectionStart ?? next.length);
    pendingCaretRef.current = masked !== text && masked !== next ? { el, pos: caret } : null;
    setText(masked);
    const iso = parseDisplay(masked);
    // Ngày không có thật hoặc ngoài min/max ⇒ không phát; blur trả về giá trị cũ.
    if (iso && !isOutOfRange(iso, min, max) && iso !== value) onChange(iso);
  };

  const select = (iso: string) => {
    if (isOutOfRange(iso, min, max)) return;
    setText(formatDisplay(iso));
    if (iso !== value) onChange(iso);
    close("input");
  };

  const onDialogKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close("toggle");
      return;
    }
    if (e.key !== "Tab") return;
    const items = Array.from(dialogRef.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    if (items.length === 0) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  const onGridKey = (e: KeyboardEvent<HTMLTableElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      select(focusIso);
      return;
    }
    const next = navigateKey(e.key, focusIso, min, max);
    if (next === null) return;
    e.preventDefault();
    focusCellRef.current = true;
    setFocusIso(next);
  };

  const shiftMonth = (n: number) => setFocusIso((cur) => clampIso(addMonths(cur, n), min, max));

  const today = todayIso();

  return (
    <div ref={wrapRef} className="relative">
      <div className="relative">
        <TextInput
          id={id}
          type="text"
          autoComplete="off"
          placeholder="dd/mm/yyyy"
          value={text}
          disabled={disabled}
          required={required}
          aria-invalid={ariaInvalid}
          aria-describedby={ariaDescribedBy}
          onChange={(e) => handleText(e.target)}
          onBlur={() => {
            setText(formatDisplay(value));
            onBlur?.();
          }}
          className="w-full pr-10"
        />
        <button
          ref={toggleRef}
          type="button"
          aria-label={t(MSG.open)}
          aria-haspopup="dialog"
          aria-expanded={open}
          disabled={disabled}
          onClick={() => (open ? close("none") : openCalendar())}
          className="absolute inset-y-0 right-1 my-auto grid h-8 w-8 place-items-center rounded-lg text-muted transition hover:text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50 disabled:pointer-events-none"
        >
          <Calendar className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      {open && (
        <div
          ref={dialogRef}
          role="dialog"
          aria-modal="true"
          aria-label={t(MSG.dialog)}
          onKeyDown={onDialogKey}
          className="absolute left-0 top-full z-30 mt-2 w-72 rounded-2xl border border-line bg-card p-3 shadow-[var(--shadow-card)]"
        >
          <DatePickerHeader
            headingId={headingId}
            focusIso={focusIso}
            today={today}
            min={min}
            max={max}
            onShift={shiftMonth}
            onJump={setFocusIso}
          />
          <table role="grid" aria-labelledby={headingId} onKeyDown={onGridKey} className="w-full border-collapse">
            <thead>
              <tr>
                {WEEKDAY_SHORT.map((d) => (
                  <th key={d.id} scope="col" className="pb-1 text-center text-xs font-medium text-muted">
                    {t(d)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {monthGrid(focusIso).map((week) => (
                <tr key={week[0].iso}>
                  {week.map((cell) => {
                    const selected = cell.iso === value;
                    const outOfRange = isOutOfRange(cell.iso, min, max);
                    return (
                      <td
                        key={cell.iso}
                        role="gridcell"
                        data-iso={cell.iso}
                        tabIndex={cell.iso === focusIso ? 0 : -1}
                        aria-selected={selected}
                        aria-disabled={outOfRange || undefined}
                        aria-current={cell.iso === today ? "date" : undefined}
                        aria-label={dayAriaLabel(cell.iso)}
                        onClick={() => select(cell.iso)}
                        className={cn(
                          "h-9 w-9 cursor-pointer rounded-lg text-center text-sm transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                          cell.inMonth ? "text-ink" : "text-muted",
                          !selected && !outOfRange && "hover:bg-card-2",
                          cell.iso === today && !selected && "font-semibold text-accent",
                          selected && "bg-accent font-semibold text-accent-ink",
                          outOfRange && "cursor-not-allowed opacity-40",
                        )}
                      >
                        {cell.day}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
