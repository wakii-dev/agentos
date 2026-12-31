export interface DiffLine {
  kind: "context" | "add" | "del" | "hunk" | "meta";
  text: string;
  oldLineNo: number | null;
  newLineNo: number | null;
}

export interface SplitDiffRow {
  kind: "hunk" | "pair" | "meta";
  left?: { lineNo: number | null; text: string; kind: "context" | "del" | "empty" };
  right?: { lineNo: number | null; text: string; kind: "context" | "add" | "empty" };
  hunkText?: string;
}

export interface DiffHunk {
  header: string;
  lines: DiffLine[];
}

export interface DiffFileBlock {
  path: string;
  oldPath?: string;
  isBinary: boolean;
  insertions: number;
  deletions: number;
  hunks: DiffHunk[];
  lines: DiffLine[];
  splitRows: SplitDiffRow[];
}

const HUNK_RE = /^@@\s+-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@(.*)$/;

function extractPathFromDiffGit(line: string): { oldPath?: string; newPath: string } {
  // Format: diff --git a/foo b/bar
  const m = line.match(/^diff --git\s+(?:"?a\/(.+?)"?)\s+(?:"?b\/(.+?)"?)$/);
  if (m) {
    return { oldPath: m[1], newPath: m[2] };
  }
  return { newPath: line.replace(/^diff --git\s+/, "").trim() };
}

function buildSplitRows(lines: DiffLine[]): SplitDiffRow[] {
  const rows: SplitDiffRow[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (line.kind === "hunk") {
      rows.push({ kind: "hunk", hunkText: line.text });
      i += 1;
      continue;
    }
    if (line.kind === "meta") {
      rows.push({ kind: "meta", hunkText: line.text });
      i += 1;
      continue;
    }
    if (line.kind === "context") {
      rows.push({
        kind: "pair",
        left: { lineNo: line.oldLineNo, text: line.text, kind: "context" },
        right: { lineNo: line.newLineNo, text: line.text, kind: "context" },
      });
      i += 1;
      continue;
    }

    // Group contiguous deletions followed by contiguous additions side-by-side
    const dels: DiffLine[] = [];
    while (i < lines.length && lines[i].kind === "del") {
      dels.push(lines[i]);
      i += 1;
    }
    const adds: DiffLine[] = [];
    while (i < lines.length && lines[i].kind === "add") {
      adds.push(lines[i]);
      i += 1;
    }

    const maxLen = Math.max(dels.length, adds.length);
    for (let k = 0; k < maxLen; k += 1) {
      const d = dels[k];
      const a = adds[k];
      rows.push({
        kind: "pair",
        left: d
          ? { lineNo: d.oldLineNo, text: d.text, kind: "del" }
          : { lineNo: null, text: "", kind: "empty" },
        right: a
          ? { lineNo: a.newLineNo, text: a.text, kind: "add" }
          : { lineNo: null, text: "", kind: "empty" },
      });
    }
  }

  return rows;
}

export function parseUnifiedDiff(patch: string): DiffFileBlock[] {
  if (!patch || !patch.trim()) return [];

  const rawLines = patch.split(/\r?\n/);
  const blocks: DiffFileBlock[] = [];
  let current: DiffFileBlock | null = null;
  let currentHunk: DiffHunk | null = null;
  let oldLine = 0;
  let newLine = 0;

  const ensureBlock = (fallbackPath = "changes"): DiffFileBlock => {
    if (!current) {
      current = {
        path: fallbackPath,
        isBinary: false,
        insertions: 0,
        deletions: 0,
        hunks: [],
        lines: [],
        splitRows: [],
      };
      blocks.push(current);
    }
    return current;
  };

  for (const raw of rawLines) {
    if (raw.startsWith("diff --git ")) {
      const { oldPath, newPath } = extractPathFromDiffGit(raw);
      current = {
        path: newPath,
        oldPath: oldPath && oldPath !== newPath ? oldPath : undefined,
        isBinary: false,
        insertions: 0,
        deletions: 0,
        hunks: [],
        lines: [],
        splitRows: [],
      };
      currentHunk = null;
      blocks.push(current);
      continue;
    }

    const block = ensureBlock();

    if (raw.startsWith("Binary files ") || raw.startsWith("GIT binary patch")) {
      block.isBinary = true;
      block.lines.push({ kind: "meta", text: raw, oldLineNo: null, newLineNo: null });
      continue;
    }

    if (
      raw.startsWith("index ") ||
      raw.startsWith("new file mode ") ||
      raw.startsWith("deleted file mode ") ||
      raw.startsWith("similarity index ") ||
      raw.startsWith("rename from ") ||
      raw.startsWith("rename to ") ||
      raw.startsWith("old mode ") ||
      raw.startsWith("new mode ") ||
      raw.startsWith("--- ") ||
      raw.startsWith("+++ ")
    ) {
      if (raw.startsWith("+++ b/")) {
        block.path = raw.slice(6).trim();
      }
      continue;
    }

    const hunkMatch = raw.match(HUNK_RE);
    if (hunkMatch) {
      oldLine = Number.parseInt(hunkMatch[1], 10);
      newLine = Number.parseInt(hunkMatch[2], 10);
      currentHunk = { header: raw, lines: [] };
      block.hunks.push(currentHunk);
      block.lines.push({ kind: "hunk", text: raw, oldLineNo: null, newLineNo: null });
      continue;
    }

    if (raw.startsWith("\\ No newline at end of file")) {
      const metaLine: DiffLine = { kind: "meta", text: raw, oldLineNo: null, newLineNo: null };
      block.lines.push(metaLine);
      if (currentHunk) currentHunk.lines.push(metaLine);
      continue;
    }

    if (raw.startsWith("+")) {
      const addLine: DiffLine = {
        kind: "add",
        text: raw.slice(1),
        oldLineNo: null,
        newLineNo: newLine,
      };
      newLine += 1;
      block.insertions += 1;
      block.lines.push(addLine);
      if (currentHunk) currentHunk.lines.push(addLine);
    } else if (raw.startsWith("-")) {
      const delLine: DiffLine = {
        kind: "del",
        text: raw.slice(1),
        oldLineNo: oldLine,
        newLineNo: null,
      };
      oldLine += 1;
      block.deletions += 1;
      block.lines.push(delLine);
      if (currentHunk) currentHunk.lines.push(delLine);
    } else if (raw.startsWith(" ") || (currentHunk && raw === "")) {
      const ctxLine: DiffLine = {
        kind: "context",
        text: raw.startsWith(" ") ? raw.slice(1) : raw,
        oldLineNo: oldLine,
        newLineNo: newLine,
      };
      oldLine += 1;
      newLine += 1;
      block.lines.push(ctxLine);
      if (currentHunk) currentHunk.lines.push(ctxLine);
    } else if (raw) {
      block.lines.push({ kind: "meta", text: raw, oldLineNo: null, newLineNo: null });
    }
  }

  for (const b of blocks) {
    b.splitRows = buildSplitRows(b.lines);
  }

  return blocks;
}

export function diffLineRatio(insertions: number, deletions: number): { addPct: number; delPct: number } {
  const total = insertions + deletions;
  if (total <= 0) return { addPct: 0, delPct: 0 };
  const addPct = Math.round((insertions / total) * 100);
  return { addPct, delPct: 100 - addPct };
}
