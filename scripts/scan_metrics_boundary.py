#!/usr/bin/env python3
"""Metrics boundary gate (TD-0432) — every dashboard series must have a producer.

A Grafana panel whose PromQL names a metric family nothing exports is *silent-wrong*:
it renders "No data" forever and reads as "zero" to whoever looks. This gate reads both
sides of the producer ↔ consumer boundary and fails loud on any consumer-only name.

Consumer side
    ``expr`` of every target of every (nested) panel in the dashboard JSON files
    (default ``infra/grafana/dashboards/*.json`` + ``infra/observability/dashboards/*.json``).
    Metric names are extracted from the PromQL after removing string literals, label
    matchers ``{...}``, range/subquery selectors ``[...]``, grouping clauses
    (``by (...)``, ``on (...)``…), Grafana variables (``$tenant``, ``${x}``,
    ``$__range``), functions and keywords.
    Targets with ``rawSql`` (PostgreSQL datasource) are not PromQL and are skipped.

Producer side
    * Python (``services/**``, tests excluded), via AST: prometheus_client
      ``Counter/Gauge/Histogram/Summary/Info/Enum`` (incl. ``namespace=``/
      ``subsystem=``/``unit=``), custom-collector ``*MetricFamily`` and OpenTelemetry
      ``meter.create_*``. Names may be literals, module constants or f-strings of them.
    * Indirect catalog entries in :data:`CATALOG_NAME_KWARGS` — a dataclass whose
      keyword names the series a collector later exports by attribute.
    * Rust (``services/edge-gateway/src``, ``apps/**/src-tauri/src``): ``Opts::new`` /
      ``HistogramOpts::new`` / ``register_*!`` literals.
    * TypeScript (``services/bff/src``, ``apps/**/src``): ``new Counter|Gauge|
      Histogram|Summary({ name: ... })`` with ``${CONST}`` resolved in-file.
    * Prometheus recording rules (``record:`` in ``infra/observability/rules/*.yaml``).

Suffixes are matched per kind: a counter family ``x`` / ``x_total`` satisfies
``x_total`` (and ``x_created``); a histogram ``x`` satisfies ``x_bucket|_sum|_count``.

Usage:  scan_metrics_boundary.py [--root DIR] [--dashboards GLOB ...] [--list]
Exit 0 = every dashboard metric has a producer; 1 = orphans printed, one per line.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DASHBOARDS = (
    "infra/grafana/dashboards/*.json",
    "infra/observability/dashboards/*.json",
)

# Metrics produced by standard exporters / infrastructure, not by repo code. Each
# entry is a name PREFIX (``up`` matches exactly) with the producer that owns it.
EXTERNAL_ALLOWLIST: dict[str, str] = {
    "up": "Prometheus scrape health (synthetic per target)",
    "scrape_": "Prometheus scrape metadata (synthetic per target)",
    "ALERTS": "Prometheus alert state series",
    "prometheus_": "Prometheus server self-metrics",
    "process_": "client library default process collector",
    "python_": "prometheus_client default platform/GC collector",
    "go_": "Go runtime collector of infra components",
    "nodejs_": "prom-client default Node.js collector",
    "http_": "prometheus-fastapi-instrumentator on the FastAPI /metrics endpoint",
    "kube_": "kube-state-metrics (kube-prometheus-stack)",
    "kubelet_": "kubelet (kube-prometheus-stack)",
    "container_": "cAdvisor via kubelet (kube-prometheus-stack)",
    "node_": "node-exporter (kube-prometheus-stack)",
    "apiserver_": "kube-apiserver (kube-prometheus-stack)",
    "traces_spanmetrics_": "span metrics (Tempo metrics-generator / OTel spanmetrics connector)",
}

# Dataclass keyword that names a series exported later by a custom collector
# (``GaugeMetricFamily(meta.series, ...)`` — not resolvable statically).
CATALOG_NAME_KWARGS: dict[str, str] = {
    "ProductMetricMeta": "series",  # services/runtime/metrics/product_funnel.py
}

_SUFFIXES = {
    "counter": ("_total", "_created"),
    "gauge": (),
    "histogram": ("_bucket", "_sum", "_count", "_created"),
    "summary": ("_sum", "_count", "_created"),
    "info": ("_info",),
    "untyped": ("_total", "_created"),  # Rust ``Opts`` = counter or gauge
    "any": ("_total", "_created", "_bucket", "_sum", "_count", "_info"),
}
_PY_KINDS = {
    "Counter": "counter", "Gauge": "gauge", "Histogram": "histogram",
    "Summary": "summary", "Info": "info", "Enum": "gauge",
    "CounterMetricFamily": "counter", "GaugeMetricFamily": "gauge",
    "HistogramMetricFamily": "histogram", "GaugeHistogramMetricFamily": "histogram",
    "SummaryMetricFamily": "summary", "InfoMetricFamily": "info",
    "StateSetMetricFamily": "gauge", "UnknownMetricFamily": "untyped",
    "create_counter": "counter", "create_up_down_counter": "gauge",
    "create_histogram": "histogram", "create_gauge": "gauge",
    "create_observable_counter": "counter", "create_observable_gauge": "gauge",
    "create_observable_up_down_counter": "gauge",
}
_NAME_RE = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*$")
_SKIP_DIRS = {"node_modules", ".venv", "dist", "build", "target", "__pycache__", "tests",
              "__tests__", "e2e", "fixtures"}

Producers = dict[str, str]  # family name -> kind


# ── consumer side: PromQL ────────────────────────────────────────────────────
_PROMQL_KEYWORDS = {
    "by", "without", "on", "ignoring", "group_left", "group_right", "bool", "and", "or",
    "unless", "offset", "inf", "nan", "atan2", "start", "end",
}
_IDENT = re.compile(r"[a-zA-Z_:][a-zA-Z0-9_:]*")


def promql_metric_names(expr: str) -> set[str]:
    """Return the metric names a PromQL expression selects."""
    s = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`[^`]*`', " ", expr)
    s = re.sub(r"\$\{[^}]*\}|\$\w+", " 1 ", s)  # Grafana variables
    prev = None
    while prev != s:  # strip innermost {...} / [...] repeatedly
        prev = s
        s = re.sub(r"\{[^{}]*\}", " ", s)
        s = re.sub(r"\[[^\[\]]*\]", " ", s)
    s = re.sub(r"\b(by|without|on|ignoring|group_left|group_right)\s*\([^()]*\)", " ", s)
    names = set()
    for m in _IDENT.finditer(s):
        tok = m.group(0)
        start, end = m.start(), m.end()
        if start and (s[start - 1].isdigit() or s[start - 1] == "."):
            continue  # part of a number / duration such as 0.95 or 1e3
        if tok.lower() in _PROMQL_KEYWORDS:
            continue
        if re.match(r"\s*\(", s[end:]):
            continue  # function or aggregation call
        names.add(tok)
    return names


def _walk_panels(panels: Iterable[dict]) -> Iterator[dict]:
    for panel in panels or []:
        yield panel
        yield from _walk_panels(panel.get("panels", []))
        for row in panel.get("rows", []) or []:
            yield from _walk_panels(row.get("panels", []))


def dashboard_metrics(path: Path) -> dict[str, list[str]]:
    """Map metric name -> panel titles that query it (PromQL targets only)."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    found: dict[str, list[str]] = {}
    for panel in _walk_panels(doc.get("panels", [])):
        for target in panel.get("targets", []) or []:
            expr = target.get("expr")
            if not expr:
                continue
            for name in promql_metric_names(expr):
                found.setdefault(name, []).append(panel.get("title") or "<untitled>")
    return found


