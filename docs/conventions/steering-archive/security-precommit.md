---
inclusion: always
---

# Pre-Commit Security Scan (Mandatory — All Workspaces)

> **Hard rule:** TRƯỚC KHI chạy `git commit` và `git push`, BẮT BUỘC scan
> bảo mật + sensitive data. KHÔNG có ngoại lệ kể cả "chỉ sửa typo", kể cả
> đang ở giữa workflow đã approve, kể cả khi user yêu cầu "commit nhanh giúp".
>
> Mục đích: chống leak secrets / API keys / PII / internal infra / customer
> data / IP của client / proprietary code-snippets ra public hoặc
> shared-with-vendor surfaces. Một lần leak là mãi mãi (history forensics,
> archives, scrapers, AI training data).
>
> **Layer 2 không thể bypass**: pre-commit hooks có thể bị `--no-verify`,
> bị disabled, bị skip qua web UI. Agent-side scan là layer độc lập.

## 1. Scope — when this rule fires

### 1.1 Always fires
- `git commit` (kể cả `--amend`, kể cả empty message, kể cả `--no-verify`)
- `git push` (kể cả force-push, kể cả branch không phải main / master)
- Public artifacts: `gh pr create`, `gh release create`, `gh gist create`
- Package publishes: `npm publish`, `pnpm publish`, `pip upload`,
  `cargo publish`, `docker push`, `helm push`
- Code-share with external surface: paste-bin links, public Slack/Discord
  channels, Notion/Confluence pages with public visibility, email attachments
- Sending code/files to AI APIs that may train on data (verify provider's
  retention policy first)

### 1.2 Does NOT fire
- Local-only operations: `git stash`, `git checkout`, `git rebase` (chưa push)
- Read-only inspections: `git log`, `git show`, `git diff`
- Sharing với người trong team đã có access (nội bộ private repo)

## 2. Secret pattern catalog (MUST be empty)

Scan TOÀN BỘ tracked files (không chỉ staged diff — public mirror snapshot
toàn working tree, leak ở đâu cũng exposed).

```bash
git ls-files -z | xargs -0 grep -nlE "$PATTERNS"
```

### 2.1 AI / LLM providers
- `sk-ant-[a-zA-Z0-9_-]{30,}` — Anthropic Claude
- `sk-proj-[a-zA-Z0-9_-]{40,}` — OpenAI project key
- `sk-[a-zA-Z0-9]{40,}` — OpenAI legacy key
- `AIza[0-9A-Za-z_-]{35}` — Google AI / Gemini / Maps / Firebase
- `mistral_[a-z]+_[A-Za-z0-9]{40,}` — Mistral
- `cohere_[A-Za-z0-9_-]{40,}` — Cohere
- `groq_[A-Za-z0-9]{40,}` — Groq
- `together_[A-Za-z0-9]{40,}` — Together AI
- `deepinfra_[A-Za-z0-9_-]{40,}` — DeepInfra
- `r8_[A-Za-z0-9]{30,}` — Replicate
- `hf_[A-Za-z0-9]{30,}` — HuggingFace

### 2.2 Source-code hosts
- `ghp_[A-Za-z0-9]{36}` — GitHub PAT classic
- `github_pat_[A-Za-z0-9_]{82}` — GitHub fine-grained PAT
- `gho_[A-Za-z0-9]{36}` — GitHub OAuth user-to-server
- `ghs_[A-Za-z0-9]{36}` — GitHub server-to-server
- `ghr_[A-Za-z0-9]{36}` — GitHub refresh
- `glpat-[A-Za-z0-9_-]{20,}` — GitLab PAT
- `gloas-[A-Za-z0-9_-]{40,}` — GitLab OAuth
- `bbpat_[A-Za-z0-9-_=]{40,}` — Bitbucket app password
- `azp_[A-Za-z0-9]{40,}` — Azure DevOps PAT (sometimes 52 chars base64)
- `atlassian_api_token` — search by env-var name + value `[A-Za-z0-9]{24}`

