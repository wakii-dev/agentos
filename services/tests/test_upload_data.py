"""Upload→DataFrame bridge (``specs/upload_data``) — the run-side twin of the browser
download bridge.

Proves: a ``source:"upload"`` input (MinIO key / local path) is materialized into the
DataFrame shape the ops expect BEFORE the interpreter runs — turning the original
``merge cannot interpret input of type str`` crash into a real merged frame; shape is
driven by declared type (``table``→1 frame, ``file[]``→list); fail-loud on nothing
readable; LFI-bounded local read (only under ``UPLOAD_DIR``); and non-upload inputs are
left untouched.
"""

import asyncio
import uuid

import pandas as pd
import pytest

from services.api.config import UPLOAD_DIR
from services.runtime.operations.base import OperationError
from services.runtime.specs.interpreter import Interpreter
from services.runtime.specs.upload_data import (
    _is_safe_local_upload,
    _read_local,
    _upload_input_names,
    materialize_upload_inputs,
)


def _upload_spec(itype="table"):
    """A form_upload-style worker: one source:"upload" input consumed by a concat merge —
    exactly the ingest shape the bug crashed on."""
    return {
        "skill_id": "ingest", "name": "An Nhận Tệp", "skill_type": "form_upload",
        "mission": "nhận tệp", "version": 1,
        "inputs": [{"name": "up", "type": itype, "source": "upload", "required": True}],
        "outputs": [{"name": "up_data", "type": "table"}],
        "operations": [{"id": "op_ingest", "kind": "merge", "input_ref": "up",
                        "params": {"mode": "concat"}}],
    }


def _fetch_upload_spec(itype="table"):
    """A canonical fetch-upload worker: the op looks up the declared input by name."""
    return {
        "skill_id": "ingest", "name": "An Nhận Tệp", "skill_type": "form_upload",
        "mission": "nhận tệp", "version": 1,
        "inputs": [{"name": "up", "type": itype, "source": "upload", "required": True}],
        "outputs": [{"name": "up_data", "type": itype}],
        "operations": [{"id": "op_fetch", "kind": "fetch",
                        "params": {"source": "upload", "name": "up"}}],
    }


@pytest.fixture()
def upload_file(tmp_path_factory):
    """Write a CSV UNDER ``UPLOAD_DIR`` (the only place a legit upload lives) and yield its
    path; cleaned up after. Bounded local read requires the file to sit under UPLOAD_DIR."""
    d = UPLOAD_DIR / f"pytest_{uuid.uuid4().hex[:8]}"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "cust.csv"
    p.write_text("Tên,Năm sinh\nA,1990\nB,1995\n", encoding="utf-8")
    yield str(p)
    try:
        p.unlink()
        d.rmdir()
    except OSError:
        pass


@pytest.fixture()
def upload_document():
    """Write a Markdown document under the same bounded upload root as production."""
    d = UPLOAD_DIR / f"pytest_{uuid.uuid4().hex[:8]}"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "sample.md"
    p.write_text("# Title\n\nBody", encoding="utf-8")
    yield str(p)
    try:
        p.unlink()
        d.rmdir()
    except OSError:
        pass


# ── _upload_input_names ──────────────────────────────────────────────────────────
class TestUploadInputNames:
    def test_table_is_single(self):
        assert _upload_input_names(_upload_spec("table")) == {"up": False}

    def test_file_array_is_multi(self):
        assert _upload_input_names(_upload_spec("file[]")) == {"up": True}

    def test_non_upload_ignored(self):
        spec = {"inputs": [{"name": "x", "type": "table", "source": "user"},
                           {"name": "y", "type": "table"}]}
        assert _upload_input_names(spec) == {}


# ── LFI gate ───────────────────────────────────────────────────────────────────────
class TestSafeLocalUpload:
    def test_file_under_upload_dir_is_safe(self, upload_file):
        assert _is_safe_local_upload(upload_file) is True

    def test_arbitrary_path_is_unsafe(self):
        # A crafted run-input path outside UPLOAD_DIR must NOT be readable (LFI defense).
        assert _is_safe_local_upload("/etc/hosts") is False
        assert _is_safe_local_upload("/etc/passwd") is False

    def test_nonexistent_is_unsafe(self):
        assert _is_safe_local_upload(str(UPLOAD_DIR / "nope_missing.csv")) is False


# ── _read_local ────────────────────────────────────────────────────────────────────
class TestReadLocal:
    def test_reads_csv(self, upload_file):
        df = _read_local(upload_file)
        assert list(df.columns) == ["Tên", "Năm sinh"] and len(df) == 2

    def test_unsupported_suffix_fails_loud(self):
        with pytest.raises(OperationError):
            _read_local("/tmp/whatever.bin")


