"""OCR golden — the data side (spec ocr-core-quality R-1): load, review, pack fields.

Golden layout (MinIO dev ``s3://agentos-eval/ocr-golden/v1/``, mirrored locally by
:func:`fetch_golden`; never in git — the images and labels carry PII)::

    items.jsonl         one row per distinct image (sha): key, tenant, mime, filenames,
                        image_file, shrunk_file, pack_workflow, …        (schema S1)
    labels.jsonl        two-pass Opus labels merged: doc_type, full_text, fields[]
                        (generic, status agreed|disputed), pack_fields{} (schema S1)
    disputed.jsonl      the rows the two passes disagree on            (``_id`` d<line>)
    review_queue.jsonl  pipeline-vs-label rows sent to a reviewer      (``_id`` r<line>)
    review.jsonl        OPTIONAL — the independent review (T-0), one decision per row
    images/<file>       the original image bytes (``--input original``)
    shrunk/<file>       the bytes production stored after its resize (``--input shrunk``)

A golden has PARTITIONS (:data:`PARTITIONS`) under the one prefix: ``v1`` (the 82 images
above, the gate) and ``added`` (images the R-8 skill labels later, append-only, the
held-out of OQ-4) — the same five files with the suffix ``_added`` (``items_added.jsonl``
…). Both share ``images/`` and ``shrunk/`` (keys never collide), and one partition is read
by the same rules as the other; extra columns (``round``) are ignored.

Only ``status == "agreed"`` label values enter a denominator (:mod:`.ocr_golden_score`); a
review decision turns a row agreed (``keep`` / ``set`` / ``A`` / ``B`` / ``golden`` /
``pipeline``) or keeps it out (``drop`` / ``undecidable``). An unknown decision, a row
that names nothing, or two decisions that disagree on one value fail loud
(:class:`GoldenError`): a review that silently half-applies would move the gate.

The fields an image is read for are the pack's own: the ``document_image_extract`` step
of ``pack_workflow`` in ``workforce_seed/packs`` (the tree the image under test ships),
the one whose field names are the label's ``pack_fields`` names.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .ocr_golden_norm import norm

#: partition → file-name suffix (spec R-8, OQ-4). ``v1`` is the default everywhere.
PARTITIONS = {"v1": "", "added": "_added"}
DEFAULT_PARTITION = "v1"
_STEMS = ("items", "labels", "disputed", "review_queue")


def golden_files(partition: str = DEFAULT_PARTITION) -> dict[str, str]:
    """``{stem: file name}`` of ``partition`` (stems ``items labels disputed review_queue
    review``); an unknown partition fails loud."""
    if partition not in PARTITIONS:
        raise GoldenError(f"unknown golden partition {partition!r} (one of {sorted(PARTITIONS)})")
    sfx = PARTITIONS[partition]
    return {stem: f"{stem}{sfx}.jsonl" for stem in (*_STEMS, "review")}


def items_file(partition: str = DEFAULT_PARTITION) -> str:
    return golden_files(partition)["items"]


INPUT_DIRS = {"shrunk": ("shrunk", "shrunk_file"), "original": ("images", "image_file")}
#: The pack skill whose step reads the fields on the image (op ``extract``, image input).
IMAGE_FIELDS_SKILL = "document_image_extract"
PACKS_DIR = Path(__file__).resolve().parents[2] / "workforce_seed" / "packs"
#: decision → what it does to the value it names (see module docstring)
_AGREE = frozenset({"keep", "set", "A", "B", "golden", "pipeline"})
_EXCLUDE = frozenset({"drop", "undecidable"})
REVIEW_DECISIONS = _AGREE | _EXCLUDE


class GoldenError(ValueError):
    """The golden (or its review) cannot be read as written — never scored around."""


GOLDEN_FILES = tuple(golden_files()[s] for s in _STEMS)
REVIEW_FILE = golden_files()["review"]


@dataclass
class Golden:
    items: dict[str, dict[str, Any]]
    labels: dict[str, dict[str, Any]]
    sha256: dict[str, str]
    review: dict[str, Any] = field(default_factory=dict)
    partition: str = DEFAULT_PARTITION


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise GoldenError(f"{path.name}:{n}: not JSON ({exc.msg})") from exc
    return rows


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def renormalize_agreed(labels: dict[str, dict]) -> int:
    """Recompute ``value_norm`` of every agreed generic field from its ``value`` with the
    CURRENT :func:`norm` (R-13): the stored value was written by the rules of labelling
    time, so a scorer fix would otherwise reach only the fields review touched. One
    normaliser for both sides. Returns how many stored values changed."""
    changed = 0
    for label in labels.values():
        for f in label.get("fields") or []:
            if f.get("status") != "agreed":
                continue
            value_norm = norm(f.get("kind"), f.get("value"))
            changed += value_norm != f.get("value_norm")
            f["value_norm"] = value_norm
    return changed


def load_golden(golden_dir: Path, *, use_review: bool = True,
                partition: str = DEFAULT_PARTITION) -> Golden:
    """Partition ``partition`` of the golden at ``golden_dir``, its review file applied
    when present. ``sha256`` is keyed by the partition's own file names."""
    names = golden_files(partition)
    required = [names[s] for s in _STEMS]
    missing = [n for n in required if not (golden_dir / n).is_file()]
    if missing:
        raise GoldenError(f"golden {golden_dir} ({partition}) lacks {missing}")
    items = {r["key"]: r for r in read_jsonl(golden_dir / names["items"])}
    labels = {r["key"]: r for r in read_jsonl(golden_dir / names["labels"])}
    unknown = sorted(set(labels) - set(items))
    if unknown:
        raise GoldenError(f"labels for {len(unknown)} key(s) not in {names['items']}")
    sha = {n: file_sha256(golden_dir / n) for n in required}
    renormalize_agreed(labels)
    review: dict[str, Any] = {"applied": False}
    review_path = golden_dir / names["review"]
    if use_review and review_path.is_file():
        sha[names["review"]] = file_sha256(review_path)
        review = apply_review(labels, read_jsonl(golden_dir / names["disputed"]),
                              read_jsonl(golden_dir / names["review_queue"]),
                              read_jsonl(review_path))
    return Golden(items=items, labels=labels, sha256=sha, review=review, partition=partition)


