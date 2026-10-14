# v3-docs-r3 · Stage 2 (SDD bản EN) — DONE

> Ngày: 2026-10-14 · Owner: KhoiPD@fpt.com · Vòng 3
> Đọc trước: `docs/_handoff/v3-docs-r3-stage-1-sdd-done.md` (nguồn VI đã cập nhật)
> Nguồn dịch: `docs/design/v3-digital-workforce-sdd.html` (3172 dòng, 11 chương, cập nhật 2026-10-14)

## 1. File đã đổi (đúng 1 file theo FILES TO WRITE)

| File | Trạng thái |
|---|---|
| `docs/design/v3-digital-workforce-sdd.en.html` | sửa — `git diff --stat`: **+1891 / −1054**, 2335 → **3172 dòng** (408 KB), 10 → **11 chương** |

Không chạm file nào khác (`git status`: chỉ `*.en.html` của stage này + `*.html` do stage 1 sửa).

## 2. Cách làm (để stage sau tái lập được)

Dựng lại bản EN theo **ranh giới chương** của bản VI (`<!-- chN -->`), mỗi chương là một part file rồi ghép:

| Chương | Cách xử lý |
|---|---|
| head/TOC (1–147) | Giữ nguyên `<style>`/CSS của bản EN (dòng 1–112); dịch mới block body-start: sub-header (SoT + board review + ADR 0058–0066 + **0067/0068/0069**), "How to read" **thêm 2 luật mới** (v3 = hệ thống mới; hợp đồng về `contracts/`; thứ tự ưu tiên tài liệu), **mục lục 11 chương** |
| ch1 (239 dòng) | Giữ phần EN cũ không đổi; dịch lại **§1.9** (luật vòng đời trong schema v3, bỏ `ALTER TABLE`/MV `workflow_usage`), **§1.12** (lệnh test PG-only + `${PGUSER}:${PGPASSWORD}` + project Playwright `lifecycle`), **§1.13** (OQ-20/OQ-21, "Ca làm"/Shift) |
| ch2 (406) · ch3 (433) · ch4 (330) · ch5 (387) · ch7 (270) · ch8 (273) · ch9 (94) · ch10 (102) | **Dịch mới toàn chương** từ bản VI (các chương này bị viết lại/sửa nhiều ở vòng 3) |
| ch6 (254) | Giữ bản EN cũ (VI không đổi nội dung) + áp 2 nhóm sửa: `/v3/brain/*` → `/brain/*`, `routes_v3_brain.py` → `routes_brain.py` (7 chỗ) và **fact-fix #24** (redactor hôm nay fail-open ⇒ v3 phải raise + metric + test đỏ-khi-gỡ) |
| ch11 (234) | **Dịch mới** (chương mới): bản đồ tầng→công nghệ bằng **inline SVG dùng CSS var** (giữ nguyên toạ độ/class, chỉ dịch label), BFF token-handler, contract-first, Granian, guardrail 3 ngôn ngữ, OTel |

**Giữ nguyên không dịch:** mọi path/symbol/tên bảng/cột/env/constraint/lệnh/JSON/SQL/DDL/ID (`chk_*`, `uq_*`, `AGENTOS_*`, `plan_hash`, `edge_jobs.kind`…), số đo, mã R-x/T-x/B-P0-x/fact-fix #n, tên riêng (`An Soát`, `An Nhân`, `Long Châu`, `Tím`), và dữ liệu tiếng Việt được **trích như dữ liệu** trong ch.6 (`## Xưng hô`, `## Từ tránh`, `## Ngôn ngữ`, `mình/anh`, `kính gửi`, `em/anh chị`). DB URL mẫu giữ đúng `${PGUSER}:${PGPASSWORD}`.

## 3. Autonomous decisions (ghi để B biết)