# ── materialize_upload_inputs ───────────────────────────────────────────────────────
class TestMaterialize:
    def test_no_upload_input_is_identity(self):
        spec = {"inputs": [{"name": "raw", "type": "table", "source": "user"}]}
        inputs = {"raw": [{"a": 1}]}
        assert materialize_upload_inputs(spec, inputs) is inputs

    def test_dataframe_passthrough(self):
        df = pd.DataFrame({"a": [1]})
        out = materialize_upload_inputs(_upload_spec("table"), {"up": df})
        assert out["up"] is df

    def test_list_of_frames_passthrough_for_file_array(self):
        frames = [pd.DataFrame({"a": [1]}), pd.DataFrame({"a": [2]})]
        out = materialize_upload_inputs(_upload_spec("file[]"), {"up": frames})
        assert out["up"] is frames

    def test_local_path_read_to_single_frame(self, upload_file):
        out = materialize_upload_inputs(_upload_spec("table"), {"up": upload_file})
        assert isinstance(out["up"], pd.DataFrame) and len(out["up"]) == 2

    def test_file_array_reads_to_list(self, upload_file):
        out = materialize_upload_inputs(_upload_spec("file[]"), {"up": [upload_file, upload_file]})
        assert isinstance(out["up"], list) and len(out["up"]) == 2
        assert all(isinstance(f, pd.DataFrame) for f in out["up"])

    def test_nothing_readable_fails_loud(self):
        # A value that resolves to no DataFrame (not a df, not a readable path/key) →
        # fail-loud, instead of a bare str reaching merge.
        with pytest.raises(OperationError):
            materialize_upload_inputs(_upload_spec("table"), {"up": 12345})

    def test_non_upload_input_untouched(self):
        spec = _upload_spec("table")
        spec["inputs"].append({"name": "keep", "type": "table", "source": "user"})
        out = materialize_upload_inputs(spec, {"up": pd.DataFrame({"a": [1]}), "keep": "left-alone"})
        assert out["keep"] == "left-alone"


# ── Integration: materialize + interpreter merge yields a real frame (the bug fix) ──
class TestBridgeThroughInterpreter:
    def test_uploaded_file_flows_into_merge_as_frame(self, upload_file):
        spec = _upload_spec("table")
        materialized = materialize_upload_inputs(spec, {"up": upload_file})
        # BEFORE the fix, ``up`` was a str → merge raised "cannot interpret input of type
        # str". Now it is a DataFrame → merge (concat of one part) yields the table.
        res = asyncio.run(Interpreter().run_skill_spec(spec, materialized))
        out = res.outputs["up_data"]
        assert list(out.columns) == ["Tên", "Năm sinh"] and len(out) == 2

    def test_declared_table_upload_is_bound_for_fetch_without_changing_table_shape(self):
        frame = pd.DataFrame({"a": [1, 2]})
        res = asyncio.run(Interpreter().run_skill_spec(_fetch_upload_spec(), {"up": frame}))
        assert res.outputs["up_data"] is frame

    def test_declared_document_upload_is_bound_for_fetch_as_markdown_envelope(self):
        from services.runtime.document_content import materialize_document

        document = materialize_document(
            b"# Title\n\nBody", format_id="markdown", filename="sample.md",
        )
        res = asyncio.run(Interpreter().run_skill_spec(
            _fetch_upload_spec("document"), {"up": document},
        ))
        assert res.outputs["up_data"] is document
        assert res.outputs["up_data"]["text"] == "# Title\n\nBody"

    def test_explicit_upload_fixture_keeps_precedence_over_declared_run_input(self):
        run_frame = pd.DataFrame({"origin": ["run"]})
        fixture_frame = pd.DataFrame({"origin": ["fixture"]})
        res = asyncio.run(Interpreter().run_skill_spec(
            _fetch_upload_spec(), {"up": run_frame},
            extra={"uploads": {"up": fixture_frame}},
        ))
        assert res.outputs["up_data"] is fixture_frame

    def test_non_upload_input_is_not_exposed_to_upload_fetch(self):
        spec = _fetch_upload_spec()
        spec["inputs"][0]["source"] = "user"
        with pytest.raises(OperationError, match="no uploaded data"):
            asyncio.run(Interpreter().run_skill_spec(
                spec, {"up": pd.DataFrame({"a": [1]})},
            ))


class TestProductionExecutorUploadBridge:
    def test_markdown_path_materializes_and_reaches_fetch_as_document(self, upload_document):
        from services.runtime.specs.run_skill_spec_exec import execute_skill_spec_step

        outputs = asyncio.run(execute_skill_spec_step(
            _fetch_upload_spec("document"), {"up": upload_document},
            run_id="run_document", step_id="ingest", store=None, persist=False,
        ))
        assert outputs["up_data"]["content_kind"] == "document"
        assert outputs["up_data"]["metadata"]["format"] == "markdown"
        assert outputs["up_data"]["text"] == "# Title\n\nBody"

    def test_csv_path_keeps_the_existing_table_fetch_behavior(self, upload_file):
        from services.runtime.specs.run_skill_spec_exec import execute_skill_spec_step

        outputs = asyncio.run(execute_skill_spec_step(
            _fetch_upload_spec("table"), {"up": upload_file},
            run_id="run_table", step_id="ingest", store=None, persist=False,
        ))
        frame = outputs["up_data"]
        assert isinstance(frame, pd.DataFrame)
        assert list(frame.columns) == ["Tên", "Năm sinh"]
        assert len(frame) == 2


