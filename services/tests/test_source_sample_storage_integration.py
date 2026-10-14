"""Real MinIO round trip for source sample bytes; run with object-store env configured."""
from __future__ import annotations

from uuid import uuid4

import pytest

from services.api._source_sample_storage import (
    SourceSampleStorageError, delete_source_sample_objects,
    get_source_sample_bytes, put_source_sample,
)
from services.api.config_infra import get_s3_bucket_if_set


def test_durable_round_trip_and_cleanup():
    if not get_s3_bucket_if_set():
        pytest.skip("Real MinIO bucket is not configured for this test host")
    tenant_id = f"test-{uuid4().hex}"
    session_id = f"ts_{uuid4().hex}"
    source_name = "Source mẫu"
    content = b"key,amount\na,10\nb,20\n"
    entry = put_source_sample(
        tenant_id, session_id, source_name, "rows.csv", content, "text/csv",
    )
    try:
        assert get_source_sample_bytes(tenant_id, session_id, source_name, entry) == content
        with pytest.raises(SourceSampleStorageError) as exc:
            get_source_sample_bytes(tenant_id, session_id, "Different source", entry)
        assert exc.value.code == "SOURCE_SAMPLE_FORBIDDEN"
    finally:
        delete_source_sample_objects(tenant_id, session_id, source_name, [entry])
    with pytest.raises(SourceSampleStorageError) as exc:
        get_source_sample_bytes(tenant_id, session_id, source_name, entry)
    assert exc.value.code == "SOURCE_SAMPLE_NOT_FOUND"