### 2.3 Cloud infra
- `AKIA[0-9A-Z]{16}` — AWS access key id (long-lived)
- `ASIA[0-9A-Z]{16}` — AWS access key id (STS)
- `(?i)aws_secret_access_key.{0,30}["'][A-Za-z0-9/+=]{40}["']` — AWS secret
- `gcp[-_]?service[-_]?account.{0,200}-----BEGIN PRIVATE KEY-----` — GCP SA JSON
- `\bAIza[0-9A-Za-z_-]{35}\b` — GCP API key
- `(?i)azure.{0,30}endpoint.{0,30}AccountKey=[A-Za-z0-9+/=]{60,}` — Azure storage
- `DefaultEndpointsProtocol=https;AccountName=.{1,40};AccountKey=[A-Za-z0-9+/=]{60,}` — Azure connection string
- `do_[a-f0-9]{64}` — DigitalOcean PAT
- `dop_v1_[a-f0-9]{64}` — DigitalOcean OAuth
- `LIN_API_[A-Za-z0-9]{40,}` — Linode API
- `\b[a-zA-Z0-9-_]{40}\.cloudflare\.com\b` — Cloudflare API token (heuristic)
- `cf_[A-Za-z0-9_-]{40,}` — Cloudflare token

### 2.4 Database / storage
- `postgres://[^:]+:[^@]+@` — Postgres URL with creds
- `postgresql://[^:]+:[^@]+@` — same
- `mysql://[^:]+:[^@]+@` — MySQL URL
- `mongodb(\+srv)?://[^:]+:[^@]+@` — MongoDB URL
- `redis://[^:]*:[^@]+@` — Redis URL with auth
- `(?i)mongodb_uri.{0,10}=.{0,5}["'][^"']*://[^:]+:[^@]+@` — env var form

### 2.5 Payments / commerce
- `sk_live_[A-Za-z0-9]{24,}` — Stripe live secret
- `sk_test_[A-Za-z0-9]{24,}` — Stripe test secret (still sensitive)
- `rk_live_[A-Za-z0-9]{24,}` — Stripe restricted live
- `whsec_[A-Za-z0-9]{32,}` — Stripe webhook secret
- `pk_live_[A-Za-z0-9]{24,}` — Stripe publishable (less sensitive but still)
- `EAA[A-Za-z0-9]{50,}` — Facebook user/app token
- `square_[a-z]+_[A-Za-z0-9_-]{20,}` — Square
- `adyen_[A-Za-z0-9]{40,}` — Adyen
- `xoxb-[A-Za-z0-9-]{40,}` — Slack bot token
- `xoxp-[A-Za-z0-9-]{40,}` — Slack user token
- `xapp-[A-Za-z0-9-]{40,}` — Slack app token
- `T[A-Z0-9]{8}/B[A-Z0-9]{8}/[A-Za-z0-9]{24}` — Slack webhook URL

### 2.6 Messaging / notifications / OAuth
- `[0-9]{8,11}:[A-Za-z0-9_-]{30,40}` — Telegram bot token
- `discord[-_]?[a-z]+.{0,30}["'][A-Za-z0-9._-]{50,}["']` — Discord bot/webhook
- `SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}` — SendGrid API key
- `key-[a-z0-9]{32}` — Mailgun
- `keyAP[A-Za-z0-9]{16}` — Mailchimp
- `AC[a-z0-9]{32}` — Twilio account SID
- `SK[a-z0-9]{32}` — Twilio API key

### 2.7 Crypto & encoded
- `-----BEGIN [A-Z ]*PRIVATE KEY-----` — PEM private (RSA/EC/PKCS8/DSA/OpenSSH)
- `-----BEGIN OPENSSH PRIVATE KEY-----` — explicit
- `-----BEGIN PGP PRIVATE KEY BLOCK-----` — GPG
- `-----BEGIN ENCRYPTED PRIVATE KEY-----` — PEM encrypted
- `-----BEGIN CERTIFICATE-----` (chỉ block nếu file là `.key` hoặc commit
  cert-with-key, cert public OK)
