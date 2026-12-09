"""ocr-core-quality T-1b — the OCR golden runner reads partition ``added`` (R-8, OQ-4).

Fixtures ``fixtures/ocr_golden/*_added.jsonl`` are synthetic and PII-free: two fake images
of round 1 (``add1`` read for pack fields, ``add2`` text only, its one generic field
disputed and kept by ``review_added.jsonl``). Every test here is red when the partition
change is reverted (no ``partition=`` / ``--partition``, fixed ``items.jsonl`` names).
"""
from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest

from services.runtime.ai.eval import ocr_golden_report as report
from services.runtime.ai.eval import ocr_golden_run as run
from services.runtime.ai.eval import ocr_golden_score as sc
from services.runtime.ai.eval.ocr_golden_data import (
    GoldenError, fetch_golden, file_sha256, golden_files, load_golden, read_jsonl,
)

FIXTURES = Path(__file__).parent / "fixtures" / "ocr_golden"
ADDED = ("items_added.jsonl", "labels_added.jsonl", "disputed_added.jsonl",
         "review_queue_added.jsonl")


def _golden(tmp_path: Path, *, review: bool = True) -> Path:
    """Both partitions side by side, as on MinIO (one prefix)."""
    g = tmp_path / "golden"
    skip = ["results.jsonl", "results_added.jsonl"] + ([] if review else ["review_added.jsonl"])
    shutil.copytree(FIXTURES, g, ignore=shutil.ignore_patterns(*skip))
    return g


