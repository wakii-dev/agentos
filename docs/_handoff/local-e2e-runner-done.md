# local-e2e-runner — done

> Việc 3 (B duyệt 2026-10-19, không cần spec — tooling test): MỘT lệnh chạy toàn bộ E2E local
> trên cụm kind `agentos`. Nhánh `feat/local-e2e-demo-cowork`. **KHÔNG commit, KHÔNG push.**

## 1. Giao được gì

| File | Nội dung |
|---|---|
| `scripts/e2e-local.sh` (mới, 544 dòng) | Runner 7 lane, preflight, tự chữa cụm, 1 retry khi lỗi hạ tầng, log riêng từng lane, bảng tổng kết, exit ≠ 0 nếu có FAIL |
| `Makefile` | 2 target `e2e-local` (đủ 7 lane) + `e2e-local-quick` (bỏ 2 lane model thật dài); thêm vào `.PHONY` + `make help` |
| `README.md` | Mục **“One command for every local E2E lane · Một lệnh chạy hết E2E local”** trong phần Tests (EN + VI) |
| `docs/techdebt/TECHDEBT.md` | **TD-0578** (token 300 s giết mọi lane > 5 phút) + **TD-0579** (`KeyError: 'id'` làm run kẹt vĩnh viễn) — cả hai là nợ **có sẵn**, phát hiện khi chạy thật |

Không chạm `apps/**`, `docs/demo/**` (agent Cowork đang làm song song). Chứng cứ: 4 file trên là toàn bộ
thay đổi của tôi (`git status`: `M Makefile`, `M README.md`, `M docs/techdebt/TECHDEBT.md`, `?? scripts/e2e-local.sh`);
`apps/cowork/src-tauri/src/bridge.rs` (mtime 11:39), `tests/native_bridge.rs` (11:40), `docs/demo/` (11:49)
thay đổi **trong lúc** tôi chạy test ⇒ của agent kia.

## 2. Dùng thế nào

```bash
make e2e-local-quick                 # golden2 · teach_byot · device1 · device2 · parity
make e2e-local                       # thêm 2 lane model thật: teach · kb
bash scripts/e2e-local.sh --list     # lane nào làm gì
bash scripts/e2e-local.sh --only golden2,parity
bash scripts/e2e-local.sh --skip device2      # máy không có GUI
```

Log: `tmp/e2e-local/<ts>-<pid>/<lane>.log` (+ `.attempt1.log` nếu đã retry, `heal.log`, `port-forward.log`).
`tmp/` đã gitignore — chứng cứ: `git check-ignore -v` → `.gitignore:42:tmp/`, và `git status` báo **0** entry dưới `tmp/`.

## 3. Đúng yêu cầu của B — bằng chứng từ lần chạy THẬT