- `(?i)jwt[_-]?secret.{0,10}=.{0,5}["'][^"']{16,}["']` — JWT signing secret
- `eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+` — JWT itself
  (rarely should be in code; OK in test fixture)

### 2.8 Generic env-var assignment patterns
Catch-all cho format `KEY=value`:

```regex
(?i)(api[_-]?key|secret|token|password|passwd|credential|auth|access[_-]?key)\s*[:=]\s*["']?[A-Za-z0-9_/+=.\-]{20,}["']?
```

Filter false positives: trong `*.example.*` files, trong test fixtures
explicit (e.g. `tests/scrub.test.ts` verify scrubber redacts placeholder
patterns), trong markdown code blocks documenting WHAT to NOT commit.

### 2.9 False-positive whitelist policy

Match được phép TỒN TẠI nếu thuộc 1 trong:
- File path khớp `*.example.*`, `*.template.*`, `*.sample.*`, `examples/`, `templates/`
- File path là test fixture rõ ràng (`tests/scrub*`, `tests/console-scrub*`,
  `__tests__/`, `*.test.*` nhưng phải xác nhận literal là synthetic)
- Trong markdown code-fence hướng dẫn user "DON'T commit this" (search-up
  context: line trên có "example", "placeholder", "sample", "DO NOT", "DON'T")
- Literal là zero / repeated chars (`AAAA-BBBB-CCCC`, `xxxxxxxx`, `0000000`)

Tất cả case khác → BLOCK.

## 3. Sensitive content catalog (per-workspace customizable)

Mỗi workspace tạo `.kiro/steering/security-overrides.md` để override / extend
các pattern dưới đây với specifics của project. **Không hardcode workspace
identifiers vào rule global này.**

### 3.1 Always-on (universal)
- Real names trong code/comments (chỉ generic placeholders: `John Doe`, `Alice`)
- Real personal email (regex: `[A-Za-z0-9._%+-]+@(gmail|yahoo|hotmail|outlook|icloud|proton|me|fastmail|protonmail)\.[A-Za-z]{2,}` — provider list mở rộng)
- Real phone numbers (regex per region; e.g. VN `(\+?84|0)[35789][0-9]{8}`)
- Government IDs (SSN, TIN, citizen ID per country) — block any 9-12 digit
  numeric that matches local format
- Credit card numbers (Luhn-checked sequences)
- Real machine usernames in absolute paths: `/Users/<name>/`, `C:\Users\<name>\`,
  `/home/<name>/`. Replace với placeholder `<you>` / `<user>` trong tracked files.

### 3.2 Workspace-specific (define in security-overrides.md)
Examples — workspace nào CÓ thì khai trong file riêng:
- Customer names / company names from active client work (NDA / IP)
- Internal hostnames / private IPs / VPN URLs / staging URLs
- Real database names, schema names that hint at customer business
- License keys for proprietary 3rd-party libs the company licensed
- Internal OAuth client IDs / app IDs (often public-ish but can fingerprint)
- Real telegram/discord/slack handles of team members
- Real bot usernames / app names that match production identifiers
- Real Telegram user_ids, Discord IDs, Slack user IDs (PII)
- Real ProjectIDs from cloud accounts (GCP project, AWS account id)
- Internal documentation URLs (Confluence/Notion/SharePoint with auth)
- Internal CI/CD job names that hint at infra topology
- Customer data samples — even anonymized (re-identification risk)
- Trade-secret algorithms / business rules
- Reproducible patches for unfixed CVEs in proprietary code

### 3.3 Override file format

`<workspace>/.kiro/steering/security-overrides.md`:

```markdown
# Security overrides for <workspace>

## Sensitive identifiers (block on commit)
- Telegram handle: `@my_handle`, user_id `123456789`
- Personal email: `me@example.com`
- Real machine username: `/Users/myname/`
- Bot name: `mycompany_real_bot`
- Customer codenames: `ProjectAcme`, `CodenameDelta`

