#!/usr/bin/env bash
# scripts/secret-scan.sh — Staged-diff secret + PII scanner (local pre-commit gate).
#
# Scans the STAGED git diff (added lines of modified files + FULL content of new
# files) for credentials / private keys / live DB URLs / PII before a commit ever
# leaves the machine. Designed to be the single secret-scanning door in the local
# pre-commit hook (.githooks/pre-commit, Step A) and reusable in CI via --all.
#
# Usage:
#   scripts/secret-scan.sh                 # scan staged changes (default)
#   scripts/secret-scan.sh --all           # scan all tracked text files (CI)
#   scripts/secret-scan.sh --selftest      # run built-in known-bad/good assertions
#   scripts/secret-scan.sh path [path...]  # scan explicit files (testing)
#
# Severity model:
#   BLOCK — real-looking provider key / private key / live DB-URL-with-creds /
#           personal PII (email/VN-phone/Luhn-valid card) outside whitelist.
#           Exit 1. Commit must not proceed.
#   WARN  — ambiguous high-entropy generic match, or 9-12 digit gov-id run.
#           Reported, does NOT block.
#   INFO  — whitelisted (example/template/sample/test fixtures, known dev creds,
#           placeholders, dev hostnames). Reported, does NOT block.
#
# bash 3.2 safe: no associative arrays, no mapfile, no ${var^^}; grep -E + case +
# while-read only. Tested under /bin/bash (GNU bash 3.2.57, macOS default).
set -u

# ── colors (plain-text safe; disabled when not a tty or NO_COLOR set) ─────────
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  C_RED='\033[0;31m'; C_YEL='\033[0;33m'; C_GRN='\033[0;32m'; C_DIM='\033[2m'; C_NC='\033[0m'
else
  C_RED=''; C_YEL=''; C_GRN=''; C_DIM=''; C_NC=''
fi

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"

# Findings are accumulated into temp files (bash 3.2 has no associative arrays).
TMP_BLOCK="$(mktemp 2>/dev/null || echo /tmp/secscan_block.$$)"
TMP_WARN="$(mktemp 2>/dev/null || echo /tmp/secscan_warn.$$)"
TMP_INFO="$(mktemp 2>/dev/null || echo /tmp/secscan_info.$$)"
: > "$TMP_BLOCK"; : > "$TMP_WARN"; : > "$TMP_INFO"
cleanup() { rm -f "$TMP_BLOCK" "$TMP_WARN" "$TMP_INFO" 2>/dev/null; }
trap cleanup EXIT

# ─────────────────────────────────────────────────────────────────────────────
# Pattern catalogs (POSIX ERE, single-quoted so backslashes survive).
# Each pattern matches a *candidate*; severity decided afterward by whitelist.
# ─────────────────────────────────────────────────────────────────────────────

# Strong secrets → BLOCK unless whitelisted. One alternation per provider class.
RE_ANTHROPIC='sk-ant-[A-Za-z0-9_-]{30,}'
RE_OPENAI_PROJ='sk-proj-[A-Za-z0-9_-]{40,}'
RE_OPENAI='sk-[A-Za-z0-9]{40,}'
RE_GOOGLE='AIza[0-9A-Za-z_-]{35}'
RE_GH_TOK='gh[oprs]_[A-Za-z0-9]{36}'
RE_GH_PAT='github_pat_[A-Za-z0-9_]{82}'
RE_GITLAB='glpat-[A-Za-z0-9_-]{20,}'
RE_AWS='(AKIA|ASIA)[0-9A-Z]{16}'
RE_SLACK_TOK='xox[baprs]-[0-9A-Za-z-]{10,}'
RE_SLACK_HOOK='hooks\.slack\.com/services/[A-Za-z0-9/+_-]{20,}'
RE_STRIPE_SK='(sk|rk)_(live|test)_[A-Za-z0-9]{24,}'
RE_STRIPE_WH='whsec_[A-Za-z0-9]{32,}'
RE_SENDGRID='SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}'
RE_TWILIO='AC[a-z0-9]{32}'
RE_TELEGRAM='[0-9]{8,11}:[A-Za-z0-9_-]{30,40}'
RE_PRIVKEY='-----BEGIN ([A-Z ]*)PRIVATE KEY-----'
RE_DBURL='(postgres(ql)?|mysql|mongodb(\+srv)?|redis)://[^:@/]+:[^@/]+@'
RE_JWT='eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+'

