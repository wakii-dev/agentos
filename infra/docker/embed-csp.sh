# CSP of the embed page /embed-kb-chat.html (spec kb-chat-mobile-embed §3c, #2849). POSIX sh,
# SOURCED by ui-entrypoint.sh (image path /docker-embed-csp.sh, ui-v2.Dockerfile) and by
# services/tests/test_ui_entrypoint_embed_csp.py. Defines functions only; no side effect on load.
#
# Both header parts built from env are validated by a strict regex, so `;`, quotes, `*`, http:,
# 'unsafe-*' or a newline can never reach the header value: a bad value fails CLOSED (connect-src
# 'self', frame-ancestors 'none'), it never widens the policy.

# One allowed frame ancestor: https://host[:port], host may start with `*.` (CSP host-source).
_EMBED_FA_LABEL='[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?'
_EMBED_FA_HOST="https://(\\*\\.)?${_EMBED_FA_LABEL}(\\.${_EMBED_FA_LABEL})*(:[0-9]{1,5})?"
_EMBED_NL='
'

# embed_frame_ancestors <raw> → prints the frame-ancestors source list.
# Accepts exactly `'none'`, `https:`, or a space-separated list of https host-sources.
# Empty or anything else ⇒ `'none'` + ONE log line on stderr (stdout is the value).
embed_frame_ancestors() {
  _fa_raw=$1
  case "$_fa_raw" in
    "'none'" | "https:")
      printf '%s' "$_fa_raw"
      return 0
      ;;
    "")
      echo "ui-entrypoint: AGENTOS_EMBED_FRAME_ANCESTORS is empty; embed page frame-ancestors 'none'" >&2
      printf '%s' "'none'"
      return 0
      ;;
    *"$_EMBED_NL"* | *"$(printf '\r')"*) ;;
    *)
      if printf '%s' "$_fa_raw" | grep -Eq "^${_EMBED_FA_HOST}( ${_EMBED_FA_HOST})*\$"; then
        printf '%s' "$_fa_raw"
        return 0
      fi
      ;;
  esac
  echo "ui-entrypoint: AGENTOS_EMBED_FRAME_ANCESTORS rejected (want 'none', https: or https://host[:port] list): '$(printf '%s' "$_fa_raw" | tr -d '\r\n')'; using 'none'" >&2
  printf '%s' "'none'"
}

# embed_csp_conf <embed_api_base> <frame_ancestors_raw> → prints the nginx `add_header` line that
# ui-v2-nginx.conf `include`s inside `location = /embed-kb-chat.html`. connect-src is 'self' plus the
# relay's origin ONLY when embed_api_base is an absolute https URL of the strict shape below;
# anything else leaves 'self' (fetch blocked = fails loud, never a wider policy).
embed_csp_conf() {
  _csp_connect="'self'"
  _csp_origin=$(printf '%s' "$1" | sed -nE 's#^(https://[A-Za-z0-9.-]+(:[0-9]+)?)(/.*)?$#\1#p')
  case "$_csp_origin" in
    *"$_EMBED_NL"*) _csp_origin="" ;;
  esac
  if [ -n "$_csp_origin" ]; then _csp_connect="'self' $_csp_origin"; fi
  _csp_fa=$(embed_frame_ancestors "$2")
  printf '%s\n' "add_header Content-Security-Policy \"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src ${_csp_connect}; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors ${_csp_fa}\" always;"
}
