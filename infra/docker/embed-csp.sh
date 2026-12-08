# CSP of the embed page /embed-kb-chat.html (spec kb-chat-mobile-embed §3c, #2849). POSIX sh,
# SOURCED by ui-entrypoint.sh (image path /docker-embed-csp.sh, ui-v2.Dockerfile) and by
# services/tests/test_ui_entrypoint_embed_csp.py. Defines functions only; no side effect on load.
#
# Both header parts built from env are validated by a strict regex, so `;`, quotes, a bare `*`,
# http: other than a localhost parent, 'unsafe-*' or a newline can never reach the header value: a
# bad value fails CLOSED (connect-src 'self', frame-ancestors 'none'), it never widens the policy.

# One allowed frame ancestor: https://host[:port], host may start with `*.` (CSP host-source).
_EMBED_FA_LABEL='[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?'
_EMBED_FA_HOST="https://(\\*\\.)?${_EMBED_FA_LABEL}(\\.${_EMBED_FA_LABEL})*(:[0-9]{1,5})?"
# A dev/CI parent page on the user's own machine (spec §3c lần 3, AD-30): http://localhost or
# http://127.0.0.1, optionally :<port> or :* (any port). No other http host, no path, no wildcard host.
_EMBED_FA_LOCAL='http://(localhost|127\.0\.0\.1)(:([0-9]{1,5}|\*))?'
# One list item: `https:`, an https host-source, or a localhost http source.
_EMBED_FA_ITEM="(https:|${_EMBED_FA_HOST}|${_EMBED_FA_LOCAL})"
_EMBED_NL='
'

# embed_frame_ancestors <raw> → prints the VALIDATED frame-ancestors source list. This one value is
# both the CSP `frame-ancestors` and `embedFrameAncestors` of /config.js (AD-30: the FE's iframeHost
# accepts a localhost http parent only when this list has a matching item), so the two can never
# disagree. Accepts exactly `'none'`, or a single-space-separated list whose items are `https:`,
# https://host[:port] (host may start with `*.`), http://localhost[:port|:*] or
# http://127.0.0.1[:port|:*]. Empty or anything else ⇒ `'none'` + ONE log line on stderr (stdout is
# the value). A valid value is a fixpoint: validating the output again returns it unchanged, silently.
# The accepted alphabet has no `"`, `\`, `<`, CR or LF, so the value is safe in a JS string literal.
embed_frame_ancestors() {
  _fa_raw=$1
  case "$_fa_raw" in
    "'none'")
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
      if printf '%s' "$_fa_raw" | grep -Eq "^${_EMBED_FA_ITEM}( ${_EMBED_FA_ITEM})*\$"; then
        printf '%s' "$_fa_raw"
        return 0
      fi
      ;;
  esac
  echo "ui-entrypoint: AGENTOS_EMBED_FRAME_ANCESTORS rejected (want 'none' or a list of https:, https://host[:port], http://localhost[:port|:*], http://127.0.0.1[:port|:*]): '$(printf '%s' "$_fa_raw" | tr -d '\r\n')'; using 'none'" >&2
  printf '%s' "'none'"
}

# embed_csp_conf <embed_api_base> <frame_ancestors> → prints the nginx `add_header` line that
# ui-v2-nginx.conf `include`s inside `location = /embed-kb-chat.html`. connect-src is 'self' plus the
# relay's origin ONLY when embed_api_base is an absolute https URL of the strict shape below;
# anything else leaves 'self' (fetch blocked = fails loud, never a wider policy). <frame_ancestors> is
# re-checked by embed_frame_ancestors; the entrypoint passes the value it already validated, which is
# a fixpoint (same string, no second log line).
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