# Generic high-entropy assignment → WARN (ambiguous), unless it looks placeholder.
RE_GENERIC='(api[_-]?key|secret|token|passwd|password|credential|access[_-]?key|private[_-]?key|client[_-]?secret)[[:space:]]*[:=][[:space:]]*["'\'']?[A-Za-z0-9_/+=.-]{20,}["'\'']?'

# PII → BLOCK (personal email / VN phone). gov-id → WARN.
RE_PII_EMAIL='[A-Za-z0-9._%+-]+@(gmail|yahoo|hotmail|outlook|icloud|proton|protonmail|fastmail)\.[a-z]{2,}'
RE_VN_PHONE='(\+?84|0)[35789][0-9]{8}'
RE_GOVID='[0-9]{9,12}'
# Candidate card runs (13-19 digits) — Luhn-validated before BLOCK.
RE_CARD='[0-9]{13,19}'

# Combined strong-secret regex (single grep pass per line for the BLOCK class).
RE_STRONG="$RE_ANTHROPIC|$RE_OPENAI_PROJ|$RE_OPENAI|$RE_GOOGLE|$RE_GH_TOK|$RE_GH_PAT|$RE_GITLAB|$RE_AWS|$RE_SLACK_TOK|$RE_SLACK_HOOK|$RE_STRIPE_SK|$RE_STRIPE_WH|$RE_SENDGRID|$RE_TWILIO|$RE_TELEGRAM|$RE_PRIVKEY|$RE_DBURL|$RE_JWT"

# Master pre-filter: union of EVERY detector. A single fast `grep -nE` per file
# finds candidate lines; only those run the (subprocess-heavy) scan_line below.
# This keeps the scanner usable across the whole tree (--all / CI). PII + generic
# + card patterns are folded in so nothing slips past the pre-filter.
RE_PREFILTER="$RE_STRONG|$RE_GENERIC|$RE_PII_EMAIL|$RE_VN_PHONE|[0-9]{13,}"

# ─────────────────────────────────────────────────────────────────────────────
# Path skip filter — noisy / binary / generated files that produce false hits.
# Returns 0 (skip) / 1 (scan).
# ─────────────────────────────────────────────────────────────────────────────
should_skip_path() {
  sp_path="$1"
  case "$sp_path" in
    */node_modules/*|node_modules/*) return 0 ;;
    */dist/*|dist/*|*/build/*|build/*) return 0 ;;
    *.min.*|*.map) return 0 ;;
    *.svg|*.png|*.jpg|*.jpeg|*.gif|*.webp|*.ico|*.pdf) return 0 ;;
    *.woff|*.woff2|*.ttf|*.eot) return 0 ;;
    package-lock.json|*/package-lock.json) return 0 ;;
    pnpm-lock.yaml|*/pnpm-lock.yaml) return 0 ;;
    poetry.lock|*/poetry.lock|*.lock) return 0 ;;
    docs/prototypes/.baseline.json) return 0 ;;
    docs/architecture/*.pdf) return 0 ;;
  esac
  return 1
}

# Is this a whitelisted (INFO-only) path? example/template/sample/test fixtures.
is_whitelist_path() {
  wp="$1"
  case "$wp" in
    *.example.*|*.template.*|*.sample.*) return 0 ;;
    */examples/*|examples/*|*/templates/*|templates/*) return 0 ;;
    *secret.yaml.example|*secrets.yaml.example) return 0 ;;
    */tests/*|tests/*|*/__tests__/*|__tests__/*) return 0 ;;
    *.test.*|*_test.py|*/test_*.py|test_*.py) return 0 ;;
    */fixtures/*|fixtures/*|*/__fixtures__/*) return 0 ;;
    # The scanner's own source legitimately contains the provider-key pattern
    # catalog + synthetic selftest vectors (fake sk_live_/AKIA/postgres-url) —
    # they are NOT real secrets. Without this it would block its own commit.
    */secret-scan.sh|secret-scan.sh) return 0 ;;
    # The security pattern catalog (regex literals + `-----BEGIN … PRIVATE KEY-----`
    # markers) is DOCUMENTED as guidance — NOT real secrets. It now lives in the
    # consolidated rule file `.kiro/steering/rules.md` (Phụ lục A) and in the archived
    # `security-precommit.md`. Same rationale as the scanner's own source above.
    */.kiro/steering/rules.md|.kiro/steering/rules.md|*/.kiro/steering/rules.en.md|.kiro/steering/rules.en.md|*/security-precommit.md|security-precommit.md) return 0 ;;
  esac
  return 1
}

