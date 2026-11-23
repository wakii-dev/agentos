"""The Log Center servers of ``dwf_catalog.SERVERS`` (spec ams-log-trace-multi-chain AD-1, R-7):
each chain has ``<chain>-log-read`` (search / profile / summarize, one tool per log source, the
index fixed per tool at aegis) and ``<chain>-log-errors`` (the message of a failed request), split
off so the catalog keeps its size budget. Same tuple shape as ``dwf_catalog.SERVERS``.
"""
from __future__ import annotations

R = "read"
_IN = "phrase (bắt buộc, mã đơn hoặc mã giao dịch, mẫu ^[A-Za-z0-9_-]{4,40}$), from, to (ISO-8601 đủ giờ phút giây, bắt buộc)"
_TOKEN = "skill_owner_secret (khoá đọc ES của chuỗi, aegis client-apikey, header X-Log-Api-Key; credential_system log-center-{chain})"


#: ams-inc-12-1-aegis AD-13 (R-13): the provider calls of one PIS transaction (index PIS
#: integration) — a read source but NOT a log_index_registry row (W3 reads it through its own
#: one-tool definition), so it is added beside the generated per-source tools of ict-log-read.
_ICT_PIS_PARTNER_CALLS = (
    "searchPisPartnerCallLogs", R, "L0",
    _IN.replace("mã đơn hoặc mã giao dịch", "mã giao dịch PIS transactionCode") + ", size (1–20, mặc định 20)",
    "hits[{id, ts (UTC Z), kind (controller_request | partner_request | partner_response_type | partner_http | http), "
    "partner_client?, path? (chỉ path API của PIS integration), method?, status?, response_type?}] (cũ trước, tối đa 20; "
    "trên PROD thường chỉ có http / partner_http), total, partial?; không bao giờ body request / response, URL đối tác, header; "
    "REST agentos-mcps ict-log-center POST /v1/ict/pis-integration/partner-calls/search")


def _chain(chain: str, label: str, tenant: str, sources: list[str],
           extra_read: tuple[tuple, ...] = ()) -> list[tuple]:
    read = []
    for s in sources:
        read += [
            (f"search{s}Logs", R, "L0", _IN + ", size (1–500), scope (actions = chỉ dòng ghi + lỗi | all)",
             "hits[{id, index, ts (UTC), method, path, status, employee_code, trace_id, request_id, kind}] (không body/header), total, partial?; lỗi query ⇒ tool error (allow_partial_search_results=false)"),
            (f"profile{s}Logs", R, "L0", _IN + ", interval (1m | 5m | 15m | 1h)",
             "buckets[{ts, count, writes, failed, reads}], total — chỉ đếm, không trường nào của dòng log"),
            (f"summarize{s}Views", R, "L0", _IN + ", after? (con trỏ trang)",
             "groups[{path, employee_code, count, first_ts, last_ts, max_status}], after (hết khi vắng hoặc groups rỗng), missing_path_count (tính riêng)"),
        ]
    read += list(extra_read)
    errors = [(f"search{s}ErrorLogs", R, "L0", _IN + "; 20 dòng cố định ở aegis",
               "hits[{id, ts, method, path, status, trace_id, message, detail}] của request HTTP ≥ 400 (câu lỗi; không body/header; bên gọi ẩn tên/số), total")
              for s in sources]
    token = _TOKEN.format(chain=chain)
    return [(f"{chain}-log-read", f"{label} — tra log thao tác (Log Center)", tenant, token, read),
            (f"{chain}-log-errors", f"{label} — câu báo lỗi (Log Center)", tenant, token, errors)]


LOG_SERVERS: list[tuple[str, str, str, str, list[tuple]]] = [
    *_chain("ict", "FPTShop", "fptshop", ["RsaOrder", "RsaEcom", "Einvoice", "PaymentGateway"],
           (_ICT_PIS_PARTNER_CALLS,)),
    *_chain("lc", "Long Châu", "long_chau", ["RsaOrder", "Oms", "PaymentGateway"]),
    *_chain("vac", "Vaccine", "long_chau", ["RsaOrder"]),
]
