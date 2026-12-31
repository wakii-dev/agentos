import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import type { PendingGate } from "@/lib/companyTypes";
import { diffLineRatio, parseUnifiedDiff, type DiffFileBlock } from "@/lib/gitDiff";
import { fetchGateDiffSummary, type GateDiffFile, type GateDiffSummary } from "@/lib/session";

const msgs = defineMessages({
  title: {
    id: "shell.gates.modal.title",
    defaultMessage: "Xác nhận duyệt Gate",
    description: "Title for gate approval confirmation modal",
  },
  baSummaryLabel: {
    id: "shell.gates.modal.ba-summary",
    defaultMessage: "Đề xuất đã chốt từ BA",
    description: "Label for BA decision suggestion box",
  },
  diffHeading: {
    id: "shell.gates.modal.diff-heading",
    defaultMessage: "Xem trước Git Diff chi tiết",
    description: "Heading for code diff preview section",
  },
  diffLoading: {
    id: "shell.gates.modal.diff-loading",
    defaultMessage: "Đang tải chi tiết thay đổi code…",
    description: "Loading text while fetching git diff summary",
  },
  diffUnavailable: {
    id: "shell.gates.modal.diff-unavail",
    defaultMessage: "Chưa lấy được diff code cho Gate này.",
    description: "Fallback message when git diff summary is unavailable",
  },
  diffClean: {
    id: "shell.gates.modal.diff-clean",
    defaultMessage: "Không có thay đổi code chưa commit trong repo này.",
    description: "Message when git working tree is clean",
  },
  diffFilesCount: {
    id: "shell.gates.modal.diff-files",
    defaultMessage: "{n} file thay đổi",
    description: "Changed file count label",
  },
  diffAllFiles: {
    id: "shell.gates.modal.diff-all-files",
    defaultMessage: "Tất cả file",
    description: "Sidebar option to view combined diff of all changed files",
  },
  diffFileSearchPh: {
    id: "shell.gates.modal.diff-search-ph",
    defaultMessage: "Lọc file hoặc tìm trong diff…",
    description: "Placeholder for filtering changed files and highlighting diff matches",
  },
  diffModeUnified: {
    id: "shell.gates.modal.diff-mode-unified",
    defaultMessage: "Unified",
    description: "Unified diff view mode button",
  },
  diffModeSplit: {
    id: "shell.gates.modal.diff-mode-split",
    defaultMessage: "Split",
    description: "Side-by-side split diff view mode button",
  },
  diffCopy: {
    id: "shell.gates.modal.diff-copy",
    defaultMessage: "Sao chép diff",
    description: "Copy diff button label",
  },
  diffCopied: {
    id: "shell.gates.modal.diff-copied",
    defaultMessage: "Đã sao chép",
    description: "Confirmation label after copying diff",
  },
  diffExpand: {
    id: "shell.gates.modal.diff-expand",
    defaultMessage: "Mở rộng",
    description: "Expand modal to full viewport",
  },
  diffCollapse: {
    id: "shell.gates.modal.diff-collapse",
    defaultMessage: "Thu gọn",
    description: "Restore modal to normal width",
  },
  diffShowPatch: {
    id: "shell.gates.modal.diff-show-patch",
    defaultMessage: "Hiện diff chi tiết",
    description: "Button to expand unified diff excerpt",
  },
  diffHidePatch: {
    id: "shell.gates.modal.diff-hide-patch",
    defaultMessage: "Ẩn diff chi tiết",
    description: "Button to collapse unified diff excerpt",
  },
  diffTruncated: {
    id: "shell.gates.modal.diff-truncated",
    defaultMessage: "Hiển thị trích đoạn đầu — chọn từng file ở cột trái hoặc mở repo để xem toàn bộ.",
    description: "Notice when diff excerpt is truncated",
  },
  diffNoPatch: {
    id: "shell.gates.modal.diff-no-patch",
    defaultMessage: "Chưa có nội dung diff văn bản cho lựa chọn này (file mới chưa theo dõi — bấm vào tên file để xem nội dung).",
    description: "Notice when files exist but unified diff is empty",
  },
  diffBinaryNotice: {
    id: "shell.gates.modal.diff-binary",
    defaultMessage: "File nhị phân (binary) — không hiển thị nội dung dạng văn bản.",
    description: "Notice displayed for binary file diffs",
  },
  diffNoMatchingFiles: {
    id: "shell.gates.modal.diff-no-match",
    defaultMessage: "Không có file khớp bộ lọc.",
    description: "Empty state when file search returns zero results",
  },
  diffNoHunks: {
    id: "shell.gates.modal.diff-file-loading",
    defaultMessage: "Đang tải diff của file…",
    description: "Loading text while fetching a single file diff",
  },
  diffColOld: {
    id: "shell.gates.modal.diff-col-old",
    defaultMessage: "Trước",
    description: "Header label for original code column in split diff",
  },
  diffColNew: {
    id: "shell.gates.modal.diff-col-new",
    defaultMessage: "Sau",
    description: "Header label for modified code column in split diff",
  },
  diffRenamedFrom: {
    id: "shell.gates.modal.diff-renamed",
    defaultMessage: "đổi tên từ {old}",
    description: "Subtitle showing previous filename for renamed files",
  },
  diffBinaryBadge: {
    id: "shell.gates.modal.diff-binary-badge",
    defaultMessage: "BIN",
    description: "Compact badge for binary files",
  },
  noteLabel: {
    id: "shell.gates.modal.note-label",
    defaultMessage: "Ghi chú xác nhận (tùy chọn)",
    description: "Label for approval note field",
  },
  notePh: {
    id: "shell.gates.modal.note-ph",
    defaultMessage: "Nhập lý do hoặc lưu ý kèm theo quyết định…",
    description: "Placeholder for approval note field",
  },
  shortcutHint: {
    id: "shell.gates.modal.shortcut-hint",
    defaultMessage: "Ctrl/Cmd + Enter để xác nhận · Esc để đóng",
    description: "Keyboard shortcut hint in footer",
  },
  cancel: {
    id: "shell.gates.modal.cancel",
    defaultMessage: "Hủy",
    description: "Cancel button in gate approval modal",
  },
  confirm: {
    id: "shell.gates.modal.confirm",
    defaultMessage: "Xác nhận ({resolution})",
    description: "Confirm resolution button in gate approval modal",
  },
  confirming: {
    id: "shell.gates.modal.confirming",
    defaultMessage: "Đang gửi…",
    description: "Busy label while resolving gate",
  },
  closeAria: {
    id: "shell.gates.modal.close-aria",
    defaultMessage: "Đóng hộp thoại duyệt Gate",
    description: "Aria label for closing gate approval modal",
  },
  refreshDiff: {
    id: "shell.gates.modal.diff-refresh",
    defaultMessage: "Làm mới diff",
    description: "Tooltip to reload diff summary",
  },
  diffQuoteHint: {
    id: "shell.gates.modal.diff-quote-hint",
    defaultMessage: "Bấm vào dòng code để trích dẫn vào ghi chú",
    description: "Hint explaining click-to-quote diff lines",
  },
  diffLineQuoteTitle: {
    id: "shell.gates.modal.diff-quote-line-title",
    defaultMessage: "Bấm để trích dẫn dòng này vào ghi chú",
    description: "Tooltip on clickable diff line",
  },
  diffQuotedBadge: {
    id: "shell.gates.modal.diff-quoted-badge",
    defaultMessage: "Đã chèn {ref}",
    description: "Transient feedback badge after quoting a diff line",
  },
});

