/**
 * Quy tắc "số proxy tin cậy" cho `trustProxy` của Fastify (spec prod-istio-routing T-3).
 *
 * Vì sao không truyền thẳng số cho Fastify: từ 5.x một `trustProxy` kiểu number bị
 * **fail-closed** (không tin `X-Forwarded-*` nào — đã đọc `fastify/lib/request.js`
 * 5.12.7), nên `request.protocol` mất `X-Forwarded-Proto` và `request.ip` thành IP
 * của gateway. Hàm dưới cho đúng ngữ nghĩa hop-count của `proxy-addr`: chuỗi là
 * `[socket, XFF phải→trái]`, tin `hops` mắt đầu ⇒ client = entry thứ `hops` từ phải.
 *
 * CÙNG quy tắc với core `services/api/routes_auth.py::client_ip_from_forwarded`
 * (env `AGENTOS_TRUST_PROXY_HOPS`) — hai phía phải khớp để audit `client_ip` một nghĩa.
 * Rủi ro còn lại (ghi ở spec): caller nội cluster gọi thẳng pod vẫn tự đặt được XFF —
 * vẫn chặt hơn `true` (tin tất cả) đang dùng.
 */

export type TrustProxyFn = (address: string, hop: number) => boolean;

/** `number` ⇒ hàm tin `hops` mắt đầu; boolean giữ nguyên cho Fastify. */
export function trustProxyOption(trustProxy: boolean | number): boolean | TrustProxyFn {
  if (typeof trustProxy === 'boolean') return trustProxy;
  const hops = trustProxy;
  return (_address, hop) => hop < hops;
}