# Does the matched line look like a placeholder / known-dev-default → INFO.
#
# IMPORTANT: This is a *line-level* heuristic intended for the LOOSE detectors
# (DB-URL documentary forms, redaction examples, scanner meta-doc, generic
# assignments, PII). It must NOT be used to downgrade a *strong* high-entropy
# provider key, because any benign word elsewhere on the line (a variable named
# `example_key`, a `# TODO rotate` comment, a `# localhost` note) would silently
# turn a REAL leaked key into a non-blocking INFO. Strong secrets use
# is_placeholder_token() against the captured token span instead. See
# classify_strong().
is_placeholder_line() {
  pl="$1"
  # Normalize to lowercase for matching (bash 3.2: use tr, not ${var,,}).
  pl_lc="$(printf '%s' "$pl" | tr '[:upper:]' '[:lower:]')"
  case "$pl_lc" in
    *replace-me*|*replace_me*|*change-me*|*change_me*|*changeme*) return 0 ;;
    *your-*|*your_*|*example*|*placeholder*|*dummy*|*fake*|*sample*) return 0 ;;
    *todo*|*xxx*|*aaaa*|*0000*) return 0 ;;          # xxx / 4×a / 4×0 placeholders
    *inject-via*|*inject_via*|*redacted*|*provided-at-runtime*) return 0 ;;
    *redact\(*|*.redact*|*redaction*) return 0 ;;    # redaction code examples
    *user:pass*|*:pass@*|*:password@*|*:secret@*|*\*\*\*@*) return 0 ;;  # doc DB-URL forms
    *regex:*|*pattern-based*|*ban-list*|*banlist*|*detector*) return 0 ;; # meta-doc about scanners
    *khoipd@fpt.com*) return 0 ;;                    # approved escalation email
    *agentos:agentos*|*agentops:agentops*) return 0 ;;  # known local-dev DB creds (v3 + v2 kế thừa)
    *minioadmin*) return 0 ;;                        # known local-dev MinIO creds
  esac
  # <angle-bracket placeholder> anywhere on the line (e.g. <password>, <user>).
  if printf '%s' "$pl" | grep -Eq '<[A-Za-z0-9_-]+>'; then return 0; fi
  # Dev hostnames inside the matched span → INFO.
  case "$pl_lc" in
    *localhost*|*127.0.0.1*|*example.com*) return 0 ;;
    *.svc.cluster.local*|*.test/*|*.test:*|*@*.test*) return 0 ;;
  esac
  # Repeated single char (e.g. AAAA-BBBB or xxxxxxxx style) → placeholder.
  if printf '%s' "$pl" | grep -Eq '(.)\1{7,}'; then return 0; fi
  return 1
}

# Does the captured TOKEN itself look like a placeholder → INFO.
#
# Operates on the matched secret span only (not the surrounding line), so a real
# high-entropy key cannot be excused by an unrelated word elsewhere on the line.
# A genuine provider key is essentially never a placeholder; the only legitimate
# INFO signals on the token are: explicit replace/change/your/example markers
# baked INTO the token, angle-bracket placeholders inside the token, or a long
# repeated-character run that no real key has.
is_placeholder_token() {
  pt="$1"
  pt_lc="$(printf '%s' "$pt" | tr '[:upper:]' '[:lower:]')"
  case "$pt_lc" in
    *replace-me*|*replace_me*|*change-me*|*change_me*|*changeme*) return 0 ;;
    *your-key*|*your_key*|*your-secret*|*your_secret*|*your-token*|*your_token*) return 0 ;;
    *example*|*placeholder*|*provided-at-runtime*|*inject-via*|*inject_via*) return 0 ;;
  esac
  # <angle-bracket placeholder> WITHIN the token (e.g. sk-ant-<key>, :<password>@).
  if printf '%s' "$pt" | grep -Eq '<[A-Za-z0-9_-]+>'; then return 0; fi
  # Long repeated-char run WITHIN the token (xxxxxxxx / aaaaaaaa / 00000000):
  # synthetic by construction; real keys do not contain 8+ identical chars.
  if printf '%s' "$pt" | grep -Eq '(.)\1{7,}'; then return 0; fi
  return 1
}

# ─────────────────────────────────────────────────────────────────────────────
# Luhn check (pure awk) — used to confirm a digit run is a real card number.
# Echoes "valid" or "" .
# ─────────────────────────────────────────────────────────────────────────────
luhn_valid() {
  printf '%s' "$1" | awk '{
    n=$0; gsub(/[^0-9]/,"",n); L=length(n);
    if (L<13 || L>19) { print ""; exit }
    sum=0; alt=0;
    for (i=L; i>=1; i--) {
      d=substr(n,i,1)+0;
      if (alt) { d*=2; if (d>9) d-=9; }
      sum+=d; alt=!alt;
    }
    if (sum%10==0) print "valid"; else print "";
  }'
}

# ─────────────────────────────────────────────────────────────────────────────
# record FINDING: severity|file|line|category|remediation|excerpt
# ─────────────────────────────────────────────────────────────────────────────
record() {
  r_sev="$1"; r_file="$2"; r_line="$3"; r_cat="$4"; r_rem="$5"; r_text="$6"
  # Trim excerpt to keep report readable; never print > 160 chars of a line.
  r_short="$(printf '%s' "$r_text" | cut -c1-160)"
  line_out="$r_file:$r_line|$r_cat|$r_rem|$r_short"
  case "$r_sev" in
    BLOCK) printf '%s\n' "$line_out" >> "$TMP_BLOCK" ;;
    WARN)  printf '%s\n' "$line_out" >> "$TMP_WARN" ;;
    INFO)  printf '%s\n' "$line_out" >> "$TMP_INFO" ;;
  esac
}

# Decide severity for a strong-secret match given path + line content.
# Arg 6 (cs_re) is the regex that matched, used to extract the TOKEN span so the
# placeholder decision is made on the secret itself — not on unrelated words on
# the line. This closes the "example_key = <real key>" / "# TODO" downgrade leak.
classify_strong() {
  cs_file="$1"; cs_line="$2"; cs_text="$3"; cs_cat="$4"; cs_rem="$5"; cs_re="$6"
  if is_whitelist_path "$cs_file"; then
    record INFO "$cs_file" "$cs_line" "$cs_cat" "whitelisted path (fixture/example)" "$cs_text"
    return
  fi
  # Extract the matched secret span; fall back to the whole line if extraction
  # fails (e.g. multiline private-key header) so we still default to BLOCK.
  cs_tok="$(printf '%s' "$cs_text" | grep -oE -e "$cs_re" 2>/dev/null | head -1)"
  [ -z "$cs_tok" ] && cs_tok="$cs_text"
  # DB URLs have legitimate documentary / known-dev-default forms, but the signal
  # must live IN the URL token (user:pass@, :***@, :<password>@, agentos:agentos@,
  # or a template/env-var password like {{ .password }} / ${NEW_PASS}), NOT in an
  # unrelated variable name like SAMPLE_DB. Checking the token span only closes the
  # "SAMPLE_DB = postgres://realuser:realpass@host" downgrade leak.
  case "$cs_cat" in
    db-url-with-creds)
      cs_tok_lc="$(printf '%s' "$cs_tok" | tr '[:upper:]' '[:lower:]')"
      # Template / env-var interpolated password (Helm {{ }}, shell ${ } / $VAR):
      # the password is resolved at deploy time and is not a committed secret.
      if printf '%s' "$cs_tok" | grep -Eq ':[^@/]*(\{\{|\$\{|\$[A-Za-z_])[^@/]*@'; then
        record INFO "$cs_file" "$cs_line" "$cs_cat" "templated/env DB-URL password (not a literal)" "$cs_text"; return
      fi
      case "$cs_tok_lc" in
        *user:pass@*|*:pass@*|*:password@*|*:secret@*|*\*\*\*@*) \
          record INFO "$cs_file" "$cs_line" "$cs_cat" "documentary DB-URL form (placeholder creds)" "$cs_text"; return ;;
        *:xxx@*|*:xxxx@*|*:xxxxx@*|*:changeme@*|*:change-me@*|*:replace-me@*) \
          record INFO "$cs_file" "$cs_line" "$cs_cat" "documentary DB-URL form (placeholder creds)" "$cs_text"; return ;;
        *:inject-via*@*|*:inject_via*@*|*:redacted@*|*:provided-at-runtime@*) \
          record INFO "$cs_file" "$cs_line" "$cs_cat" "documentary DB-URL form (runtime-injected creds)" "$cs_text"; return ;;
        *agentos:agentos@*|*agentops:agentops@*|*minioadmin*) \
          record INFO "$cs_file" "$cs_line" "$cs_cat" "known local-dev creds" "$cs_text"; return ;;
        *@localhost*|*@127.0.0.1*|*@*.svc.cluster.local*|*@*.test*) \
          record INFO "$cs_file" "$cs_line" "$cs_cat" "dev-host DB-URL" "$cs_text"; return ;;
      esac
      ;;
    private-key)
      # A bare "-----BEGIN ... PRIVATE KEY-----" header that appears mid-prose
      # alongside scanner meta-doc markers (regex:/pattern-based/detector) is a
      # documentation reference to the pattern, not an actual key block. A real
      # PEM file has the header on its own line with no such prose. Restrict this
      # exception to lines that BOTH mention the header inline (text after it on
      # the same line) AND carry a meta-doc marker.
      cs_text_lc="$(printf '%s' "$cs_text" | tr '[:upper:]' '[:lower:]')"
      # Only excuse when the line carries a scanner-meta-doc marker AND does NOT
      # contain a base64-looking key body (>=16 base64 chars). 'example' alone is
      # NOT enough — a real inline key with the word example must still BLOCK.
      if printf '%s' "$cs_text" | grep -Eq 'PRIVATE KEY-----.+' \
         && ! printf '%s' "$cs_text" | grep -Eq 'PRIVATE KEY-----[^A-Za-z0-9]*[A-Za-z0-9+/]{16,}'; then
        case "$cs_text_lc" in
          *regex:*|*pattern-based*|*ban-list*|*banlist*|*detector*) \
            record INFO "$cs_file" "$cs_line" "$cs_cat" "meta-doc reference to key pattern (not a key)" "$cs_text"; return ;;
        esac
      fi
      ;;
  esac
  # For every strong class: only a placeholder TOKEN (not a placeholder line)
  # downgrades to INFO.
  if is_placeholder_token "$cs_tok"; then
    record INFO "$cs_file" "$cs_line" "$cs_cat" "placeholder token (not a real secret)" "$cs_text"
    return
  fi
  record BLOCK "$cs_file" "$cs_line" "$cs_cat" "$cs_rem" "$cs_text"
}

# ─────────────────────────────────────────────────────────────────────────────
# scan_line FILE LINENO TEXT — run all detectors against one line of content.
# ─────────────────────────────────────────────────────────────────────────────
scan_line() {
  sl_file="$1"; sl_no="$2"; sl_text="$3"

  # 1) Strong provider/private-key/DB-URL/JWT secrets.
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_PRIVKEY"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "private-key" "remove key; rotate it; load from secret manager / env" "$RE_PRIVKEY"
  fi
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_DBURL"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "db-url-with-creds" "move credentials to env/secret; never embed user:pass in URL" "$RE_DBURL"
  fi
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_ANTHROPIC|$RE_OPENAI_PROJ|$RE_OPENAI|$RE_GOOGLE"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "ai-provider-key" "revoke key at provider; use env var / secret manager" "$RE_ANTHROPIC|$RE_OPENAI_PROJ|$RE_OPENAI|$RE_GOOGLE"
  fi
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_GH_TOK|$RE_GH_PAT|$RE_GITLAB"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "scm-token" "revoke PAT at GitHub/GitLab; use CI secret" "$RE_GH_TOK|$RE_GH_PAT|$RE_GITLAB"
  fi
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_AWS"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "aws-access-key" "deactivate+delete IAM key; use role/STS" "$RE_AWS"
  fi
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_SLACK_TOK|$RE_SLACK_HOOK"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "slack-token-or-webhook" "rotate Slack token / regenerate webhook" "$RE_SLACK_TOK|$RE_SLACK_HOOK"
  fi
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_STRIPE_SK|$RE_STRIPE_WH"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "stripe-key" "roll Stripe key in dashboard" "$RE_STRIPE_SK|$RE_STRIPE_WH"
  fi
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_SENDGRID"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "sendgrid-key" "revoke SendGrid API key" "$RE_SENDGRID"
  fi
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_TWILIO"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "twilio-sid" "rotate Twilio credentials" "$RE_TWILIO"
  fi
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_TELEGRAM"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "telegram-bot-token" "revoke via @BotFather" "$RE_TELEGRAM"
  fi
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_JWT"; then
    classify_strong "$sl_file" "$sl_no" "$sl_text" "jwt" "rotate signing key; do not commit live tokens" "$RE_JWT"
  fi

  # 2) Generic high-entropy assignment → WARN (or INFO if whitelisted/placeholder).
  #    Skip if a strong pattern already fired on this exact text to avoid dupes.
  if printf '%s' "$sl_text" | grep -Eiq -e "$RE_GENERIC"; then
    if ! printf '%s' "$sl_text" | grep -Eq -e "$RE_STRONG"; then
      if is_whitelist_path "$sl_file" || is_placeholder_line "$sl_text"; then
        record INFO "$sl_file" "$sl_no" "generic-secret-assignment" "placeholder/fixture — verify not real" "$sl_text"
      else
        record WARN "$sl_file" "$sl_no" "generic-secret-assignment" "high-entropy literal assigned to a secret-named var; confirm not real, move to env" "$sl_text"
      fi
    fi
  fi

  # 3) PII — personal email.
  if printf '%s' "$sl_text" | grep -Eiq -e "$RE_PII_EMAIL"; then
    if is_whitelist_path "$sl_file" || is_placeholder_line "$sl_text"; then
      record INFO "$sl_file" "$sl_no" "pii-email" "whitelisted / approved address" "$sl_text"
    else
      record BLOCK "$sl_file" "$sl_no" "pii-email" "remove personal email; use placeholder or env" "$sl_text"
    fi
  fi

  # 4) PII — VN phone.  Ignore obvious sample 0123456789 / repeated digits.
  if printf '%s' "$sl_text" | grep -Eq -e "$RE_VN_PHONE"; then
    if is_whitelist_path "$sl_file" || is_placeholder_line "$sl_text" \
       || printf '%s' "$sl_text" | grep -Eq '0123456789|(.)\1{8,}'; then
      record INFO "$sl_file" "$sl_no" "pii-vn-phone" "sample/whitelisted number" "$sl_text"
    else
      record BLOCK "$sl_file" "$sl_no" "pii-vn-phone" "remove real phone number" "$sl_text"
    fi
  fi

  # 5) Credit card — Luhn-validated digit runs (strip separators first).
  cand="$(printf '%s' "$sl_text" | grep -oE "$RE_CARD" | head -1)"
  if [ -n "$cand" ]; then
    # A run of one repeated digit (e.g. 0000…/1111…) is a placeholder, not a card.
    is_monotone=0
    printf '%s' "$cand" | grep -Eq '^(.)\1*$' && is_monotone=1
    if [ "$is_monotone" -eq 0 ] && [ "$(luhn_valid "$cand")" = "valid" ]; then
      if is_whitelist_path "$sl_file" || is_placeholder_line "$sl_text"; then
        record INFO "$sl_file" "$sl_no" "credit-card" "fixture/placeholder — Luhn-valid but whitelisted" "$sl_text"
      else
        record BLOCK "$sl_file" "$sl_no" "credit-card" "remove card number (Luhn-valid)" "$sl_text"
      fi
    fi
  fi

  # 6) Government-ID — 9-12 digit run → WARN only (too noisy to block).
  #    Skip if it was already a phone/card hit or whitelisted.
  if printf '%s' "$sl_text" | grep -Eq "(^|[^0-9])$RE_GOVID([^0-9]|$)"; then
    if ! printf '%s' "$sl_text" | grep -Eq -e "$RE_VN_PHONE|$RE_CARD"; then
      if ! is_whitelist_path "$sl_file" && ! is_placeholder_line "$sl_text"; then
        record WARN "$sl_file" "$sl_no" "gov-id-candidate" "9-12 digit run; confirm not a real CMND/CCCD/SSN/TIN" "$sl_text"
      fi
    fi
  fi
}

# ─────────────────────────────────────────────────────────────────────────────
# scan a FULL file (new files in staged mode, and --all mode).
# ─────────────────────────────────────────────────────────────────────────────
scan_full_file() {
  sff="$1"
  [ -f "$sff" ] || return 0
  should_skip_path "$sff" && return 0
  # Binary guard: grep -Il exits 0 only for text files.
  grep -Il '' "$sff" >/dev/null 2>&1 || return 0
  # Fast pre-filter: one grep per file yields only candidate "lineno:content"
  # lines, so the heavy per-line classifier runs on a tiny subset.
  grep -nE -e "$RE_PREFILTER" "$sff" 2>/dev/null | while IFS= read -r row; do
    ln="${row%%:*}"
    content="${row#*:}"
    scan_line "$sff" "$ln" "$content"
  done
}

# ─────────────────────────────────────────────────────────────────────────────
# scan the ADDED lines of a modified file from the staged diff.
# git diff --cached --unified=0 emits hunk headers (@@ -a,b +c,d @@); we track
# the running new-file line number so each '+' line gets its real line number.
# ─────────────────────────────────────────────────────────────────────────────
scan_staged_added() {
  ssa_file="$1"
  should_skip_path "$ssa_file" && return 0
  newno=0
  while IFS= read -r dline; do
    case "$dline" in
      '+++ '*) continue ;;                      # file header, not content
      '@@ '*)
        # Parse +c[,d] from "@@ -a,b +c,d @@" → set newno to c-1.
        hunk="$(printf '%s' "$dline" | sed -E 's/^@@ -[0-9,]+ \+([0-9]+).*/\1/')"
        case "$hunk" in
          ''|*[!0-9]*) newno=0 ;;
          *) newno=$((hunk - 1)) ;;
        esac
        ;;
      '+'*)
        newno=$((newno + 1))
        addtext="${dline#+}"
        # Pre-filter: only classify added lines that hit at least one detector.
        if printf '%s' "$addtext" | grep -Eq -e "$RE_PREFILTER"; then
          scan_line "$ssa_file" "$newno" "$addtext"
        fi
        ;;
      ' '*) newno=$((newno + 1)) ;;             # context (only with unified>0)
      *) : ;;                                    # '-' removed / other → ignore
    esac
  done < <(git diff --cached --unified=0 --diff-filter=ACMRT -- "$ssa_file")
}

