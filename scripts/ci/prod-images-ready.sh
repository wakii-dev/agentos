#!/usr/bin/env bash
# scripts/ci/prod-images-ready.sh — job prod-images-ready (.gitlab/ci/prod-cd.yml): mọi image của
# lần chạy (helm_args_images theo PROD_CHARTS) có trong ECR prod ĐÚNG digest prod-build vừa push,
# và scan-on-push của ECR đã có KẾT QUẢ (COMPLETE hoặc ACTIVE) trước khi preflight chấm cổng
# CRITICAL. preflight.sh bước 12 chỉ WARN (không chặn) khi chưa đọc được kết quả ⇒ job này chờ
# (poll, PROD_SCAN_WAIT_MINUTES, mặc định 15) để "chưa có kết quả" không bao giờ bị coi là sạch.
# Cùng chính sách với preflight: CRITICAL > 0 ⇒ FAIL. Chỉ đọc (crane digest + describe-image-scan-findings).
# Cần: IMAGE_TAG, PROD_IMAGE_DIGESTS (dotenv prod-build), PROD_ECR_PREFIX, PROD_AWS_PROFILE,
# crane đã đăng nhập (prod-env.sh PROD_ECR_LOGIN=crane).
# Không -E: ERR trap chỉ ở mức script, không bắn trong $(…) của điều kiện if.
set -euo pipefail
trap 'printf "\033[1;31m ✗\033[0m prod-images-ready.sh:%s exited %s: %s\n" "$LINENO" "$?" "$BASH_COMMAND" >&2' ERR

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/deploy/lib/helm-args.sh
. "$ROOT/scripts/deploy/lib/helm-args.sh"
# shellcheck source=scripts/deploy/lib/prod-common.sh
. "$ROOT/scripts/deploy/lib/prod-common.sh"

WAIT_MIN="${PROD_SCAN_WAIT_MINUTES:-15}"
[[ "$WAIT_MIN" =~ ^[0-9]+$ ]] || die "PROD_SCAN_WAIT_MINUTES phải là số phút"
[ -n "${PROD_IMAGE_DIGESTS:-}" ] && [ -n "${IMAGE_TAG:-}" ] || die "thiếu IMAGE_TAG / PROD_IMAGE_DIGESTS (dotenv của prod-build)"
# shellcheck disable=SC2086  # danh sách chart là word list
_ha_check_digests $HELM_ARGS_CHARTS || die "PROD_IMAGE_DIGESTS không ghim đủ image của lần chạy"

deadline=$(( $(date +%s) + WAIT_MIN * 60 ))
# Every image is checked before the job fails, so one run names every image to fix (#2844: the
# api CRITICALs hid whether bff could be scanned at all).
failed=()
fail() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; failed+=("${1%%@*}"); }
for img in $(helm_args_images); do
  d="$(_ha_digest_of "$img")"
  [ -n "$d" ] || die "không có digest cho $img"
  got="$(crane digest "$PROD_ECR_PREFIX/$img:$IMAGE_TAG" 2>/dev/null || true)"
  [ "$got" = "$d" ] || die "$img:$IMAGE_TAG trong ECR prod là '${got:-<không có>}', không phải $d"
  while :; do
    if scan="$(prod_ecr_scan_counts "$img" "$d" 2>"$TMPDIR/scan.err")"; then
      status="${scan%%$'\t'*}"; crit="${scan#*$'\t'}"
      case "$crit" in None|"") crit=0 ;; esac
      if [ "$status" = COMPLETE ] || [ "$status" = ACTIVE ]; then
        [[ "$crit" =~ ^[0-9]+$ ]] || { fail "$img@$d: số CRITICAL không đọc được ('$crit')"; break; }
        if [ "$crit" -ne 0 ]; then
          prod_ecr_critical_findings "$img" "$d" | sed 's/^/    CRITICAL /' >&2 || true
          fail "$img@$d có $crit CRITICAL trong ECR scan — sửa base image/dependency, không nới cổng"
          break
        fi
        say "$img@$d scan $status, 0 CRITICAL"
        break
      fi
      # Terminal ECR statuses never turn into a result: waiting out the deadline only hides
      # the cause (#2844: UNSUPPORTED_IMAGE for an Alpine 3.25 base cost 15 min per release).
      case "$status" in
        UNSUPPORTED_IMAGE|SCAN_ELIGIBILITY_EXPIRED|FINDINGS_UNAVAILABLE|FAILED)
          fail "$img@$d: ECR scan status $status sẽ không bao giờ có kết quả — không coi là sạch; đổi base image ECR scan được (UNSUPPORTED_IMAGE) hoặc push lại image rồi Retry"
          break ;;
      esac
      why="scan status ${status:-unknown}"
    else
      why="$(head -n 1 "$TMPDIR/scan.err")"
    fi
    if [ "$(date +%s)" -ge "$deadline" ]; then
      fail "$img@$d: chưa có kết quả scan sau ${WAIT_MIN} phút ($why) — không coi là sạch; kiểm scan-on-push / quyền ecr:DescribeImageScanFindings rồi Retry"
      break
    fi
    say "$img: chờ scan ($why)…"
    sleep 30
  done
done
[ "${#failed[@]}" -eq 0 ] || die "image chưa đạt cổng scan: ${failed[*]}"
say "đủ image + scan sạch trong ECR prod (tag $IMAGE_TAG)"
