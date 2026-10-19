# v3-docs-r3 · Stage 3 — Senior review tính nhất quán (consistency review r3) — DONE

> Ngày: 2026-10-14 · Reviewer: senior architect (sub-agent) · Owner: `KhoiPD@fpt.com`
> SoT đối chiếu: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` (ưu tiên tuyệt đối)
> Phạm vi đọc: spec VI/EN · SDD VI/EN · kiến trúc VI/EN · board review VI/EN · ADR-0058…0069 · 8 handoff stage 1–2
> Luật áp dụng: rules §8 (senior review + boundary/scope/tech-fresh), §0 (fix ở tầng generic), §13 (không drift/không vá per-case), §9 (scan), §12 (verify trước khi khẳng định)

**VERDICT: SẴN SÀNG ĐỂ B DUYỆT** — 14 finding (0 P0 · 4 P1 · 7 P2 · 3 P3), **đã vá hết**; mọi cổng kiểm chạy lại xanh; `secret-scan` **BLOCK = 0**. Phần còn mở để B quyết (không tự vá) liệt kê ở §6 — không chặn `approve spec`.

---

## 1. Bảng finding

| Sev | ID | File | Mô tả (sự thật đã kiểm) | Đã vá |
|---|---|---|---|---|
| **P1** | F-01 | spec VI+EN · SDD VI+EN · arch VI+EN · **ADR-0069** · board §11.1 ×2 | **Mâu thuẫn danh pháp metric.** Spec R-29 + D-8 ra gate `curl /metrics \| grep -c agentos_ ≥ 6`, nhưng SDD/kiến trúc đặt **18 series mới của v3** theo prefix cũ `agentops_` (`a2a`·`bff`·`brain`·`edge`·`intent`·`redactor`). Đã grep code: **0 hit** cho cả 6 họ ⇒ đều là series **mới**, không phải kế thừa. Hai hệ chạy **song song** (ADR-0069 §1) và cùng bị scrape ⇒ series trùng tên **không truy được nguồn** (silent-wrong ở biên observability). Không ADR nào nói luật này. | ✅ Fix ở **tầng sở hữu quyết định**: `ADR-0069 §6` đổi thành "env prefix `AGENTOS_*` **+ metric namespace `agentos_*`**" + **carve-out đúng 3 định danh kế thừa có tên** + gate CI (`0 series mới agentops_*`); H1 + Implementation Tasks/Tests cập nhật theo. Rồi đổi tên cả nhóm: spec 1, SDD 29, arch 3 (**VI 33 ≡ EN 33**). Board §11.1 ghi rõ đây là **đảo** đề xuất OQ-19 của board (§8/§10 board nói "giữ brand `agentops_*`"). |
| **P1** | F-02 | SDD VI+EN | **Env mới mang prefix cũ.** `AGENTOPS_A2A_CARD_SIGNING_KEY` / `_PUBLIC_URL` / `_MAX_DEPTH` — grep code **0 hit** ⇒ env **mới**, trái ADR-0069 §6 (deployment mới chỉ `AGENTOS_*`, thấy prefix cũ thì **raise lúc khởi động**). Cùng lúc `AGENTOPS_TEST_PG_URL` trong §1.12 **là thật** (`services/tests/conftest.py:526,605,1069`) nên luật §6 cũ đọc như tự mâu thuẫn. | ✅ Đổi `AGENTOPS_A2A_*` → `AGENTOS_A2A_*` (4 VI + 4 EN). Thêm note ở SDD §1.12 (VI+EN) trỏ carve-out 3 mục của ADR-0069 §6 ⇒ lệnh test đúng *và* luật đúng. |
| **P1** | F-03 | spec VI+EN | **3 câu trả lời OQ cũ còn nguyên văn, trái quyết định vòng 3**, lại không có note "Vòng 3 sửa" (quy ước mà R-2/R-8/R-8b/R-9 đang dùng): **OQ-3** "sidecar Python chỉ trên desktop" (SoT §3 đã **BỎ** sidecar) · **OQ-4** "đại phẫu ngay trong v3 — rename toàn bộ lõi `agent*`" (R-2b: schema mới, **0 `RENAME`**) · **OQ-19** "chưa cần đổi brand hạ tầng, env `AGENTOPS_*` giữ nguyên" (ADR-0069 §1+§6 + dòng delta D-5 nói ngược). | ✅ Thêm 3 note `Vòng 3 sửa:` / `Revised in round 3:` (3 VI + 3 EN, tổng 6 ≡ 6), giữ nguyên câu cũ làm lịch sử. |
| **P1** | F-04 | SDD VI | **Tài liệu nói sai về chính nó:** header VI ghi "bản EN hiện **chưa đồng bộ** với vòng 3 — cần một lượt dịch riêng", trong khi bản EN tự ghi "**in sync**" và parity cấu trúc đo được **100 %** (h2 12 · h3 113 · table 59 · tr 529 · pre 46 · svg 3 · 3175 = 3175 dòng). Stage 2 (en-sdd) đã nêu đây là việc còn lại cho stage có quyền ghi file VI. | ✅ Sửa thành "**đã đồng bộ**" kèm cách kiểm (parity cấu trúc). |
| **P2** | F-05 | spec VI+EN · SDD VI+EN | **R-29 "5 số đo" vs SDD §10.3 "8 số đo"**, không chỗ nào ánh xạ ⇒ đọc như hai yêu cầu khác nhau. | ✅ Ghi ánh xạ ở **cả hai phía**: P-1…P-5 = (a)–(e) của R-29 · P-6, P-7 = 2 mục funnel R-29 bắt đo trước chặng 2 · P-8 = đối soát ETL của R-30. |
| **P2** | F-06 | spec VI+EN | **T-25 mất khỏi §Tasks** (T-24 → T-26) nhưng Changelog vòng 2 vẫn ghi "thêm … T-25…T-32" ⇒ ID treo. Nội dung cũ (`migration lifecycle_v3.py`) đã bị **T-33** hấp thụ do SDD ch.2.3 chốt **một chủ DDL** `agentos_core.py`. | ✅ Note ở đầu §Tasks: T-25 gộp vào T-33, mọi phụ thuộc cũ chuyển sang T-33, nêu rõ vì sao §Tasks không có dòng T-25. |
| **P2** | F-07 | arch VI+EN | **R-28 (chợ kỹ năng / gói ngành) lên Must ở vòng 3** nhưng tài liệu kiến trúc có **0 lần** nhắc marketplace (0 cả trước vòng 3) ⇒ một Must không có chỗ trong kiến trúc. | ✅ Thêm 1 dòng bảng delta §2 (VI+EN): v2 có SDK `services/sdk/domain_pack/` (**đã verify tồn tại**) nhưng chưa khép vòng → v3 khép vòng publish → install materialize → upgrade → uninstall, không thêm bề mặt hạ tầng. `<tr>` 121 ≡ 121. |
| **P2** | F-08 | arch EN | **Dòng ngôn ngữ bị lặp và tự trỏ chính nó**: bản EN có cả dòng "Tiếng Việt → bản VI" *và* dòng "English → `…en.html`" (chính nó). Spec EN đã đúng khuôn, arch EN thì chưa. | ✅ Bỏ dòng tự trỏ. |
| **P2** | F-09 | arch EN | **Câu "tenant HO" còn bản tiền-vòng-3** ("FPTShop ↔ Long Châu only under an explicit contract — OQ-16") thay vì bản VI (HO đọc/tổng hợp, có audit) và **thiếu trích `(R-19, ADR-0062)`** ⇒ đây là **khác biệt tập ID duy nhất** tìm được giữa VI và EN trong cả 4 cặp tài liệu. | ✅ Dịch lại theo VI + thêm trích dẫn + thêm điều kiện "đọc chéo live chỉ sau khi RLS enforce thật". Tập ID VI ≡ EN. |
| **P2** | F-10 | spec VI+EN | **§References + note Pass 2 nói SDD "10 chương"**, thực tế **11** (vòng 3 thêm ch.11 đa ngôn ngữ + BFF); mô tả chương còn ghi "rename" trong khi ch.2 nay là "schema mới + ETL". | ✅ Sửa thành 11 chương + đổi "rename" → "schema mới + ETL". Dòng Changelog vòng 2 giữ "10 chương" làm lịch sử. |
| **P2** | F-11 | SDD VI+EN | **17 đường dẫn chưa tồn tại** được dùng ngoài bảng "Files tạo/sửa" nên không có dấu `tạo`/`(mới)` (`contracts/**`, `services/bff/src/contracts.gen.ts`, `services/runtime/edge/**`, `services/runtime/ai/intent/`, `apps/cowork/crates/**`, `scripts/{codegen,chaos,e2e}/**`, `services/tests/fixtures/golden_v3/`…) — rules §13.1.5. | ✅ Fix **một chỗ** thay vì vá 17 chỗ: thêm luật đọc vào "Cách đọc"/"How to read" — ngoài bảng "Files tạo/sửa", mọi path chưa có trong repo là **tạo mới trong v3**; path đã có luôn trích `file:dòng`. |
| **P3** | F-12 | spec VI+EN | **D-4 dòng 6 vẫn để ngỏ** "Ca làm / Bước (hoặc **Lần chạy** — OQ-1)" dù OQ-1 đã chốt "Ca làm"; thêm nữa cột thuật ngữ EN của **bản VI** ghi "Run / Step" trong khi quyết định là EN = **"Shift"**. | ✅ "Ca làm / Bước (**chốt** OQ-1 — bỏ 'Lần chạy')" + cột EN = "Shift / Step" ở cả hai bản. |
| **P3** | F-13 | SDD VI+EN | 1 trong 4 lệnh test v3 trỏ DB **`agentops`** (`…5433/agentops`) trong khi 3 lệnh còn lại dùng `agentos` ⇒ chạy test v3 trên DB v2. | ✅ → `…5433/agentos` (1 VI + 1 EN). |
| **P3** | F-14 | spec VI+EN | `docs/_handoff/v3-digital-workforce-stage-N-done.md` dùng như path thật, không đánh dấu chưa tồn tại (là **tên khuôn** cho handoff mỗi stage). | ✅ Ghi rõ "tên khuôn … chưa tồn tại" trong note §Tasks. |

### Đã kiểm — KHÔNG phải finding (chống false-positive)

| Nghi vấn | Kết luận (bằng chứng) |
|---|---|
| `ADR-0058b` được tham chiếu nhưng không có file | **Đúng ngữ cảnh**: 2 hit ở arch (VI 838 / EN 842) là câu "ADR-0058b … **không tồn tại** ⇒ đã xoá", 4 hit còn lại là **finding của board** (dòng 15). Không phải link treo. |
| `services/runtime/ai/intent/`, `services/runtime/brain/` không có dấu "(mới)" trong arch | **Có dấu**, ở nhãn zone của SVG: arch VI 875 `… (mới)`, EN 879 `… (new)`; VI 972 / EN 976 tương tự; prose ghi "Code home **đề xuất**" / "**Proposed** code home". Flag trước đó là do cửa sổ ngữ cảnh của script, không phải thiếu dấu. |
| 2 khối `<pre>` chứa ký tự khung (`├──`, `└──`) | **Không phải ASCII-art diagram**: cả 2 là **cây thư mục** sổ tay (`~/RAI Cowork/brain/`) — thuộc loại "code/schema/CLI" mà rules §1 bước 2 cho phép trong `<pre>`; không có bản vẽ kiến trúc/flow/sequence nào dạng text. 0 hit `mermaid` trên cả 8 file. |
| `agentops_*` còn 14 hit trong board review | **Đúng ngữ cảnh lịch sử**: toàn bộ nằm ở §1–§10 (nội dung review gốc, giữ byte-identical), trong đó 2 hit là đề xuất "giữ brand `agentops_*`" đã bị §11 đảo — nay §11.1 **trỏ thẳng** vào chỗ đảo đó. `ch11` có **0** hit `agentops_`. |
| `agentops_llm_decision_total` vẫn còn (2 hit) | **Cố ý**: là series **đã tồn tại** trong `services/runtime/ai/metrics.py` (7 hit code, 2 file) ⇒ carve-out #1 của ADR-0069 §6. |
| HTMLParser báo 1 "mismatch span" ở SDD | `<wbr>` (void tag) — có sẵn ở `HEAD` (dòng 1638), **giống nhau VI/EN**; thêm `wbr` vào tập void ⇒ **0 lỗi 8/8 file**. |
| SoT §8 "rustup stable trên máy dev" không xuất hiện | Được phủ **theo cách vận hành**: `cargo test` / `cargo clippy -- -D warnings` / `cargo deny check` là cổng trong spec §Verification + SDD ch.4/5/11 (12 chỗ). Là ghi chú hậu cần, không phải quyết định thiết kế ⇒ không cần dòng riêng. |

---

## 2. Kết quả grep (sau khi vá) — 12 từ khoá bắt buộc

Ma trận đếm (VI | EN **bằng nhau tuyệt đối** trên cả 4 cặp; chênh duy nhất là cách diễn đạt EN của "clone profile" → đã soi tay từng hit):

| File | sidecar | PyInst | Electron | RENAME | to_regclass | compat-view | `/v3/` | vi-only | "Lần chạy" | Jev API | clone profile | FPT Chat |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| spec VI / EN | 13/13 | 5/5 | 4/4 | 10/10 | 0/0 | 4/4 | 3/3 | 3/3 | 2/2 | 3/3 | 5/5 | 4/4 |
| SDD VI / EN | 4/4 | 2/2 | 0/0 | 5/5 | 3/3 | 1/1 | 0/0 | 0/0 | 0/0 | 0/0 | 2/2 | 11/11 |
| arch VI / EN | 11/11 | 0/0 | 2/2 | 2/2 | 0/0 | 2/2 | 1/1 | 0/0 | 0/0 | 6/6 | 8/7 | 25/25 |
| board VI / EN | 4/4 | 2/2 | 0/0 | 3/3 | 2/2 | 6/6 | 6/6 | 3/3 | 2/2 | 1/1 | 4/2 | 8/8 |
| ADR 0058…0069 | 10 | 8 | 4 | 9 | 1 | 8 | 5 | 0 | 0 | 5 | 5 | 3 |

**Đã soi ngữ cảnh từng hit — tất cả thuộc 1 trong 4 loại hợp lệ:** (a) câu phủ định/bỏ ("BỎ sidecar Python", "không `RENAME`", "không compat-view", "KHÔNG dùng Jev API", "không clone profile"); (b) **Alternatives bị loại** trong ADR (A3 Electron, A5 facade `/v3/*`, A6 giữ `AGENTOPS_*`, A7 clone profile, A1 Jev API); (c) **lịch sử** (Changelog, OQ cũ — nay đều có note "Vòng 3 sửa"); (d) **finding của board** (`to_regclass`, `/v3/`, compat-view, vi-only trong §1–§10 — §11 thắng, có note). Riêng `FPT Chat` 25 hit ở arch: **chiều gửi đi đã có** (hợp lệ), **chiều nhận hoãn sau v3** (2 hit nói rõ) — khớp SoT §8.

Thêm (các cổng khác):

```
mermaid (8 file HTML, grep -i)                            → 0
token metric dạng agentops_<tên> (6 file spec/SDD/arch)   → 0   trừ đúng 1 carve-out (dưới)
  · đã đổi tên 66 chỗ: spec 1 · SDD 29 · arch 3 cho MỖI ngôn ngữ (VI 33 ≡ EN 33)
agentops_llm_decision_total                               → 2   = SDD VI + SDD EN (carve-out #1 của ADR-0069 §6;
                                                                  đã verify tồn tại: services/runtime/ai/metrics.py, 7 hit code)
  (+ 4 lần nhắc trong §Reviewer Log Pass 3 của spec VI/EN — là prose giải thích luật, không phải tên series thiết kế)
AGENTOPS_A2A_* còn lại                                    → 0        (trước khi vá: 4 VI + 4 EN)
ADR tham chiếu mà không có file                           → chỉ ADR-0058b, cả 6 hit đều là "không tồn tại ⇒ xoá"
ID định nghĩa trong spec: R 1…38 (0 lỗ) · OQ 1…42 (0 lỗ) · T 1…46 (thiếu 25, đã ghi chú gộp vào T-33)
ADR slug trong spec: 0058/0067/0068/0069 → 4/4 trỏ đúng file thật
```

> **Lưu ý cho stage sau:** cổng `grep -c mermaid = 0` và `grep agentops_ = 0` vẫn dùng được, nhưng phải chạy **loại trừ §Reviewer Log** (hoặc dùng mẫu chặt `agentops_[a-z]{3}`), vì Pass 3 có nhắc 2 chuỗi này khi giải thích bản vá. Số đo chặt: `grep -rhoE 'agentops_[a-z]{3}[a-z_]*' … | grep -v llm_decision | wc -l` = **0**.

## 3. Parity VI ≡ EN (đo lại sau khi vá)

```
cặp                      h2  h3  table  tr   th   td   pre  svg  section li   ul/ol   ID-set  Pass
spec        VI/EN      9/9 21/21 15/15 219/219  =    =   0/0  0/0   9/9   =     =     EQUAL   4/4
SDD         VI/EN    12/12 113/113 59/59 529/529 =   =  46/46 3/3  67/67  =     =     EQUAL    —
architecture VI/EN   12/12 46/46 15/15 121/121  =    =   1/1 10/10 16/16  =     =     EQUAL    —
board review VI/EN   12/12 22/22 21/21 213/213  =    =   0/0  0/0  12/12  =     =     EQUAL    —
```

- **Không còn** chênh lệch tag nào trên cả 4 cặp; **tập ID (R/T/OQ/D/B-P0/ADR) bằng nhau tuyệt đối** (trước khi vá: arch VI có `ADR-0062` mà EN không → F-09).
- Cấu trúc HTML: **0 lỗi, 0 thẻ chưa đóng** trên 8/8 file (kiểm bằng HTMLParser có stack đóng/mở, `wbr` tính là void).
- `Pass` trong Reviewer Log spec: **4/4** (Pass 0·1·2 giữ nguyên, **Pass 3 append**, không ghi đè).
- Board review: `116/0` ở **cả hai** bản (0 dòng xoá) ⇒ §1–§10 vẫn **byte-identical**, thay đổi chỉ trong §11.

### Render thật (http.server + Chromium, 1280 px)

| Tài liệu | Kết quả đo |
|---|---|
| spec VI | 9 `h2` **đúng thứ tự template** · 4 Pass (0·1·2·3) · 6 note "Vòng 3 sửa" · **0** card tràn ngang · doc overflow **0** · `<td>` rỗng **0** · hàng > 5 cột **0** · dòng D-4 hiện "Ca làm / Bước (**chốt** OQ-1 — bỏ 'Lần chạy') · Shift / Step" |
| spec EN | 9 `h2` cùng thứ tự · 4 Pass · 6 note "Revised in round 3" · 0 tràn · 0 `<td>` rỗng · D-4 "settled in OQ-1 … Shift / Step" · có "11 chapters" + "merged into T-33" |
| SDD VI | **11 chương**, **11/11 link mục lục resolve** · 3 SVG **982x295 · 982x440 · 982x634** (trùng số stage 1 ⇒ bản vá không đụng hình) · doc overflow **0** · body hiện "bản EN **đã** đồng bộ" · có luật đường dẫn + ánh xạ §10.3 + note carve-out · **35** token `agentos_*`, chỉ còn `agentops_llm_decision_total` |
| arch VI | 10 SVG còn nguyên · dòng delta "Chợ kỹ năng" render 4 ô (h=151 px) · bảng delta 12 hàng · tràn ngang **chỉ** card §4 = **24 px** (= đúng số pre-existing stage 1 báo ⇒ **bản vá không làm xấu thêm**) · doc overflow 0 |
| arch EN | 10 SVG · dòng marketplace 4 ô · **chỉ còn 1** dòng ngôn ngữ (đã bỏ dòng tự trỏ) · bullet HO hiện bản mới có `(R-19, ADR-0062)` · tràn chỉ card §4 = **29 px** (pre-existing) · doc overflow 0 |

Đã tắt server và dọn file tạm sau khi đo (`git status` không còn gì ngoài `docs/`).

## 4. 7 P0 của board — chỗ xử lý cụ thể (kiểm lại)

| P0 | Cách đóng | Nơi có gate |
|---|---|---|
| B-P0-1 | **Không còn áp dụng** — hệ thống mới, schema tên sạch, 0 `RENAME` | spec D-8 + R-2b · SDD ch2.1 · ADR-0069 §2 |
| B-P0-2 | CHECK có tên `chk_*` + đủ trạng thái (gồm `degraded`, `deprecated`) ngay từ schema đầu | spec D-8 · SDD ch2.3 + ch1.9 + ch5.3 |
| B-P0-3 | Readout nhãn **1 token A/B/C** + assert tokenizer `/tokenize` + position-bias + test đỏ-khi-gỡ | spec D-8 · SDD ch3.4/3.5 · ADR-0063 |
| B-P0-4 | `plan_hash = sha256(tool, canonical_json(args))` + TTL ≤ 15 ph + 1 lần + UPDATE có điều kiện (TOCTOU) | spec D-8 · SDD ch7.3 · ADR-0060/0061 |
| B-P0-5 | Bỏ duyệt khỏi IPC WebView · overlay **native** · CSP · `withGlobalTauri=false` · **BFF cookie** (không token ở `localStorage`) | spec D-8 + R-31 · SDD ch4.3/4.7/11.2 · arch (2 hit) · ADR-0059/0068 |
| B-P0-6 | R-29 số đo + baseline funnel + metric `agentos_*` + mốc M0–M3 theo cổng (đội = AI agent) | spec D-8 + R-29 · SDD ch10.3 (P-1…P-8) |
| B-P0-7 | Spike đóng gói là **GATE VÀO** chặng 2 trên máy Win **và** mac thật dưới AV/EDR/GPO + proxy | spec D-8 + T-42 · SDD ch10.2/4.13/5.12 |

Đếm hiện diện: spec `B-P0-1…7` = 8·5·5·4·6·4·5 hit; SDD = 1·3·3·4·9·1·4 hit. Board §11.3 có đủ **7/7** dòng ở cả VI và EN.

## 5. Secret-scan (rules §9)

```
$ bash scripts/secret-scan.sh <18 file docs đã đổi + 3 ADR mới>
BLOCK=0  WARN=0  INFO=12
CLEAN      (exit 0)
```

12 INFO = **DSN dạng biến** `postgresql://${PGUSER}:${PGPASSWORD}@…` trong SDD (6 VI + 6 EN) — placeholder env, không phải credential literal; whitelist của scanner xếp INFO. **Không có secret/PII thật.** Chưa commit (rules §1 bước 9 — chờ lệnh của B/orchestrator); khi commit phải scan lại `@{u}..HEAD`.

## 6. Còn mở — KHÔNG tự vá (để B quyết / batch sau)

| # | Sev | Nội dung | Vì sao không vá trong lượt này |
|---|---|---|---|
| 1 | **P2** (có sẵn từ vòng 2) | **20 requirement chưa có cổng trong spec §Verification**: R-0, R-3, R-3b, R-8b, **R-12…R-27**. Trong đó R-12, R-13, R-21, R-22, R-25, R-26, R-27 **cũng không** có cổng ở SDD. §Verification hiện phủ R-1…R-11 + R-28…R-38 + 5/7 B-P0. | Viết 20 cổng bây giờ là **bịa** (rules §13.1.5 cấm) — cổng phải dẫn từ thiết kế có thật. Cần B chốt: bổ sung cổng trong lượt sau, hay chấp nhận cổng ở tầng SDD/chương. |
| 2 | **P2** (có sẵn) | Card §4 tài liệu kiến trúc **tràn ngang 24 px (VI) / 29 px (EN)** ở 1280 px — stage arch đã ghi, cùng nguyên nhân ở cả hai bản. | Pre-existing, ngoài phạm vi review nhất quán; sửa cần đổi layout card. |
| 3 | **P2** | Version `unverified`: **Granian 2.8.4 · msgspec 0.22.0 · orjson 3.13.0** (`pip index` trên Python 3.9 của máy dev trả 2.5.7 / 0.20.0 / 3.11.5 do `Requires-Python`), thêm "Temporal Rust SDK GA 2026-09-23", "Playwright không có binding Rust chính thức", crate macOS AX. | Đã ghi `unverified` đúng luật (rules §2/§8.4). Pin + verify lại trên index CI **lúc code**, không phải lúc duyệt tài liệu. |
| 4 | — | **4 OQ mở** (đúng bằng SoT §9): **OQ-39** cert Windows Authenticode + Apple Developer ID (chặn *phát hành pilot*, không chặn dev/spike) · **OQ-40** endpoint vLLM GPU cho bake-off (chưa có ⇒ T1 OFF, clarify-only) · **OQ-41** metadata SSO công ty + danh sách endpoint MCP/REST Inside/SSC (chưa có ⇒ Golden 2 chạy mock MCP) · **OQ-42** máy Windows có OpenSSH (cần đến chặng 2). | Cần input ngoài (B / IT / DevOps). Không chặn `approve spec`. |

### Dòng nợ nên append vào `docs/techdebt/TECHDEBT.md` (ngoài FILES TO WRITE của stage này ⇒ **chưa ghi**, dán nguyên văn khi được phép)

```
| TD-0369 | 2026-10-14 | P2 | docs/specs (verification coverage) | review r3 (`v3-docs-r3-stage-3-review-done.md` §6.1) | spec v3 §Verification thiếu cổng cho 20 requirement: R-0, R-3, R-3b, R-8b, R-12…R-27; 7 trong số đó (R-12/13/21/22/25/26/27) cũng không có cổng ở SDD. Lỗ có từ vòng 2, review r3 không bịa cổng. | Bổ sung cổng dẫn từ thiết kế ch.1 SDD (hoặc chốt với B rằng cổng sống ở tầng SDD) trong 1 batch. | Open |
| TD-0370 | 2026-10-14 | P3 | docs/architecture (layout) | review r3 · stage arch | Card §4 của `v3-digital-workforce-architecture{,.en}.html` tràn ngang 24 px (VI) / 29 px (EN) tại 1280 px. | Rút ngắn token dài / cho phép wrap trong card §4. | Open |
| TD-0371 | 2026-10-14 | P2 | infra/config (env prefix codemod) | ADR-0069 §6 + review r3 F-02 | Codemod `AGENTOPS_* → AGENTOS_*` cho deployment mới: 667 tên env trong `services/**/*.py`, 90 file đọc env (10 file config). Carve-out tạm: `AGENTOPS_TEST_PG_URL`, `AGENTOPS_VAULT_KEY`, series `agentops_llm_decision_total`. | Chuẩn hoá đọc env về module config trước, rồi đổi prefix + fail-loud khi thấy prefix cũ + gate grep CI (ADR-0069 §6.1–6.3). | Open |
```