## Internal infra (block on commit)
- Hostname: `internal.company.com`, `vpn.company.com`
- Private IPs: `10.42.x.x`, `172.20.x.x` (in production code)
- API endpoints: `https://api-internal.company.com`
- Database: `prod-db.cluster-abc.us-east-1.rds.amazonaws.com`
```

Khi scan, agent đọc file này + rule global + assemble final regex.

## 4. .gitignore coverage (one-time per workspace)

Verify `.gitignore` cover ít nhất các nhóm:

```gitignore
# Secrets & credentials
.env
.env.*
!.env.example
!.env.template
*.key
*.pem
*.p12
*.pfx
*.crt
*.cert
*.csr
*.kdbx          # KeePass
*.gpg
*.asc

# Cloud / IaC state
.terraform/
*.tfstate
*.tfstate.backup
.tfvars
!example.tfvars
!*.example.tfvars
.serverless/
serverless.env.yml

# Service account JSON (NEVER commit)
**/service-account*.json
**/credentials.json
**/firebase-*-adminsdk-*.json

# Runtime state & databases
*.sqlite
*.sqlite-journal
*.sqlite-wal
*.db
*.db-journal
*.db-shm
*.db-wal
*.lock
*.pid
*.log
logs/

# Build / deps
node_modules/
__pycache__/
*.pyc
.pytest_cache/
.mypy_cache/
.ruff_cache/
target/        # Rust / Java
dist/
build/
.next/
out/
.nuxt/

# Editor / OS
.DS_Store
Thumbs.db
desktop.ini
*.swp
*.swo
.idea/
.vscode/
*.iml

# Caches
.cache/
.parcel-cache/
.eslintcache
.stylelintcache
coverage/
.nyc_output/