# ── producer side ────────────────────────────────────────────────────────────
def _iter_files(base: Path, suffixes: tuple[str, ...]) -> Iterator[Path]:
    if not base.exists():
        return
    for path in base.rglob("*"):
        if path.suffix not in suffixes or not path.is_file():
            continue
        rel_parts = path.relative_to(base).parts
        if any(p in _SKIP_DIRS for p in rel_parts):
            continue
        name = path.name
        if name.startswith("test_") or ".test." in name or ".spec." in name:
            continue
        yield path


def _resolve_str(node: ast.AST | None, consts: dict[str, str]) -> str | None:
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return consts.get(node.id)
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.FormattedValue):
                r = _resolve_str(v.value, consts)
                if r is None:
                    return None
                parts.append(r)
            else:
                r = _resolve_str(v, consts)
                if r is None:
                    return None
                parts.append(r)
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _resolve_str(node.left, consts), _resolve_str(node.right, consts)
        return left + right if left is not None and right is not None else None
    return None


def _call_name(func: ast.AST) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def python_producers(path: Path) -> Producers:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError):
        return {}
    consts: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            value = _resolve_str(node.value, consts)
            if value is not None:
                consts[node.targets[0].id] = value
    aliases = {  # ``from prometheus_client import Counter as _Counter``
        a.asname: a.name
        for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
        for a in node.names if a.asname and a.name in _PY_KINDS
    }
    out: Producers = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fname = _call_name(node.func)
        fname = aliases.get(fname or "", fname)
        kw = {k.arg: k.value for k in node.keywords if k.arg}
        if fname in CATALOG_NAME_KWARGS:
            name = _resolve_str(kw.get(CATALOG_NAME_KWARGS[fname]), consts)
            if name and _NAME_RE.match(name):
                out[name] = "any"
            continue
        kind = _PY_KINDS.get(fname or "")
        if kind is None:
            continue
        is_otel = (fname or "").startswith("create_")
        # prometheus types require a documentation arg — this filters collections.Counter
        if not is_otel and len(node.args) < 2 and "documentation" not in kw:
            continue
        name = _resolve_str(node.args[0] if node.args else kw.get("name"), consts)
        if not name or not _NAME_RE.match(name):
            continue
        if not is_otel:
            prefix = [_resolve_str(kw.get(k), consts) for k in ("namespace", "subsystem")]
            unit = _resolve_str(kw.get("unit"), consts)
            name = "_".join(p for p in (*prefix, name) if p)
            if unit and not name.endswith("_" + unit):
                name = f"{name}_{unit}"
        out[name] = kind
    return out