# ─────────────────────────────────────────────────────────────────────────────
# Modes
# ─────────────────────────────────────────────────────────────────────────────
run_staged() {
  # New files → scan full content. Modified/copied/renamed → scan added lines.
  # NOTE: R (rename) MUST be included. A `git mv old.py new.py` + appended secret
  # is classified R (e.g. R097) by git, so without R it lands in NEITHER list and
  # bypasses the scanner entirely. A renamed path fed to the path-scoped diff in
  # scan_staged_added() emits its whole new content as '+' lines (fail-toward-BLOCK),
  # so the full body is scanned safely. T (type-change) folded in for completeness.
  added_files="$(git diff --cached --name-only --diff-filter=A 2>/dev/null)"
  mod_files="$(git diff --cached --name-only --diff-filter=CMRT 2>/dev/null)"
  while IFS= read -r f; do
    [ -z "$f" ] && continue
    scan_full_file "$REPO_ROOT/$f"
  done <<EOF
$added_files
EOF
  while IFS= read -r f; do
    [ -z "$f" ] && continue
    scan_staged_added "$f"
  done <<EOF
$mod_files
EOF
}

run_all() {
  git ls-files | while IFS= read -r f; do
    [ -z "$f" ] && continue
    scan_full_file "$REPO_ROOT/$f"
  done
}

