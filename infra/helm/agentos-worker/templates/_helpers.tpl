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