# ── review (T-0) ─────────────────────────────────────────────────────────────

def _target(row: dict[str, Any], disputed: list[dict], queue: list[dict]) -> dict[str, Any]:
    rid = str(row.get("_id") or "")
    table = {"d": disputed, "r": queue}.get(rid[:1])
    if table is None or not rid[1:].isdigit() or int(rid[1:]) >= len(table):
        raise GoldenError(f"review row {rid!r} names no disputed (d<n>) / queue (r<n>) row")
    target = table[int(rid[1:])]
    if target.get("key") != row.get("key"):
        raise GoldenError(f"review row {rid}: key differs from the row it decides")
    return target


def _pass_value(decision: str, target: dict[str, Any], label_value: Any,
                label_value_b: Any, review_value: Any) -> Any:
    """The raw value an agreeing decision keeps (before normalisation)."""
    if decision == "set":
        if review_value is None:
            raise GoldenError("review decision 'set' carries no value")
        return review_value
    if decision in ("A", "B"):
        if "A" in target or "B" in target:
            return target.get(decision)
        return label_value if decision == "A" else label_value_b
    if decision == "pipeline":
        if "pipeline" not in target:
            raise GoldenError("review decision 'pipeline' on a row with no pipeline value")
        return target["pipeline"]
    return label_value  # keep / golden: the label as written