run_paths() {
  for f in "$@"; do
    scan_full_file "$f"
  done
}

# ─────────────────────────────────────────────────────────────────────────────
# Report
# ─────────────────────────────────────────────────────────────────────────────
# Count non-empty lines in a file. Always exits 0 and prints a single integer
# (grep -c exits 1 on zero matches, which broke the `|| echo 0` fallback).
count_findings() {
  cf_n="$(grep -c . "$1" 2>/dev/null)"
  case "$cf_n" in ''|*[!0-9]*) cf_n=0 ;; esac
  printf '%s' "$cf_n"
}

print_group() {
  pg_label="$1"; pg_color="$2"; pg_file="$3"
  cnt="$(count_findings "$pg_file")"
  [ "$cnt" -eq 0 ] && return 0
  printf "${pg_color}── %s (%s) ──${C_NC}\n" "$pg_label" "$cnt"
  while IFS='|' read -r loc cat rem excerpt; do
    [ -z "$loc" ] && continue
    printf "  ${pg_color}%s${C_NC}  ${C_DIM}[%s]${C_NC} %s\n" "$loc" "$cat" "$rem"
    printf "      ${C_DIM}%s${C_NC}\n" "$excerpt"
  done < "$pg_file"
  echo ""
}

print_report() {
  nb="$(count_findings "$TMP_BLOCK")"
  nw="$(count_findings "$TMP_WARN")"
  ni="$(count_findings "$TMP_INFO")"
  echo "═══ Secret / PII Scan ═══"
  echo ""
  print_group "BLOCK" "$C_RED" "$TMP_BLOCK"
  print_group "WARN"  "$C_YEL" "$TMP_WARN"
  print_group "INFO"  "$C_DIM" "$TMP_INFO"
  echo "─────────────────────────"
  printf "BLOCK=%s  WARN=%s  INFO=%s\n" "$nb" "$nw" "$ni"
  if [ "$nb" -gt 0 ]; then
    printf "${C_RED}FAILED${C_NC}: %s blocking finding(s) — remove/rotate before commit.\n" "$nb"
    return 1
  fi
  if [ "$nw" -gt 0 ]; then
    printf "${C_YEL}PASSED WITH WARNINGS${C_NC}: %s warning(s) — review the WARN list.\n" "$nw"
  else
    printf "${C_GRN}CLEAN${C_NC}\n"
  fi
  return 0
}