1. **Dòng cảnh báo đầu tài liệu**: bản VI ghi "bản EN hiện **chưa** đồng bộ". Ở bản EN tôi viết thành *"the VI edition is the source. **Note:** this EN edition is **in sync** with the 2026-10-14 (round 3) update of the VI source."* — không thể để bản EN tự nói nó chưa đồng bộ sau khi vừa đồng bộ. **Việc còn lại cho stage sau:** sửa dòng tương ứng trong **bản VI** (hiện vẫn nói EN chưa đồng bộ) — ngoài FILES TO WRITE của stage này.
2. Thuật ngữ chốt (dùng thống nhất toàn file): Nhân viên số = **Digital Worker** · Kỹ năng = **Skill** · Quy trình = **Workflow** · Ca làm = **shift** (nhãn hiển thị giữ "Ca làm"/Shift ở §1.13) · Sổ tay cá nhân = **Personal Notebook** · Cổng ý định = **Intent Gateway** · chế độ làm việc = **working mode** (ask/plan/safe_auto/autonomous giữ nguyên key) · "sửa sự thật #n" = **fact fix #n** · "cổng kiểm thử" = **test gate** · "điểm mở" = **open point** · "đỏ-khi-gỡ" = **red-when-removed**.
3. Số thập phân chuyển dấu phẩy → dấu chấm (0,95 → 0.95; 5,3 rps → 5.3 rps) theo quy ước EN; giá trị không đổi.

## 4. Exit gate — kết quả thật

```
GATE 1 — HTMLParser (EN):  parse=OK  start_tags=7365  bytes=408400  unclosed=[]  mismatch=[]
                           (VI: start_tags=7365 — khớp tuyệt đối)
GATE 2 — Heading parity:   VI h2=12 h3=113  ·  EN h2=12 h3=113   → BẰNG NHAU
GATE 3 — secret-scan:      bash scripts/secret-scan.sh docs/design/v3-digital-workforce-sdd.en.html
                           BLOCK=0  WARN=0  INFO=6 → CLEAN
                           (6 INFO = DB-URL mẫu dạng ${PGUSER}:${PGPASSWORD}, đúng yêu cầu)
GATE 4 — mermaid/ASCII:    grep -c mermaid = 0
BONUS  — parity cấu trúc VI vs EN (grep -c, khớp 100%):
         h2 12 · h3 113 · h4 13 · pre 46 · table 59 · <tr> 529 · <li> 189 · svg 3
         section 67 / </section> 67 · flow 25 · fnode 112 · pill p-new 81 / p-ext 22 / p-keep 8 · callout 18
         id="chN" diff = rỗng (ch1…ch11 cùng thứ tự) · tổng dòng 3172 = 3172
BONUS  — render thật (http.server + Chromium qua Playwright):
         11 chương · 11 link mục lục đều resolve (unresolved=[]) · 3 SVG 982x295 / 982x440 / 982x634
         · 0 rect zero-width · 0 text ra ngoài viewBox · 113 h3 · 59 bảng · 46 pre
         · không overflow ngang · console chỉ 1 lỗi = 404 favicon
BONUS  — không còn prose tiếng Việt: grep "của|các |không |trong |được |Chương|Rủi ro|Cổng kiểm|Mục tiêu" = 0
         (chỉ còn tên riêng + dữ liệu VN trích dẫn trong ch.6 — có chủ đích)
git diff --stat: 1 file changed, 1891 insertions(+), 1054 deletions(-)
```

## 5. Hợp đồng / quyết định stage sau phải tôn trọng

Giống stage 1 (không đổi): API theo resource không tiền tố version; một chủ DDL `migrations/agentos_core.py`; một schema mỗi hợp đồng biên trong `contracts/`; `edge_jobs.kind` không có `'op'`; credential/policy pack EdDSA `AGENTOS_EDGE_SIGNING_KEY`; T1 OFF ⇒ clarify-only tới khi có endpoint vLLM; HO chỉ đọc/tổng hợp, admin = KhoiPD; env `AGENTOS_*` / ETL `AGENTOS_ETL_SOURCE_*`.

Thêm cho tài liệu: **bản VI là nguồn**; mọi lần sửa VI sau này phải sửa EN **cùng MR** (hai bản đã khớp 1-1 theo chương/mục/bảng/sơ đồ nên diff dễ map).

## 6. Việc còn lại (không thuộc stage này)

- Sửa dòng cảnh báo "bản EN chưa đồng bộ" trong **bản VI** (§3 mục 1) — cần stage có quyền ghi file VI.
- Version `Granian 2.8.4 / msgspec 0.22 / orjson 3.13` vẫn ghi **`unverified`** ở ch.11 (cả hai bản) — pin + verify trên index CI khi code.
- Chưa commit (theo rules §1 bước 9: commit ở stage cuối sau senior review + scan).
