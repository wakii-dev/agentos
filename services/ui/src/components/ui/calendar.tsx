import { DayPicker, type DayPickerProps } from "react-day-picker";
import { vi } from "react-day-picker/locale";
import "react-day-picker/style.css";
import { cn } from "@/lib/utils";

type CalendarProps = DayPickerProps;

function Calendar({ className, ...props }: CalendarProps) {
  return (
    <DayPicker
      locale={vi}
      weekStartsOn={1}
      className={cn("p-3", className)}
      {...props}
    />
  );
}

export { Calendar, type CalendarProps };
