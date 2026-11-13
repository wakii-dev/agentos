"""R-7 (spec tax-reconciliation-onboarding): a file a machine step downloaded becomes
the table the skill reads — through the canonical reader — and a bad file stops at
that step.

Synthetic fixtures only (no real tax data): three "tax" exports + one "BI" export,
small enough to count by hand. The object store is faked at the ONE gateway every
reader goes through (``services.infra.s3_client.get_s3_client``), so the real
``load_download_frame`` → ``csv_io`` path runs unchanged.

Red when reverted:

* drop the ``resolve_device_recording_fetch_data`` call from
  ``recording_fetch.resolve_browser_recording_fetch_data`` → the device op has no
  data and the fetch raises ``FetchNotAvailable`` (``test_device_object_key_*``);
* drop ``sniff_suffix`` from ``load_device_table`` → a key with no suffix fails
  "unsupported type" (``test_a_download_without_a_filename_is_typed_by_its_bytes``);
* drop the empty-frame guard → an empty export passes on as a table.
"""
from __future__ import annotations

import asyncio
import io

import pandas as pd
import pytest

from services.runtime.activities import device_download
from services.runtime.activities.recording_fetch import resolve_browser_recording_fetch_data
from services.runtime.ai.device_step import DEVICE_OBJECT_KEY_INPUT
from services.runtime.operations.base import OperationError
from services.runtime.operations.fetch import FetchNotAvailable
from services.runtime.specs.interpreter import Interpreter

_NO_CODE_GEN = {"escape_hatch": False, "custom_python": None}


class _FakeS3:
    """Objects by key; honours ``Range`` like S3 does."""

    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = objects

    def get_object(self, Bucket: str, Key: str, Range: str | None = None) -> dict:  # noqa: N803
        body = self.objects[Key]
        if Range:
            start, end = Range.split("=", 1)[1].split("-")
            body = body[int(start):int(end) + 1]
        return {"Body": io.BytesIO(body), "ContentType": None}


@pytest.fixture
def s3(monkeypatch):
    objects: dict[str, bytes] = {}
    fake = _FakeS3(objects)
    monkeypatch.setattr("services.infra.s3_client.get_s3_client", lambda: fake)
    monkeypatch.setattr("services.api.config_infra.get_s3_bucket_if_set", lambda: "agentos-test")
    return objects