def _decide_generic(label: dict, target: dict, decision: str, value: Any) -> tuple:
    kind, raw = target.get("kind"), target.get("value")
    fields = label.get("fields") or []
    index = next((i for i, f in enumerate(fields) if f.get("status") == "disputed"
                  and f.get("kind") == kind and f.get("value") == raw), None)
    if index is None:
        raise GoldenError(f"review: disputed field of kind {kind!r} not in the label")
    if decision in _EXCLUDE:
        return ("field", index), None
    if decision not in ("keep", "set"):
        raise GoldenError(f"review decision {decision!r} does not apply to a generic field")
    if decision == "set" and value is None:
        raise GoldenError("review decision 'set' carries no value")
    hit = fields[index]
    hit["value_norm"] = norm(kind, value if decision == "set" else raw)
    hit["status"] = "agreed"
    return ("field", index), hit["value_norm"]


def _decide_pack(label: dict, name: str, target: dict, decision: str, value: Any) -> tuple:
    pack = (label.get("pack_fields") or {}).get(name)
    if pack is None:
        raise GoldenError(f"review: pack field {name!r} not in the label")
    if decision in _EXCLUDE:
        pack["status"] = "excluded"
        return ("pack", name), None
    raw = _pass_value(decision, target, pack.get("value"), pack.get("value_B"), value)
    pack["value_norm"] = norm(pack["kind"], raw)
    pack["status"] = "agreed"
    return ("pack", name), pack["value_norm"]


def _decide_doc_type(label: dict, target: dict, decision: str, value: Any) -> tuple:
    if decision in _EXCLUDE:
        return ("doc_type", None), label.get("doc_type")
    raw = _pass_value(decision, target, label.get("doc_type"), label.get("doc_type_B"), value)
    label["doc_type"], label["doc_type_agreed"] = raw, True
    return ("doc_type", None), raw


def _review_order(row: dict[str, Any]) -> tuple[str, int]:
    rid = str(row.get("_id") or "")
    return rid[:1], int(rid[1:]) if rid[1:].isdigit() else -1


def apply_review(labels: dict[str, dict], disputed: list[dict], queue: list[dict],
                 rows: Iterable[dict]) -> dict[str, Any]:
    """Apply ``review.jsonl`` to ``labels`` IN PLACE; returns counts per decision."""
    counts: dict[str, int] = {}
    seen: dict[tuple, Any] = {}
    for row in sorted(rows, key=_review_order):
        decision = row.get("decision")
        if decision not in REVIEW_DECISIONS:
            raise GoldenError(f"review row {row.get('_id')}: unknown decision {decision!r}")
        target = _target(row, disputed, queue)
        label = labels.get(row["key"])
        if label is None:
            raise GoldenError(f"review row {row.get('_id')}: key has no label")
        what, value = target.get("what"), row.get("value")
        if "pipeline" in target:  # a pipeline-vs-label queue row: names one pack field
            slot, out = _decide_pack(label, str(target.get("field")), target, decision, value)
        elif what == "field":
            slot, out = _decide_generic(label, target, decision, value)
        elif what == "pack_field":
            slot, out = _decide_pack(label, str(target.get("name")), target, decision, value)
        elif what == "doc_type":
            slot, out = _decide_doc_type(label, target, decision, value)
        else:
            raise GoldenError(f"review row {row.get('_id')}: cannot tell what it decides")
        slot = (row["key"], *slot)
        if slot in seen and seen[slot] != out:
            raise GoldenError(f"review rows disagree on {slot[1]} {slot[2]} of one image")
        seen[slot] = out
        counts[decision] = counts.get(decision, 0) + 1
    return {"applied": True, "rows": sum(counts.values()), "by_decision": dict(sorted(
        counts.items()))}


# ── pack fields ──────────────────────────────────────────────────────────────

def _workflows(packs_dir: Path) -> Iterable[tuple[str, dict[str, Any]]]:
    for path in sorted(packs_dir.glob("*.json")):
        pack = json.loads(path.read_text(encoding="utf-8"))
        for wf in pack.get("workflows") or []:
            yield path.name, wf