def _run_dir(tmp_path: Path, meta: dict | None, name: str = "run") -> Path:
    r = tmp_path / name
    r.mkdir()
    shutil.copy(FIXTURES / "results_added.jsonl", r / "results.jsonl")
    if meta is not None:
        (r / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    return r


def _scores(run_dir: Path) -> dict:
    return json.loads((run_dir / "scores.json").read_text(encoding="utf-8"))


# ── data: load / fetch ───────────────────────────────────────────────────────


def test_partition_file_names_carry_the_added_suffix():
    assert golden_files("v1") == {
        "items": "items.jsonl", "labels": "labels.jsonl", "disputed": "disputed.jsonl",
        "review_queue": "review_queue.jsonl", "review": "review.jsonl"}
    assert golden_files("added") == {
        "items": "items_added.jsonl", "labels": "labels_added.jsonl",
        "disputed": "disputed_added.jsonl", "review_queue": "review_queue_added.jsonl",
        "review": "review_added.jsonl"}
    with pytest.raises(GoldenError, match="unknown golden partition"):
        golden_files("v2")


def test_load_golden_added_reads_only_the_added_files(tmp_path):
    g = _golden(tmp_path)
    added = load_golden(g, use_review=False, partition="added")
    assert added.partition == "added"
    assert sorted(added.items) == sorted(added.labels) == ["add1", "add2"]
    assert sorted(added.sha256) == sorted(ADDED)
    assert added.sha256["items_added.jsonl"] == file_sha256(g / "items_added.jsonl")
    v1 = load_golden(g, use_review=False)                  # default stays v1, untouched
    assert v1.partition == "v1" and sorted(v1.items) == ["img1", "img2", "img3", "img4"]
    assert "items_added.jsonl" not in v1.sha256


def test_an_added_partition_missing_a_file_fails_loud(tmp_path):
    g = _golden(tmp_path)
    (g / "review_queue_added.jsonl").unlink()     # the loader needs the (empty) queue file
    with pytest.raises(GoldenError, match=r"\(added\) lacks \['review_queue_added.jsonl'\]"):
        load_golden(g, partition="added")


def test_the_added_review_applies_with_its_round_column(tmp_path):
    g = _golden(tmp_path)
    golden = load_golden(g, partition="added")
    assert golden.review == {"applied": True, "rows": 1, "by_decision": {"keep": 1}}
    assert "review_added.jsonl" in golden.sha256
    ref = golden.labels["add2"]["fields"][0]
    assert (ref["status"], ref["value_norm"]) == ("agreed", "FT9001")
    # the v1 review file never leaks into the added partition (and vice versa)
    assert load_golden(g, partition="v1").review == {"applied": False}


class _Bucket:
    """``get_object`` like boto3 on MinIO: an absent key raises ``NoSuchKey``."""

    class NoSuchKey(Exception):
        pass

    def __init__(self, files: dict[str, bytes]):
        self.files, self.asked = files, []

    def get_object(self, *, Bucket: str, Key: str) -> dict:
        self.asked.append((Bucket, Key))
        if Key not in self.files:
            raise self.NoSuchKey(f"NoSuchKey: {Key}")
        return {"Body": io.BytesIO(self.files[Key])}


def _bucket(prefix: str, names: list[str]) -> _Bucket:
    return _Bucket({prefix + n: (FIXTURES / n).read_bytes() for n in names})


def test_fetch_golden_added_downloads_the_added_files_under_the_shared_prefix(tmp_path):
    client = _bucket("ocr-golden/v1/", [*ADDED, "review_added.jsonl", "items.jsonl"])
    got = fetch_golden(client, "s3://agentos-eval/ocr-golden/v1/", tmp_path / "g",
                       partition="added")
    assert got == [*ADDED, "review_added.jsonl"]
    assert {k for _, k in client.asked} == {f"ocr-golden/v1/{n}" for n in got}
    assert not (tmp_path / "g" / "items.jsonl").exists()
    # the optional review file may be absent; a required one may not
    no_review = _bucket("ocr-golden/v1/", list(ADDED))
    assert fetch_golden(no_review, "s3://agentos-eval/ocr-golden/v1/", tmp_path / "h",
                        partition="added") == list(ADDED)
    with pytest.raises(GoldenError, match="labels_added.jsonl"):
        fetch_golden(_bucket("ocr-golden/v1/", ["items_added.jsonl"]),
                     "s3://agentos-eval/ocr-golden/v1/", tmp_path / "i", partition="added")


# ── runner: --partition → run.json ──────────────────────────────────────────


class _NoopSandbox:
    def __init__(self, client: _Bucket):
        self.raw_s3, self.ledger = client, {"put_object_skipped": 0}

    def install(self, db_url: str) -> None:
        pass


def test_runner_partition_flag_fetches_added_and_records_it_in_run_json(tmp_path, monkeypatch):
    client = _bucket("ocr-golden/v1/", [*ADDED, "review_added.jsonl"])
    monkeypatch.setattr(run, "Sandbox", lambda: _NoopSandbox(client))
    monkeypatch.setattr(run, "_fields_for", lambda golden: {})
    out, gdir = tmp_path / "out", tmp_path / "g"
    assert run.main(["--golden", "s3://agentos-eval/ocr-golden/v1/", "--golden-dir", str(gdir),
                     "--out", str(out), "--partition", "added", "--limit", "0"]) == 0
    meta = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert meta["partition"] == "added"
    assert meta["golden_sha256"]["items_added.jsonl"] == file_sha256(
        FIXTURES / "items_added.jsonl")
    assert "items.jsonl" not in meta["golden_sha256"]
    assert run.build_parser().parse_args(
        ["--golden", "s3://b/p/", "--golden-dir", "g", "--out", "o"]).partition == "v1"


# ── scorer: partition, sha, held-out ─────────────────────────────────────────


def _added_meta(**over) -> dict:
    meta = {"run_id": "added-r1", "partition": "added", "input": "shrunk",
            "golden_sha256": {"items_added.jsonl": file_sha256(FIXTURES / "items_added.jsonl")}}
    meta.update(over)
    return meta


def test_scorer_scores_the_added_partition_on_its_own_labels(tmp_path):
    g, out = _golden(tmp_path), _run_dir(tmp_path, _added_meta())
    rc = sc.main(["--golden", str(g), "--run", str(out), "--partition", "added"])
    s = _scores(out)
    # R-7 gates unchanged: no RSA screen in this partition ⇒ k4_rsa_recall None ⇒ fails
    assert rc == 1
    assert [g["metric"] for g in s["gates"] if not g["pass"]] == ["k4_rsa_recall"]
    assert s["partition"] == "added" and s["run"]["partition"] == "added"
    assert s["metrics"]["images"] == 2
    # add1 order_code + amount found · add2 FT9001 (agreed by the review) found
    assert s["metrics"]["recall_fields"] == [3, 3]
    assert (s["extract_all"]["correct"], s["extract_all"]["true_null"]) == (2, 2)
    assert s["metrics"]["k1_accepted_precision"] == 1.0
    assert s["thresholds"] == sc.THRESHOLDS
    assert s["heldout"] == sc.HELDOUT_NOTE                 # 2 images < 20
    assert s["review"]["applied"] is True


@pytest.mark.parametrize("partition,meta,message", [
    ("added", {"partition": "v1", "golden_sha256": {}}, "partition 'v1', scored on 'added'"),
    ("added", {"golden_sha256": {"items.jsonl": "0" * 64}}, "partition 'v1'"),  # pre-T-1b run
    ("v1", {"partition": "added"}, "partition 'added', scored on 'v1'"),
    ("added", {"partition": "added", "golden_sha256": {"items_added.jsonl": "0" * 64}},
     "items_added.jsonl sha256 differs"),
])
def test_a_run_of_another_partition_or_items_file_exits_2(tmp_path, capsys, partition, meta,
                                                         message):
    g, out = _golden(tmp_path), _run_dir(tmp_path, meta)
    assert sc.main(["--golden", str(g), "--run", str(out), "--partition", partition]) == 2
    assert message in capsys.readouterr().err
    assert not (out / "scores.json").exists()


def test_a_v1_sha_in_an_added_run_is_not_compared_to_the_added_items(tmp_path):
    """The sha check reads the items file OF THE PARTITION, never ``items.jsonl``."""
    g = _golden(tmp_path)
    out = _run_dir(tmp_path, _added_meta(golden_sha256={
        "items.jsonl": "0" * 64,
        "items_added.jsonl": file_sha256(FIXTURES / "items_added.jsonl")}))
    assert sc.main(["--golden", str(g), "--run", str(out), "--partition", "added"]) == 1
    assert _scores(out)["partition"] == "added"


def _grow_added(g: Path, n: int) -> None:
    """``n`` synthetic text-only images in the added partition (no pack, one code each)."""
    items, labels = [], []
    for i in range(n):
        key = f"syn{i:02d}"
        items.append({"key": key, "round": 2, "tenant": "tenant_test", "mime": "image/png",
                      "filenames": [f"{key}.png"], "image_file": f"{key}.png",
                      "shrunk_file": f"{key}.png", "pack_workflow": None,
                      "workflow": "wf_test_text_only.tenant_test"})
        labels.append({"key": key, "round": 2, "workflow": "wf_test_text_only.tenant_test",
                       "doc_type": "other", "fields": [
                           {"name": "order_number", "kind": "order_number", "value": str(i),
                            "value_norm": str(i), "status": "agreed"}]})
    for name, rows in (("items_added.jsonl", items), ("labels_added.jsonl", labels)):
        (g / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    for name in ("disputed_added.jsonl", "review_queue_added.jsonl"):
        (g / name).write_text("", encoding="utf-8")


@pytest.mark.parametrize("n,independent", [(19, False), (20, True), (23, True)])
def test_heldout_line_names_the_added_partition_from_twenty_images(tmp_path, n, independent):
    g = _golden(tmp_path, review=False)
    _grow_added(g, n)
    added = load_golden(g, partition="added")
    note = sc.heldout_note(added)
    if independent:
        assert note == f"held-out độc lập: added ({n} ảnh, không dùng chọn tham số)"
    else:
        assert note == sc.HELDOUT_NOTE
    assert sc.HELDOUT_MIN_IMAGES == 20


def test_a_large_v1_golden_is_never_called_held_out(tmp_path):
    g = _golden(tmp_path, review=False)
    _grow_added(g, 25)
    for stem in ("items", "labels", "disputed", "review_queue"):
        shutil.copy(g / f"{stem}_added.jsonl", g / f"{stem}.jsonl")
    assert sc.heldout_note(load_golden(g, partition="v1")) == sc.HELDOUT_NOTE


def test_scores_and_report_carry_the_held_out_line_of_the_partition(tmp_path):
    g = _golden(tmp_path, review=False)
    _grow_added(g, 20)
    out = tmp_path / "run"
    out.mkdir()
    records = [{"key": r["key"], "ocr_text": f"So don {r['fields'][0]['value']}",
                "calls": [{"feature": "kb.ocr", "status": "success", "latency_ms": 500,
                           "in": 500, "out": 40}]}
               for r in read_jsonl(g / "labels_added.jsonl")]
    (out / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records),
                                       encoding="utf-8")
    (out / "run.json").write_text(json.dumps({"run_id": "added-r2", "partition": "added"}))
    sc.main(["--golden", str(g), "--run", str(out), "--partition", "added"])
    line = "held-out độc lập: added (20 ảnh, không dùng chọn tham số)"
    assert _scores(out)["heldout"] == line
    assert report.main(["--run", str(out)]) == 0
    page = (out / "report.html").read_text(encoding="utf-8")
    assert line in page and sc.HELDOUT_NOTE not in page
    assert "partition added" in page
