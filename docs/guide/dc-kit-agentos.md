# Hướng dẫn sử dụng DC kit trong AgentOS

> Đối tượng: thành viên team AgentOS (người viết ticket, người duyệt, người review/merge, người vận hành).
> Hiện trạng ghi theo `origin/ci` của AgentOS ngày 30/11/2026 (handoff `docs/_handoff/dc-on-eks-stage-2-done.md`)
> và cấu hình đang chạy trên dev EKS đo ngày 27/11/2026. Khi tài liệu này lệch với repo hoặc cụm, repo và cụm đúng.
>
> Bản Confluence: [Hướng dẫn sử dụng DC kit trong AgentOS](https://confluence.frt.vn/spaces/AIN/pages/367073037)
> (cùng nội dung, có ảnh demo). Sửa file này trước, rồi chép lên Confluence.

Đọc nhanh theo vai trò:

| Bạn là | Đọc |
|---|---|
| Người viết ticket | [4.3 Viết ticket](#43-bước-1-viết-ticket), [4.4 Gắn nhãn](#44-bước-2-gắn-nhãn-dc-và-trả-lời-câu-hỏi), [7 Demo](#7-demo-sử-dụng) |
| Người quyết nghiệp vụ | [4.5 Duyệt kế hoạch](#45-bước-3-duyệt-kế-hoạch) |
| Người review/merge | [3.3 Nguyên tắc](#33-nguyên-tắc), [4.7 Review và merge](#47-bước-5-review-và-merge-mr-gom) |
| Người vận hành | [4.8 Chạy tay](#48-chạy-tay-một-issue-chỉ-người-vận-hành), [5 Sự cố](#5-sự-cố-thường-gặp), [8 Máy vận hành Linux](#8-máy-vận-hành-linux-dùng-chung) |

---

## 1. DC kit là gì

DC kit (Digital Coder, gói `dc` trong repo kit `frt-public-projects/toys/kiro-crew`) nhận một yêu cầu, tự lập kế
hoạch, chia việc cho nhiều agent viết code song song, cho máy kiểm kết quả, cho một reviewer độc lập đọc diff, rồi mở
merge request. Người chỉ làm những việc máy không tự suy ra được: viết yêu cầu, trả lời câu hỏi nghiệp vụ, duyệt kế
hoạch, review và merge vào `ci`.

Với AgentOS, đầu vào thường là một **ticket Jira project AG gắn nhãn `dc`**. Đầu ra là **MR vào nhánh `ci`** do người
merge. DC không bao giờ tự merge vào `ci` hay `main`.

### Thuật ngữ

| Thuật ngữ | Nghĩa |
|---|---|
| Kit | Repo `kiro-crew`, dùng chung cho nhiều dự án (AgentOS, LAB, Pharmacy). Team AgentOS không sửa code kit; thiếu gì thì mở issue ở repo kit. |
| Lượt (run) | Một lần `dc.run` xử lý một issue GitLab, từ kế hoạch tới MR. |
| Ticket / phần / issue | Ticket Jira nói *muốn gì*; kit tách ticket thành các *phần*, mỗi phần là một issue GitLab `[AG-n.k]` nói *sửa gì ở đâu*. |
| Nhánh ticket | `dc/AG-<n>`, cắt từ `main`. MR của từng issue đi vào nhánh này; cuối cùng có một MR gom `dc/AG-<n>` → `ci`. |
| Lệnh kiểm (`check`) | Lệnh tất định quyết định xanh/đỏ cho code agent viết. Ở AgentOS là `scripts/dc/check.sh`. |
| Vùng cổng | Các file mà diff của DC không được chạm (hook, CI, script cổng, infra, cấu hình công cụ). Chạm vào là đỏ. |
| Người vận hành (operator) | Người giữ cấu hình cụm (`dc-project.toml`), áp cấu hình CronJob, chạy tay khi cần. Hiện chỉ có KhoiPD. |
| Sổ (ledger) | File trạng thái theo ticket trên PVC của CronJob, là nguồn sự thật của luồng Jira. |

---

## 2. Kiến trúc

### 2.1 Tổng quan hệ thống

```mermaid
flowchart LR
    W(["Người viết ticket"])
    B(["Người quyết nghiệp vụ"])
    O(["Người vận hành"])
    T(["Người kỹ thuật"])

    subgraph Jira["Jira AG"]
        TK["Ticket<br/>nhãn dc → dc-ready"]
    end

    subgraph EKS["dev EKS, ns dc-kit"]
        CFG["ConfigMap, PVC sổ,<br/>Secret dùng chung"]
        CJ["CronJob<br/>dc-flow-agentos-5b72ba<br/>5 phút một lần"]
        J2["Job pha 2<br/>mỗi issue một Job"]
    end

    subgraph RAI["RAI"]
        CTX["Context engine<br/>đọc code đã index,<br/>đồ thị gọi giữa repo"]
        CF["Confluence<br/>trang kế hoạch"]
        CH["FPTChat<br/>báo người quyết"]
    end

    subgraph GitLab["GitLab agentos"]
        IS["Issue AG-n.k<br/>nhãn dc-burn"]
        BR["Nhánh dc/AG-n"]
        MRG["MR gom<br/>dc/AG-n → ci"]
        CI["Nhánh ci<br/>→ deploy-eks"]
    end

    W -->|"(1) viết, gắn nhãn dc"| TK
    B -->|"(4) trả lời, gắn dc-ready"| TK
    TK -->|"(2) đọc ticket"| CJ
    CJ -.->|comment hỏi| TK
    CJ -->|"(3) lập kế hoạch"| CTX
    CJ -->|đăng kế hoạch| CF
    CJ -->|thông báo| CH
    CJ -->|"(5) tạo issue"| IS
    CJ -->|"(6) phóng Job"| J2
    J2 -->|"(7) MR issue, kit tự merge"| BR
    BR --> MRG
    T -->|"(8) review, merge"| MRG
    MRG --> CI
    O -->|flowcron apply| CFG
    CFG -.- CJ
```

Số trên mũi tên là thứ tự các bước. Tên đầy đủ của các thành phần:

| Ô trong sơ đồ | Thành phần |
|---|---|
| Jira AG | Jira `reqs.frt.vn`, project AG |
| ConfigMap, PVC sổ, Secret dùng chung | ConfigMap `dc-flow-agentos-5b72ba-config`; PVC chứa sổ theo ticket và sổ chi phí; Secret `dc-gitlab`, `dc-kiro`, `dc-jira`, `dc-context`, `dc-claude` |
| RAI | RAI context engine `rai.frt.vn/mcp`; DC đăng Confluence và gửi FPTChat qua RAI |
| GitLab agentos | Repo `frt-public-projects/aix-bo/agentos` |

Điểm cần nhớ:

- Mọi agent (lập kế hoạch, viết code, review) chạy bằng **backend Kiro** (`DC_BACKEND_LOCK=kiro`), trả bằng credit
  Kiro từ Secret `dc-kiro`.
- DC **đọc code qua RAI** (context engine) khi lập kế hoạch, và **clone nhánh từ GitLab** khi viết code trong Job.
- AgentOS dùng chung Secret với 5 CronJob khác (LAB x2, Pharmacy x3). Ticket, comment và commit của DC hiện mang tài
  khoản của KhoiPD.

### 2.2 Phần của kit và phần riêng của AgentOS

| Của kit (không chép vào repo AgentOS) | Riêng AgentOS |
|---|---|
| `dc.run`, `dc.fleet`, `dc.flow`: lập kế hoạch, chia task, review, mở MR | `.dc.toml` ở gốc repo: lệnh kiểm, nhánh đích `ci`, backend, trần chi phí |
| Sandbox cho code agent viết (bubblewrap trên Linux) | `scripts/dc/check.sh`: chạy `.githooks/pre-commit` trên diff của nhánh, ruff, vitest ui-v2, bff, contracts, pytest (khi có Postgres) |
| Cổng chung: file khoá, file rủi ro, secret, nới test | Vùng cổng của repo (`GATE_RE` trong `check.sh`) |
| Lớp cụm `cluster/`: image, Job, CronJob (`cluster.launch`, `cluster.batch`, `cluster.flowcron`) | `scripts/dc/generate.sh`: sinh lại client khi contract đổi |
| Luồng Jira (`dc.flow`), khuôn ticket (`docs/ticket-guide.md` của kit) | `scripts/dc/metrics.py`: số đo theo lượt và số nền của dự án |
| | ADR-0101: DC được commit/push ở đâu, ai merge |
| | `dc-project.toml` (trên máy người vận hành, không nằm trong repo) |

Các file `scripts/dc/run-eks.sh`, `incluster-entrypoint.sh`, `claude-token-wrapper.sh`, `sandbox_probe.py`,
`scripts/lib/dc-eks.sh`, `infra/docker/dc.Dockerfile` **không còn dùng** từ 11/11/2026; giữ để tra cứu.

### 2.3 Bên trong một lượt `dc.run` (một issue → một MR)

```mermaid
flowchart TD
    A["Đọc issue GitLab<br/>(title + mô tả)"] --> P["Lập kế hoạch<br/>planner chỉ đọc, chia task"]
    P --> TS["Các task chạy song song<br/>mỗi task một worktree + một agent"]
    TS --> G["Cổng task, rẻ trước:<br/>file rủi ro → file khoá → secret<br/>→ nới test → check.sh → review task"]
    G -->|"đỏ: lý do file:dòng về agent"| TS
    G -->|xanh| M["Gộp vào nhánh tích hợp<br/>generate + check lại"]
    M --> AC["accept: check.sh --accept<br/>(chạy 2 lần)"]
    AC -->|trượt| FX["Agent sửa trên nhánh tích hợp<br/>(bản sửa qua lại đủ cổng)"]
    FX --> AC
    AC -->|đạt| R["Reviewer độc lập rà toàn diff"]
    R -->|P0/P1| FX
    R -->|"không P0/P1<br/>P2/P3 ghi vào MR"| PUB["Publish: đẩy nhánh, mở MR<br/>mô tả dựng từ kết quả thật"]
    PUB --> REP["report.json: thời gian, chi phí,<br/>số vòng, lý do trượt"]
```

- Mỗi task có tối đa `rounds` (3) lượt sửa theo lỗi máy và `review_rounds` (2) lượt sửa theo review. Hết quỹ thì task
  `failed`, lượt không ra MR.
- Agent tự dừng (`DC-BLOCKED`) khi gặp điều không tự quyết được; reviewer quyết thay hoặc đẩy lên người
  (`needs_decision`). Phần chờ người được tách thành issue con `[Chờ quyết] tách từ #n`.
- P2 của reviewer thành issue theo sau, link trong MR.

### 2.4 Lệnh kiểm của AgentOS (`scripts/dc/check.sh`)

DC chạy git với `core.hooksPath=/dev/null` (hook trong worktree là code agent sửa được). Vì vậy lệnh kiểm phải tự
chạy lại cổng của repo:

1. Dựng một thư mục git tạm trỏ về kho object thật, HEAD = merge-base với `origin/ci`, rồi chạy **nguyên bản**
   `.githooks/pre-commit` trên diff của nhánh. Một nguồn luật duy nhất.
2. **Vùng cổng**: diff chạm hook, `scripts/ci|dc|gitlab|contracts|lib|hooks/`, `infra/`, `.kiro/`, `CLAUDE.md`,
   `Makefile`, `.dc.toml`, script quét, baseline, cấu hình công cụ (`package.json`, `pyproject.toml`,
   `requirements*.txt`, `tsconfig*.json`, cấu hình eslint/vite/vitest/playwright…) ⇒ đỏ và dừng ngay.
3. **Chỉ lỗi mới chặn**: ruff và vitest so với merge-base; lỗi có sẵn trên `ci` không chặn.
4. **pytest** cho các file test liên quan tới diff, chỉ khi lượt chạy có Postgres sidecar (`DC_SERVICE_DIR`). Trên
   CronJob hiện **chưa bật** (xem mục 6).

Mã thoát: `0` đạt · `1` cổng đỏ · `2` không chạy được (lỗi hạ tầng, không giao cho agent sửa).

### 2.5 Ranh giới bảo mật

| Lớp | Chặn gì |
|---|---|
| Sandbox OS (bubblewrap) | Không đọc nơi giữ credential; chỉ ghi được worktree và thư mục tạm; không ghi `.git`, `.kiro`, `.claude`, `.mcp.json`; lệnh kiểm không có mạng |
| Tầng tool của agent | Agent Kiro chỉ có tool file (read/glob/grep/write) với `deniedPaths`, **không có shell** |
| Cổng sau lượt agent | Mọi lệnh cổng và reviewer chạy trên bản checkout mới của đúng commit; quét secret; file khoá; nới test |
| Quy tắc của repo (ADR-0101) | DC chỉ commit/push trên nhánh nó tạo; không merge vào `ci`; vùng cổng do người sửa |

Token (GitLab, Kiro, Jira, RAI) nằm trong Secret của cụm, không vào môi trường của code agent, log hay `report.json`.

---

## 3. Working model

### 3.1 Vai trò

| Vai trò | Ai (hiện tại) | Làm gì |
|---|---|---|
| Người viết ticket | Bất kỳ ai trong team | Viết ticket AG theo khuôn, tự kiểm mô tả, gắn nhãn `dc` |
| Người quyết nghiệp vụ | Được gắn thẻ trong `[flow] notify` (hiện NhiLNY) | Trả lời câu hỏi của DC, duyệt trang kế hoạch (gắn `dc-ready`) |
| Người kỹ thuật | Chưa khai trong `notify.tech` | Review MR gom, chạy pytest EKS cho phần Python, merge vào `ci` |
| Người vận hành | KhoiPD | Giữ `dc-project.toml`, `flowcron apply`, chạy tay issue, xử lý ticket kẹt, đọc sổ chi phí |
| Team lead | — | Duyệt trần chi phí theo ngày, chọn người vận hành và người kỹ thuật |
| DC (kit) | CronJob + Job trên EKS | Kiểm ticket, hỏi, lập kế hoạch, tạo issue, code, kiểm, review, mở MR, merge MR issue vào `dc/AG-<n>` |

### 3.2 RACI theo bước

| Bước | Viết ticket | Nghiệp vụ | Kỹ thuật | Vận hành | DC |
|---|---|---|---|---|---|
| Viết ticket + gắn `dc` | **R/A** | C | C | | |
| Kiểm ticket, hỏi khi thiếu | I | I | | | **R** |
| Trả lời câu hỏi (sửa mô tả) | **R** | **A** | C | | |
| Lập + đăng kế hoạch Confluence | I | I | I | | **R** |
| Duyệt kế hoạch (`dc-ready`) | C | **R/A** | C | | |
| Tạo issue, code, MR issue → `dc/AG-<n>` | | | I | I | **R** |
| Review + merge MR gom → `ci` | I | I | **R/A** | C | |
| Ticket kẹt, cấu hình, chi phí | | | C | **R/A** | |

R = làm, A = chịu trách nhiệm cuối, C = được hỏi ý kiến, I = được báo.

### 3.3 Nguyên tắc

- **DC không merge vào `ci`.** Merge vào `ci` là đưa code vào nhánh được deploy lên dev EKS (job `deploy-eks` chạy tay từ #2669), nên người merge.
- **Điều kiện merge** (ADR-0101): reviewer của kit không báo P0/P1 và không có P2 là regression do chính MR; MR đổi
  Python không có test đỏ mới so với merge-base khi chạy trên cụm (`scripts/test-eks.sh`, so danh sách test đỏ);
  không xung đột, quét secret sạch, lệnh kiểm xanh; merge squash, tiêu đề conventional commit có số issue. Thiếu một
  điều kiện thì người quyết.
- **Ticket nhỏ**: một module, vài file, AC đo được. Ticket lớn hoặc mơ hồ tốn credit và hay trượt.
- **Việc phù hợp với DC**: tech-debt, bug có phạm vi rõ, thay đổi trong ui-v2 / bff / services không chạm vùng cổng.
- **Việc nên để người làm**: sửa vùng cổng (hook, CI, infra, `.kiro/`, `package.json`, `requirements*.txt`…), thêm
  dependency, đổi `contracts/` (image Job chưa có toolchain Rust), việc cần pytest chạy trong vòng lặp của agent.
- **Jira và GitLab là nơi trao đổi.** DC chỉ đọc **mô tả** ticket, không đọc comment hay chat (trừ câu trả lời dạng
  `1A` cho câu hỏi ở bước kế hoạch). Ghi chú của phiên vận hành trên MR bắt đầu bằng `[dc-pilot]`.

---

## 4. Quy trình sử dụng

### 4.1 Luồng chính: từ ticket Jira tới `ci`

```mermaid
flowchart TD
    A1["<b>Giai đoạn 1: Chuẩn bị ticket</b><br/>Người viết ticket tạo ticket AG theo khuôn,<br/>gắn nhãn dc"]
    A2{"DC kiểm mô tả:<br/>đủ tiêu chí chấp nhận?"}
    A3["DC comment câu hỏi A/B/C.<br/>Người viết SỬA MÔ TẢ ticket"]
    B1["<b>Giai đoạn 2: Lập kế hoạch</b><br/>DC đọc code qua RAI, chọn repo,<br/>chia ticket thành các phần"]
    B2{"Còn câu hỏi<br/>nghiệp vụ?"}
    B3["Người quyết nghiệp vụ<br/>trả lời bằng comment 1A, 1B"]
    C1["<b>Giai đoạn 3: Duyệt kế hoạch</b><br/>DC đăng trang kế hoạch lên Confluence,<br/>comment link lên ticket, báo FPTChat"]
    C2{"Người quyết nghiệp vụ<br/>đồng ý kế hoạch?"}
    D1["<b>Giai đoạn 4: DC code, không cần người</b><br/>DC tạo nhánh dc/AG-n và các issue GitLab.<br/>Mỗi issue một Job: code, kiểm, review, MR.<br/>Kit tự merge từng MR issue vào dc/AG-n"]
    E1["<b>Giai đoạn 5: Đưa vào ci</b><br/>DC mở MR gom dc/AG-n → ci"]
    E2["Người kỹ thuật review MR gom,<br/>chạy test-eks nếu đổi Python, merge"]
    E3["Người vận hành<br/>đánh dấu ticket done"]

    A1 --> A2
    A2 -->|thiếu| A3
    A3 -->|DC đọc lại mô tả| A2
    A2 -->|đủ| B1
    B1 --> B2
    B2 -->|có| B3
    B3 -->|DC lập lại| B1
    B2 -->|không| C1
    C1 --> C2
    C2 -->|"không: comment xin sửa"| B1
    C2 -->|"đồng ý: gắn nhãn dc-ready"| D1
    D1 -->|đủ mọi issue| E1
    E1 --> E2
    E2 --> E3

    classDef human fill:#fde2c4,stroke:#d9822b,color:#000
    classDef machine fill:#dbe9ff,stroke:#3b6fd1,color:#000
    class A1,A3,B3,C2,E2,E3 human
    class A2,B1,B2,C1,D1,E1 machine
```

Ô màu cam là việc người làm, ô màu xanh là việc DC tự làm. DC quét Jira khoảng 5 phút một lần, nên sau mỗi bước
của người phải chờ ít nhất một lượt quét. Chi tiết từng giai đoạn ở mục 4.3 đến 4.7.

### 4.2 Trạng thái trong sổ (cho người vận hành)

Mỗi trạng thái thuộc một giai đoạn của 4.1:

| Giai đoạn | Trạng thái trong sổ |
|---|---|
| 1. Chuẩn bị ticket | `needs_info` (chờ người sửa mô tả), `ready` |
| 2. Lập kế hoạch | `planned`, `verified`, `needs_decision` (chờ người trả lời hoặc người vận hành `resolve`) |
| 3. Duyệt kế hoạch | `published` (chờ gắn `dc-ready`), `revise`, `approved` |
| 4. DC code | `issued`, `reviewed` |
| 5. Đưa vào `ci` | `done` |

```mermaid
stateDiagram-v2
    [*] --> needs_info: intake, thiếu AC
    [*] --> ready: intake, đủ
    needs_info --> ready: người sửa mô tả
    ready --> planned: plan
    ready --> needs_decision: plan có câu hỏi
    planned --> verified: verify đạt
    planned --> needs_decision: verify vẫn sai sau một lượt sửa
    needs_decision --> planned: plan lại sau khi người trả lời
    needs_decision --> revise: người vận hành resolve
    verified --> published: đăng trang kế hoạch
    published --> approved: người gắn dc-ready
    published --> revise: người comment xin sửa
    revise --> planned: lập lại kế hoạch
    approved --> issued: tạo nhánh + issue
    issued --> reviewed: review diff gộp
    reviewed --> done: MR gom merge, người vận hành resolve
    issued --> done: MR gom merge, người vận hành resolve
    done --> [*]
```

Sau khi MR gom đã merge, sổ chưa tự chuyển sang `done`; người vận hành chạy
`flowcron exec -- resolve --ticket AG-<n> --to done --reason "MR gom !<n> đã merge"`.

### 4.3 Bước 1: Viết ticket

Dán khuôn sau vào mô tả ticket Jira AG (họ wiki). Điền hết `<…>` và `...`; dòng không áp dụng thì xoá. Ticket mẫu đã
chạy thật: [AG-89](https://reqs.frt.vn/browse/AG-89) (mục 7).

```text
h3. Mục tiêu
<vấn đề nghiệp vụ, 1–3 câu>

h3. Phạm vi
*Trong phạm vi:*
* ...

*Ngoài phạm vi:*
* ...

h3. Tiêu chí chấp nhận
* Khi <điều kiện> thì <kết quả kiểm được>. Cách kiểm: <tay / tự động>

h3. Quy tắc nghiệp vụ
* Chưa chốt: <câu hỏi> — mặc định: <giá trị>

h3. Liên quan
* Làm giống: <màn hình/chức năng/ticket>
* Giao diện: <link thiết kế, hoặc "không có">
* Phi chức năng: <dữ liệu cá nhân, phân quyền, audit, hoặc "không áp dụng">

h3. Người quyết
* Nghiệp vụ: [~username]
```

Trường Jira khi tạo ticket AG: **Issue Type** `Story`, **Component** bắt buộc (hiện project chỉ có `KB`), **Labels**
`dc`, **Priority** (thành nhãn P0–P3 của issue), link **Blocks** (thứ tự giữa các ticket).

Lưu ý khi viết:

- **Mục "Tiêu chí chấp nhận" là bắt buộc**, mỗi dòng một hành vi dạng "Khi … thì …", đo được.
- Viết mô tả bằng markdown thì dùng `-` hoặc `*` cho danh sách AC, **không dùng `#`** (`#` thành tiêu đề, ra 0 tiêu
  chí).
- Đừng viết theo khuôn issue (FILES, Các bước, Done when): chọn file là việc của DC.
- Giá trị nghiệp vụ chưa chốt ghi `Chưa chốt: … — mặc định: …`; thiếu phần mặc định thì ticket bị chặn.
- Ở họ wiki, để một dòng trống trước `*Ngoài phạm vi:*`, không thì Jira hiện nó dính vào gạch đầu dòng trước.

Phép kiểm chặn ở intake (Definition of Ready):

| Mã | Chặn khi |
|---|---|
| D1 | Không có mô tả hoặc không có AC nào |
| D2 | Còn chỗ giữ chỗ của khuôn (`<điều kiện>`, `...`, `[~username]`) |
| D3 | Thiếu người quyết nghiệp vụ (chỉ chặn khi dự án khai `decider_sections`; AgentOS chưa khai) |
| D4 | Dòng "Chưa chốt" thiếu phần mặc định |
| D5 | Thiếu mục phạm vi (chỉ chặn khi dự án khai `scope_sections`; AgentOS chưa khai) |
| D6 | Link Confluence trong ticket mà DC không đọc được |

**Tự kiểm trước khi gắn nhãn** (chạy ở gốc clone kit, Linux/macOS/WSL2; chỉ đọc file, không gọi mạng, không tốn
credit). Lưu mô tả vào `mo-ta.txt`:

```bash
# in từng tiêu chí đọc được; không in dòng nào ⇒ ticket sẽ dừng ở intake
python3 -c "import sys; from dc.flowactext import acceptance_from_text; print(*acceptance_from_text(sys.stdin.read()), sep='\n')" < mo-ta.txt
# Definition of Ready: in danh sách mã còn thiếu, [] là đạt
python3 -c "import sys; from dc import flowactext, flowdor; t = sys.stdin.read(); c = {'scope_sections': ['Phạm vi'], 'decider_sections': ['Người quyết']}; print(flowdor.evaluate(t, flowactext.acceptance_for(t, c), c)['missing'])" < mo-ta.txt
```

### 4.4 Bước 2: Gắn nhãn `dc` và trả lời câu hỏi

- Gắn nhãn `dc`. Trong khoảng 5 phút DC đọc ticket.
- Thiếu thông tin ⇒ DC viết **một comment** gộp các câu hỏi đánh số, mỗi câu có lựa chọn A/B/C. **Trả lời bằng cách
  sửa mô tả ticket** theo lựa chọn; DC đọc lại mô tả ở lượt sau. Trả lời trong comment hay chat không có tác dụng.
- Câu hỏi phát sinh ở bước lập kế hoạch thì trả lời bằng **comment riêng** dạng `1A`, `1B: lý do`.

### 4.5 Bước 3: Duyệt kế hoạch

- DC đăng trang kế hoạch lên Confluence, comment link lên ticket và nhắn nhóm FPTChat.
- Người quyết đọc trang: các phần (mỗi phần một repo, một MR), file sẽ sửa, rủi ro đã chấp nhận, câu hỏi còn mở.
- Đồng ý ⇒ **gắn nhãn `dc-ready`**. Cần sửa ⇒ comment yêu cầu, DC lập lại kế hoạch. Không sửa tay trang đã đăng (DC
  phát hiện và dừng chờ người).

### 4.6 Bước 4: DC tạo issue và code

- DC tạo nhánh `dc/AG-<n>` (cắt từ `main`) và các issue `[AG-n.k]` nhãn `dc-burn`, có `Depends on` giữa các issue.
- Mỗi issue chạy thành một Job trên EKS, mở MR vào `dc/AG-<n>`; kit tự merge MR issue vào nhánh ticket khi đủ điều
  kiện.
- Team không cần làm gì ở bước này. Muốn xem tiến độ: xem issue/MR trên GitLab, hoặc nhờ người vận hành chạy `trace`.

### 4.7 Bước 5: Review và merge MR gom

Khi đủ issue, DC mở một MR gom `dc/AG-<n>` → `ci`. Người kỹ thuật:

1. Đọc mô tả MR: Verification, Senior review (P2/P3 của reviewer), Security scan, mục "Gate/infra touched" nếu có.
2. Đọc diff như MR thường. Mục "Gate/infra touched" nghĩa là diff sửa dữ liệu mà cổng đọc
   (`contracts/naming-map.json`, `scripts/fe-i18n-rules.json`, `docs/reports/error-contract-inventory.json`); xem kỹ.
3. **MR đổi Python**: chạy pytest vùng ảnh hưởng trên EKS cho cả merge-base và nhánh MR, so danh sách test đỏ:
   `bash scripts/test-eks.sh <các file test>`. Ghi kết quả vào MR.
4. Đủ điều kiện ở mục 3.3 ⇒ merge squash, tiêu đề conventional commit có số issue.
5. Báo người vận hành đóng ticket trong sổ (mục 4.2).

### 4.8 Chạy tay một issue (chỉ người vận hành)

Dùng khi cần chạy một issue GitLab có sẵn không qua Jira, hoặc cần Postgres sidecar cho pytest. Chạy từ clone kit
trên Linux/WSL2 (kit không chạy trên Windows):

1. Rà issue: không ai đang làm, file nêu trong mô tả còn trên `origin/ci`, mô tả nêu file và cách biết đã xong.
2. Nhận việc: `bash scripts/gitlab/claim.sh <n> --no-worktree`.
3. Một issue: `python3 -m cluster.launch …`; nhiều issue: `python3 -m cluster.batch --max-parallel <k> --batch-usd
   <trần>`. Cần pytest thì thêm `--service-image postgres=<ref>@sha256:<digest>` (image Postgres có pgvector).
4. DC mở MR từ `feat/<n>-dc-<run>` vào `ci`. Merge theo mục 3.3.
5. Ghi số đo: `python3 scripts/dc/metrics.py run …`.

Lệnh vận hành CronJob hay dùng:

```bash
python3 -m cluster.flowcron --config dc-project.toml status
python3 -m cluster.flowcron --config dc-project.toml apply                       # đổi cấu hình CronJob
python3 -m cluster.flowcron --config dc-project.toml exec -- report --all        # chi phí, thời gian theo bước
python3 -m cluster.flowcron --config dc-project.toml exec -- trace AG-<n>        # ticket → issue → MR
python3 -m cluster.flowcron --config dc-project.toml exec -- resolve --ticket AG-<n> --to done --reason "…"
```

---

## 5. Sự cố thường gặp

| Hiện tượng | Nguyên nhân hay gặp | Cách xử lý |
|---|---|---|
| Ticket gắn `dc` mà không có gì xảy ra | Ticket đã Done, sai project, hoặc CronJob bị tạm dừng | Kiểm statusCategory và nhãn; hỏi người vận hành `flowcron status` |
| DC hỏi lại "Khi nào thì ticket này được coi là xong?" | Bộ đọc ra 0 AC (thiếu mục, dùng `#` trong markdown, viết theo khuôn issue) | Sửa mục "Tiêu chí chấp nhận" theo mục 4.3, tự kiểm bằng lệnh |
| Trả lời trong comment mà DC không nhận | DC chỉ đọc mô tả ở bước intake | Sửa mô tả ticket |
| Ticket đứng ở `needs_decision` | Câu hỏi ở bước kế hoạch, kế hoạch vẫn sai sau một lượt sửa, trang bị sửa tay, không tạo được nhánh ticket | Người vận hành xem lý do trong sổ, `resolve` kèm câu trả lời |
| Lượt không ra MR, lý do "vùng cổng" | Việc cần sửa file trong vùng cổng (dependency, cấu hình công cụ, hook) | Người làm phần đó bằng MR thường; DC không làm được |
| `check.sh` thoát 2 | Lỗi hạ tầng (thiếu công cụ, thiếu `node_modules`, thiếu gói pytest) | Báo người vận hành; không nới cổng |
| Đổi `check.sh` hoặc `.dc.toml` mà Job vẫn chạy bản cũ | Pod clone nhánh `ci` | Chỉ có hiệu lực sau khi merge vào `ci` |
| MR gom đã merge nhưng ticket chưa `done` | Kit chưa tự chuyển trạng thái sau MR gom | Người vận hành chạy `resolve --to done` |

---

## 6. Giới hạn hiện tại và việc còn mở

DC đã chạy thật cho AgentOS (CronJob từ 23/11/2026; AG-1 và AG-6 đã vào `ci`) nhưng **chưa coi là triển khai xong**.
Bốn điều kiện, đều chưa đạt lúc viết:

| # | Điều kiện | Hiện trạng |
|---|---|---|
| 1 | Có ít nhất một người vận hành ngoài KhoiPD | Một người vận hành; `dc-project.toml` chỉ có trên máy KhoiPD. Máy vận hành Linux dùng chung đã dựng và chạy tay được một issue (mục 7.5, 8); còn thiếu `dc-project.toml` và quyền vào cụm |
| 2 | Trần chi phí theo ngày do team lead duyệt, đã áp lên CronJob | AgentOS đang không giới hạn (`day_usd`, `day_credits`); LAB/Pharmacy để 40 USD / 300 credit |
| 3 | Bước pytest chạy được trên CronJob | Chưa: kit chưa truyền image service ở `flowcron`, image Job chưa có gói bộ test, sidecar cần Postgres có pgvector (#2584) |
| 4 | Một đợt chạy đo tỷ lệ MR merge và chi phí mỗi MR, so với pilot trên Mac (2,25 USD/MR) | Chưa đo; chi phí trên cụm nằm trong sổ của kit trên PVC |

Giới hạn khác:

- Thay đổi Python không có pytest trong vòng kiểm của DC ⇒ người review chạy `scripts/test-eks.sh`.
- Image Job chưa có toolchain Rust ⇒ issue đổi `contracts/` vẫn chạy trên máy người vận hành.
- `notify.tech` rỗng ⇒ chưa người kỹ thuật nào được gắn thẻ tự động.
- Credit Kiro của AgentOS và Pharmacy rút chung 3 khoá trong `dc-kiro`.

---

## 7. Demo sử dụng

Một lượt chạy thật ngày 30/11/2026 (CronJob của dev EKS và máy vận hành `daidx`), ticket [AG-89](https://reqs.frt.vn/browse/AG-89):
thêm dấu `:` vào tiêu đề "Bốn khu vực chính" của trang Giới thiệu chung (`/overview`). Chọn thay đổi nhỏ nhất có
thể để không ảnh hưởng hệ thống: một chuỗi tiếng Việt, không backend, không dữ liệu. Người làm: HoanDH5 (viết
ticket, duyệt kế hoạch).

**Kết quả:** đi hết từ ticket tới MR gom vào `ci`.

- CronJob làm đúng nửa đầu: intake, kế hoạch, tạo issue.
- Pha 2 của CronJob (Job viết code) không chạy, nên người vận hành chạy tay `dc.run` cho issue
  [#2598](https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos/-/work_items/2598) trên máy vận hành Linux
  (mục 8). Lệnh kiểm và các cổng giống hệt trên cụm.
- DC mở [MR !922](https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos/-/merge_requests/922) vào
  `dc/AG-89` sau 6 phút 37 giây, tốn 3,55 credit. Lệnh kiểm xanh, reviewer PASS.
- MR gom [!923](https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos/-/merge_requests/923) `dc/AG-89` → `ci`
  đang chờ người kỹ thuật review và merge.

Vì sao phải chạy tay: [7.7](#77-chỗ-dừng-của-cronjob-pha-2-không-chạy).

### 7.1 Dòng thời gian

| Giờ (30/11) | Ai | Việc | Bằng chứng |
|---|---|---|---|
| 15:53 | HoanDH5 | Tạo ticket AG-89, gắn nhãn `dc` | ảnh 2 |
| 16:02 | DC | Đăng kế hoạch phiên bản 1 lên Confluence, comment link lên ticket (9 phút sau khi tạo) | ảnh 3, 4 |
| 16:11 | HoanDH5 | Đọc kế hoạch, thấy thiếu `vi.json`, comment xin sửa | ảnh 4 |
| 16:24 | DC | Đăng kế hoạch phiên bản 2 (đã thêm `vi.json`), 13 phút sau comment | ảnh 5 |
| 16:28 | HoanDH5 | Gắn nhãn `dc-ready` (duyệt) | ảnh 6 |
| 16:30 | DC | Tạo nhánh `dc/AG-89` và issue #2598 `[AG-89.1]` nhãn `dc-burn`, comment link lên ticket (2 phút sau khi duyệt) | ảnh 7, 8 |
| 16:30 → 18:30 | CronJob | Pha 2 không chạy lượt nào cho #2598 | mục 7.7 |
| 18:35 | HoanDH5 (vận hành) | Chạy tay `dc.run --from-issue 2598 --target dc/AG-89 --publish` trên VM `daidx` | log, mục 7.5 |
| 18:41 | DC | Mở MR !922 `feat/2598-dc-…` → `dc/AG-89`: lệnh kiểm GREEN, Senior review PASS, Security scan CLEAN | ảnh 9, 10, 11 |
| 18:49 | HoanDH5 (vận hành) | Merge !922 vào nhánh ticket (bước kit tự làm trên cụm) | |
| 18:57 | HoanDH5 (vận hành) | Mở MR gom !923 `dc/AG-89` → `ci`, comment link lên ticket | ảnh 12 |
| — | Người kỹ thuật | Review và merge !923 | chờ |

Thời gian người làm: khoảng 10 phút cho ticket và duyệt kế hoạch, cộng thời gian dựng máy vận hành (một lần). Chi phí
lượt code: 3,55 credit Kiro, 0 USD. Chi phí bước kế hoạch nằm trong sổ của kit trên PVC; người vận hành đọc bằng
`flowcron exec -- report --ticket AG-89`.

### 7.2 Ticket mẫu

Trang trước khi sửa:

![Trang Giới thiệu chung trước khi sửa](assets/dc-kit-agentos/01-overview-before.png)

Mô tả ticket (họ wiki). Trước khi gắn nhãn đã tự kiểm bằng lệnh ở mục 4.3: đọc được 2 tiêu chí, Definition of Ready
trả `[]`.

```text
h3. Mục tiêu
Chạy thử luồng DC kit của AgentOS từ ticket tới MR bằng một thay đổi giao diện rất nhỏ, không rủi ro: tiêu đề khung
"Bốn khu vực chính" trên trang Giới thiệu chung (/overview) có thêm dấu hai chấm ở cuối.

h3. Phạm vi
*Trong phạm vi:*
* Đổi chữ tiêu đề khung khu vực chính trên trang Giới thiệu chung từ "Bốn khu vực chính" thành "Bốn khu vực chính:" (bản tiếng Việt).

*Ngoài phạm vi:*
* Bản tiếng Anh "Four main areas" giữ nguyên.
* Không đổi tiêu đề, mô tả, thẻ, liên kết, bố cục hay màu nào khác của trang.
* Không đổi backend, API, cơ sở dữ liệu, cấu hình hay hạ tầng.

h3. Tiêu chí chấp nhận
* Khi mở trang Giới thiệu chung bằng tiếng Việt thì tiêu đề khung khu vực chính hiện đúng "Bốn khu vực chính:". Cách kiểm: tự động (vitest của trang Overview) và tay trên ci-agentos.frt.vn sau khi merge
* Khi mở trang Giới thiệu chung thì mọi chữ khác của trang giữ nguyên như trước. Cách kiểm: tự động

h3. Quy tắc nghiệp vụ
* Không áp dụng: chỉ đổi một chuỗi hiển thị.

h3. Liên quan
* Giao diện: không có thiết kế; trang hiện tại https://ci-agentos.frt.vn/overview
* Phi chức năng: không áp dụng

h3. Người quyết
* Nghiệp vụ: [~75626]
```

Trường Jira: Story, Priority Low, Component KB (trường bắt buộc, project chỉ có một giá trị), Labels `dc`.

![Ticket AG-89 vừa tạo](assets/dc-kit-agentos/02-ticket-created.png)

Intake đủ điều kiện thì DC **không comment**: ticket im lặng cho tới khi có kế hoạch. Có comment hỏi nghĩa là mô tả
thiếu (mục 4.4).

### 7.3 Trang kế hoạch và cách xin sửa

Kế hoạch phiên bản 1 ([trang Confluence](https://confluence.frt.vn/spaces/AO/pages/367073172)) có một phần AG-89.1,
sửa `Overview.tsx` và thêm `Overview.test.tsx`:

![Kế hoạch phiên bản 1](assets/dc-kit-agentos/03-plan-v1.png)

Đọc kế hoạch như đọc MR: file có đủ không, bước có đúng không. Phiên bản 1 **thiếu `services/ui-v2/src/i18n/vi.json`**:
file này sinh từ `defaultMessage` (`npm run i18n:extract`), và bước B4 của `.githooks/pre-commit`
(`scripts/check-fe-i18n.mjs`) đòi `vi.json` bằng đúng kết quả extract. Chỉ đổi `Overview.tsx` thì lệnh kiểm đỏ và agent
tốn thêm vòng sửa. Cách xin sửa: **comment trên ticket**, nói thiếu gì và vì sao, không sửa tay trang Confluence.

![Comment kế hoạch v1 và comment xin sửa](assets/dc-kit-agentos/04-ticket-comments-plan-v1-revise.png)

DC đọc comment, lập lại và đăng phiên bản 2 trên cùng trang (13 phút): thêm `vi.json` vào Files, thêm bước cập nhật
`vi.json` và lệnh `npm run check:i18n` vào "Xong khi".

![Kế hoạch phiên bản 2](assets/dc-kit-agentos/05-plan-v2.png)

Mục "Điểm verify chưa kiểm được" và "Câu hỏi mở (không chặn)" là chỗ DC tự báo điều nó chưa chắc; người duyệt nên đọc
kỹ hai mục này.

### 7.4 Duyệt và DC tạo issue

Kế hoạch đúng ⇒ gắn nhãn `dc-ready`:

![Ticket có nhãn dc-ready](assets/dc-kit-agentos/06-ticket-dc-ready.png)

Hai phút sau DC tạo nhánh `dc/AG-89` (cắt từ `main`) và issue #2598 `[AG-89.1]` nhãn `dc-burn`, rồi comment link lên
ticket:

![Comment DC đã tạo issue](assets/dc-kit-agentos/07-ticket-issue-created.png)

![Issue GitLab do DC tạo](assets/dc-kit-agentos/08-gitlab-issue.png)

Thân issue gồm: link ticket, Mục đích, AC phủ, FILES, Bối cảnh (đoạn trích code ở commit đích), Các bước, Xong khi.
Đây là thứ Job pha 2 đọc để code.

### 7.5 DC code và mở MR issue

Trên cụm, bước này do Job pha 2 tự làm. Ở demo, người vận hành chạy đúng lệnh đó trên máy vận hành (mục 8, đã có
`kiro-cli` đăng nhập, `glab` đăng nhập, clone `~/.dc-fleet/agentos-1` có `node_modules`):

```bash
cd ~/kiro-crew
export DC_BACKEND_LOCK=kiro                 # như pod của CronJob: mọi agent dùng Kiro
git -C ~/.dc-fleet/agentos-1 fetch origin dc/AG-89 && git -C ~/.dc-fleet/agentos-1 branch -f dc/AG-89 origin/dc/AG-89
python3 -m dc.doctor --repo ~/.dc-fleet/agentos-1 --backend kiro --target dc/AG-89 --run-check   # không tốn credit
python3 -m dc.run --repo ~/.dc-fleet/agentos-1 --from-issue 2598 --target dc/AG-89 --publish --backend kiro --budget-credits 150
python3 -m dc.status          # ở terminal khác: tiến độ từng task
```

`dc.doctor` phải ✓ hết; dòng cuối là `check.sh` chạy trên nhánh đích sạch, trong sandbox. Nhánh đích phải có cục bộ
trong clone (`branch -f`), không thì doctor báo "không xác định được commit của nhánh đích".

Kết quả của lượt (`dc.status`):

```text
20261130-113516-787319  agentos-1  #2598  kiro  done/done ✓  0:06:37  0.00 usd + 3.55 cr
  _plan                                       === 2026-11-30T11:35:43 xong ===
  guide-heading-colon  merged r1              === 2026-11-30T11:37:03 xong ===
  _review                                     === 2026-11-30T11:41:47 xong ===
```

DC chia issue thành một task (`guide-heading-colon`), xong ở vòng 1. Sau đó DC gộp vào nhánh tích hợp, chạy
`check.sh --accept`, cho reviewer độc lập rà, rồi đẩy nhánh và mở MR. Diff đúng ba file của kế hoạch v2:

```diff
--- services/ui-v2/src/pages/Overview.tsx
-  guideTitle: { id: "overview.guide.heading", defaultMessage: "Bốn khu vực chính", description: "Tiêu đề phần khu vực chính" },
+  guideTitle: { id: "overview.guide.heading", defaultMessage: "Bốn khu vực chính:", description: "Tiêu đề phần khu vực chính" },
--- services/ui-v2/src/i18n/vi.json
-    "defaultMessage": "Bốn khu vực chính",
+    "defaultMessage": "Bốn khu vực chính:",
+++ services/ui-v2/src/pages/Overview.test.tsx   (file mới, 41 dòng: 2 test vitest cho hai AC)
```

![MR !922 do DC mở](assets/dc-kit-agentos/09-mr-issue-922.png)

Mô tả MR do DC dựng từ kết quả thật. **Verification** là output của `check.sh --accept`: vitest ui-v2 318 file,
3255 test đạt, `[dc-check] GREEN`.

![Verification của MR !922](assets/dc-kit-agentos/10-mr-922-verification.png)

**Senior review** của reviewer độc lập: PASS, 0 P0/P1, một P3: `docs/guide/user-guide.html` còn trích tiêu đề cũ.
**Security scan**: CLEAN.

![Review, security scan và trạng thái merge của MR !922](assets/dc-kit-agentos/11-mr-922-review-security.png)

### 7.6 MR gom vào `ci`

MR issue đủ điều kiện (ADR-0101) thì merge vào nhánh ticket `dc/AG-89`; trên cụm kit tự làm bước này. Khi mọi phần
của ticket đã vào nhánh ticket, mở MR gom `dc/AG-89` → `ci`
([!923](https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos/-/merge_requests/923)):

![MR gom !923](assets/dc-kit-agentos/12-mr-gom-923.png)

Người review MR gom cần biết:

- **Nhánh ticket cắt từ `main`**, nên MR gom mang theo commit có trên `main` mà `ci` chưa có. Với AG-89 đó là #2522
  (`infra/helm/*/values-prod-eks.yaml`) và #2514 (pack `hr-h9`), nên MR có 8 file thay vì 3. Xem tab Changes trước khi
  merge; không muốn mang theo thì chỉ cherry-pick commit của MR issue.
- P3 của reviewer ghi trong mô tả MR gom.
- Sau khi merge và deploy, mở `/overview` kiểm tiêu đề "Bốn khu vực chính:", rồi người vận hành đóng ticket trong sổ
  (`resolve --to done`).

### 7.7 Chỗ dừng của CronJob: pha 2 không chạy

Số liệu từ GitLab ngày 30/11/2026 (nhãn `dc-burn`, nhánh `feat/<issue>-dc-*`):

| Issue | Tạo | Lượt `dc.run` / MR |
|---|---|---|
| #2350 `[AG-1.1]`, #2351 `[AG-6.1]` | 20/11 | MR !664, !666 merge vào `dc/AG-1`, `dc/AG-6` trong vòng 1 giờ |
| #2442 `[AG-12.1]` | 23/11 10:21 UTC | MR !748 lúc 10:59 UTC, merge vào `dc/AG-12` |
| #2446 `[AG-19.1]` | 23/11 14:45 UTC | chưa có, 7 ngày |
| #2598 `[AG-89.1]` | 30/11 09:30 UTC | CronJob: chưa có sau 2 giờ. Chạy tay: MR !922 lúc 11:41 UTC |

Từ chiều 23/11 (cùng ngày CronJob chuyển sang khoá backend `kiro`), pha 2 của CronJob chưa đưa issue `dc-burn` nào của
AgentOS ra MR. Nửa đầu của tick (intake → kế hoạch → issue) vẫn chạy, như AG-89 cho thấy. Sau khi nhánh ticket đủ
phần, CronJob cũng không mở MR gom: `dc/AG-12` có !748 merge từ 23/11 mà chưa có MR gom.

Cùng issue đó chạy tay trên máy vận hành thì ra MR trong 7 phút. Vậy issue, lệnh kiểm và backend Kiro đều ổn, lỗi
nằm ở pha 2 của pod CronJob. Từ ngoài cụm không xem được lý do. Người vận hành xem `fleet-run.log` của tick
(`flowcron status`, đoạn `===` của repo `aix-bo/agentos`) và sổ fleet. Phải sửa xong chỗ này thì team mới dùng được
luồng mà không cần người vận hành chạy tay (mục 6).

---

## 8. Máy vận hành Linux dùng chung

Kit không chạy trên Windows. Người vận hành cần một máy Linux (hoặc WSL2) có clone kit, công cụ và tài khoản. Team có
một VM dùng chung do anh Đạt cấp (`daidx`, Ubuntu 24.04.5, 16 vCPU, 30 GiB RAM, đĩa 193 GB). VM chỉ vào được qua VPN
hoặc mạng nội bộ FPT; key SSH dùng chung trong team, xin anh Đạt, không đưa lên git hay chat công khai.

### 8.1 Vào VM

```bash
# Linux / WSL2 / macOS: giải nén gói SSH anh Đạt gửi rồi
bash daidx-ssh/setup.sh      # chép key vào ~/.ssh, thêm Host daidx vào ~/.ssh/config
ssh daidx
```

Windows PowerShell: `ssh -i .\id_ed25519_daidx_team datnm11@<IP trong README của gói>`. Lỗi timeout là chưa bật VPN;
`Permission denied` là sai file key hoặc key chưa `chmod 600`.

### 8.2 Cài công cụ (đã làm trên `daidx` ngày 30/11/2026, làm lại khi dựng máy mới)

```bash
# 1. Sandbox của kit cần bubblewrap (socat, ripgrep cho agent)
sudo apt-get update && sudo apt-get install -y bubblewrap socat ripgrep unzip curl

# 2. Ubuntu 24.04 chặn user namespace của bwrap (kernel.apparmor_restrict_unprivileged_userns=1).
#    Cho riêng /usr/bin/bwrap một profile AppArmor, không tắt cơ chế cho cả máy.
sudo tee /etc/apparmor.d/bwrap >/dev/null <<'EOF'
abi <abi/4.0>,
include <tunables/global>

profile bwrap /usr/bin/bwrap flags=(unconfined) {
  userns,
  include if exists <local/bwrap>
}
EOF
sudo apparmor_parser -r /etc/apparmor.d/bwrap
bwrap --ro-bind / / --unshare-user --unshare-pid --proc /proc true && echo "bwrap OK"
# gỡ: sudo apparmor_parser -R /etc/apparmor.d/bwrap && sudo rm /etc/apparmor.d/bwrap

# 3. kiro-cli đúng dòng bản kit đã đo (kiro.TESTED trong dc/kiro.py, hiện 2.30.)
curl -fsSL https://cli.kiro.dev/install | bash -s -- --version 2.30.0 --force --no-modify-path
mkdir -p ~/.kiro ~/.local/share/kiro-cli
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc && export PATH="$HOME/.local/bin:$PATH"
kiro-cli --version            # kiro-cli 2.30.0

# 4. Clone kit (nhánh ci) vào home, không đặt trong /tmp
git clone https://git2.fptshop.com.vn/frt-public-projects/toys/kiro-crew.git ~/kiro-crew

# 5. Kiểm sandbox thật của kit: không gọi model, không tốn credit
cd ~/kiro-crew && python3 -m unittest tests.test_dc_sandbox tests.test_dc_kiro_linux -v
```

Kết quả trên `daidx` (30/11/2026): Python 3.12.3, git 2.43, glab 1.36, bubblewrap 0.9.0, kiro-cli 2.30.0; bài kiểm
sandbox `Ran 80 tests … OK (skipped=3)`, các lớp `RealSandbox` và `RealLinuxBox` đều chạy (không bị skip). Ba bài
skip là bài chỉ áp dụng cho macOS hoặc cho container có token nền tảng.

### 8.3 Chuẩn bị để chạy tay một issue (đã làm cho demo AG-89)

```bash
# 6. kiro-cli đăng nhập bằng IAM Identity Center của FRT (device flow: in URL + mã, mở URL trên máy có trình duyệt)
kiro-cli login --use-device-flow --license pro --identity-provider https://frt-aws.awsapps.com/start --region ap-southeast-1
kiro-cli whoami               # Logged in with IAM Identity Center … Email: <tài khoản>

# 7. glab đăng nhập host GitLab bằng token có scope api (đọc token từ stdin, không để trong lịch sử shell)
glab auth login --hostname git2.fptshop.com.vn --stdin < <file token một dòng> && rm <file token một dòng>
glab config set -h git2.fptshop.com.vn git_protocol https

# 8. Node 22 (ui-v2/bff) và ruff cho lệnh kiểm của AgentOS
#    Node: tải bản latest-v22.x từ nodejs.org vào ~/.local/node22 (kiểm SHASUMS256), thêm vào PATH
curl -LsSf https://astral.sh/uv/install.sh | sh && uv tool install ruff

# 9. Clone riêng cho dc (không dùng checkout đang làm việc) + node_modules ở clone đó
git -c credential.helper='!glab auth git-credential' clone --filter=blob:none \
  https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git ~/.dc-fleet/agentos-1
cd ~/.dc-fleet/agentos-1 && git config credential.https://git2.fptshop.com.vn.helper '!glab auth git-credential'
(cd services/ui-v2 && npm ci) && (cd services/bff && npm ci)
```

Rồi chạy theo mục 7.5: `dc.doctor --run-check`, sau đó `dc.run --from-issue <n> --target dc/AG-<k> --publish`.

Lưu ý khi dùng VM chung:

- Tài khoản Kiro và token GitLab trên VM là của người đã đăng nhập. Credit và commit tính cho người đó, và ai có key
  SSH của VM cũng dùng được hai tài khoản này. Ở demo là tài khoản cá nhân của HoanDH5, token GitLab hết hạn ngày
  01/12/2026. Chạy lâu dài thì dùng tài khoản bot: khoá API Kiro qua `DC_KIRO_API_KEY_FILE` (`docs/kiro-runbook.md`
  của kit) và token bot của GitLab.
- Đổi người: `kiro-cli logout`, `glab auth logout --hostname git2.fptshop.com.vn`, rồi đăng nhập lại.

### 8.4 Còn thiếu để vận hành CronJob từ VM

| Thiếu | Để làm gì | Cách làm |
|---|---|---|
| `dc-project.toml` + `kubectl` context tới cụm dev EKS | Xem/đổi CronJob, đọc `fleet-run.log` và sổ chi phí (`flowcron status`, `exec -- report`) | Xin KhoiPD bản `dc-project.toml` và quyền namespace `dc-kit` |
| PAT Jira trong `~/.kiro/jira-token` | Chạy luồng Jira từ máy (không qua CronJob) | Theo `dc/README.md` của kit, mục Jira bằng PAT |

Luồng Jira của team vẫn chạy trên CronJob, không phụ thuộc VM. VM dùng cho người vận hành: chạy tay issue (như demo)
và, khi có `dc-project.toml`, quản lý CronJob.

---

## 9. Tài liệu tham khảo

Trong repo AgentOS (`origin/ci`):

- `scripts/dc/README.md`: hướng dẫn vận hành, lệnh kiểm làm gì, số đo.
- `.dc.toml`: cấu hình DC của repo.
- `docs/roadmap/decisions/0101-dc-autonomous-commit-on-dc-branches.md`: ADR-0101, ai được merge.
- `docs/specs/dc-pilot.html`, `docs/specs/dc-on-eks.html`: spec pilot và chạy trên EKS.
- `docs/_handoff/dc-pilot-report.html`, `docs/_handoff/dc-on-eks-stage-2-done.md`: báo cáo pilot, hiện trạng EKS.

Trong repo kit (`frt-public-projects/toys/kiro-crew`, nhánh `ci`):

- `docs/ticket-guide.md`: viết ticket cho luồng Jira, Definition of Ready, bộ đọc AC.
- `docs/workflow.md`: các bước của một lượt `dc.run`.
- `docs/architecture.md`: mô-đun, ranh giới bảo mật, dữ liệu.
- `dc/README.md` mục "Luồng Jira → issue": lệnh `dc.flow`, máy trạng thái.
- `docs/ci-eks.md`, `docs/onboarding.md`, `docs/kiro-runbook.md`: chạy trên cụm, đưa dự án mới lên, backend Kiro.