export interface GateApproveModalProps {
  gate: PendingGate;
  resolution: string;
  initialNote?: string;
  baDecisionSummary?: string;
  repoPath?: string;
  onOpenTicket?: (ticketId: string) => void;
  onCancel: () => void;
  onConfirm: (gate: PendingGate, resolution: string, note?: string) => Promise<void>;
}

type DiffViewMode = "unified" | "split";

function statusBadgeClass(status: string): string {
  switch (status) {
    case "A":
    case "U":
      return "border-emerald-400/35 bg-emerald-500/15 text-emerald-200";
    case "D":
      return "border-rose-400/35 bg-rose-500/15 text-rose-200";
    default:
      return "border-amber-400/35 bg-amber-500/15 text-amber-200";
  }
}

function splitCellClass(kind: "context" | "add" | "del" | "empty"): string {
  if (kind === "add") return "bg-emerald-500/12 text-emerald-100";
  if (kind === "del") return "bg-rose-500/12 text-rose-100";
  if (kind === "empty") return "bg-white/[0.015] text-slate-600";
  return "text-slate-300";
}

function matchesQuery(text: string, query: string): boolean {
  if (!query) return false;
  return text.toLowerCase().includes(query.toLowerCase());
}

function FileStatBar({ insertions, deletions }: { insertions: number; deletions: number }) {
  const { addPct, delPct } = diffLineRatio(insertions, deletions);
  if (addPct === 0 && delPct === 0) return null;
  return (
    <div
      className="flex h-1.5 w-16 overflow-hidden rounded-full bg-white/[0.08]"
      aria-hidden="true"
    >
      {addPct > 0 && (
        <span className="h-full bg-emerald-400" style={{ width: `${addPct}%` }} />
      )}
      {delPct > 0 && (
        <span className="h-full bg-rose-400" style={{ width: `${delPct}%` }} />
      )}
    </div>
  );
}

