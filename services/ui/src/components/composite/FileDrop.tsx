import { useCallback, useState, type DragEvent } from 'react';
import { useIntl } from 'react-intl';
import { Upload } from 'lucide-react';
import { cn } from '@/lib/utils';

interface Props {
  id?: string;
  accept?: string;
  multiple?: boolean;
  onFiles?: (files: File[]) => void;
  className?: string;
  "aria-invalid"?: React.AriaAttributes["aria-invalid"];
  "aria-describedby"?: string;
}

export function FileDrop({
  id,
  accept,
  multiple = false,
  onFiles,
  className,
  "aria-invalid": ariaInvalid,
  "aria-describedby": ariaDescribedBy,
}: Props) {
  const [dragging, setDragging] = useState(false);
  const intl = useIntl();

  const handleDrop = useCallback((e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const files = Array.from(e.dataTransfer.files);
    onFiles?.(multiple ? files : files.slice(0, 1));
  }, [onFiles, multiple]);

  const handleChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    onFiles?.(files);
  }, [onFiles]);

  return (
    <label
      htmlFor={id}
      className={cn(
        "flex flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-8 cursor-pointer transition-colors",
        dragging ? "border-accent bg-accent-soft" : "border-line hover:border-accent/50",
        className,
      )}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
    >
      <Upload className="h-8 w-8 text-muted-foreground" strokeWidth={1.5} />
      <span className="text-sm text-muted-foreground">{intl.formatMessage({ id: 'filedrop.placeholder' })}</span>
      <input
        id={id}
        type="file"
        className="sr-only"
        accept={accept}
        multiple={multiple}
        aria-invalid={ariaInvalid}
        aria-describedby={ariaDescribedBy}
        onChange={handleChange}
      />
    </label>
  );
}