# ── Local-path run input → fail LOUD (no key guessing; source enforces the key) ──
class TestLocalPathFailsLoud:
    def test_local_fs_path_fails_loud_actionable(self):
        # A run value that is a local FS path the worker cannot read (older-UI run) must
        # fail LOUD with an actionable message — NOT be mis-used as a MinIO key (opaque
        # NoSuchKey) and NOT be reconstructed/guessed.
        from services.runtime.specs.upload_data import _read_one_ref
        with pytest.raises(OperationError) as e:
            _read_one_ref("/tmp/agentos/uploads/finance.lead/up_1/data.xlsx",
                          store=None, input_name="f")
        assert "tải lại" in str(e.value)

    def test_plain_object_key_still_reads(self, monkeypatch):
        import pandas as pd
        import services.runtime.specs.artifact_data as ad
        from services.runtime.specs.upload_data import _read_one_ref
        seen = {}

        def fake(store, *, minio_key=None, filename=None, **kw):
            seen["key"] = minio_key
            return pd.DataFrame({"a": [1]})

        monkeypatch.setattr(ad, "load_download_frame", fake)
        out = _read_one_ref("tenants/fptshop/uploads/up_1/data.csv", store=None, input_name="f",
                            tenant_id="fptshop")
        assert isinstance(out, pd.DataFrame)
        assert seen["key"] == "tenants/fptshop/uploads/up_1/data.csv"


# ── Upload SOURCE: fail loud when S3 configured but the write fails (no path garbage) ──
class TestUploadSourceFailLoud:
    def test_store_raises_when_configured_write_fails(self, monkeypatch):
        import services.api.routes_uploads as ru
        monkeypatch.setattr("services.api.config_infra.get_s3_bucket_if_set", lambda: "ci-bucket")

        class _BadClient:
            def put_object(self, **kw):
                raise RuntimeError("s3 down")
        monkeypatch.setattr("services.infra.s3_client.get_s3_client", lambda: _BadClient())
        with pytest.raises(ru.ObjectStoreWriteError):
            ru._store_upload_to_object_store(
                key_prefix="tenants/t/uploads/up_1/", safe_name="f.csv",
                content=b"x", content_type="text/csv")

    def test_store_returns_none_when_not_configured(self, monkeypatch):
        import services.api.routes_uploads as ru
        monkeypatch.setattr("services.api.config_infra.get_s3_bucket_if_set", lambda: None)
        assert ru._store_upload_to_object_store(
            key_prefix="uploads/u/up_1/", safe_name="f.csv",
            content=b"x", content_type="text/csv") is None


class TestTeamUploadBinding:
    def test_document_binding_is_durable_and_owner_scoped(self, monkeypatch):
        import services.api.routes_uploads as ru
        from services.api.auth import Principal

        session = {"tenant_id": "fptshop", "owner": "alice"}

        class Store:
            def get(self, session_id):
                return session if session_id == "ts_1" else None

            def update(self, session_id, **patch):
                assert session_id == "ts_1"
                session.update(patch)

        monkeypatch.setattr("services.api._teams_helpers._get_store", lambda: Store())
        principal = Principal("alice", "a@example.com", "Alice", [], [], tenant_id="fptshop")
        ru._bind_team_upload(
            session_id="ts_1", input_name="Contract", content_kind="document",
            filename="contract.pdf", path="/tmp/contract.pdf",
            key="tenants/fptshop/uploads/up_1/contract.pdf", principal=principal,
        )

        assert session["uploaded_file_key"] == "tenants/fptshop/uploads/up_1/contract.pdf"
        assert session["uploaded_file_path"] is None
        assert session["upload_bindings"]["Contract"]["content_kind"] == "document"

    def test_invalid_content_kind_fails_before_mutating_session(self):
        import services.api.routes_uploads as ru
        from fastapi import HTTPException
        from services.api.auth import Principal

        principal = Principal("alice", "a@example.com", "Alice", [], [], tenant_id="fptshop")
        with pytest.raises(HTTPException) as exc:
            ru._bind_team_upload(
                session_id="ts_1", input_name=None, content_kind="pdf",
                filename="contract.pdf", path="/tmp/contract.pdf", key=None,
                principal=principal,
            )
        assert exc.value.status_code == 400
