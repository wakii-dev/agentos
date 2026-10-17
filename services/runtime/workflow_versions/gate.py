"""Chữ ký cổng chất lượng (gate signature) cho một bản publish — R-21, SDD §1.4/§1.5.

Thành phần harness: **Validation** (thành phần 3) — một bản chỉ được publish khi
có bằng chứng *deterministic* rằng ĐÚNG định nghĩa đó đã qua trial/golden, chứ
không phải "owner nói là đã test".

Vấn đề đang chặn
----------------
SDD §1.4 ``draft → tested``: "trial/golden PASS … chữ ký gate ghi kèm hash
definition"; ``tested → published vN``: "gate còn hạn". Nếu chữ ký KHÔNG buộc vào
hash định nghĩa thì owner có thể: trial PASS bản A → sửa thành bản B → publish B
với chữ ký của A. Bản publish khi đó mang một lời hứa chất lượng mà nó chưa từng
đạt — silent-wrong ở biên "tested → published" (§0 bất biến 4). Vì vậy chữ ký
mang ``definition_hash`` và :func:`verify_gate` so lại hash của ĐÚNG định nghĩa
đang publish.

Dạng trên dây
-------------
``gate1.<base64url(payload_json)>.<base64url(hmac_sha256)>`` với payload
``{"v":1,"wf":<workflow_id>,"h":<definition_hash>,"iat":<epoch>,"exp":<epoch>,
"by":<ai_cấp>,"ev":<bằ_chứng>}``.

Khoá ký — DẪN XUẤT, không thêm config mới
-----------------------------------------
Theo đúng khuôn đã có trong repo (``services/api/_ws_ticket.py``): khoá =
``HMAC-SHA256(base, b"agentos-workflow-gate-v1")`` với ``base`` là khoá
session-vault (chia sẻ giữa mọi pod) hoặc, ở tier dev, dev JWT secret. Nhãn
domain-separation để khoá gate không bao giờ trùng mục đích khác của cùng secret.
KHÔNG mint env var mới (§13.1.3 canonical path, §6.3 config tập trung).

Fail-closed: không có base secret ⇒ :func:`sign_gate` raise
:class:`GateKeyUnavailable` và :func:`verify_gate` trả ``GateVerdict(ok=False,
reason="no_key")`` — một chữ ký KHÔNG kiểm được thì coi như KHÔNG đạt, không bao
giờ "cho qua vì không kiểm được".
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass

logger = logging.getLogger("agentos.runtime.workflow_versions.gate")

#: Tiền tố nhận dạng + phiên bản schema payload. ``verify_gate`` chỉ nhận đúng giá trị này.
GATE_PREFIX = "gate1"
_GATE_VERSION = 1

#: Nhãn domain-separation (xem docstring module).
_GATE_KEY_LABEL = b"agentos-workflow-gate-v1"

#: Hạn mặc định của một chữ ký gate: 7 ngày. SDD §1.4 chỉ nói "gate còn hạn" mà
#: không nêu số; chọn 7 ngày = đủ cho một vòng duyệt của approver, và đủ ngắn để
#: một bản "đã test từ tháng trước" không publish được mà không trial lại.
#: Caller nêu ``ttl_seconds`` tường minh khi có policy khác.
DEFAULT_GATE_TTL_SECONDS = 7 * 24 * 3600


class GateKeyUnavailable(Exception):
    """Không dẫn xuất được khoá ký (không có vault key LẪN dev JWT secret).

    Caller (route publish / trial) map sang 503 để người dùng thấy đây là lỗi
    cấu hình hạ tầng, KHÔNG phải quy trình của họ sai.
    """


@dataclass(frozen=True)
class GateVerdict:
    """Kết quả kiểm một chữ ký gate.

    ``ok`` — chữ ký hợp lệ, đúng quy trình, đúng hash, còn hạn.
    ``reason`` — mã lý do khi không đạt, dùng cho thông điệp lỗi + log:
    ``no_key`` · ``malformed`` · ``bad_signature`` · ``bad_version`` ·
    ``workflow_mismatch`` · ``hash_mismatch`` · ``expired``.
    ``definition_hash`` / ``issued_at`` / ``expires_at`` — đọc được từ payload
    (kể cả khi không đạt, để log chỉ ra chữ ký thuộc bản nào).
    """

    ok: bool
    reason: str = ""
    definition_hash: str = ""
    issued_at: int = 0
    expires_at: int = 0


def _b64url_encode(raw: bytes) -> str:
    """URL-safe base64 KHÔNG padding (gọn, an toàn khi nằm trong JSON/URL)."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    """Nghịch đảo của :func:`_b64url_encode` — pad lại rồi decode."""
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def _gate_key() -> bytes | None:
    """Khoá HMAC chia sẻ giữa mọi pod, hoặc ``None`` khi không có base secret.

    Import muộn ``services.api.config`` vì module runtime này được nạp trong
    worker (nơi config api là import nặng) và vì chính ``config`` không phụ thuộc
    ngược — giữ đúng khuôn các import muộn khác trong ``services/runtime``.
    """
    try:
        from services.api.config import JWT_DEV_SECRET, get_vault_key

        base = get_vault_key() or ""
        if not base:
            base = JWT_DEV_SECRET or ""
    except Exception as exc:  # noqa: BLE001 — config không nạp được ⇒ coi như không có khoá
        logger.warning("gate key: không đọc được config (%s) → không có khoá", exc)
        return None
    if not base:
        return None
    return hmac.new(base.encode(), _GATE_KEY_LABEL, hashlib.sha256).digest()


def _sign_payload(key: bytes, payload_b64: str) -> str:
    return _b64url_encode(hmac.new(key, payload_b64.encode("ascii"), hashlib.sha256).digest())


def sign_gate(
    workflow_id: str,
    definition_hash: str,
    *,
    issued_by: str = "",
    evidence: str = "",
    ttl_seconds: int = DEFAULT_GATE_TTL_SECONDS,
    now: int | None = None,
) -> str:
    """Cấp chữ ký gate cho ĐÚNG ``definition_hash`` của ``workflow_id``.

    Gọi ở chỗ trial/golden vừa PASS (chuyển ``draft → tested``). Chữ ký buộc vào
    hash nên sửa định nghĩa sau đó sẽ làm nó mất hiệu lực — đúng ý SDD.

    Raise :class:`GateKeyUnavailable` khi không có khoá (fail-closed).
    """
    if not workflow_id or not definition_hash:
        raise ValueError("sign_gate cần cả workflow_id và definition_hash")
    key = _gate_key()
    if key is None:
        raise GateKeyUnavailable(
            "không dẫn xuất được khoá ký gate (thiếu vault key và dev JWT secret)"
        )
    iat = int(now if now is not None else time.time())
    payload = {
        "v": _GATE_VERSION,
        "wf": workflow_id,
        "h": definition_hash,
        "iat": iat,
        "exp": iat + int(ttl_seconds),
        "by": issued_by,
        "ev": evidence,
    }
    payload_b64 = _b64url_encode(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    return f"{GATE_PREFIX}.{payload_b64}.{_sign_payload(key, payload_b64)}"


def verify_gate(
    token: str | None,
    workflow_id: str,
    definition_hash: str,
    *,
    now: int | None = None,
) -> GateVerdict:
    """Kiểm một chữ ký gate với ĐÚNG quy trình + hash định nghĩa đang publish.

    Thứ tự kiểm (mỗi bước fail-closed, không bước nào bỏ qua được):
    khoá → dạng token → HMAC → phiên bản payload → ``workflow_id`` → hash → hạn.

    Hash lệch = định nghĩa đã bị sửa SAU khi trial PASS ⇒ ``hash_mismatch``. Đó
    là ca chặn chính mà R-21 yêu cầu.
    """
    if not token:
        return GateVerdict(ok=False, reason="malformed")
    key = _gate_key()
    if key is None:
        return GateVerdict(ok=False, reason="no_key")
    parts = str(token).split(".")
    if len(parts) != 3 or parts[0] != GATE_PREFIX:
        return GateVerdict(ok=False, reason="malformed")
    _prefix, payload_b64, sig_b64 = parts
    # compare_digest trên chuỗi base64url: so sánh hằng thời gian, không rò độ
    # lệch qua thời gian chạy.
    if not hmac.compare_digest(sig_b64, _sign_payload(key, payload_b64)):
        return GateVerdict(ok=False, reason="bad_signature")
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return GateVerdict(ok=False, reason="malformed")
    if not isinstance(payload, dict):
        return GateVerdict(ok=False, reason="malformed")
    got_hash = str(payload.get("h") or "")
    iat = int(payload.get("iat") or 0)
    exp = int(payload.get("exp") or 0)
    if payload.get("v") != _GATE_VERSION:
        return GateVerdict(ok=False, reason="bad_version",
                           definition_hash=got_hash, issued_at=iat, expires_at=exp)
    if str(payload.get("wf") or "") != workflow_id:
        return GateVerdict(ok=False, reason="workflow_mismatch",
                           definition_hash=got_hash, issued_at=iat, expires_at=exp)
    if not got_hash or got_hash != definition_hash:
        return GateVerdict(ok=False, reason="hash_mismatch",
                           definition_hash=got_hash, issued_at=iat, expires_at=exp)
    if exp <= int(now if now is not None else time.time()):
        return GateVerdict(ok=False, reason="expired",
                           definition_hash=got_hash, issued_at=iat, expires_at=exp)
    return GateVerdict(ok=True, definition_hash=got_hash, issued_at=iat, expires_at=exp)
