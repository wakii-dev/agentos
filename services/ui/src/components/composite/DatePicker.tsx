import { useState, useCallback } from "react";
import { parse, format, isValid } from "date-fns";
import { CalendarDays } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Calendar } from "@/components/ui/calendar";

interface Props {
  value?: string;
  onChange?: (value: string) => void;
  placeholder?: string;
  className?: string;
  id?: string;
  ariaLabel?: string;
  "aria-invalid"?: React.AriaAttributes["aria-invalid"];
  "aria-describedby"?: string;
}

const FMT = "dd/MM/yyyy";

function parseDate(v: string | undefined): Date | undefined {
  if (!v) return undefined;
  const d = parse(v, FMT, new Date());
  return isValid(d) ? d : undefined;
}

export function DatePicker({
  value,
  onChange,
  placeholder = "dd/MM/yyyy",
  className,
  id,
  ariaLabel,
  "aria-invalid": ariaInvalid,
  "aria-describedby": ariaDescribedBy,
}: Props) {
  const [raw, setRaw] = useState(value ?? "");
  const [open, setOpen] = useState(false);
  const selected = parseDate(value);

  const handleSelect = useCallback((date: Date | undefined) => {
    if (date) {
      const formatted = format(date, FMT);
      setRaw(formatted);
      onChange?.(formatted);
    }
    setOpen(false);
  }, [onChange]);

  const handleBlur = useCallback(() => {
    const d = parse(raw, FMT, new Date());
    if (isValid(d)) {
      onChange?.(format(d, FMT));
    } else if (raw === "") {
      onChange?.("");
    }
  }, [raw, onChange]);

  return (
    <div className={`relative flex items-center ${className ?? ""}`}>
      <Input
        id={id}
        type="text"
        inputMode="numeric"
        value={raw}
        onChange={(e) => setRaw(e.target.value)}
        onBlur={handleBlur}
        placeholder={placeholder}
        aria-label={ariaLabel ?? "Chọn ngày"}
        aria-invalid={ariaInvalid}
        aria-describedby={ariaDescribedBy}
        pattern="\d{2}/\d{2}/\d{4}"
        className="pr-10"
      />
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="absolute right-1 top-1/2 -translate-y-1/2 h-7 w-7"
            aria-label="Mở lịch"
          >
            <CalendarDays className="h-4 w-4" />
          </Button>
        </PopoverTrigger>
        <PopoverContent className="w-auto p-0" align="end">
          <Calendar
            mode="single"
            selected={selected}
            onSelect={handleSelect}
          />
        </PopoverContent>
      </Popover>
    </div>
  );
}
