export type CodeTokenKind = "plain" | "keyword" | "string" | "comment" | "number" | "type";

export interface CodeToken {
  kind: CodeTokenKind;
  text: string;
}

const KEYWORDS = new Set([
  "async", "await", "break", "case", "catch", "class", "const", "continue",
  "default", "def", "delete", "elif", "else", "enum", "export", "extends",
  "false", "finally", "for", "from", "func", "function", "go", "if",
  "implements", "import", "in", "interface", "let", "mut", "new", "nil",
  "null", "package", "private", "protected", "pub", "public", "readonly",
  "return", "static", "struct", "switch", "throw", "true", "try", "type",
  "typeof", "undefined", "var", "void", "while", "yield",
]);

const TOKEN_RE =
  /(\/\/[^\n]*|#[^\n]*|\/\*[\s\S]*?\*\/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\b\d+(?:\.\d+)?\b|\b[A-Z][A-Za-z0-9_]*\b|\b[a-z_][A-Za-z0-9_]*\b)/g;

/**
 * Pure, safe tokenizer returning structured spans for React rendering
 * (never emits HTML strings or uses dangerouslySetInnerHTML).
 */
export function tokenizeCodeLine(line: string, filePath?: string): CodeToken[] {
  if (!line) return [];
  const ext = (filePath || "").split(".").pop()?.toLowerCase() ?? "";
  const isHashCommentLang = ext === "py" || ext === "sh" || ext === "yml" || ext === "yaml" || ext === "toml";

  const tokens: CodeToken[] = [];
  let lastIndex = 0;
  TOKEN_RE.lastIndex = 0;
  let m: RegExpExecArray | null;

  while ((m = TOKEN_RE.exec(line)) !== null) {
    if (m.index > lastIndex) {
      tokens.push({ kind: "plain", text: line.slice(lastIndex, m.index) });
    }
    const raw = m[0];
    let kind: CodeTokenKind = "plain";
    if (raw.startsWith("//") || raw.startsWith("/*") || (isHashCommentLang && raw.startsWith("#"))) {
      kind = "comment";
    } else if (raw.startsWith('"') || raw.startsWith("'") || raw.startsWith("`")) {
      kind = "string";
    } else if (/^\d/.test(raw)) {
      kind = "number";
    } else if (KEYWORDS.has(raw)) {
      kind = "keyword";
    } else if (/^[A-Z][A-Za-z0-9_]*$/.test(raw) && raw.length > 1) {
      kind = "type";
    }
    tokens.push({ kind, text: raw });
    lastIndex = m.index + raw.length;
  }

  if (lastIndex < line.length) {
    tokens.push({ kind: "plain", text: line.slice(lastIndex) });
  }
  return tokens;
}

export function codeTokenClass(kind: CodeTokenKind): string {
  switch (kind) {
    case "keyword":
      return "text-[#93c5fd]";
    case "string":
      return "text-[#fde68a]";
    case "comment":
      return "italic text-white/45";
    case "number":
      return "text-[#c4b5fd]";
    case "type":
      return "text-hud-cyan";
    default:
      return "";
  }
}