def _xlsx(frame: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    frame.to_excel(buf, index=False)
    return buf.getvalue()


def _csv(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")


def _device_spec(skill_id: str, output: str, filename: str | None = None) -> dict:
    params = {"source": "recording", "access_method": "device_recording",
              "recording_id": "rec_portal", "dynamic_params": {"mst": skill_id}}
    if filename:
        params["filename"] = filename
    return {
        "skill_id": skill_id, "name": skill_id, "skill_type": "fetch", "mission": "tải file",
        "inputs": [], "outputs": [{"name": output, "type": "table"}],
        "operations": [{"id": output, "kind": "fetch", "params": params}],
        "acceptance_criteria": [], "code_gen": dict(_NO_CODE_GEN), "version": 1,
    }


async def _table_from_device(spec: dict, object_key: str) -> pd.DataFrame:
    """What `run_skill_spec` does for a device skill: resolve, then interpret."""
    fetch = await resolve_browser_recording_fetch_data(
        spec, {}, run_id="run_t", task_id=spec["skill_id"],
        inputs={DEVICE_OBJECT_KEY_INPUT: object_key}, store=None)
    result = await Interpreter().run_skill_spec(spec, {}, extra=dict(fetch))
    return result.outputs[spec["outputs"][0]["name"]]


# Three tax files (one per tax code) and the BI export — invoice no + amount.
TAX = [
    pd.DataFrame({"so_hd": ["HD1", "HD2"], "tien": [100, 200]}),
    pd.DataFrame({"so_hd": ["HD3"], "tien": [300]}),
    pd.DataFrame({"so_hd": ["HD4", "HD5"], "tien": [400, 500]}),
]
BI = pd.DataFrame({"so_hd": ["HD1", "HD2", "HD3", "HD4", "HD6"],
                   "tien": [100, 250, 300, 400, 600]})


def test_device_object_keys_become_tables_and_merge_then_reconcile_consumes_them(s3):
    """3 tax xlsx + 1 BI csv from four machine steps ⇒ merge(3) ⇒ reconcile vs BI.

    Hand count: HD1 HD3 HD4 match · HD2 amount differs · HD5 only in tax ·
    HD6 only in BI.
    """
    keys = []
    for i, frame in enumerate(TAX, start=1):
        key = f"edge/fptshop/run_t/tai_mst_{i}__device/thue-{i}.xlsx"
        s3[key] = _xlsx(frame)
        keys.append(key)
    s3["edge/fptshop/run_t/tai_bi__device/bi.csv"] = _csv(BI)

    async def scenario():
        tables = [await _table_from_device(_device_spec(f"tai_mst_{i}", f"thue_{i}"), key)
                  for i, key in enumerate(keys, start=1)]
        bi = await _table_from_device(_device_spec("tai_bi", "bi"),
                                      "edge/fptshop/run_t/tai_bi__device/bi.csv")
        recon_spec = {
            "skill_id": "doi_soat", "name": "đối soát", "skill_type": "reconcile",
            "mission": "gộp rồi đối soát",
            "inputs": [{"name": f"thue_{i}", "type": "table", "source": "skill"} for i in (1, 2, 3)]
            + [{"name": "bi", "type": "table", "source": "skill"}],
            "outputs": [{"name": "ket_qua", "type": "table"}],
            "operations": [
                {"id": "thue_gop", "kind": "merge", "input_ref": ["thue_1", "thue_2", "thue_3"],
                 "params": {"mode": "concat", "expected_parts": 3, "on_missing_part": "fail"}},
                {"id": "ket_qua", "kind": "reconcile",
                 "params": {"left_ref": "thue_gop", "right_ref": "bi", "key": ["so_hd"],
                            "compare_fields": ["tien"], "tolerance": 0, "on_mismatch": "flag"}},
            ],
            "acceptance_criteria": [], "code_gen": dict(_NO_CODE_GEN), "version": 1,
        }
        inputs = {f"thue_{i}": t for i, t in enumerate(tables, start=1)} | {"bi": bi}
        return tables, await Interpreter().run_skill_spec(recon_spec, inputs)

    tables, result = asyncio.run(scenario())
    assert [len(t) for t in tables] == [2, 1, 2]
    out = result.outputs["ket_qua"]
    status = dict(zip(out["so_hd"], out["_match"]))
    assert status == {"HD1": "match", "HD2": "mismatch", "HD3": "match", "HD4": "match",
                      "HD5": "missing_right", "HD6": "missing_left"}


def test_without_the_device_resolver_the_fetch_has_no_data(s3, monkeypatch):
    """The revert guard, stated directly: the device op's data comes ONLY from the
    machine step's object key."""
    s3["k.csv"] = _csv(BI)
    monkeypatch.setattr(device_download, "device_fetch_ops", lambda spec: [])

    with pytest.raises(FetchNotAvailable):
        asyncio.run(_table_from_device(_device_spec("tai_bi", "bi"), "k.csv"))


def test_a_download_without_a_filename_is_typed_by_its_bytes(s3):
    """The machine step declared no filename ⇒ the key ends in `output.bin`; the
    workbook is still read as a workbook."""
    key = "edge/fptshop/run_t/tai_mst_1__device/output.bin"
    s3[key] = _xlsx(TAX[0])
    frame = asyncio.run(_table_from_device(_device_spec("tai_mst_1", "thue_1"), key))
    assert list(frame["so_hd"]) == ["HD1", "HD2"]


@pytest.mark.parametrize("body, needle", [
    (b"<!DOCTYPE html><html><body>Phien dang nhap het han</body></html>", "HTML"),
    (b"%PDF-1.7 ...", "PDF"),
    (b"", "rỗng"),
    (b"\x00\x01\x02\x03binary", "nhị phân"),
])
def test_a_file_that_is_not_a_table_fails_at_that_step(s3, body, needle):
    key = "edge/fptshop/run_t/tai_mst_1__device/output.bin"
    s3[key] = body
    with pytest.raises(OperationError) as excinfo:
        asyncio.run(_table_from_device(_device_spec("tai_mst_1", "thue_1"), key))
    assert needle in str(excinfo.value)


def test_a_corrupt_workbook_fails_loud(s3):
    """Named .xlsx but the bytes are not a workbook — the reader's error, at the step."""
    key = "edge/fptshop/run_t/tai_mst_1__device/thue.xlsx"
    s3[key] = b"PK\x03\x04 this is not really a workbook"
    with pytest.raises(OperationError):
        asyncio.run(_table_from_device(_device_spec("tai_mst_1", "thue_1"), key))


def test_an_export_with_no_rows_is_never_passed_on(s3):
    key = "edge/fptshop/run_t/tai_mst_1__device/thue.csv"
    s3[key] = b"so_hd,tien\n"
    with pytest.raises(OperationError) as excinfo:
        asyncio.run(_table_from_device(_device_spec("tai_mst_1", "thue_1"), key))
    assert "không có dòng" in str(excinfo.value)


def test_a_wired_step_that_returned_no_file_fails_instead_of_simulating(s3):
    spec = _device_spec("tai_mst_1", "thue_1")
    with pytest.raises(OperationError):
        asyncio.run(resolve_browser_recording_fetch_data(
            spec, {}, run_id="r", task_id="t", inputs={DEVICE_OBJECT_KEY_INPUT: None},
            store=None))


def test_a_trial_without_a_machine_step_is_left_to_simulate(s3):
    """No wiring (trial / dev run) ⇒ no fabricated table: the op honestly has no data."""
    spec = _device_spec("tai_mst_1", "thue_1")
    fetch = asyncio.run(resolve_browser_recording_fetch_data(
        spec, {}, run_id="r", task_id="t", inputs={}, store=None))
    assert "thue_1" not in (fetch.get("fetch_data") or {})
