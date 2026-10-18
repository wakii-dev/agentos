"""Bản nháp phiên phải trả lại kho file mẫu (spec ``v3-stage3-unblock.html`` O-5, T-6).

Vì sao có file này. Mở lại một phiên dạy việc (F5 / "Tiếp tục thiết lập") thì khung
"File mẫu" **trắng** dù phiên đã có file: projection của bản nháp không mang kho mẫu.
Hai cái giá — (1) bằng chứng grounding mà người dùng phải tự kiểm (tên file thật, tên
cột thật) biến mất khỏi mắt họ; (2) FE không nhận ra slot đã có nên nạp lại vào **đúng
slot cũ**, và writer GỘP file mới vào đó ⇒ một "nguồn" mang tên file A nhưng cột là
A ∪ B, đúng loại silent-wrong mà AD-5 sinh ra để diệt.

Chạy ở **tầng route**, thật, trên PostgreSQL đã migrate do harness PG-only cấp
(``AGENTOPS_TEST_PG_URL``). Khuôn fixture lấy từ ``test_routes_intake.py`` (cùng
cổng ``/intake/sample-columns``), nên thứ được kiểm là HỢP ĐỒNG người dùng thấy: file
đi vào bằng **chính cổng FE dùng**, rồi đọc ra bằng **chính hai cổng FE đọc**.

Mỗi test dưới đây **đỏ khi gỡ bản sửa** (gỡ ``uploaded_samples`` khỏi projection):

* ``GET /teach/{sid}`` trả đủ ``{slot, filename, columns}`` cho từng file đã nạp;
* ``GET /v2/setup/teach/{sid}`` — cổng ui-v2 **thật sự** gọi (``lib/api.ts::getDraft``)
  — trả y hệt, chứng minh facade v2 không làm rơi field;
* nạp lại **cùng** tên file ⇒ vẫn một thẻ (thay, không nhân đôi), còn hai file khác
  tên ⇒ hai slot riêng với **header riêng của từng file** (không hợp nhất);
* phiên chưa có file ⇒ ``[]`` (danh sách rỗng, không thiếu khoá) để FE không phải đoán;
* phiên của người khác ⇒ 404 **trước khi** đọc tới kho mẫu (tên file + tên cột là dữ
  liệu người dùng; ownership check có sẵn phải còn nguyên).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

OWNER = "finance.lead"          # chain claim tenant fptshop (SEED_USERS)
# ``builder.longchau`` tồn tại trong SEED_USERS CHÍNH vì mục đích này: cùng vai
# builder nhưng chain ``long_chau`` ("so cross-tenant isolation tests can …").
# KHÔNG dùng ``admin.platform``: nó mang ``platform.admin`` nên được phép XEM bản nháp
# xuyên tenant (đúng theo docstring ``get_draft``) — test sẽ mất nghĩa.
OTHER_TENANT_USER = "builder.longchau"

# Hai file khác nhau, header khác nhau — để test chứng minh được "header RIÊNG của
# từng file", thứ mà một bản gộp slot sẽ làm sai. Tab-separated: khuôn
# ``preview._read_csv_sample`` thử tab trước rồi mới phẩy (y như test_routes_intake).
BANK_CSV = (
    b"ref\tngay\tdien_giai\tso_tien\n"
    b"BK-001\t2026-01-02\tchuyen khoan\t1500000\n"
)
LEDGER_CSV = (
    b"ref\tngay_ghi\ttai_khoan\tso_tien_ghi\n"
    b"LG-001\t2026-01-02\t131\t1500000\n"
)
BANK_FILE = "sao-ke.csv"
LEDGER_FILE = "so-ke-toan.csv"
BANK_COLS = ["ref", "ngay", "dien_giai", "so_tien"]
LEDGER_COLS = ["ref", "ngay_ghi", "tai_khoan", "so_tien_ghi"]

_DOC = (
    "Đối soát sao kê ngân hàng với sổ kế toán nội bộ theo mã tham chiếu. "
    "Xuất file Excel các dòng chênh lệch."
)


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SKILL_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_directive_history, _reset_rate_limits
    from services.api.teams_session_store import reset_store

    reset_store()
    _reset_rate_limits()
    _reset_directive_history()
    import services.api.app as app_mod

    c = TestClient(app_mod.app, raise_server_exceptions=False)
    yield c
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()


def _headers(client: TestClient, username: str = OWNER) -> dict:
    resp = client.post("/auth/login", json={"username": username, "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def auth_headers(client: TestClient) -> dict:
    return _headers(client)


@pytest.fixture
def flag_on(monkeypatch):
    """``intake.structured`` ON cho tiến trình test (worker-local monkeypatch — không
    ghi vào tenant_config dùng chung, tránh rò qua xdist worker khác). Khuôn lấy từ
    ``test_routes_intake.py::flag_on``."""
    import services.api.routes_intake as ri

    monkeypatch.setattr(ri, "_intake_structured_enabled", lambda tenant_id: True)


@pytest.fixture
def object_store(monkeypatch):
    """Thùng object in-memory cho **đúng một** seam: ghi byte file mẫu lên MinIO.

    Vì sao cần: MinIO chạy trong cụm kind (ns ``agentos-infra``), không mở ra host, nên
    ``put_source_sample`` trả ``OBJECT_STORE_UNAVAILABLE`` ở harness PG-only — các test
    upload có sẵn (``test_routes_intake.py::TestSampleColumns``) vì thế **đỏ sẵn** trên
    ``HEAD`` sạch, không phải do lát này.

    Vì sao vẫn chạy route thật chứ không tự bơm dict vào phiên: cái cần ghim là nguyên
    một đường — cổng FE gọi → sanitize → sampler thật → writer thật
    (``persist_uploaded_sample``) → session store PostgreSQL thật → **hai** cổng đọc. Chỉ
    thay lần ghi byte, vì projection của O-5 không đọc tới byte (không locator, không
    row). Khuôn monkeypatch lấy từ ``test_upload_data.py::TestUploadSourceFailLoud``;
    patch tên **đã bind trong module** ``_source_sample_storage`` (nó import trực tiếp),
    không patch module nguồn — patch module nguồn sẽ không có tác dụng.

    E2E thật của O-5 vẫn là lane Playwright ``teach`` trên cụm kind (spec, cột Chứng minh).
    """
    objects: dict[str, bytes] = {}

    class _InMemoryS3:
        def put_object(self, *, Bucket: str, Key: str, Body: bytes, **_kw) -> dict:
            objects[f"{Bucket}/{Key}"] = Body
            return {"ETag": "stub"}

    monkeypatch.setattr(
        "services.api._source_sample_storage.get_s3_bucket_if_set", lambda: "test-bucket")
    monkeypatch.setattr(
        "services.api._source_sample_storage.get_s3_client", lambda: _InMemoryS3())
    return objects


def _new_session(client: TestClient, headers: dict) -> str:
    resp = client.post(
        "/teach/from-requirement",
        data={"description": _DOC, "name": "Đối soát sao kê"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["session_id"]


def _upload(client: TestClient, headers: dict, session_id: str,
            filename: str, content: bytes) -> None:
    """Nạp một file mẫu y như Portal làm: slot id = **chính tên file**
    (``useTeachSession.sampleSlotId``), không phải ``upload_N`` theo số đếm."""
    resp = client.post(
        f"/teach/{session_id}/intake/sample-columns",
        files={"file": (filename, content, "text/csv")},
        data={"input_name": filename, "slot_id": filename},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text


def _samples(client: TestClient, headers: dict, session_id: str, *,
             path: str = "/teach") -> list[dict]:
    resp = client.get(f"{path}/{session_id}", headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert "uploaded_samples" in data, "projection bản nháp thiếu khoá uploaded_samples"
    return data["uploaded_samples"]


# ── 1. Hợp đồng: hai file đã nạp hiện lại đủ slot · tên · header RIÊNG ───────

def test_draft_returns_each_uploaded_sample_with_its_own_header(
        client, auth_headers, flag_on, object_store):
    """Mỗi file một slot, mỗi slot header của CHÍNH nó.

    Gỡ ``uploaded_samples`` khỏi projection ⇒ KeyError ở ``_samples`` ⇒ đỏ. Một bản
    hợp nhất header (union) cũng đỏ ở hai assert cuối."""
    session_id = _new_session(client, auth_headers)
    _upload(client, auth_headers, session_id, BANK_FILE, BANK_CSV)
    _upload(client, auth_headers, session_id, LEDGER_FILE, LEDGER_CSV)

    samples = _samples(client, auth_headers, session_id)

    by_slot = {s["slot"]: s for s in samples}
    assert set(by_slot) == {BANK_FILE, LEDGER_FILE}, samples
    assert by_slot[BANK_FILE]["filename"] == BANK_FILE
    assert by_slot[LEDGER_FILE]["filename"] == LEDGER_FILE
    # Header riêng của từng file — KHÔNG phải hợp của cả hai (AD-5).
    assert by_slot[BANK_FILE]["columns"] == BANK_COLS
    assert by_slot[LEDGER_FILE]["columns"] == LEDGER_COLS


def test_v2_facade_returns_the_same_inventory_ui_v2_reads(
        client, auth_headers, flag_on, object_store):
    """``GET /v2/setup/teach/{sid}`` là cổng ui-v2 **thật sự** gọi
    (``lib/api.ts::getDraft`` → ``teachApi.getDraft``). Facade v2 chỉ bồi thêm
    ``v2_setup``/``presentation`` lên CÙNG một dict, nên field mới phải đi qua nguyên
    vẹn — test này là cổng chống việc một facade tương lai lọc field."""
    session_id = _new_session(client, auth_headers)
    _upload(client, auth_headers, session_id, BANK_FILE, BANK_CSV)

    engine = _samples(client, auth_headers, session_id, path="/teach")
    facade = _samples(client, auth_headers, session_id, path="/v2/setup/teach")
    assert facade == engine
    assert facade == [{"slot": BANK_FILE, "filename": BANK_FILE, "columns": BANK_COLS}]


# ── 2. Nạp lại cùng tên file ⇒ THAY, không nhân đôi thẻ ──────────────────────

def test_reupload_of_the_same_filename_stays_one_slot(client, auth_headers, flag_on, object_store):
    """Slot ổn định = tên file ⇒ nạp lại chính file đó là THAY THẾ.

    Đây là nửa sau của lý do O-5 tồn tại: FE thấy lại slot nên không tạo slot thứ hai,
    và BE thay file trong slot cũ thay vì gộp hai nguồn."""
    session_id = _new_session(client, auth_headers)
    _upload(client, auth_headers, session_id, BANK_FILE, BANK_CSV)
    _upload(client, auth_headers, session_id, BANK_FILE, BANK_CSV)

    samples = _samples(client, auth_headers, session_id)
    assert [s["slot"] for s in samples] == [BANK_FILE]
    assert samples[0]["columns"] == BANK_COLS


# ── 3. Chưa có file ⇒ danh sách rỗng (có khoá), không phải thiếu khoá ────────

def test_session_without_samples_returns_an_empty_list(client, auth_headers):
    """FE không phải phân biệt "chưa nạp" với "backend cũ": khoá luôn có mặt."""
    session_id = _new_session(client, auth_headers)
    assert _samples(client, auth_headers, session_id) == []


# ── 4. Tên file + tên cột là dữ liệu người dùng — ownership check phải còn ───

def test_other_tenant_cannot_read_the_sample_inventory(client, auth_headers, flag_on, object_store):
    """Phiên của tenant khác ⇒ **403** trước khi đọc tới kho mẫu, nên không có đường nào
    lấy được tên file/tên cột của người khác qua field mới.

    403 (không phải 404) là hợp đồng của ``_teams_session.require_session``: lệch tenant
    hoặc lệch owner ⇒ ``403 access denied``; 404 dành cho phiên không tồn tại. Gỡ gate
    tenant/owner ⇒ 200 kèm kho mẫu của người khác ⇒ đỏ ở cả ba assert dưới."""
    session_id = _new_session(client, auth_headers)
    _upload(client, auth_headers, session_id, BANK_FILE, BANK_CSV)

    intruder = _headers(client, OTHER_TENANT_USER)
    for path in ("/teach", "/v2/setup/teach"):
        resp = client.get(f"{path}/{session_id}", headers=intruder)
        assert resp.status_code == 403, f"{path} → {resp.status_code}: {resp.text}"
        assert BANK_FILE not in resp.text
        assert "dien_giai" not in resp.text