| Yêu cầu B | Trạng thái | Bằng chứng (chạy thật, không mô phỏng) |
|---|---|---|
| Từ chối cụm/context chứa `agentops` như `deploy-fast.sh` | ✅ | 3 đường đều exit 1: `KUBE_CONTEXT=kind-ho-agentops` · `APP_NAMESPACE=ho-agentops` · `KIND_CLUSTER_NAME=ho-agentops` → `refusing to run: a target contains 'agentops' (AgentOps v2)`. Mọi lệnh đều ghim `--context kind-agentos` (context đang bật của máy là `kind-ho-agentops` ⇒ không được dùng context ngầm) |
| Preflight: context, pods Running+Ready, `/api/healthz` + `/bff/healthz` 200 trong < 3 s | ✅ | `✓ all pods in ns agentos are Running and Ready` · `✓ ingress healthy: /api/healthz + /bff/healthz 200 in <3s` (cả 6 lần chạy). Kiểm cả **READY n/n**, không chỉ STATUS — pod `0/1` trả lời rỗng |
| 504/timeout ⇒ tự chữa (kindnet → coredns + bff), đợi, kiểm lại; hết cách ⇒ fail rõ (TD-0575) | ✅ **chữa thật 2 lần** | Lượt 1: `device1` ăn `504 Gateway Time-out` của nginx → `==> healing the cluster (heal #1)` → `✓ healthy again after the kindnet restart` → chạy lại → **48/48**. Lượt 2: sampler bắt cụm hỏng lúc 12:35:50 → chữa → chạy lại. Hết cách thì in đủ runbook + `heal.log` rồi exit 1 |
| Port-forward PG 5435 cho `teach_byot_e2e.py`, đọc DSN từ `~/.agentos/v3-local-dsn`, không in mật khẩu, trap dọn khi thoát | ✅ (sau khi tôi **sửa bug của chính mình**) | Cổng lấy từ DSN bằng `sed` (chỉ lấy port, không in DSN): `127.0.0.1:5435`. `✓ postgres port-forward up on 127.0.0.1:5435 (pid 7918, killed on exit)` → sau khi thoát: `ps | grep port-forward` → **none ✓** |
| Mỗi lane 1 log riêng trong `tmp/e2e-local/<ts>/` | ✅ | `golden2.log · teach_byot.log · device1.log · device1.attempt1.log · device1.health · device2.log · parity.log · teach.log · kb.log · heal.log · port-forward.log` |
| 7 lane: golden2 · teach_byot · device1 · device2 · parity · teach · kb (kb chỉ khi có project) | ✅ **cả 7 đã chạy thật** | kb được lọc theo `grep 'name:\s*"kb"'` trong `playwright.config.ts` (có ⇒ chạy); Playwright chạy trong `services/ui-v2` với `PLAYWRIGHT_BASE_URL=https://agentos.test:8443`, Node 20 lane |
| Lỗi hạ tầng ⇒ chữa rồi chạy lại **đúng 1 lần**, ghi “retried after infra heal”; lỗi sản phẩm **không** retry | ✅ | Bảng lượt 1: `device1 PASS 48/48 335s (retried after infra heal)`. `golden2` FAIL vì token hết hạn (lỗi môi trường **không chữa được bằng retry**) ⇒ **không** retry, đúng ý “không retry vô ích” |
| Bảng tổng kết lane / PASS-FAIL / số check / thời gian / log; exit ≠ 0 nếu FAIL | ✅ | Xem §4. Exit: all-PASS → `exit=0`; có FAIL → `make: *** [e2e-local-quick] Error 1` |
| `--only` / `--skip` | ✅ | `--only teach_byot,parity` chạy đúng 2 lane · `--only nosuchlane` → exit 2 · `--skip nosuchlane` → exit 2 · `--skip` hết → exit 2 `no lanes selected` |
| `tmp/` đã gitignore | ✅ | `.gitignore:42:tmp/`; `git status` 0 entry |
| Thêm đoạn vào README mục Tests | ✅ | README.md +23 dòng, EN + VI |

**Exit gate kỹ thuật:** `bash -n scripts/e2e-local.sh` OK · `shellcheck scripts/e2e-local.sh` **exit 0, 0 finding** ·
`bash scripts/secret-scan.sh scripts/e2e-local.sh Makefile README.md docs/techdebt/TECHDEBT.md` → **BLOCK=0 WARN=0 INFO=4 CLEAN** ·
`make -n e2e-local e2e-local-quick` resolve đúng · `bash scripts/lint-guardrails.sh` → `PASSED WITH WARNINGS: 61 warning(s), 0 error`
(đúng 61 như baseline ghi trong `v3-e2e-ui-done.md` ⇒ tôi **không thêm** warning nào; `.sh` không thuộc budget LOC — `STAGED_SOURCE` chỉ gate `.py/.ts/.tsx`, và script cùng cỡ với `golden2-leave.sh` 673 dòng).

## 4. Bảng tổng kết — 3 lượt `make e2e-local-quick` + 1 lượt lane model thật

**Lượt 1 · 11:36 → 11:56 (cụm còn tốt) — 4/5 lane xanh, đúng số B kỳ vọng**

```
  LANE        STATUS CHECKS    TIME    LOG
  golden2     FAIL   32/50     867s    …/golden2.log
  teach_byot  PASS   25/25     7s      …/teach_byot.log
  device1     PASS   48/48     335s    …/device1.log   (retried after infra heal)
  device2     PASS   17/17     3s      …/device2.log
  parity      PASS   20/20     16s     …/parity.log
      · cluster healed 1 time(s) during this run (TD-0575)
 ✗ 1 of 5 lane(s) FAILED
```
⇒ `teach_byot 25/25` ✅ · `device 48/48 + 17/17` ✅ · `parity 20/20` ✅ — **đúng y kỳ vọng của B**. Chỉ `golden2` đỏ (§5).

