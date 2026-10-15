"""Inventory legacy API/UI error boundaries for structured-error migration.

The report is intentionally static-analysis only: it never imports application
modules, connects to infrastructure, or executes route code.
"""

from __future__ import annotations

import argparse
import ast
import html
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_JSON = ROOT / "docs/reports/error-contract-inventory.json"
DEFAULT_HTML = ROOT / "docs/reports/error-contract-inventory.html"

ROUTE_DECORATORS = {"get", "post", "put", "patch", "delete", "options", "head"}
ERROR_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]+$")

FRONTEND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("shared_formatter", re.compile(r"\bformatApiError\s*\(")),
    ("raw_error_message", re.compile(r"(?:\b(?:e|err|error)|(?:\((?:e|err|error)\s+as\s+\w+\)))\.message\b")),
    ("stringified_error", re.compile(
        r"\b(?:String|JSON\.stringify)\s*\(\s*(?:e|err|error)\s*\)"
    )),
    ("raw_error_property", re.compile(
        r"\b(?:toast\.error|set[A-Za-z0-9_]*Error)\s*\([^\n]*(?:e|err|error)\.(?:raw|body)\b"
    )),
    ("local_extractor", re.compile(r"\bextract(?:ErrorCode|FieldErrors|SpecErrors|GraphInvalid)\s*\(")),
    ("toast_surface", re.compile(r"\btoast\.error\s*\(")),
    ("inline_surface", re.compile(r"\bset[A-Za-z0-9_]*Error\s*\(")),
    ("page_surface", re.compile(r"<ErrorState\b")),
)


@dataclass(frozen=True)
class BackendFinding:
    file: str
    line: int
    owner: str
    route_method: str | None
    route_path: str | None
    status: str
    body_shape: str
    code: str | None
    detail_keys: list[str]


@dataclass(frozen=True)
class FrontendFinding:
    file: str
    line: int
    owner: str
    category: str
    surface: str
    excerpt: str


@dataclass(frozen=True)
class ProtocolErrorFinding:
    file: str
    line: int
    owner: str
    route_method: str | None
    route_path: str | None
    shape: str


@dataclass(frozen=True)
class CanonicalErrorFinding:
    file: str
    line: int
    owner: str
    code: str | None


