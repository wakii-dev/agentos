"""The FPTShop POS order status read of ``dwf_catalog.SERVERS`` added for AMS INC-18.1 (spec
ams-inc-18-1-aegis AD-17 / AD-18, R-5, #2307), split off so the catalog keeps its size budget.
Same tuple shape as ``dwf_catalog.SERVERS`` (it sits at its end).
"""
from __future__ import annotations

R = "read"

ICT_POS_READS: list[tuple] = [
    ("ict-pos-order-read", "FPTShop — trạng thái đơn trên POS", "fptshop", "user (token người dùng, aegis kiểm lc-sso-user tenant fsh)", [("getPosOrderStatus", R, "L0", "orderCode (bắt buộc, path, ^[A-Za-z0-9]{20,32}$, sai ⇒ 422 trước khi chạm DB), shop_code? (5 chữ số, chỉ đối chiếu, không lọc), created_after? (ISO-8601 có múi giờ: đọc dòng đồng bộ từ 1 ngày trước mốc)", "{found, target (tên logic đích DB POS), sync_rows[{order_status, order_status_name, doc_type, doc_type_name, order_channel, created_at}] (tối đa 10, mới nhất trước), sync_completed_at (dòng order_status = 4 mới nhất | null), pos{doc_status (N, O, F, D, S, T, W, C, A), status_label (mã ngoài bảng ⇒ null), doc_type, doc_date, created_at, updated_at, shop_code, source (ordr | archive | none)} | null, doc_entry_present (chỉ cờ)}; không có dòng đồng bộ ⇒ found false, pos null; không SĐT / khách / MST / địa chỉ / IMEI / nhân viên / số DocEntry; REST agentos-mcps ict-pos-order GET /v1/ict/pos/orders/{orderCode}/status (DB POS chỉ đọc, 2 câu SELECT cố định)")]),  # ams-inc-18-1-aegis R-5 (#2307)
]