# ─────────────────────────────────────────────────────────────────────────────
# Self-test — synthetic known-bad / known-good assertions.
# ─────────────────────────────────────────────────────────────────────────────
selftest() {
  st_pass=0; st_fail=0
  # assert_block FILE LINE  → expect a BLOCK record exists
  assert() {
    a_desc="$1"; a_want="$2"; a_file="$3"; a_text="$4"
    : > "$TMP_BLOCK"; : > "$TMP_WARN"; : > "$TMP_INFO"
    scan_line "$a_file" 1 "$a_text"
    got="clean"
    [ -s "$TMP_BLOCK" ] && got="BLOCK"
    if [ "$got" != "BLOCK" ] && [ -s "$TMP_WARN" ]; then got="WARN"; fi
    if [ "$got" != "BLOCK" ] && [ "$got" != "WARN" ] && [ -s "$TMP_INFO" ]; then got="INFO"; fi
    if [ "$got" = "$a_want" ]; then
      st_pass=$((st_pass + 1))
      printf "  ${C_GRN}PASS${C_NC} %-46s (want=%s)\n" "$a_desc" "$a_want"
    else
      st_fail=$((st_fail + 1))
      printf "  ${C_RED}FAIL${C_NC} %-46s want=%s got=%s\n" "$a_desc" "$a_want" "$got"
    fi
  }

  echo "═══ secret-scan selftest ═══"
  # Provider keys — every shape must BLOCK on a synthetic value.
  assert "anthropic"      BLOCK "src/x.py" 'KEY = "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789ABCD"'
  assert "openai-proj"    BLOCK "src/x.py" 'KEY = "sk-proj-abcdefghijklmnopqrstuvwxyz0123456789abcdefghij"'
  assert "openai-legacy"  BLOCK "src/x.py" 'KEY = "sk-abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGH"'
  assert "google-aiza"    BLOCK "src/x.py" 'KEY = "AIzaSyA1234567890abcdefghijklmnopqrstuv"'
  assert "github-pat-cls" BLOCK "src/x.py" 'TOKEN = "ghp_a1B2c3D4e5a1B2c3D4e5a1B2c3D4e5a1B2c3"'
  assert "github-pat-fg"  BLOCK "src/x.py" 'T = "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"'
  assert "gitlab-pat"     BLOCK "src/x.py" 'T = "glpat-a1B2c3D4e5f6G7h8I9j0"'
  assert "aws-akia"       BLOCK "src/x.py" 'AWS = "AKIAIOSFODNN7QWERTYU"'
  assert "aws-asia"       BLOCK "src/x.py" 'AWS = "ASIAIOSFODNN7QWERTYU"'
  assert "slack-token"    BLOCK "src/x.py" 'T = "xoxb-1234567890-aZ9bY8cX7wV6uT5sR"'
  assert "slack-webhook"  BLOCK "src/x.py" 'URL = "https://hooks.slack.com/services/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"'
  assert "stripe-live"    BLOCK "src/x.py" 'K = "sk_live_a1B2c3D4e5f6G7h8I9j0K1l2"'
  assert "stripe-whsec"   BLOCK "src/x.py" 'K = "whsec_a1B2c3D4e5f6G7h8I9j0K1l2M3n4O5p6"'
  assert "sendgrid"       BLOCK "src/x.py" 'K = "SG.a1B2c3D4e5f6G7h8I9j0K1.b1C2d3E4f5b1C2d3E4f5b1C2d3E4f5b1C2d3E4f5g1H"'
  assert "twilio-sid"     BLOCK "src/x.py" 'K = "ACabcdef0123456789abcdef0123456789"'
  assert "telegram"       BLOCK "src/x.py" 'K = "123456789:AAEhBOweik9ai2ain4iwo93jfu0iaAbCdEf"'
  assert "private-key"    BLOCK "src/x.pem" '-----BEGIN RSA PRIVATE KEY-----'
  assert "openssh-key"    BLOCK "src/x.pem" '-----BEGIN OPENSSH PRIVATE KEY-----'
  assert "db-url-creds"   BLOCK "src/x.py" 'DB = "postgresql://admin:Sup3rS3cretPw@db.prod.internal:5432/app"'
  assert "jwt"            BLOCK "src/x.py" 'TOK = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"'
  # PII
  assert "pii-email"      BLOCK "src/x.py" 'OWNER = "john.smith@gmail.com"'
  # Whitelist → INFO not BLOCK
  assert "placeholder"    INFO  "src/x.py"  'api_key = "REPLACE-ME-WITH-REAL-KEY-abcdef123456"'
  assert "example-path"   INFO  "config/secret.yaml.example" 'token: sk_live_abcdefghijklmnopqrstuvwx'
  assert "dev-db-creds"   INFO  "values.yaml" 'DB = "postgresql://agentos:agentos@postgres:5432/agentos_test"'
  # Path-whitelist must anchor "test" to a path boundary, NOT match it as a loose
  # substring — else any file whose name contains "test" (latest, contest,
  # attestation, fastest…) would silently bypass the scanner. Regression guard.
  assert "latest-not-wl"  BLOCK "services/api/latest_sync.py" 'KEY = "AKIA2X7QZJ4KLMNP8RST"'
  assert "real-testfile"  INFO  "services/api/test_foo.py"    'KEY = "AKIA2X7QZJ4KLMNP8RST"'
  # fpt.com is a corporate domain (not in the personal-email banlist), so the
  # approved escalation address is never even a PII candidate → clean. The
  # khoipd@fpt.com entry in is_placeholder_line() is belt-and-suspenders for the
  # generic detector. A personal-domain email IS blocked (see pii-email above).
  assert "approved-email" clean "values.yaml" 'AGENTOS_FPTCHAT_ESCALATION_EMAIL: "khoipd@fpt.com"'
  assert "approved-via-wl" INFO "values.yaml" 'access_token = "your-changeme-token-value-here-1234"'
  # Clean
  assert "normal-code"    clean "src/x.py" 'def add(a, b): return a + b'
  assert "short-string"   clean "src/x.py" 'name = "hello world"'

  echo "─────────────────────────"
  printf "selftest: ${C_GRN}%s passed${C_NC}, " "$st_pass"
  if [ "$st_fail" -gt 0 ]; then
    printf "${C_RED}%s failed${C_NC}\n" "$st_fail"
    return 1
  fi
  printf "%s failed\n" "$st_fail"
  return 0
}

# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────
MODE="staged"
PATHS=""
case "${1:-}" in
  --selftest) selftest; exit $? ;;
  --all)      MODE="all" ;;
  --staged)   MODE="staged" ;;
  "")         MODE="staged" ;;
  -* )        echo "unknown flag: $1" >&2; exit 2 ;;
  * )         MODE="paths"; PATHS="$*" ;;
esac

case "$MODE" in
  staged) run_staged ;;
  all)    run_all ;;
  paths)  run_paths $PATHS ;;
esac

print_report
exit $?
