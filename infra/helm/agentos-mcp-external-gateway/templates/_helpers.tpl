{{/* Names + labels of the external zone. The NetworkPolicies key on `agentos.io/ext-role`;
Services select `app` (a separate label), so a probe pod that borrows a role label to test a
policy never becomes a Service endpoint (T-2 spike shape). */}}
{{- define "ext.ns" -}}agentos-external{{- end -}}
{{- define "ext.adapter" -}}agentos-mcp-ext-adapter{{- end -}}
{{- define "ext.proxy" -}}agentos-mcp-ext-proxy{{- end -}}
{{- define "ext.mock" -}}vendor-mock{{- end -}}
{{- define "ext.svcSuffix" -}}.agentos-external.svc.cluster.local{{- end -}}
{{- define "ext.adapterPort" -}}8000{{- end -}}
{{- define "ext.proxyPort" -}}3128{{- end -}}
{{- define "ext.mockPort" -}}8000{{- end -}}
{{- define "ext.gatewayPort" -}}4000{{- end -}}

{{- define "ext.labels" -}}
app.kubernetes.io/part-of: agentos-mcp-external-gateway
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{/* Host of the in-zone mock (allowed to the adapter only when vendorMock.enabled). */}}
{{- define "ext.mockHost" -}}{{ include "ext.mock" . }}{{ include "ext.svcSuffix" . }}{{- end -}}

{{/* The adapter's --allowed-hosts: the registry allow-list (+ the in-zone mock on ci). */}}
{{- define "ext.adapterAllowedHosts" -}}
{{- $hosts := .Values.egressProxy.allowList | default list -}}
{{- if .Values.vendorMock.enabled -}}{{- $hosts = append $hosts (include "ext.mockHost" .) -}}{{- end -}}
{{- join "," $hosts -}}
{{- end -}}

{{/* data/profiles/<key>.json, or the synthetic/ variant (acme-social, R-13 test vendor). */}}
{{- define "ext.profile" -}}
{{- $root := index . 0 -}}{{- $key := index . 1 -}}
{{- $doc := $root.Files.Get (printf "data/profiles/%s.json" $key) -}}
{{- if not $doc -}}{{- $doc = $root.Files.Get (printf "data/profiles/synthetic/%s.json" $key) -}}{{- end -}}
{{- if not $doc -}}{{- fail (printf "agentos-mcp-external-gateway: no vendor profile data/profiles/%s.json" $key) -}}{{- end -}}
{{- $doc -}}
{{- end -}}

{{- define "ext.catalog" -}}
{{- $root := index . 0 -}}{{- $key := index . 1 -}}
{{- $doc := $root.Files.Get (printf "data/catalogs/%s.json" $key) -}}
{{- if not $doc -}}{{- fail (printf "agentos-mcp-external-gateway: no catalog data/catalogs/%s.json" $key) -}}{{- end -}}
{{- $doc -}}
{{- end -}}

{{- define "ext.podSecurity" -}}
runAsNonRoot: true
runAsUser: {{ . }}
seccompProfile: { type: RuntimeDefault }
{{- end -}}

{{- define "ext.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: ["ALL"] }
{{- end -}}

{{/* Rolls the adapter + mock when any served profile/catalog or adapter value changes
(the ConfigMaps update in place; both processes read them once at start-up). */}}
{{- define "ext.dataChecksum" -}}
{{- $data := list (toJson .Values.adapter) (include "ext.adapterAllowedHosts" .) -}}
{{- range .Values.adapter.servers -}}
{{- $data = append $data (include "ext.profile" (list $ .)) -}}
{{- $data = append $data (include "ext.catalog" (list $ .)) -}}
{{- end -}}
{{- join "|" $data | sha256sum -}}
{{- end -}}

{{/* imagePullSecrets of the chart's own pods (TD-2081); renders nothing when empty. */}}
{{- define "ext.imagePullSecrets" -}}
{{- with .Values.imagePullSecrets -}}
imagePullSecrets:
{{ toYaml . }}
{{- end -}}
{{- end -}}