def pack_fields(pack_workflow: str, names: Iterable[str], *,
                packs_dir: Path = PACKS_DIR) -> dict[str, Any]:
    """``{pack, workflow, version, step_id, fields, code_candidates}`` of the image-read step
    of ``pack_workflow`` (``<workflow id>[.<tenant>]``) whose field names are ``names``;
    ``code_candidates`` = the step binds that input (the ticket's codes, R-5 source c)."""
    wf_id = pack_workflow.split(".", 1)[0]
    want = set(names)
    found = []
    for pack_file, wf in _workflows(packs_dir):
        if wf.get("id") != wf_id:
            continue
        for step in (wf.get("definition") or {}).get("steps") or []:
            if (step.get("skill_ref") or {}).get("skill_id") != IMAGE_FIELDS_SKILL:
                continue
            fields = (step.get("params") or {}).get("fields") or []
            if {f.get("name") for f in fields} == want:
                found.append({"pack": pack_file, "workflow": wf_id,
                              "version": wf.get("version"), "step_id": step.get("id"),
                              "fields": fields, "code_candidates":
                              "code_candidates" in (step.get("inputs") or {})})
    if len({json.dumps([f["fields"], f["code_candidates"]], sort_keys=True)
            for f in found}) != 1:
        raise GoldenError(f"{pack_workflow}: {len(found)} {IMAGE_FIELDS_SKILL} step(s) read "
                          "exactly the labelled fields (need one field list)")
    return found[0]


# ── object store (in the Job: the golden bucket, read only) ─────────────────

def split_s3_uri(uri: str) -> tuple[str, str]:
    if not uri.startswith("s3://"):
        raise GoldenError(f"golden uri must be s3://bucket/prefix/, got {uri!r}")
    bucket, _, prefix = uri[len("s3://"):].partition("/")
    if not bucket or not prefix:
        raise GoldenError(f"golden uri must be s3://bucket/prefix/, got {uri!r}")
    return bucket, prefix.rstrip("/") + "/"


def fetch_golden(client: Any, uri: str, dest: Path, *,
                 partition: str = DEFAULT_PARTITION) -> list[str]:
    """Download the JSONL files of ``partition`` (and its review file when there) under
    ``dest``."""
    bucket, prefix = split_s3_uri(uri)
    names = golden_files(partition)
    dest.mkdir(parents=True, exist_ok=True)
    got = []
    for name in (*(names[s] for s in _STEMS), names["review"]):
        try:
            body = client.get_object(Bucket=bucket, Key=prefix + name)["Body"].read()
        except Exception as exc:  # noqa: BLE001 — the optional file may be absent; re-raised
            if name == names["review"] and "NoSuchKey" in type(exc).__name__ + str(exc):
                continue
            raise GoldenError(f"cannot read {uri}{name}: {type(exc).__name__}") from exc
        path = dest / name
        path.write_bytes(body)
        path.chmod(0o600)
        got.append(name)
    return got


def image_key(uri: str, item: dict[str, Any], input_kind: str) -> tuple[str, str]:
    """``(bucket, key)`` of the bytes ``item`` is read from under ``--input input_kind``."""
    bucket, prefix = split_s3_uri(uri)
    folder, column = INPUT_DIRS[input_kind]
    name = Path(str(item.get(column) or "")).name
    if not name:
        raise GoldenError(f"item {item.get('key')}: no {column}")
    return bucket, f"{prefix}{folder}/{name}"


__all__ = ["DEFAULT_PARTITION", "GOLDEN_FILES", "Golden", "GoldenError", "IMAGE_FIELDS_SKILL",
           "INPUT_DIRS", "PARTITIONS", "REVIEW_DECISIONS", "REVIEW_FILE", "apply_review",
           "fetch_golden", "file_sha256", "golden_files", "image_key", "items_file",
           "load_golden", "pack_fields", "read_jsonl", "split_s3_uri"]