**Lượt 3 · 13:05 → 13:40 (sau khi agent kia deploy lại api) — có nhãn nguyên nhân**

```
  LANE        STATUS CHECKS    TIME    LOG
  golden2     FAIL   31/50     861s    …/golden2.log
  teach_byot  FAIL   5/13      540s    …   (token expired mid-lane (realm access token = 300s))
  device1     FAIL   24/31     661s    …   (a bounded wait expired (cluster slower than the lane budget))
  device2     PASS   17/17     2s      …/device2.log
  parity      PASS   20/20     15s     …/parity.log
 ✗ 3 of 5 lane(s) FAILED
```

**Lane model thật (`--only teach,kb`) · 13:42 → 13:50**

```
  teach       PASS   19/19     51s     …/teach.log
  kb          FAIL   14/15     438s    …/kb.log
```
`teach` **19/19 xanh với model thật**. `kb` đỏ **đúng 1 test**: `kb.spec.ts:168 · upload → sẵn dùng → FAQ tự sinh`
chạy 7,0 phút rồi trượt `toBeVisible` — **trùng khít TD-0340 đã có trong ledger** (“lane `kb` còn flake do ĐỘ TRỄ MODEL”,
cũng 14 passed/1 failed, test đó chạy lại thì PASS). Không phải nợ mới.

## 5. Vì sao `golden2` đỏ — KHÔNG phải lỗi sản phẩm, KHÔNG phải do runner

Ba lượt đỏ **đúng cùng một dòng**: `[b8] FAIL other-key replay → HTTP 401 (expected 409)` (32/50 · 31/50 · 31/50).
Không phải flake — là một biên xác định:

1. **Realm phát access token sống 300 s.** Đo trực tiếp, không suy đoán: cùng một token, cùng một endpoint —
   `t=0s GET /api/auth/me → 200` · `t=310s → 401 {"detail":"invalid token: Signature has expired"}`.
   (`exp - iat = 300`; `AGENTOPS_DEV_AUTH` **không** set ⇒ token Keycloak thật, có hết hạn.)
2. **Lane đăng nhập MỘT lần** rồi dùng lại token suốt lượt, mà lượt dài **861–868 s** ⇒ mọi lời gọi sau mốc
   5 phút trả 401 và đổ dây sang các assert sau. `teach_byot` in thẳng chuỗi đó: `HTTP 401 … 'Signature has expired'`.
3. **Sản phẩm vẫn đúng:** run mà `golden2` bỏ dở (`run_e898ddd971504212`) **tự về `awaiting_approval`** mấy phút sau —
   tức luồng nghỉ phép chạy được, chỉ là chậm hơn hạn chờ 180 s của lane.

⇒ Ghi **TD-0578** (sửa ở helper login của lane: refresh theo `exp`; hoặc nâng `accessTokenLifespan` **chỉ** ở overlay local).
Runner đã dán nhãn `token expired mid-lane (realm access token = 300s)` vào bảng để không ai đọc nhầm là lỗi sản phẩm.
**Tôi không sửa `golden2-leave.sh`** — ngoài phạm vi việc này (§13.1.6), và đổi cách xác thực của một lane cần review riêng.

**Nhiễu môi trường cộng thêm (đã đo, không đoán):** `agentos-api` bị **agent khác deploy lại lúc ~12:50**
(pod hash `7cd49f64d5` → `58b978cb47`, 14 phút tuổi) ⇒ `teach_byot` từ **7 s** (25/25, lượt 1) thành **540 s**;
`device1` từ 335 s thành 1847 s. Lúc kiểm lại: `healthz` 5 ms, login 30 ms ⇒ cụm tự lành, không phải lỗi sản phẩm.
LLM của cụm trỏ `https://mkp-api.fptcloud.com/v1` (`gemma-4-26B-A4B-it`) nên độ trễ model đi qua mạng, dao động mạnh.