function DiffBlockView({
  block,
  viewMode,
  highlightQuery,
  quotedKey,
  onQuoteLine,
}: {
  block: DiffFileBlock;
  viewMode: DiffViewMode;
  highlightQuery: string;
  quotedKey: string | null;
  onQuoteLine: (filePath: string, lineNo: number | null, codeText: string, key: string) => void;
}) {
  return (
    <div
      className="overflow-hidden border-b border-white/[0.07] last:border-b-0"
      data-testid={`gate-diff-block-${block.path}`}
    >
      <div className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.08] bg-[#0b1326]/95 px-3 py-1.5 backdrop-blur-sm">
        <div className="flex min-w-0 items-center gap-2">
          <span className="truncate font-mono text-[11px] font-semibold text-slate-100" title={block.path}>
            {block.path}
          </span>
          {block.oldPath && (
            <span className="truncate font-mono text-[10px] text-slate-400">
              {t(msgs.diffRenamedFrom, { old: block.oldPath })}
            </span>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2 font-mono text-[10px] tabular-nums">
          {block.isBinary ? (
            <span className="rounded border border-slate-500/40 bg-slate-500/15 px-1.5 py-0.5 text-slate-300">
              {t(msgs.diffBinaryBadge)}
            </span>
          ) : (
            <>
              <span className="text-emerald-300">{`+${block.insertions}`}</span>
              <span className="text-rose-300">{`-${block.deletions}`}</span>
            </>
          )}
        </div>
      </div>

      {block.isBinary ? (
        <div className="px-3 py-2.5 text-[11px] text-slate-400">
          {t(msgs.diffBinaryNotice)}
        </div>
      ) : viewMode === "split" ? (
        <div className="overflow-x-auto bg-[#050912]">
          <table className="w-full min-w-[640px] border-collapse font-mono text-[10.5px] leading-5">
            <thead className="border-b border-white/[0.06] bg-white/[0.02] text-[9.5px] uppercase tracking-wider text-slate-500">
              <tr>
                <th className="w-10 px-1.5 py-1 text-right font-normal">{"#"}</th>
                <th className="w-1/2 border-r border-white/[0.06] px-2 py-1 text-left font-medium">
                  {t(msgs.diffColOld)}
                </th>
                <th className="w-10 px-1.5 py-1 text-right font-normal">{"#"}</th>
                <th className="w-1/2 px-2 py-1 text-left font-medium">
                  {t(msgs.diffColNew)}
                </th>
              </tr>
            </thead>
            <tbody>
              {block.splitRows.map((row, idx) => {
                if (row.kind === "hunk") {
                  return (
                    <tr key={idx} className="bg-sky-500/10 text-sky-300">
                      <td colSpan={4} className="whitespace-pre px-3 py-0.5 text-[10px]">
                        {row.hunkText}
                      </td>
                    </tr>
                  );
                }
                if (row.kind === "meta") {
                  return (
                    <tr key={idx} className="bg-white/[0.02] text-slate-400">
                      <td colSpan={4} className="whitespace-pre px-3 py-0.5 text-[10px]">
                        {row.hunkText}
                      </td>
                    </tr>
                  );
                }
                const left = row.left ?? { lineNo: null, text: "", kind: "empty" as const };
                const right = row.right ?? { lineNo: null, text: "", kind: "empty" as const };
                const leftHit = matchesQuery(left.text, highlightQuery);
                const rightHit = matchesQuery(right.text, highlightQuery);
                const leftKey = `${block.path}:split:${idx}:L`;
                const rightKey = `${block.path}:split:${idx}:R`;
                const leftClickable = left.kind !== "empty";
                const rightClickable = right.kind !== "empty";
                return (
                  <tr key={idx}>
                    <td className={`select-none px-1.5 text-right text-[9.5px] tabular-nums opacity-60 ${splitCellClass(left.kind)}`}>
                      {left.lineNo ?? ""}
                    </td>
                    <td
                      onClick={() => {
                        if (!leftClickable) return;
                        if (typeof window !== "undefined" && window.getSelection()?.toString()) return;
                        onQuoteLine(block.path, left.lineNo, left.text, leftKey);
                      }}
                      title={leftClickable ? t(msgs.diffLineQuoteTitle) : undefined}
                      data-testid={leftClickable ? `gate-diff-quote-${block.path}-${idx}-left` : undefined}
                      className={`whitespace-pre border-r border-white/[0.06] px-2 ${splitCellClass(left.kind)} ${
                        leftClickable ? "cursor-pointer hover:bg-sky-500/15" : ""
                      } ${
                        quotedKey === leftKey
                          ? "bg-sky-500/22 ring-1 ring-inset ring-sky-400/70"
                          : leftHit
                            ? "ring-1 ring-inset ring-amber-400/60"
                            : ""
                      }`}
                    >
                      {left.text || " "}
                    </td>
                    <td className={`select-none px-1.5 text-right text-[9.5px] tabular-nums opacity-60 ${splitCellClass(right.kind)}`}>
                      {right.lineNo ?? ""}
                    </td>
                    <td
                      onClick={() => {
                        if (!rightClickable) return;
                        if (typeof window !== "undefined" && window.getSelection()?.toString()) return;
                        onQuoteLine(block.path, right.lineNo, right.text, rightKey);
                      }}
                      title={rightClickable ? t(msgs.diffLineQuoteTitle) : undefined}
                      data-testid={rightClickable ? `gate-diff-quote-${block.path}-${idx}-right` : undefined}
                      className={`whitespace-pre px-2 ${splitCellClass(right.kind)} ${
                        rightClickable ? "cursor-pointer hover:bg-sky-500/15" : ""
                      } ${
                        quotedKey === rightKey
                          ? "bg-sky-500/22 ring-1 ring-inset ring-sky-400/70"
                          : rightHit
                            ? "ring-1 ring-inset ring-amber-400/60"
                            : ""
                      }`}
                    >
                      {right.text || " "}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="overflow-x-auto bg-[#050912]">
          <table className="w-full border-collapse font-mono text-[10.5px] leading-5">
            <tbody>
              {block.lines.map((line, idx) => {
                if (line.kind === "hunk") {
                  return (
                    <tr key={idx} className="bg-sky-500/10 text-sky-300">
                      <td colSpan={3} className="whitespace-pre px-3 py-0.5 text-[10px]">
                        {line.text}
                      </td>
                    </tr>
                  );
                }
                if (line.kind === "meta") {
                  return (
                    <tr key={idx} className="bg-white/[0.02] text-slate-400">
                      <td colSpan={3} className="whitespace-pre px-3 py-0.5 text-[10px]">
                        {line.text}
                      </td>
                    </tr>
                  );
                }
                const isAdd = line.kind === "add";
                const isDel = line.kind === "del";
                const rowClass = isAdd
                  ? "bg-emerald-500/12 text-emerald-100"
                  : isDel
                    ? "bg-rose-500/12 text-rose-100"
                    : "text-slate-300";
                const marker = isAdd ? "+" : isDel ? "-" : " ";
                const isHit = matchesQuery(line.text, highlightQuery);
                const rowKey = `${block.path}:uni:${idx}`;
                const lineRefNo = line.newLineNo ?? line.oldLineNo ?? null;
                return (
                  <tr
                    key={idx}
                    onClick={() => {
                      if (typeof window !== "undefined" && window.getSelection()?.toString()) return;
                      onQuoteLine(block.path, lineRefNo, line.text, rowKey);
                    }}
                    title={t(msgs.diffLineQuoteTitle)}
                    data-testid={`gate-diff-quote-${block.path}-${idx}`}
                    className={`cursor-pointer transition-colors hover:bg-sky-500/15 ${rowClass} ${
                      quotedKey === rowKey
                        ? "bg-sky-500/22 ring-1 ring-inset ring-sky-400/70"
                        : isHit
                          ? "ring-1 ring-inset ring-amber-400/60"
                          : ""
                    }`}
                  >
                    <td className="w-9 select-none px-1.5 text-right text-[9.5px] tabular-nums opacity-55">
                      {line.oldLineNo ?? ""}
                    </td>
                    <td className="w-9 select-none border-r border-white/[0.06] px-1.5 text-right text-[9.5px] tabular-nums opacity-55">
                      {line.newLineNo ?? ""}
                    </td>
                    <td className="whitespace-pre px-2">
                      <span
                        className={`mr-1.5 inline-block w-2 select-none ${
                          isAdd ? "text-emerald-300" : isDel ? "text-rose-300" : "text-slate-600"
                        }`}
                      >
                        {marker}
                      </span>
                      {line.text || " "}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function GateApproveModal({
  gate,
  resolution,
  initialNote = "",
  baDecisionSummary,
  repoPath,
  onOpenTicket,
  onCancel,
  onConfirm,
}: GateApproveModalProps) {
  useLocale();
  const [note, setNote] = useState(initialNote);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [diffLoading, setDiffLoading] = useState(true);
  const [diffError, setDiffError] = useState("");
  const [diff, setDiff] = useState<GateDiffSummary | null>(null);
  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [fileDiffCache, setFileDiffCache] = useState<Record<string, GateDiffSummary>>({});
  const [fileLoading, setFileLoading] = useState(false);
  const [showPatch, setShowPatch] = useState(true);
  const [viewMode, setViewMode] = useState<DiffViewMode>("unified");
  const [expanded, setExpanded] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [copied, setCopied] = useState(false);
  const [reloadTick, setReloadTick] = useState(0);
  const [quotedKey, setQuotedKey] = useState<string | null>(null);
  const [quotedRef, setQuotedRef] = useState<string | null>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const noteInputRef = useRef<HTMLTextAreaElement>(null);
  const quoteTimerRef = useRef<number | null>(null);

  useEffect(() => {
    setNote(initialNote);
  }, [initialNote, gate.gateId, resolution]);

  useEffect(() => {
    return () => {
      if (quoteTimerRef.current !== null) {
        window.clearTimeout(quoteTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setDiffLoading(true);
    setDiffError("");
    setSelectedFile(null);
    setFileDiffCache({});
    if (typeof fetchGateDiffSummary !== "function") {
      setDiff(null);
      setDiffLoading(false);
      return () => {
        cancelled = true;
      };
    }
    void fetchGateDiffSummary(gate.gateId, repoPath ? { repoPath } : undefined)
      .then((res) => {
        if (cancelled) return;
        setDiff(res);
      })
      .catch((err) => {
        if (cancelled) return;
        setDiff(null);
        setDiffError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (!cancelled) setDiffLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [gate.gateId, repoPath, reloadTick]);

  const handleSelectFile = (filePath: string | null) => {
    setSelectedFile(filePath);
    if (!filePath) return;
    if (fileDiffCache[filePath]) return;
    if (typeof fetchGateDiffSummary !== "function") return;
    setFileLoading(true);
    void fetchGateDiffSummary(gate.gateId, {
      ...(repoPath ? { repoPath } : {}),
      filePath,
    })
      .then((res) => {
        setFileDiffCache((prev) => ({ ...prev, [filePath]: res }));
      })
      .catch(() => {
        // Fallback smoothly to excerpt in main diff if single-file load fails
      })
      .finally(() => {
        setFileLoading(false);
      });
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) {
        e.stopPropagation();
        onCancel();
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && !busy) {
        e.preventDefault();
        formRef.current?.requestSubmit();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onCancel]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await onConfirm(gate, resolution, note.trim() || undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  };

  const activeDiff = selectedFile ? fileDiffCache[selectedFile] ?? diff : diff;
  const activePatch = activeDiff?.patchExcerpt ?? "";
  const activeTruncated = Boolean(activeDiff?.truncated);

  const parsedBlocks = useMemo(() => {
    const blocks = parseUnifiedDiff(activePatch);
    if (!selectedFile) return blocks;
    const cached = fileDiffCache[selectedFile];
    if (cached && cached.selectedFile === selectedFile) return blocks;
    const filtered = blocks.filter((b) => b.path === selectedFile);
    return filtered.length > 0 ? filtered : blocks;
  }, [activePatch, fileDiffCache, selectedFile]);

  const filteredFiles: GateDiffFile[] = useMemo(() => {
    const files = diff?.files ?? [];
    const q = searchQuery.trim().toLowerCase();
    if (!q) return files;
    return files.filter((f) => f.path.toLowerCase().includes(q));
  }, [diff?.files, searchQuery]);

  const selectedFileMeta = useMemo(
    () => (selectedFile ? diff?.files.find((f) => f.path === selectedFile) ?? null : null),
    [diff?.files, selectedFile],
  );

  const handleCopyDiff = async () => {
    if (!activePatch || typeof navigator === "undefined" || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(activePatch);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard permission failures gracefully
    }
  };

  const handleQuoteDiffLine = (
    filePath: string,
    lineNo: number | null,
    codeText: string,
    key: string,
  ) => {
    const cleanCode = codeText.trim().slice(0, 90);
    const loc = lineNo ? `${filePath}:L${lineNo}` : filePath;
    const snippet = cleanCode ? `[${loc}] \`${cleanCode}\`` : `[${loc}]`;
    setNote((prev) => {
      const trimmed = prev.trimEnd();
      if (!trimmed) return snippet;
      if (trimmed.includes(snippet)) return prev;
      return `${trimmed}\n${snippet}`;
    });
    setQuotedKey(key);
    setQuotedRef(loc);
    if (quoteTimerRef.current !== null) {
      window.clearTimeout(quoteTimerRef.current);
    }
    quoteTimerRef.current = window.setTimeout(() => {
      setQuotedKey(null);
      setQuotedRef(null);
    }, 1600);
    noteInputRef.current?.focus();
  };

  const isReject = /reject|deny|block/i.test(resolution);
  const modalSizeClass = expanded
    ? "h-[94vh] max-h-[94vh] max-w-[96vw]"
    : "max-h-[90vh] max-w-5xl";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 backdrop-blur-sm sm:p-4"
      onClick={() => !busy && onCancel()}
      data-testid="gate-approve-modal"
      role="dialog"
      aria-modal="true"
      aria-label={t(msgs.title)}
    >
      <form
        ref={formRef}
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => void handleSubmit(e)}
        className={`flex w-full flex-col overflow-hidden rounded-xl border border-white/14 bg-[#0b1222] text-slate-100 shadow-2xl transition-all ${modalSizeClass}`}
      >
        {/* Header */}
        <div className="flex shrink-0 items-start justify-between gap-3 border-b border-white/[0.08] px-4 py-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-white">{t(msgs.title)}</h3>
              <span className="rounded border border-white/12 bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                {gate.gateId}
              </span>
              {gate.ticketId && onOpenTicket ? (
                <button
                  type="button"
                  onClick={() => onOpenTicket(gate.ticketId!)}
                  className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-sky-200 hover:bg-sky-500/25"
                >
                  {gate.ticketId}
                </button>
              ) : gate.ticketId ? (
                <span className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-sky-200">
                  {gate.ticketId}
                </span>
              ) : null}
              {gate.botName && (
                <span className="text-[11px] text-slate-400">{gate.botName}</span>
              )}
            </div>
            <p className="mt-1 line-clamp-2 text-xs leading-snug text-slate-300">{gate.question}</p>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <button
              type="button"
              onClick={() => setExpanded((v) => !v)}
              data-testid="gate-approve-expand"
              className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-1 text-[10.5px] text-slate-300 hover:bg-white/10 hover:text-white"
            >
              {t(expanded ? msgs.diffCollapse : msgs.diffExpand)}
            </button>
            <button
              type="button"
              aria-label={t(msgs.closeAria)}
              disabled={busy}
              onClick={onCancel}
              className="rounded-md px-2 py-1 text-base leading-none text-slate-400 hover:bg-white/10 hover:text-white disabled:opacity-50"
            >
              {"×"}
            </button>
          </div>
        </div>

        {/* Main Body */}
        <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-hidden px-4 py-3">
          {baDecisionSummary && (
            <div
              data-testid="gate-approve-ba-summary"
              className="shrink-0 rounded-lg border border-amber-400/35 bg-amber-500/10 px-3 py-2 text-xs text-amber-100"
            >
              <div className="mb-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-300">
                {t(msgs.baSummaryLabel)}
              </div>
              <div>{baDecisionSummary}</div>
            </div>
          )}

          {/* Detailed Git Diff Panel */}
          <div
            data-testid="gate-approve-diff-panel"
            className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-white/10 bg-[#080e1c]"
          >
            {/* Diff Toolbar */}
            <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-white/[0.08] bg-white/[0.02] px-3 py-2">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-semibold text-slate-100">{t(msgs.diffHeading)}</span>
                {diff?.available && (
                  <>
                    <span className="rounded bg-white/[0.06] px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                      {diff.repoName}
                    </span>
                    <span className="rounded border border-sky-400/30 bg-sky-500/12 px-1.5 py-0.5 font-mono text-[10px] text-sky-200">
                      {diff.branch}
                    </span>
                    <div
                      className="flex items-center gap-2 font-mono text-[11px] tabular-nums"
                      data-testid="gate-approve-diff-stats"
                    >
                      <span className="text-slate-300">
                        {t(msgs.diffFilesCount, { n: diff.totalFiles })}
                      </span>
                      <span className="text-emerald-300">{`+${diff.insertions}`}</span>
                      <span className="text-rose-300">{`-${diff.deletions}`}</span>
                      <FileStatBar insertions={diff.insertions} deletions={diff.deletions} />
                    </div>
                  </>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                {diff?.available && diff.totalFiles > 0 && (
                  <>
                    <div
                      className="flex overflow-hidden rounded-md border border-white/10 bg-black/30"
                      role="group"
                    >
                      <button
                        type="button"
                        data-testid="gate-approve-mode-unified"
                        aria-pressed={viewMode === "unified"}
                        onClick={() => setViewMode("unified")}
                        className={`px-2 py-0.5 text-[10.5px] font-medium transition-colors ${
                          viewMode === "unified"
                            ? "bg-sky-500/25 text-sky-100"
                            : "text-slate-400 hover:bg-white/[0.06] hover:text-slate-200"
                        }`}
                      >
                        {t(msgs.diffModeUnified)}
                      </button>
                      <button
                        type="button"
                        data-testid="gate-approve-mode-split"
                        aria-pressed={viewMode === "split"}
                        onClick={() => setViewMode("split")}
                        className={`border-l border-white/10 px-2 py-0.5 text-[10.5px] font-medium transition-colors ${
                          viewMode === "split"
                            ? "bg-sky-500/25 text-sky-100"
                            : "text-slate-400 hover:bg-white/[0.06] hover:text-slate-200"
                        }`}
                      >
                        {t(msgs.diffModeSplit)}
                      </button>
                    </div>

                    <button
                      type="button"
                      data-testid="gate-approve-copy-diff"
                      disabled={!activePatch}
                      onClick={() => void handleCopyDiff()}
                      className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-[10.5px] text-slate-300 hover:bg-white/10 hover:text-white disabled:opacity-40"
                    >
                      {t(copied ? msgs.diffCopied : msgs.diffCopy)}
                    </button>

                    <button
                      type="button"
                      data-testid="gate-approve-toggle-patch"
                      onClick={() => setShowPatch((v) => !v)}
                      className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-[10.5px] font-medium text-sky-300 hover:bg-white/10 hover:text-sky-200"
                    >
                      {t(showPatch ? msgs.diffHidePatch : msgs.diffShowPatch)}
                    </button>
                  </>
                )}

                <button
                  type="button"
                  title={t(msgs.refreshDiff)}
                  onClick={() => setReloadTick((v) => v + 1)}
                  className="rounded-md px-1.5 py-0.5 text-[11px] text-slate-400 hover:bg-white/10 hover:text-white"
                >
                  {"↻"}
                </button>
              </div>
            </div>

            {/* Diff Content Area */}
            {diffLoading ? (
              <div
                data-testid="gate-approve-diff-loading"
                className="space-y-2 p-4 text-xs text-slate-400"
              >
                <div className="h-3 w-2/3 animate-pulse rounded bg-white/[0.06]" />
                <div className="h-3 w-1/2 animate-pulse rounded bg-white/[0.05]" />
                <div className="h-3 w-3/4 animate-pulse rounded bg-white/[0.04]" />
                <div className="pt-1 text-[11px]">{t(msgs.diffLoading)}</div>
              </div>
            ) : diffError ? (
              <div className="p-4 text-xs text-rose-200" data-testid="gate-approve-diff-error">
                {diffError}
              </div>
            ) : !diff?.available ? (
              <div className="p-4 text-xs text-slate-400" data-testid="gate-approve-diff-unavailable">
                {diff?.reason || t(msgs.diffUnavailable)}
              </div>
            ) : diff.totalFiles === 0 ? (
              <div className="p-4 text-xs text-slate-400" data-testid="gate-approve-diff-clean">
                {t(msgs.diffClean)}
              </div>
            ) : (
              <div className="flex min-h-0 flex-1 flex-col md:flex-row">
                {/* Left Sidebar: File List */}
                <aside className="flex max-h-44 shrink-0 flex-col border-b border-white/[0.08] bg-[#091122] md:max-h-none md:w-64 md:border-r md:border-b-0">
                  <div className="border-b border-white/[0.06] p-2">
                    <input
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder={t(msgs.diffFileSearchPh)}
                      data-testid="gate-approve-file-search"
                      className="w-full rounded-md border border-white/10 bg-black/35 px-2 py-1 text-[11px] text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/50"
                    />
                  </div>
                  <div className="min-h-0 flex-1 overflow-y-auto" data-testid="gate-approve-diff-files">
                    <button
                      type="button"
                      data-testid="gate-approve-all-files"
                      onClick={() => handleSelectFile(null)}
                      className={`flex w-full items-center justify-between gap-2 border-b border-white/[0.04] px-2.5 py-1.5 text-left text-[11px] transition-colors ${
                        selectedFile === null
                          ? "bg-sky-500/18 font-semibold text-white"
                          : "text-slate-300 hover:bg-white/[0.05]"
                      }`}
                    >
                      <span>{t(msgs.diffAllFiles)}</span>
                      <span className="font-mono text-[10px] tabular-nums text-slate-400">
                        {diff.totalFiles}
                      </span>
                    </button>

                    {filteredFiles.length === 0 ? (
                      <div className="px-2.5 py-3 text-[11px] text-slate-500">
                        {t(msgs.diffNoMatchingFiles)}
                      </div>
                    ) : (
                      filteredFiles.map((file, idx) => {
                        const active = selectedFile === file.path;
                        const fileName = file.path.split("/").pop() || file.path;
                        const dirPrefix = file.path.includes("/")
                          ? file.path.slice(0, file.path.lastIndexOf("/") + 1)
                          : "";
                        return (
                          <button
                            key={file.path}
                            type="button"
                            data-testid={`gate-approve-file-${idx}`}
                            onClick={() => handleSelectFile(file.path)}
                            title={file.path}
                            className={`flex w-full items-center justify-between gap-1.5 border-b border-white/[0.04] px-2.5 py-1.5 text-left text-[11px] transition-colors ${
                              active
                                ? "bg-sky-500/20 text-white"
                                : "text-slate-300 hover:bg-white/[0.05]"
                            }`}
                          >
                            <div className="flex min-w-0 items-center gap-1.5">
                              <span
                                className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded border font-mono text-[9px] font-bold ${statusBadgeClass(file.status)}`}
                              >
                                {file.status}
                              </span>
                              <span className="min-w-0 truncate font-mono text-[10.5px]">
                                {dirPrefix && (
                                  <span className="text-slate-500">{dirPrefix}</span>
                                )}
                                <span className={active ? "font-semibold text-white" : "text-slate-200"}>
                                  {fileName}
                                </span>
                              </span>
                            </div>
                            <span className="flex shrink-0 items-center gap-1 font-mono text-[9.5px] tabular-nums">
                              {file.binary ? (
                                <span className="text-slate-400">{t(msgs.diffBinaryBadge)}</span>
                              ) : (
                                <>
                                  {file.insertions > 0 && (
                                    <span className="text-emerald-300">{`+${file.insertions}`}</span>
                                  )}
                                  {file.deletions > 0 && (
                                    <span className="text-rose-300">{`-${file.deletions}`}</span>
                                  )}
                                </>
                              )}
                            </span>
                          </button>
                        );
                      })
                    )}
                  </div>
                </aside>

                {/* Right Pane: Structured Diff Preview */}
                {showPatch && (
                  <div
                    className="min-h-[200px] flex-1 overflow-y-auto bg-[#050912]"
                    data-testid="gate-approve-diff-patch"
                  >
                    {fileLoading ? (
                      <div className="p-4 text-xs text-slate-400">{t(msgs.diffNoHunks)}</div>
                    ) : selectedFileMeta?.binary ? (
                      <div className="p-4 text-xs text-slate-400">{t(msgs.diffBinaryNotice)}</div>
                    ) : parsedBlocks.length > 0 ? (
                      <>
                        {parsedBlocks.map((block, idx) => (
                          <DiffBlockView
                            key={`${block.path}-${idx}`}
                            block={block}
                            viewMode={viewMode}
                            highlightQuery={searchQuery.trim()}
                            quotedKey={quotedKey}
                            onQuoteLine={handleQuoteDiffLine}
                          />
                        ))}
                        {activeTruncated && (
                          <div className="border-t border-white/[0.08] bg-amber-500/10 px-3 py-2 text-[10.5px] text-amber-200">
                            {t(msgs.diffTruncated)}
                          </div>
                        )}
                      </>
                    ) : (
                      <div className="p-4 text-xs text-slate-400">{t(msgs.diffNoPatch)}</div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Note Input */}
          <label className="block shrink-0 space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-medium text-slate-300">{t(msgs.noteLabel)}</span>
              {quotedRef ? (
                <span
                  data-testid="gate-approve-quoted-badge"
                  className="rounded border border-sky-400/40 bg-sky-500/18 px-1.5 py-0.2 font-mono text-[10px] text-sky-200"
                >
                  {t(msgs.diffQuotedBadge, { ref: quotedRef })}
                </span>
              ) : (
                diff?.available &&
                diff.totalFiles > 0 && (
                  <span className="text-[10px] text-slate-500">{t(msgs.diffQuoteHint)}</span>
                )
              )}
            </div>
            <textarea
              ref={noteInputRef}
              rows={2}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={t(msgs.notePh)}
              data-testid="gate-approve-note-input"
              className="w-full resize-none rounded-lg border border-white/12 bg-[#0d1527] px-3 py-1.5 text-xs leading-relaxed text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
            />
          </label>

          {error && (
            <div className="shrink-0 rounded-lg border border-rose-400/35 bg-rose-500/12 px-3 py-2 text-xs text-rose-200" role="alert">
              {error}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-white/[0.08] px-4 py-2.5">
          <span className="hidden text-[10.5px] text-slate-500 sm:inline">
            {t(msgs.shortcutHint)}
          </span>
          <div className="ml-auto flex items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={onCancel}
              data-testid="gate-approve-cancel"
              className="rounded-lg border border-white/12 px-3 py-1.5 text-xs text-slate-300 hover:bg-white/10 disabled:opacity-50"
            >
              {t(msgs.cancel)}
            </button>
            <button
              type="submit"
              disabled={busy}
              data-testid="gate-approve-confirm"
              className={`rounded-lg border px-3.5 py-1.5 text-xs font-semibold text-white disabled:opacity-50 ${
                isReject
                  ? "border-rose-400/50 bg-rose-500/28 hover:bg-rose-500/40"
                  : "border-emerald-400/50 bg-emerald-500/28 hover:bg-emerald-500/40"
              }`}
            >
              {busy ? t(msgs.confirming) : t(msgs.confirm, { resolution })}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