# Backup files (often contain old secrets)
*.bak
*.backup
*~
```

Workspace-specific additions go into the workspace's `.gitignore`, không vào
rule global.

## 5. Operational flow

### 5.1 Trước MỖI `git commit`

1. **Stage explicit** — `git add <files>` (KHÔNG `git add .` blanket — review từng file)
2. **Diff scan** — chạy 4 nhóm:
   - §2 — secret pattern catalog
   - §3.1 — universal sensitive content
   - §3.2 — workspace overrides (đọc `.kiro/steering/security-overrides.md`)
   - §4 — .gitignore coverage
3. **Self-confirm** — đọc lại `git diff --cached` từ đầu đến cuối (max 5 phút)
4. **Commit** — chỉ khi 3 bước trên pass

### 5.2 Trước MỖI `git push`

1. **Re-scan history sắp push**:
   ```bash
   git log @{u}..HEAD -p | <pattern matchers from §2 §3>
   ```
   Catch case: secret bị commit cũ + scrub commit sau → history vẫn lộ →
   phải `git filter-repo` trước.
2. **Verify remote URL** — `git remote -v`. Public/mirror? Personal repo? Org?
3. **Verify branch protection** — đang force-push? Đang push lên branch
   shared? Cần PR thay vì direct push?
4. **Push** — chỉ khi pass

### 5.3 Trước public release / mirror push
Thêm bước:
- Run automated tooling: `gitleaks detect`, `trufflehog filesystem .`,
  `detect-secrets scan`
- Diff full HEAD vs source: `git diff` đoạn merge nếu có
- Audit `package.json`, `requirements.txt` cho deps ngầm dùng credentials
- Check binaries / lock files (`package-lock.json`, `Cargo.lock`) cho registry
  URLs có inline auth

## 6. Anti-patterns (forbidden)

- ❌ "Commit nhanh, fix sau" — không có "fix sau" với secret leak; mỗi giây
  trên public là một crawler đã thấy
- ❌ Bỏ qua scan vì "chỉ là docs / test / comment" — fixture vẫn có thể chứa
  key thật bị paste nhầm; comment vẫn searchable; markdown code blocks vẫn
  được index by GitHub search
- ❌ Tin tưởng pre-commit hook tự động làm hết — hooks bị bypass dễ dàng
- ❌ Scan KHÔNG dùng pattern matcher mạnh (vd grep "password" only) —
  miss `apikey`, `secret`, `token`, base64-encoded forms, env-var indirect
- ❌ Push trước rồi mới scan — secret đã ra wire, scrub sau = useless
- ❌ Trust regex 100% — false negative vẫn có. Combine với external tools
  (gitleaks, trufflehog) cho high-stakes scenarios
- ❌ Ignore deps lock files — `package-lock.json` đôi khi chứa registry URL
  với basic-auth credentials embedded
- ❌ Ignore binary/blob files — image metadata (EXIF) có thể chứa GPS,
  thumbnail có thể chứa preview của file gốc
- ❌ "Test branch không sao" — public repo branch vẫn searchable; commit
  history persist forever

## 7. Recovery — nếu lỡ leak

Phát hiện secret đã push → **coi như đã rò ngay**:

1. **Revoke ngay** — rotate token / API key tại provider. KHÔNG đợi "scrub
   commit xong rồi rotate". Provider dashboard:
   - Anthropic: console.anthropic.com → API Keys → revoke
   - OpenAI: platform.openai.com → API Keys → revoke
   - GitHub: github.com/settings/tokens → revoke (classic) hoặc
     github.com/settings/personal-access-tokens (fine-grained)
   - AWS: IAM → Users → user → Security credentials → deactivate + delete
   - GCP: console.cloud.google.com → IAM & Admin → Service accounts → keys → delete
   - Telegram: @BotFather → /revoke
   - Stripe: dashboard.stripe.com → Developers → API Keys → roll
   - Slack: api.slack.com → Your Apps → Install settings → reinstall (rotates token)
2. **Rewrite history** — `git filter-repo --invert-paths --path <file>` hoặc
   `git filter-repo --replace-text patterns.txt`
3. **Force-push** — `git push --force-with-lease origin main`
4. **Notify** — báo team / collaborator để pull lại; nếu repo public, có
   thể đã có fork → contact GitHub support nếu cần purge cache
5. **Audit** — kiểm tra provider audit log xem có ai dùng token đã leak
   trong khoảng thời gian rò
6. **Postmortem** — write up internal: nguyên nhân (workflow gap, manual
   slip, tool failure), prevention (thêm hook, thêm pattern, training)

## 8. Tooling integrations (recommend)

Per-workspace nên cài 1 trong:

- **gitleaks** — `brew install gitleaks` → `gitleaks protect --staged`
- **trufflehog** — `pip install trufflehog` → `trufflehog filesystem .`
- **detect-secrets** — `pip install detect-secrets` → `detect-secrets scan`
- **husky + lint-staged** — pre-commit hook chạy 1 trong 3 trên ở stage time

CI gate: GitHub Actions có `gitleaks/gitleaks-action`, GitLab có built-in
secret detection. Bật cho repo public + mirror.

Workspace shortcut: nếu có `scripts/security-scan.sh` (hoặc tương đương),
dùng nó. Repo này: `bash scripts/install-pre-commit.sh` cài hook chạy secret/PII scan
+ code-health guardrails ở stage-time — không thể skip nếu không pass.

## 9. Override (yêu cầu strict)

Có thể skip rule này CHỈ KHI user confirm trong cùng turn message với phrase
literal:

> "Tôi đã tự scan, OK rồi, bỏ qua rule pre-commit-security cho lần này"

(hoặc tương đương rõ ràng — KHÔNG được suy luận từ "commit nhanh giúp",
"OK đi", "tin mình rồi").

Khi override:
- LOG decision vào commit message:
  > `chore(deps): bump foo (security scan: skipped per user override at <timestamp>)`
- LOG vào audit trail (nếu workspace có): file `.audit/security-skips.log`
  với timestamp + commit SHA + user explicit phrase

Override KHÔNG áp dụng cho `git push` lên public/mirror — push lên public
luôn phải pass scan, không có override path.