## 6. Nợ mới ghi (đều CÓ SẴN, không do nhánh này)

| ID | Sev | Nội dung | Chứng minh là có sẵn |
|---|---|---|---|
| **TD-0578** | P2 | Lane E2E đăng nhập 1 lần + token realm 300 s ⇒ lane > 5 phút tự 401 và đổ dây | Đo token 200→401 ở t=310 s; nhánh này không chạm `services/` hay script lane |
| **TD-0579** | P2 | `step` thiếu khoá `id` ⇒ `KeyError: 'id'` tại `services/runtime/workflow.py:1968` (`_run_frontier`), activation Temporal **retry vĩnh viễn**, 3 run (`run_c6853208256b41b9`, `run_27f69e50fff14f93`, `run_7bba3cd03b5a46a3`) kẹt `running` ≥ 3 giờ, không ai được báo — trái bất biến “fail-loud hoặc degrade-to-resolvable” | Lần đầu xuất hiện trong log worker **10:18:56**, tức **77 phút TRƯỚC** khi tôi chạy lượt đầu (11:36); nhánh không chạm `services/` |

## 7. Hai bug của CHÍNH runner — tôi tự tìm khi chạy thật và đã sửa

1. **Port-forward sống sót sau khi thoát** (yêu cầu “trap dọn” bị vi phạm). Gốc: `kc port-forward … &` background một
   **shell function** ⇒ `$!` là subshell (50142), `kubectl` thật (50144) thành con mồ côi (`ppid=1`) giữ cổng 5435 cho
   lượt sau. Sửa: background `kubectl` trực tiếp để `$!` là pid thật. Kiểm lại: tạo pid 7918 → thoát → `ps` **none**.
2. **Hai lượt chạy cùng giây ghi chung thư mục log** (xoá bằng chứng của nhau). Sửa: `tmp/e2e-local/<ts>-<pid>/`.
   Kiểm lại: chạy song song 2 lượt → `…-135125-89107` và `…-135125-89108`, cả hai `parity 20/20`.

Ngoài ra `shellcheck` bắt **một bug thật của bash 3.2**: `local name="$1" log="…/$name.log"` chết
`unbound variable` dưới `set -u` (xác nhận bằng `/bin/bash -c` trên máy) ⇒ tách thành 2 câu `local`.

## 8. Một cải tiến thiết kế đáng nói: đo sức khoẻ **trong lúc** lane chạy

Lượt 1 cho thấy cách phân loại “lỗi hạ tầng” ban đầu của tôi **chưa đủ**: `golden2` chạy xuyên qua một lần cụm hỏng
nhưng không in chuỗi transport nào, và khi lane kết thúc thì ingress đã 200 lại ⇒ kiểm-sau-khi-chết báo “healthy”,
lane trông như lỗi sản phẩm. Nên thêm **sampler lấy mẫu `/healthz` 10 s/lần trong suốt lane**
(`<lane>.health`): lane đỏ + có mẫu hỏng trong cửa sổ ⇒ hạ tầng ⇒ chữa + retry 1 lần; lane đỏ mà **cả cửa sổ đều 200**
⇒ phát hiện thật, **không** retry. Bắt được ngay ở lượt 2:
`· the ingress failed 1 health sample(s) during this lane (first: 2026-10-19 12:35:50)`.

## 9. Việc còn lại / gợi ý cho B

1. **`golden2` không thể 50/50 trên máy này tới khi xử TD-0578** (861 s > 300 s là số học, không phải flake).
   Muốn xanh ngay: xử TD-0578, hoặc tạm `--skip golden2` khi chỉ cần smoke.
2. **TD-0579**: nên dọn 3 run kẹt (`temporal workflow terminate`) và validate `step.id` ở biên — run kẹt vĩnh viễn
   làm mọi lane device đo nhiễu.
3. Cụm này đang có **nhiều agent dùng chung**; một lần `deploy-fast.sh` của người khác giữa lượt chạy sẽ làm đỏ
   vài lane. Khi cần số “sạch”, chạy lúc không ai deploy, hoặc chạy lại lane đỏ.
4. **Chưa commit, chưa push** theo đúng yêu cầu.