_RUST_RE = re.compile(
    r'(?P<ctor>HistogramOpts|Opts)::new\(\s*"(?P<n1>[^"]+)"'
    r'|register_(?P<macro>\w+?)(?:_vec)?!\(\s*"(?P<n2>[^"]+)"'
)


def rust_producers(path: Path) -> Producers:
    out: Producers = {}
    for m in _RUST_RE.finditer(path.read_text(encoding="utf-8")):
        if m.group("n1"):
            out[m.group("n1")] = "histogram" if m.group("ctor") == "HistogramOpts" else "untyped"
        else:
            macro = m.group("macro")
            out[m.group("n2")] = "histogram" if "histogram" in macro else "untyped"
    return out


_TS_CONST = re.compile(r"""const\s+(\w+)\s*(?::\s*\w+)?\s*=\s*(['"`])([^'"`$]*)\2""")
_TS_CTOR = re.compile(
    r"new\s+(Counter|Gauge|Histogram|Summary)\s*(?:<[^>]*>)?\s*\(\s*\{[^}]*?"
    r"name\s*:\s*(['\"`])([^'\"`]*)\2",
    re.S,
)


def ts_producers(path: Path) -> Producers:
    text = path.read_text(encoding="utf-8")
    consts = {m.group(1): m.group(3) for m in _TS_CONST.finditer(text)}
    out: Producers = {}
    for m in _TS_CTOR.finditer(text):
        name = re.sub(r"\$\{(\w+)\}", lambda v: consts.get(v.group(1), "\0"), m.group(3))
        if _NAME_RE.match(name):
            out[name] = m.group(1).lower()
    return out


def recording_rule_producers(path: Path) -> Producers:
    return {
        m.group(1): "gauge"
        for m in re.finditer(r"^\s*-?\s*record:\s*['\"]?([a-zA-Z_:][\w:]*)",
                             path.read_text(encoding="utf-8"), re.M)
    }


def collect_producers(root: Path) -> Producers:
    producers: Producers = {}
    for path in _iter_files(root / "services", (".py",)):
        producers.update(python_producers(path))
    rust_roots = [root / "services/edge-gateway/src", *root.glob("apps/*/src-tauri/src")]
    for base in rust_roots:
        for path in _iter_files(base, (".rs",)):
            producers.update(rust_producers(path))
    ts_roots = [root / "services/bff/src", *root.glob("apps/*/src")]
    for base in ts_roots:
        for path in _iter_files(base, (".ts",)):
            producers.update(ts_producers(path))
    for path in _iter_files(root / "infra/observability/rules", (".yaml", ".yml")):
        producers.update(recording_rule_producers(path))
    return producers


def exported_series(producers: Producers) -> set[str]:
    """Expand family names to every series name they expose on /metrics."""
    series: set[str] = set()
    for name, kind in producers.items():
        base = name
        if kind in ("counter", "untyped", "any") and name.endswith("_total"):
            base = name[: -len("_total")]
        series.add(name)
        series.add(base)
        series.update(base + sfx for sfx in _SUFFIXES[kind])
    return series


def is_external(name: str) -> bool:
    return any(name == p or (p.endswith("_") and name.startswith(p))
               for p in EXTERNAL_ALLOWLIST)


def find_orphans(root: Path, dashboard_globs: Iterable[str]) -> list[tuple[str, str, list[str]]]:
    """Return ``(dashboard, metric, panel titles)`` for every metric with no producer."""
    series = exported_series(collect_producers(root))
    orphans = []
    for pattern in dashboard_globs:
        for path in sorted(root.glob(pattern)):
            for name, titles in sorted(dashboard_metrics(path).items()):
                if name in series or is_external(name):
                    continue
                orphans.append((str(path.relative_to(root)), name, sorted(set(titles))))
    return orphans


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--dashboards", nargs="+", default=list(DEFAULT_DASHBOARDS),
                        help="glob(s) relative to --root")
    parser.add_argument("--list", action="store_true", help="print every producer family")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.list:
        for name, kind in sorted(collect_producers(root).items()):
            print(f"{kind:10} {name}")
        return 0
    orphans = find_orphans(root, args.dashboards)
    for dash, name, titles in orphans:
        print(f"{dash}: metric `{name}` has no producer (panels: {'; '.join(titles)})")
    if orphans:
        print(f"FAILED: {len(orphans)} dashboard metric(s) without a producer", file=sys.stderr)
        return 1
    print("metrics boundary OK: every dashboard metric has a producer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