## 7. File đã ghi trong stage này

| File | Diff (so với `HEAD`, gồm cả stage 1–2) | Thay đổi của stage 3 |
|---|---|---|
| `docs/specs/v3-digital-workforce.html` | +316 / −140 | F-03 (3 note) · F-05 · F-06 · F-10 · F-12 · F-14 · Pass 3 |
| `docs/specs/v3-digital-workforce.en.html` | +367 / −191 | như trên (EN) |
| `docs/design/v3-digital-workforce-sdd.html` | +1571 / −731 | F-01 (29) · F-02 (4 + note §1.12) · F-04 · F-05 · F-11 · F-13 |
| `docs/design/v3-digital-workforce-sdd.en.html` | +1898 / −1058 | như trên (EN), trừ F-04 (bản EN đã đúng) |
| `docs/architecture/v3-digital-workforce-architecture.html` | +555 / −448 | F-01 (3) · F-07 |
| `docs/architecture/v3-digital-workforce-architecture.en.html` | +559 / −450 | F-01 (3) · F-07 · F-08 · F-09 |
| `docs/architecture/v3-digital-workforce-board-review.html` | +116 / −0 | F-01 (clause §11.1 — vẫn 0 dòng xoá) |
| `docs/architecture/v3-digital-workforce-board-review.en.html` | +116 / −0 | như trên (EN) |
| `docs/roadmap/decisions/0069-agentos-new-deployment-etl-from-v2.md` | 142 → **148** dòng | F-01/F-02 **root cause**: H1 + §6 (metric namespace + carve-out 3 mục) + gate §6.3 + Tests |
| `docs/_handoff/v3-docs-r3-stage-3-review-done.md` | mới | file này |

