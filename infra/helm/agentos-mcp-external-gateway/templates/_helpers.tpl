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

{{/* remoteRef body (key + property) of ONE ExternalSecret row — spec prod-devops-alignment R-1.
The row tables in templates/externalsecret.yaml stay the source; only this builds the ref, and
the five charts (api, worker, bff, edge-gateway, mcp-external-gateway) carry the same body
(pinned by services/tests/test_externalsecrets_render.py). Input dict: es (.Values.externalSecrets),
prefix (keyPrefix, no trailing /), path, property.
  externalSecrets.pathOverrides[path] set  ⇒ key <prefix>/<override>, property <property> (flat)
  externalSecrets.bundle set               ⇒ key <prefix>/<bundle>,   property <path>.<property>
                                             with "/" in path read as nesting (gjson path):
                                             mcp-external/<server> + app_key ⇒ mcp-external.<server>.app_key
  neither (default)                        ⇒ key <prefix>/<path>,     property <property>
In bundle mode a path/property segment outside [A-Za-z0-9_-] fails the render: gjson gives
. * ? | # @ ! = < > % \ a meaning, so such a name would read the wrong field. */}}
{{- define "agentos.esRemoteRef" -}}
{{- $overrides := .es.pathOverrides | default dict -}}
{{- $bundle := .es.bundle | default "" -}}
{{- if hasKey $overrides .path -}}
key: {{ printf "%s/%s" .prefix (required (printf "externalSecrets.pathOverrides.%s must name a secret" .path) (index $overrides .path)) }}
property: {{ .property }}
{{- else if $bundle -}}
{{- if not (regexMatch "^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$" .path) -}}
{{- fail (printf "ExternalSecret path %q cannot be a gjson path under externalSecrets.bundle (allowed: [A-Za-z0-9_-] segments joined by /)" .path) -}}
{{- end -}}
{{- if not (regexMatch "^[A-Za-z0-9_-]+$" .property) -}}
{{- fail (printf "ExternalSecret property %q cannot be a gjson path segment under externalSecrets.bundle (allowed: [A-Za-z0-9_-])" .property) -}}
{{- end -}}
key: {{ printf "%s/%s" .prefix $bundle }}
property: {{ printf "%s.%s" (replace "/" "." .path) .property }}
{{- else -}}
key: {{ printf "%s/%s" .prefix .path }}
property: {{ .property }}
{{- end -}}
{{- end -}}
