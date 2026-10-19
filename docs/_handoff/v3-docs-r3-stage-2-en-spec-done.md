# v3-docs-r3 · Stage 2 (spec EN) — DONE

> Ngày: 2026-10-14 · Owner: KhoiPD@fpt.com · Vòng 3
> Nguồn: `docs/specs/v3-digital-workforce.html` (VI = SoT) + `docs/_handoff/v3-docs-r3-stage-1-spec-done.md` + `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md`

## 1. File đã đổi (đúng 1 file)

| File | Trạng thái |
|---|---|
| `docs/specs/v3-digital-workforce.en.html` | sửa (441 → 606 dòng; `git diff --stat` = +355/−190) |

Không sửa file nào khác. Head/`<style>` giữ **nguyên văn** (79 dòng đầu copy từ bản EN cũ) ⇒ style không drift.

## 2. Parity với bản VI (cấu trúc + số hiệu)

| Hạng mục | VI | EN |
|---|---|---|
| `<h2>` (đúng thứ tự template) | 9 | 9 |
| `<h3>` | 21 | 21 |
| `<table>` | 15 | 15 |
| `<tr>` Changelog | 7 | 7 |
| `<tr>` Requirements | 47 | 47 |
| `<tr>` Design | 70 | 70 |
| `<tr>` Tasks | 52 | 52 |
| `<tr>` Open Questions | 43 | 43 |
| ID ô đầu dòng (R/T/OQ/B-P0) | 137 | 137 — **cùng thứ tự** |
| Tập `D-*` · `ADR-00xx` | D-1…D-9 + D-4b · 0053/0057/0058–0063/0067–0069 | giống hệt |
| `Pass ` trong Reviewer Log | 3 | 3 (Pass 0 · 1 · 2, append-only) |

Không thêm/bớt mục nào: mọi R-0…R-38, T-0…T-46, OQ-1…OQ-42, D-1…D-9, B-P0-1…7 có mặt 1-1.

## 3. Quy ước dịch đã áp (giữ xuyên suốt)

- **Ca làm = Shift** · Nhân viên số = **Digital Worker** · Kỹ năng = **Skill** · Quy trình = **Workflow** · Bàn làm việc = **Workstation** · Chức danh = **Job role** · Pháp nhân = **Legal entity** · Cổng ý định = **Intent Gateway** · Sổ tay cá nhân = **Personal Notebook** · Báo sai = **Report wrong**.
- **Chặng = Stop**; riêng "Chặng 0" = **Stage 0** (barrier) để không lẫn với 3 stop song song.
- **Giữ nguyên, không dịch**: path (`/workers`, `/skills`, `/runs`, `/devices`), slug ADR (`0067-polyglot-language-placement`…), metric `agentos_*`, `edge-job.schema.json`, `skill-spec.schema.json`, `make contracts-check`, định danh chế độ `ask-first`/`plan-first`/`auto-safe`/`autonomous`, tên env `AGENTOS_*`/`AGENTOPS_*`, `plan_hash`, `chk_workflows_status`.
- **3 câu quyết định** dịch là **"NO LONGER APPLIES"** (OQ-23, OQ-38, B-P0-1) — không để trống.
- Tiếng Việt còn lại là **có chủ ý** (audit 18 dòng): nhãn link "Tiếng Việt", cột *Product (vi)* của D-4, `"Ca làm"`/`"Lần chạy"`, tên riêng `Long Châu`, `Tím`, `Nhân viên số` trong ngoặc ở §Context.
- Sửa 2 lỗi của bản EN cũ khi dịch lại: dòng link song ngữ bị **lặp 2 lần** (nay 1 dòng, khớp VI) và câu "Sau golden R-7" còn tiếng Việt trong R-10 (nay "After golden R-7").

## 4. Exit gate — kết quả thật

```
$ python3 -c "import html.parser;html.parser.HTMLParser().feed(open('docs/specs/v3-digital-workforce.en.html').read());print('parse ok')"
parse ok

$ # so <tr> từng section VI vs EN
Requirements     VI= 47  EN= 47  EQUAL
Tasks            VI= 52  EN= 52  EQUAL
Open Questions   VI= 43  EN= 43  EQUAL
Changelog        VI=  7  EN=  7  EQUAL
Design           VI= 70  EN= 70  EQUAL

$ grep -c mermaid docs/specs/v3-digital-workforce.en.html
0

$ grep -c 'Pass ' docs/specs/v3-digital-workforce.en.html
3

$ grep -c '<td>—</td><td>—</td>' docs/specs/v3-digital-workforce.en.html
0

$ bash scripts/secret-scan.sh docs/specs/v3-digital-workforce.en.html
BLOCK=0  WARN=0  INFO=0
CLEAN
```

- Sơ đồ: D-1 (4 lớp) và D-7 (4 lớp) là **visual HTML bằng CSS box dùng CSS var** — không mermaid, không ASCII-art; `<pre>` không dùng.
- Chưa commit (stage này chỉ sửa tài liệu; commit theo lệnh orchestrator sau khi B xác nhận).

## 5. Ghi chú cho stage sau

1. Bản VI vẫn là **nguồn**; mọi sửa tiếp theo phải sửa VI trước rồi đồng bộ EN (file EN ghi rõ điều này ở dòng đầu).
2. §Reviewer Log của EN **không** thêm pass riêng cho việc dịch (giữ h3 parity 21/21); lịch sử lượt đồng bộ EN nằm ở file handoff này.
3. Bản EN vẫn trỏ `docs/architecture/v3-digital-workforce-board-review.en.html` và `v3-digital-workforce-sdd.en.html` (bản EN của board/SDD) — đúng như bản EN cũ; nếu stage khác đổi tên các file đó thì phải sửa 2 link này.
4. Câu "Chưa làm trong pass này: bản EN — stage EN đồng bộ sau" trong Pass 2 được **dịch nguyên văn** theo VI (không tự sửa thành "đã xong") để EN không lệch nội dung VI; nếu B muốn cập nhật, sửa ở **VI trước**.