**Không chạm:** code (`services/**`), `docs/architecture/_tools/gen-v3-layer-diagrams.py` (đã kiểm: generator **không** chứa tên metric nào ⇒ sinh lại sơ đồ không ghi đè bản vá F-01), ADR-0058…0068, `docs/techdebt/TECHDEBT.md` (ngoài scope — xem §6).

## 8. Việc cho bước sau

1. **B duyệt:** `approve spec v3-digital-workforce` (12 ADR vẫn `Status: Proposed — chờ B duyệt cùng approve spec`). ADR-0069 là **L3** ⇒ cần **A = KhoiPD** ký Responsible AI Checklist trước merge (rules §11), hoặc ghi miễn RAI trong một ADR riêng.
2. **Quyết 2 điểm ở §6**: cổng cho R-12…R-27 (bổ sung hay nhận cổng ở tầng SDD) · thời điểm chạy codemod env prefix (TD-0371).
3. **Commit** (rules §1 bước 9 + §9): nhánh feature tách từ nhánh tích hợp, scan lại `@{u}..HEAD` trước push, `--no-verify` bị cấm. Stage này **chưa commit**.
4. **Lúc code:** verify lại Granian/msgspec/orjson trên index CI rồi pin; dựng gate CI mới của ADR-0069 §6.3 (`0 series mới agentops_*`, `0` lần đọc `AGENTOPS_` ngoài allowlist 3 mục).
