"""Use-case conclusions → masterdata PL code + labels (factory S1e TD-1977).

A use case's template cell "Kết quả cuối có thể có" lists its conclusions
(``Bước 5: PL=Data, Label=Data_Bravo, Data_Platform; Bước 5: 'PL1 : Payment'``). A
hand-back to the coordinating workflow must carry the PL as a MASTERDATA code of the
ticket's project and the labels as a LIST — not a rule id. This module turns the cell into
rows of the worker pack table ``<team>_<worker>_conclusions`` (config ``conclusions``):

``{use_case, project, conclusion, pl, in_masterdata, labels}`` — ``conclusion`` is a
deterministic id of the PL/label text (``pl_<slug>`` / ``label_<slug>``, the id a rule
table names its decision), ``pl`` the masterdata code when the text IS a code of the
project's masterdata (sheet "Masterdata PL"), else the template text verbatim with
``in_masterdata: false`` (``null`` for a label-only conclusion) — never guessed: an unresolved PL reaches the receiver as text,
which flags it for the approver (degrade-to-resolvable). ``aliases`` (config) is the only
place a reviewed text → code mapping may be added.

Deterministic, data-only (rules §3.2: no use case in code).
"""
from __future__ import annotations

import re
import unicodedata

_STEP_PREFIX = re.compile(r"^\s*Bước\s*[\d.]+\s*:\s*", re.IGNORECASE)
_PL = re.compile(r"PL\s*=\s*'?([^,'(]+?)'?\s*(?:\(|,|$)", re.IGNORECASE)
_QUOTED = re.compile(r"^'([^']+)'")
_LABEL = re.compile(r"Label\s*[=:]?\s*(.+)$", re.IGNORECASE)


def slug(text: str) -> str:
    folded = unicodedata.normalize("NFKD", str(text).replace("đ", "d").replace("Đ", "D"))
    ascii_text = "".join(c for c in folded if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")


def _labels(text: str) -> list[str]:
    return [v.strip() for v in re.split(r"[,/]", text) if v.strip()]


def parse(cell: str, separator: str = ";") -> list[dict]:
    """``[{conclusion, pl_text, labels}]`` of one "Kết quả" cell (an item naming neither a
    PL nor a label — e.g. a notification — is not a conclusion and is skipped)."""
    out: list[dict] = []
    seen: set[str] = set()
    for item in str(cell or "").split(separator):
        body = _STEP_PREFIX.sub("", item.strip())
        pl_text, labels = None, []
        quoted, pl = _QUOTED.match(body), _PL.search(body)
        if pl:
            pl_text = pl.group(1).strip()
        elif quoted:
            pl_text = quoted.group(1).strip()
        label = _LABEL.search(body)
        if label:
            labels = _labels(label.group(1))
        if pl_text is None and not labels:
            continue
        cid = f"pl_{slug(pl_text)}" if pl_text else f"label_{slug(labels[0])}"
        if cid in seen:
            continue
        seen.add(cid)
        out.append({"conclusion": cid, "pl_text": pl_text, "labels": labels})
    return out


def rows(use_case: str, project: str, cell: str, codes: dict, spec: dict) -> list[dict]:
    """Table rows of one use case (``codes``: project -> masterdata PL codes)."""
    aliases = {(str(k)).casefold(): v for k, v in (spec.get("aliases") or {}).items()}
    # a use case of several projects ("TADS, VADS") may conclude any of their codes
    known = {c for p in re.split(r"[,;/]", str(project)) for c in codes.get(p.strip()) or ()}
    out = []
    for c in parse(cell, spec.get("separator") or ";"):
        text = c["pl_text"] or ""
        code = text if text in known else aliases.get(text.casefold(), "")
        out.append({"use_case": use_case, "project": project, "conclusion": c["conclusion"],
                    "pl": code if code in known else (text or None),
                    "in_masterdata": bool(code and code in known),
                    "labels": c["labels"]})
    return out


def table(name: str, wf_rows: list[dict], spec: dict) -> dict:
    return {"name": name, "version": "1.0.0", "description": spec.get("description") or "",
            "columns": [{"name": "use_case", "type": "string"},
                        {"name": "project", "type": "string"},
                        {"name": "conclusion", "type": "string"},
                        {"name": "pl", "type": "string"},
                        {"name": "in_masterdata", "type": "boolean"},
                        {"name": "labels", "type": "array"}],
            "rows": wf_rows}


__all__ = ["parse", "rows", "slug", "table"]
