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
