import { useMemo } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface Props {
  draft: unknown;
  published: unknown;
  title?: string;
}

interface DiffLine {
  type: "added" | "removed" | "unchanged";
  content: string;
}

function computeDiff(a: string[], b: string[]): DiffLine[] {
  const lines: DiffLine[] = [];
  const maxLen = Math.max(a.length, b.length);
  for (let i = 0; i < maxLen; i++) {
    if (i >= a.length) {
      lines.push({ type: "added", content: b[i] });
    } else if (i >= b.length) {
      lines.push({ type: "removed", content: a[i] });
    } else if (a[i] !== b[i]) {
      lines.push({ type: "removed", content: a[i] });
      lines.push({ type: "added", content: b[i] });
    } else {
      lines.push({ type: "unchanged", content: a[i] });
    }
  }
  return lines;
}

const COLORS = { added: "bg-status-ok-bg text-status-ok", removed: "bg-status-err-bg text-status-err", unchanged: "" };
const PREFIXES = { added: "+", removed: "-", unchanged: " " };

export function DiffView({ draft, published, title = "So sánh thay đổi" }: Props) {
  const diff = useMemo(() => {
    const pubLines = JSON.stringify(published ?? {}, null, 2).split("\n");
    const draftLines = JSON.stringify(draft ?? {}, null, 2).split("\n");
    return computeDiff(pubLines, draftLines);
  }, [draft, published]);

  const hasChanges = diff.some((l) => l.type !== "unchanged");

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        {!hasChanges ? (
          <p className="text-sm text-muted-foreground">Không có thay đổi.</p>
        ) : (
          <pre className="max-h-96 overflow-auto rounded border p-3 text-xs font-mono" aria-label="Diff view">
            {diff.map((line, i) => (
              <div key={i} className={COLORS[line.type]}>
                <span className="select-none text-muted-foreground">{PREFIXES[line.type]} </span>
                {line.content}
              </div>
            ))}
          </pre>
        )}
      </CardContent>
    </Card>
  );
}
