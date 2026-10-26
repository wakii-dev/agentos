"""Read side of ``scripts/pack_from_template.py``: the use-case templates (read-only).

Reuses — never copies — the inventory generator's reader and catalog
(``docs/specs/_tools/gen-dwf-inventory.py::read_book`` / ``definition_keys`` and
``dwf_catalog.py``: SYSTEM_MAP, SERVERS, ``bind``), so the spec tables and the
generated pack skeletons can never cluster or bind a row differently.

Adds only what a pack needs and the inventory does not read: the worker's scope
text, the tenants of each workflow, an optional trigger text and the use-case columns
that describe each workflow — WHERE to read them
(sheet, column, code table) is data in ``_pack_from_template_config.json`` (rules §3.2:
no template- or use-case-specific value in code). Every lookup is by header name and
fails loud when a header or a code is missing.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "docs" / "specs" / "_tools"
CONFIG = Path(__file__).resolve().parent / "_pack_from_template_config.json"


class TemplateError(ValueError):
    """The template cannot be turned into packs without a human decision."""


def _load_inventory():
    """``gen-dwf-inventory.py`` (hyphenated, so not importable by name) + its catalog."""
    if str(TOOLS_DIR) not in sys.path:
        sys.path.insert(0, str(TOOLS_DIR))
    spec = importlib.util.spec_from_file_location("_dwf_inventory",
                                                  TOOLS_DIR / "gen-dwf-inventory.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    import dwf_catalog  # noqa: E402  (path set above)

    return module, dwf_catalog


INVENTORY, CATALOG = _load_inventory()


def _sheet(path: Path, name: str) -> list[dict]:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if name not in wb.sheetnames:
        raise TemplateError(f"{path.name}: sheet {name!r} missing")
    rows = list(wb[name].iter_rows(values_only=True))
    head = [INVENTORY._txt(c) for c in rows[0]]
    return [dict(zip(head, (INVENTORY._txt(c) for c in r))) for r in rows[1:] if r and r[0]]


def _col(row: dict, header: str, where: str) -> str:
    if header not in row:
        raise TemplateError(f"{where}: column {header!r} missing")
    return row[header]


def load_config(path: Path = CONFIG) -> dict:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    teams = [t["team"] for t in cfg["templates"]]
    if len(set(teams)) != len(teams):
        raise TemplateError(f"{path.name}: duplicate team in templates[]")
    return cfg


def known_tenants(cfg: dict) -> frozenset:
    out: set[str] = set()
    for t in cfg["templates"]:
        rule = t["tenants"]
        out.update(rule.get("fixed") or [])
        out.update((rule.get("codes") or {}).values())
    return frozenset(out)


def _tenants_of_text(text: str, known: frozenset, where: str) -> list[str]:
    """``"fptshop, long_chau (…)"`` -> sorted known tenants named in the cell."""
    found = sorted(t for t in known if t in text)
    if not found:
        raise TemplateError(f"{where}: no known tenant in {text!r}")
    return found


def _code_tenants(text: str, codes: dict, where: str) -> list[str]:
    parts = [c.strip() for c in text.replace(";", ",").split(",") if c.strip()]
    unknown = [c for c in parts if c not in codes]
    if not parts or unknown:
        raise TemplateError(f"{where}: code(s) {unknown or text!r} not in tenants.codes "
                            f"{sorted(codes)}")
    return sorted({codes[c] for c in parts})


def _lookup(path: Path, spec: dict) -> dict[str, str]:
    return {_col(r, spec["key"], path.name): _col(r, spec["value"], path.name)
            for r in _sheet(path, spec["sheet"])}


def _describe_rows(path: Path, spec: dict | None) -> dict[str, dict]:
    """``{use-case key: {"summary": [..], "details": [(label, text), ..]}}`` from the
    ``description`` config (sheet + key + summary/detail columns); ``{}`` when none."""
    if not spec:
        return {}
    out = {}
    for row in _sheet(path, spec["sheet"]):
        where = f"{path.name} sheet {spec['sheet']}"
        out[_col(row, spec["key"], where)] = {
            "summary": [_col(row, c, where) for c in spec["summary"]],
            "details": [(d["label"], _col(row, d["column"], where))
                        for d in spec.get("details") or []]}
    return out


def _cell_rows(path: Path, spec: dict | None) -> dict[str, str]:
    """``{workflow code: cell}`` of the ``inputs`` config (use-case "đầu vào" column)."""
    if not spec:
        return {}
    prefix = spec.get("workflow_prefix", "")
    return {prefix + k: v for k, v in _lookup(path, spec).items()}


def _condition_rows(path: Path, spec: dict | None) -> dict[str, dict[int, str]]:
    """``{workflow code: {TT: condition}}`` of the ``conditions`` config (step sheet)."""
    if not spec:
        return {}
    out: dict[str, dict[int, str]] = {}
    where = f"{path.name} sheet {spec['sheet']}"
    for row in _sheet(path, spec["sheet"]):
        tt = _col(row, spec["tt"], where)
        if not str(tt).strip().isdigit():
            continue
        wf = spec.get("workflow_prefix", "") + _col(row, spec["key"], where)
        out.setdefault(wf, {})[int(tt)] = _col(row, spec["column"], where)
    return out


def _conclusion_rows(path: Path, spec: dict | None) -> tuple[dict, dict]:
    """``({workflow code: (project, "kết quả" cell)}, {project: [masterdata PL codes]})``
    of the ``conclusions`` config (S1e TD-1977); ``({}, {})`` when none."""
    if not spec:
        return {}, {}
    where = f"{path.name} sheet {spec['sheet']}"
    prefix = spec.get("workflow_prefix", "")
    cells = {prefix + _col(r, spec["key"], where): (_col(r, spec["project"], where),
                                                    _col(r, spec["column"], where))
             for r in _sheet(path, spec["sheet"])}
    md = spec["masterdata"]
    codes: dict[str, list[str]] = {}
    for r in _sheet(path, md["sheet"]):
        project, code = (_col(r, md[k], f"{path.name} sheet {md['sheet']}").strip()
                         for k in ("project", "code"))
        if project and code:
            codes.setdefault(project, []).append(code)
    return cells, codes


def read_template(path: Path, tcfg: dict, known: frozenset) -> dict:
    """``{workers, skills, wf_tenants, wf_trigger, wf_text}`` for one template (``tcfg`` =
    its ``templates[]`` entry).

    * ``workers`` / ``skills``: exactly ``gen-dwf-inventory.read_book`` (+ ``scope``);
    * ``wf_tenants``: workflow id -> sorted tenants (``tenants.fixed``, or the code
      column of ``tenants.lookup`` mapped by ``tenants.codes``, else the worker's cell);
    * ``wf_trigger``: workflow id -> the configured trigger text ("" when none);
    * ``wf_text``: workflow id -> its use-case row's ``description`` columns (absent
      when the workflow has no use-case row — the builder then describes it from its
      own steps).
    """
    team, rule = tcfg["team"], tcfg["tenants"]
    workers, skills = INVENTORY.read_book(path, team)
    scope = {_col(r, "Mã", path.name): _col(r, "Phạm vi công việc", path.name)
             for r in _sheet(path, "Digital worker")}
    for w in workers:
        w["scope"] = scope.get(w["code"], "")
    by_code = {w["code"]: w for w in workers}
    codes_of = _lookup(path, rule["lookup"]) if rule.get("lookup") else {}
    trig = tcfg.get("trigger")
    trigger_of = _lookup(path, trig) if trig else {}
    desc = tcfg.get("description")
    text_of = _describe_rows(path, desc)
    wf_tenants: dict[str, list[str]] = {}
    wf_trigger: dict[str, str] = {}
    wf_text: dict[str, dict] = {}
    for s in skills:
        wf = s["wf"]
        if wf in wf_tenants:
            continue
        where = f"{path.name} workflow {wf}"
        worker = by_code.get(s["worker"])
        if worker is None:
            raise TemplateError(f"{where}: worker {s['worker']!r} not in sheet Digital worker")
        if rule.get("fixed"):
            wf_tenants[wf] = sorted(rule["fixed"])
        elif wf in codes_of:
            wf_tenants[wf] = _code_tenants(codes_of[wf], rule["codes"], where)
        elif rule.get("fallback") == "worker_cell":
            wf_tenants[wf] = _tenants_of_text(worker["tenant"], known, where)
        else:
            raise TemplateError(f"{where}: no tenant rule matches")
        wf_trigger[wf] = trigger_of.get(wf.removeprefix(trig["workflow_prefix"]), "") \
            if trig else ""
        text = text_of.get(wf.removeprefix(desc.get("workflow_prefix", ""))) if desc else None
        if text is not None:
            wf_text[wf] = text
    cells = _cell_rows(path, tcfg.get("inputs") and {
        "sheet": tcfg["inputs"]["sheet"], "key": tcfg["inputs"]["key"],
        "value": tcfg["inputs"]["column"],
        "workflow_prefix": tcfg["inputs"].get("workflow_prefix", "")})
    conclusions, pl_codes = _conclusion_rows(path, tcfg.get("conclusions"))
    hitl = _cell_rows(path, tcfg.get("hitl") and {  # S3i-gen: the use case's HITL point
        "sheet": tcfg["hitl"]["sheet"], "key": tcfg["hitl"]["key"],
        "value": tcfg["hitl"]["column"],
        "workflow_prefix": tcfg["hitl"].get("workflow_prefix", "")})
    return {"wf_hitl": {wf: c for wf, c in hitl.items() if wf in wf_tenants},
            "workers": workers, "skills": skills, "wf_tenants": wf_tenants,
            "wf_trigger": wf_trigger, "wf_text": wf_text,
            "wf_inputs": {wf: c for wf, c in cells.items() if wf in wf_tenants},
            "wf_conditions": _condition_rows(path, tcfg.get("conditions")),
            "wf_conclusions": {wf: c for wf, c in conclusions.items() if wf in wf_tenants},
            "pl_codes": {team: pl_codes}}


def read_templates(paths: dict[str, Path], cfg: dict) -> dict:
    """Every configured template (``paths``: team -> xlsx), with the catalog's coverage
    + governance checks over ALL rows (fail loud)."""
    known = known_tenants(cfg)
    missing = sorted({t["team"] for t in cfg["templates"]} - set(paths))
    extra = sorted(set(paths) - {t["team"] for t in cfg["templates"]})
    if missing or extra:
        raise TemplateError(f"templates: missing {missing}, unknown {extra}")
    out = {"workers": [], "skills": [], "wf_tenants": {}, "wf_trigger": {}, "wf_text": {},
           "wf_inputs": {}, "wf_conditions": {}, "wf_conclusions": {}, "pl_codes": {},
           "wf_hitl": {}}
    for tcfg in cfg["templates"]:
        one = read_template(paths[tcfg["team"]], tcfg, known)
        out["workers"] += one["workers"]
        out["skills"] += one["skills"]
        out["wf_tenants"].update(one["wf_tenants"])
        out["wf_trigger"].update(one["wf_trigger"])
        out["wf_text"].update(one["wf_text"])
        out["wf_inputs"].update(one["wf_inputs"])
        out["wf_conditions"].update(one["wf_conditions"])
        out["wf_conclusions"].update(one["wf_conclusions"])
        out["pl_codes"].update(one["pl_codes"])
        out["wf_hitl"].update(one["wf_hitl"])
    CATALOG.check_coverage(out["skills"])
    CATALOG.check_approvals(out["skills"])
    return out


__all__ = ["CATALOG", "CONFIG", "INVENTORY", "TemplateError", "known_tenants",
           "load_config", "read_template", "read_templates"]