def _rel(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _owner_for(path: Path) -> str:
    name = path.stem.lower()
    parts = {part.lower() for part in path.parts}
    if "admin" in parts or "admin" in name:
        return "admin"
    if "teamcreation" in parts or any(token in name for token in ("team", "intake")):
        return "team_creation"
    if any(token in name for token in ("run", "session", "schedule")):
        return "runtime_operations"
    if any(token in name for token in ("builder", "template", "worker", "proposal")):
        return "authoring_catalog"
    if any(token in name for token in ("auth", "login", "tenant", "rbac")):
        return "identity_access"
    if any(token in name for token in ("setting", "integration", "notification")):
        return "settings_integrations"
    return "platform_api" if path.suffix == ".py" else "platform_ui"


def _literal_string(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _keyword(call: ast.Call, name: str) -> ast.AST | None:
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def _http_exception_parts(call: ast.Call) -> tuple[ast.AST | None, ast.AST | None]:
    status = _keyword(call, "status_code")
    detail = _keyword(call, "detail")
    if status is None and call.args:
        status = call.args[0]
    if detail is None and len(call.args) > 1:
        detail = call.args[1]
    return status, detail


def _node_text(node: ast.AST | None) -> str:
    if node is None:
        return "unknown"
    try:
        return ast.unparse(node)
    except Exception:
        return type(node).__name__


def _dict_items(node: ast.Dict) -> dict[str, ast.AST]:
    result: dict[str, ast.AST] = {}
    for key, value in zip(node.keys, node.values):
        literal = _literal_string(key)
        if literal is not None:
            result[literal] = value
    return result


def _detail_shape(detail: ast.AST | None) -> tuple[str, str | None, list[str]]:
    if detail is None:
        return "missing", None, []
    if isinstance(detail, ast.Constant) and isinstance(detail.value, str):
        code = detail.value if ERROR_CODE_RE.fullmatch(detail.value) else None
        return "string", code, []
    if isinstance(detail, ast.JoinedStr):
        return "formatted_string", None, []
    if isinstance(detail, ast.Dict):
        items = _dict_items(detail)
        code = _literal_string(items.get("error")) or _literal_string(items.get("code"))
        return "object", code, sorted(items)
    if isinstance(detail, (ast.List, ast.Tuple)):
        return "array", None, []
    return f"dynamic:{type(detail).__name__}", None, []


def _route_context(function: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[str | None, str | None]:
    for decorator in function.decorator_list:
        if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
            continue
        method = decorator.func.attr.lower()
        if method not in ROUTE_DECORATORS:
            continue
        path = _literal_string(decorator.args[0]) if decorator.args else None
        return method.upper(), path
    return None, None


class _BackendVisitor(ast.NodeVisitor):
    def __init__(self, path: Path, root: Path) -> None:
        self.path = path
        self.root = root
        self.route_stack: list[tuple[str | None, str | None]] = []
        self.findings: list[BackendFinding] = []
        self.protocol_findings: list[ProtocolErrorFinding] = []
        self.canonical_findings: list[CanonicalErrorFinding] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.route_stack.append(_route_context(node))
        self.generic_visit(node)
        self.route_stack.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.route_stack.append(_route_context(node))
        self.generic_visit(node)
        self.route_stack.pop()

    def visit_Call(self, node: ast.Call) -> None:
        call_name = _call_name(node.func)
        if call_name == "AppException":
            code = _literal_string(node.args[0]) if node.args else _literal_string(_keyword(node, "code"))
            self.canonical_findings.append(CanonicalErrorFinding(
                file=_rel(self.path, self.root), line=node.lineno,
                owner=_owner_for(self.path), code=code,
            ))
        if call_name == "HTTPException":
            status_node, detail_node = _http_exception_parts(node)
            shape, code, keys = _detail_shape(detail_node)
            method, route = next(
                (context for context in reversed(self.route_stack) if any(context)),
                (None, None),
            )
            self.findings.append(
                BackendFinding(
                    file=_rel(self.path, self.root),
                    line=node.lineno,
                    owner=_owner_for(self.path),
                    route_method=method,
                    route_path=route,
                    status=_node_text(status_node),
                    body_shape=shape,
                    code=code,
                    detail_keys=keys,
                )
            )
        self.generic_visit(node)

    def visit_Return(self, node: ast.Return) -> None:
        method, route = next(
            (context for context in reversed(self.route_stack) if any(context)),
            (None, None),
        )
        if method:
            shape = None
            if isinstance(node.value, ast.Dict) and "error" in _dict_items(node.value):
                shape = "object_with_error"
            elif isinstance(node.value, ast.Call):
                name = _call_name(node.value.func) or ""
                if name.lower().endswith("error"):
                    shape = f"error_factory:{name}"
            if shape:
                self.protocol_findings.append(ProtocolErrorFinding(
                    file=_rel(self.path, self.root), line=node.lineno,
                    owner=_owner_for(self.path), route_method=method, route_path=route,
                    shape=shape,
                ))
        self.generic_visit(node)


def scan_backend(api_root: Path, root: Path) -> tuple[
    list[BackendFinding], list[dict[str, Any]], list[ProtocolErrorFinding],
    list[CanonicalErrorFinding],
]:
    findings: list[BackendFinding] = []
    protocol_findings: list[ProtocolErrorFinding] = []
    canonical_findings: list[CanonicalErrorFinding] = []
    files: list[dict[str, Any]] = []
    for path in sorted(api_root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = _rel(path, root)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except (SyntaxError, UnicodeDecodeError) as exc:
            files.append({"file": rel, "owner": _owner_for(path), "status": "parse_error", "error": str(exc)})
            continue
        visitor = _BackendVisitor(path, root)
        visitor.visit(tree)
        findings.extend(visitor.findings)
        protocol_findings.extend(visitor.protocol_findings)
        canonical_findings.extend(visitor.canonical_findings)
        files.append(
            {
                "file": rel,
                "owner": _owner_for(path),
                "status": "classified",
                "http_exception_count": len(visitor.findings),
            }
        )
    return findings, files, protocol_findings, canonical_findings


def _frontend_surface(line: str) -> str:
    if "toast.error" in line:
        return "toast"
    if re.search(r"set[A-Za-z0-9_]*Error\s*\(", line):
        return "inline_state"
    if "<ErrorState" in line:
        return "page_state"
    return "handler_or_helper"


def scan_frontend(ui_root: Path, root: Path) -> list[FrontendFinding]:
    findings: list[FrontendFinding] = []
    for path in sorted(ui_root.rglob("*")):
        if path.suffix not in {".ts", ".tsx"} or "node_modules" in path.parts:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for category, pattern in FRONTEND_PATTERNS:
                if pattern.search(line):
                    findings.append(
                        FrontendFinding(
                            file=_rel(path, root),
                            line=number,
                            owner=_owner_for(path),
                            category=category,
                            surface=_frontend_surface(line),
                            excerpt=line.strip()[:240],
                        )
                    )
    return findings


def _count(items: Iterable[str]) -> dict[str, int]:
    return dict(sorted(Counter(items).items()))


def build_report(root: Path = ROOT) -> dict[str, Any]:
    backend, backend_files, protocol_errors, canonical_errors = scan_backend(
        root / "services/api", root
    )
    frontend = scan_frontend(root / "services/ui-v2/src", root)
    canonical = sum(1 for item in backend if item.body_shape == "object" and item.code)
    raw_ui = sum(1 for item in frontend if item.category in {
        "raw_error_message", "stringified_error", "raw_error_property",
    })
    return {
        "schema_version": 1,
        "scope": {"backend": "services/api/**/*.py", "frontend": "services/ui-v2/src/**/*.{ts,tsx}"},
        "summary": {
            "backend_files": len(backend_files),
            "backend_parse_errors": sum(1 for item in backend_files if item["status"] != "classified"),
            "http_exception_calls": len(backend),
            "coded_object_errors": canonical,
            "canonical_problem_errors": len(canonical_errors),
            "legacy_uncoded_errors": sum(1 for item in backend if not item.code),
            "protocol_error_returns": len(protocol_errors),
            "team_creation_error_calls": sum(1 for item in backend if item.owner == "team_creation"),
            "frontend_findings": len(frontend),
            "frontend_raw_render_risks": raw_ui,
            "frontend_shared_formatter_uses": sum(1 for item in frontend if item.category == "shared_formatter"),
        },
        "backend_counts": {
            "by_shape": _count(item.body_shape for item in backend),
            "by_owner": _count(item.owner for item in backend),
            "by_status": _count(item.status for item in backend),
        },
        "frontend_counts": {
            "by_category": _count(item.category for item in frontend),
            "by_owner": _count(item.owner for item in frontend),
            "by_surface": _count(item.surface for item in frontend),
        },
        "backend_files": backend_files,
        "backend_findings": [asdict(item) for item in backend],
        "protocol_error_findings": [asdict(item) for item in protocol_errors],
        "canonical_error_findings": [asdict(item) for item in canonical_errors],
        "frontend_findings": [asdict(item) for item in frontend],
    }


def _rows(values: dict[str, int]) -> str:
    return "".join(f"<tr><td>{html.escape(key)}</td><td>{value}</td></tr>" for key, value in values.items())


def render_html(report: dict[str, Any]) -> str:
    summary = report["summary"]
    return f"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Error Contract Inventory — Slice 0</title><style>
:root{{--bg:#f5f5f7;--card:#fff;--ink:#1d1d1f;--muted:#6e6e73;--line:#d9d9de;--accent:#0066cc}}
@media(prefers-color-scheme:dark){{:root{{--bg:#000;--card:#1c1c1e;--ink:#f5f5f7;--muted:#a1a1a6;--line:#38383a;--accent:#2997ff}}}}
*{{box-sizing:border-box}}body{{margin:0;padding:40px 18px;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}}main{{max-width:980px;margin:auto}}h1{{font-size:30px;letter-spacing:0}}h2{{margin-top:34px;border-bottom:1px solid var(--line);padding-bottom:7px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}}.card{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:18px}}.n{{font-size:28px;font-weight:700;color:var(--accent)}}.muted{{color:var(--muted)}}table{{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line)}}th,td{{padding:9px 11px;border-bottom:1px solid var(--line);text-align:left}}th{{color:var(--muted)}}code{{font-family:ui-monospace,monospace}}
</style></head><body><main><h1>Error Contract Inventory</h1><p class="muted">Slice 0 baseline · generated by <code>scripts/error_contract_inventory.py</code></p>
<div class="grid">
<div class="card"><div class="n">{summary['backend_files']}</div><div>Backend files classified</div></div>
<div class="card"><div class="n">{summary['http_exception_calls']}</div><div>HTTPException calls</div></div>
<div class="card"><div class="n">{summary['coded_object_errors']}</div><div>Coded object errors</div></div>
<div class="card"><div class="n">{summary['frontend_raw_render_risks']}</div><div>Raw UI render risks</div></div>
<div class="card"><div class="n">{summary['legacy_uncoded_errors']}</div><div>Legacy uncoded errors</div></div>
<div class="card"><div class="n">{summary['protocol_error_returns']}</div><div>Protocol-level error returns</div></div>
<div class="card"><div class="n">{summary['team_creation_error_calls']}</div><div>Team creation error calls</div></div>
</div>
<h2>Backend body shapes</h2><table><tr><th>Shape</th><th>Count</th></tr>{_rows(report['backend_counts']['by_shape'])}</table>
<h2>Backend ownership waves</h2><table><tr><th>Owner</th><th>Count</th></tr>{_rows(report['backend_counts']['by_owner'])}</table>
<h2>Frontend categories</h2><table><tr><th>Category</th><th>Count</th></tr>{_rows(report['frontend_counts']['by_category'])}</table>
<h2>Exit evidence</h2><div class="card"><p>Machine-readable detail, including every file/call-site, is stored beside this report in <code>error-contract-inventory.json</code>.</p><p>Parse errors: <strong>{summary['backend_parse_errors']}</strong>. Canonical RFC 9457 problems at baseline: <strong>{summary['canonical_problem_errors']}</strong>.</p></div>
</main></body></html>"""


def write_report(report: dict[str, Any], json_path: Path, html_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    html_path.write_text(render_html(report), encoding="utf-8")


def raw_ui_risk_signatures(report: dict[str, Any]) -> set[tuple[str, str, str]]:
    """Return stable production-source signatures; line numbers may move during migration."""
    return {
        (item["file"], item["category"], item["excerpt"])
        for item in report["frontend_findings"]
        if item["category"] in {"raw_error_message", "stringified_error", "raw_error_property"}
        and ".test." not in item["file"]
        and "/__tests__/" not in item["file"]
    }


def new_raw_ui_risks(report: dict[str, Any], baseline: dict[str, Any]) -> set[tuple[str, str, str]]:
    return raw_ui_risk_signatures(report) - raw_ui_risk_signatures(baseline)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--html", type=Path, default=DEFAULT_HTML)
    parser.add_argument(
        "--check-baseline",
        type=Path,
        help="fail without rewriting reports when production UI adds a new raw-error render risk",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = build_report(args.root.resolve())
    if args.check_baseline:
        baseline = json.loads(args.check_baseline.resolve().read_text(encoding="utf-8"))
        added = new_raw_ui_risks(report, baseline)
        if added:
            print("New raw UI error render risks:")
            for file, category, excerpt in sorted(added):
                print(f"- {file} [{category}] {excerpt}")
            return 1
        print("Error-contract baseline guard passed: no new raw UI render risks.")
        return 1 if report["summary"]["backend_parse_errors"] else 0
    write_report(report, args.json.resolve(), args.html.resolve())
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 1 if report["summary"]["backend_parse_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
