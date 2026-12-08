{{/*
One route destination: FQDN in the release namespace (a short name would also resolve
relative to the VirtualService namespace; the FQDN keeps the rendered object explicit).
Usage: {{ include "agentos-public-route.dest" (list . .Values.backends.api) }}
*/}}
{{- define "agentos-public-route.dest" -}}
{{- $root := index . 0 -}}
{{- $b := index . 1 -}}
- destination:
    host: {{ printf "%s.%s.svc.cluster.local" (required "backend service name is required" $b.service) $root.Release.Namespace }}
    port:
      number: {{ required "backend port is required" $b.port }}
{{- end -}}

{{- define "agentos-public-route.gatewayRef" -}}
{{- if .Values.gateway.create -}}
{{ .Release.Namespace }}/{{ .Values.gateway.name }}
{{- else -}}
{{ required "gateway.ref (<namespace>/<name>) is required when gateway.create=false" .Values.gateway.ref }}
{{- end -}}
{{- end -}}


{{/*
Security response headers of every route (#2327 H-8): `headers.response.set` from
.Values.securityHeaders (sorted, so the render is stable). Empty map ⇒ renders nothing.
HSTS is NOT here: TLS ends at Cloudflare, which owns Strict-Transport-Security.
Usage (at the route's indentation): {{- include "agentos-public-route.responseHeaders" . | nindent 6 }}
A route that must drop some keys (embed-page, kb-chat-mobile-embed §3c, #2849) passes a dict:
  {{- include "agentos-public-route.responseHeaders" (dict "root" . "omit" (list "X-Frame-Options")) | nindent 6 }}
— still ONE source of headers: the set is .Values.securityHeaders minus the listed keys.
*/}}
{{- define "agentos-public-route.responseHeaders" -}}
{{- $root := . -}}
{{- $omit := list -}}
{{- if hasKey . "root" -}}
{{- $root = .root -}}
{{- $omit = .omit | default list -}}
{{- end -}}
{{- $h := dict -}}
{{- range $k, $v := $root.Values.securityHeaders -}}
{{- if not (has $k $omit) -}}
{{- $_ := set $h $k $v -}}
{{- end -}}
{{- end -}}
{{- with $h -}}
headers:
  response:
    set:
      {{- range $k := keys $h | sortAlpha }}
      {{ $k }}: {{ index $h $k | quote }}
      {{- end }}
{{- end }}
{{- end -}}
