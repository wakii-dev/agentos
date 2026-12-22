// GENERATED FILE — DO NOT EDIT.
//
// Source of truth: contracts/openapi/*.yaml + contracts/schemas/*.schema.json
// Regenerate:      make contracts-gen
// Drift gate:      make contracts-check   (regenerates, then fails on any diff)
//
// Hand-editing this file breaks the one guarantee it exists for: that
// TypeScript, Python and Rust describe the same bytes on the wire. Change the
// contract instead, regenerate, and commit both halves together.

#![allow(clippy::redundant_closure_call)]
#![allow(clippy::needless_lifetimes)]
#![allow(clippy::match_single_binding)]
#![allow(clippy::clone_on_copy)]
#![allow(clippy::derivable_impls)]
#![allow(clippy::large_enum_variant)]

#[doc = "Generated index of the AgentOS contract set — one entry per file in contracts/schemas/. Do not edit: it is rebuilt by scripts/contracts/bundle.mjs on every generation run. Its only job is to give the TypeScript, Python and Rust generators one identical, self-contained input so the three languages cannot drift apart at a boundary."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct AgentosContracts {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub bff_frame: ::std::option::Option<BffFrame>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub policy_pack: ::std::option::Option<PolicyPack>,
}
#[doc = "One server-sent event as it reaches the browser through the BFF. The BFF relays what the core emitted UNCHANGED — same event name, same payload, same timestamp, same trace id — and only re-establishes the stream when it drops, resuming from the last event id. It must not re-wrap, rename, summarise or soften a frame: the browser and the core agree on this one shape, and the BFF is a pipe between them, which is what keeps a failure looking the same to the user as it does in the logs. `event` must equal the SSE `event:` line, because a client filtering on that line would otherwise silently miss payloads it was told it would get. This schema is the single owner of that envelope; the transport rules around it (an `id:` line the client echoes as Last-Event-ID, and a heartbeat sent as an SSE COMMENT rather than a data frame, so it never reaches onmessage and never invalidates a cache) live in the SSE convention and are deliberately not modelled as frames here. The BFF's own HTTP surface — login, callback, logout, session, the CSRF header — is an HTTP contract, not a frame, and is described by the BFF service's own OpenAPI document when that service is built."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct BffFrame {
    #[doc = "Event-specific payload. Always a JSON object, never a bare string or array, so a consumer can add a field without the shape changing category. Never carries a token, a credential or an unredacted document body."]
    pub data: ::serde_json::Map<::std::string::String, ::serde_json::Value>,
    pub event: BffFrameEventName,
    #[doc = "Present on every shift-scoped envelope."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub run_id: ::std::option::Option<BffFrameRunId>,
    #[doc = "W3C trace id, the same value as in the portal request, the core span, the Temporal worker and the edge job — so one incident is one trace across all three languages."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub trace_id: ::std::option::Option<::std::string::String>,
    #[doc = "When the core emitted the event: ISO 8601 UTC with a trailing Z. Not when the BFF forwarded it — the browser needs the origin time to order events across a reconnect."]
    pub ts: ::chrono::DateTime<::chrono::offset::Utc>,
}
#[doc = "Dotted lower-case family and action, for example `run.succeeded`, `step.degraded`, `approval.created`, `artifact.ready`. Left open rather than frozen as an enum because each feature adds its own events, but the shape is enforced so an ad-hoc name like `RunDone` cannot slip onto the wire."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct BffFrameEventName(::std::string::String);
impl ::std::ops::Deref for BffFrameEventName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<BffFrameEventName> for ::std::string::String {
    fn from(value: BffFrameEventName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for BffFrameEventName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 64usize {
            return Err("longer than 64 characters".into());
        }
        if value.chars().count() < 3usize {
            return Err("shorter than 3 characters".into());
        }
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)+$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for BffFrameEventName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for BffFrameEventName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for BffFrameEventName {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "Present on every shift-scoped envelope."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct BffFrameRunId(::std::string::String);
impl ::std::ops::Deref for BffFrameRunId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<BffFrameRunId> for ::std::string::String {
    fn from(value: BffFrameRunId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for BffFrameRunId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 64usize {
            return Err("longer than 64 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for BffFrameRunId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for BffFrameRunId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for BffFrameRunId {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "The signed rule set a workstation enforces locally. The server owns and signs it (services/runtime/devices/policy_pack.py); the Cowork host in Rust verifies the signature against the key pinned at pairing and then applies it. This file is the single owner of the shape (B-P1-04): the edge_policy_packs.policy column is documented as 'validated against this schema', and no chapter defines a second policy shape. The host fails closed — a bad signature, an expired pack, a policy_version that moved backwards or a scope that does not match the device denies every job with reason `policy_invalid`. Where tenant, user and device packs overlap, the stricter rule wins."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct PolicyPack {
    pub allowlist: PolicyPackAllowlist,
    pub approval: PolicyPackApproval,
    #[doc = "After this instant the pack is invalid and every job is denied. There is no grace period: a machine that cannot refresh its policy stops acting, it does not keep acting on stale rules."]
    pub expires_at: ::chrono::DateTime<::chrono::offset::Utc>,
    #[doc = "The only directories the machine may touch. A path outside every grant is denied with `grant_miss` and audited; the user can widen scope through a native folder dialog, never through web content."]
    pub grants: ::std::vec::Vec<PolicyPackGrant>,
    pub issued_at: ::chrono::DateTime<::chrono::offset::Utc>,
    pub max_level: PolicyPackDelegationLevel,
    #[doc = "Monotonic per scope. The host refuses a pack whose version is lower than the one it already holds, so an attacker cannot roll policy back to a looser state."]
    pub policy_version: ::std::num::NonZeroU64,
    #[doc = "Policy-DSL rules, evaluated with the same semantics on the server and in the host enforcer. Each item follows the canonical DSL schema at templates/_schema/policy-dsl.v1.json (compiled by services/runtime/policy_dsl.py::compile_policy) — kept as an opaque object here on purpose, so the DSL keeps exactly one schema instead of a drifting copy. Evaluation context is {kind, level, paths, origin, app_id, effect}; `deny` denies, `requires_review` escalates to ask."]
    pub rules: ::std::vec::Vec<::serde_json::Map<::std::string::String, ::serde_json::Value>>,
    pub scope: PolicyPackScope,
    pub signature: PolicyPackSignature,
    pub tenant_id: PolicyPackTenantId,
}
#[doc = "Where the machine may act. An origin or app outside the lists is denied with `allowlist_miss`. The browser extension holds no permanent host permission: it receives the origins of one job and may attach only to tabs on those origins."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct PolicyPackAllowlist {
    #[doc = "Desktop application identifiers allowed for `desktop_action` — bundle id on macOS, executable or AUMID on Windows."]
    pub apps: ::std::vec::Vec<PolicyPackAllowlistAppsItem>,
    #[doc = "Exact web origins, scheme included, e.g. `https://example.gov.vn`. No wildcard host."]
    pub origins: ::std::vec::Vec<PolicyPackAllowlistOriginsItem>,
    #[doc = "Exact web origins the machine's owner granted for READ jobs only (device_site_grants, spec cowork-sheet-row-enrich H9). For a job whose web effect is not `read` only `origins` counts. Same form as `origins`; never repeats an entry of `origins`; absent means none (the server omits it when empty, so a pack without site grants is unchanged)."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub read_origins: ::std::vec::Vec<PolicyPackAllowlistReadOriginsItem>,
    #[doc = "Where a `file_upload` job may send a file without asking per file (spec cowork-folder-transfer D-5, D-25, ADR-0113): an exact host (`host` or `host:port`, https only), or a host and the first segments of the path (`host/bucket`) when several parties share it. Segments are compared whole; an entry with a path never covers a link whose path has an empty segment (one `/` at the end is fine), a dot segment, a `%`, a backslash or a character outside ASCII. Declared by the tenant's administrator. Absent means none: every upload is denied with `upload_host_miss`. The server sends it only to a machine whose host announced the `folder_transfer` feature, because an older host refuses a pack with an unknown member; an entry with a path only to one that announced `folder_transfer_form`."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub upload_hosts: ::std::vec::Vec<PolicyPackAllowlistUploadHostsItem>,
}
#[doc = "`PolicyPackAllowlistAppsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackAllowlistAppsItem(::std::string::String);
impl ::std::ops::Deref for PolicyPackAllowlistAppsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackAllowlistAppsItem> for ::std::string::String {
    fn from(value: PolicyPackAllowlistAppsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackAllowlistAppsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackAllowlistAppsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackAllowlistAppsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackAllowlistAppsItem {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "`PolicyPackAllowlistOriginsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackAllowlistOriginsItem(::std::string::String);
impl ::std::ops::Deref for PolicyPackAllowlistOriginsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackAllowlistOriginsItem> for ::std::string::String {
    fn from(value: PolicyPackAllowlistOriginsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackAllowlistOriginsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^https?://[^/\\s]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^https?://[^/\\s]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackAllowlistOriginsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackAllowlistOriginsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackAllowlistOriginsItem {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "`PolicyPackAllowlistReadOriginsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackAllowlistReadOriginsItem(::std::string::String);
impl ::std::ops::Deref for PolicyPackAllowlistReadOriginsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackAllowlistReadOriginsItem> for ::std::string::String {
    fn from(value: PolicyPackAllowlistReadOriginsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackAllowlistReadOriginsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^https?://[^/\\s]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^https?://[^/\\s]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackAllowlistReadOriginsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackAllowlistReadOriginsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackAllowlistReadOriginsItem {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "`PolicyPackAllowlistUploadHostsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackAllowlistUploadHostsItem(::std::string::String);
impl ::std::ops::Deref for PolicyPackAllowlistUploadHostsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackAllowlistUploadHostsItem> for ::std::string::String {
    fn from(value: PolicyPackAllowlistUploadHostsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackAllowlistUploadHostsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new(
                    "^[a-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9_~-][A-Za-z0-9._~-]*)*$",
                )
                .unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err ("doesn't match pattern \"^[a-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9_~-][A-Za-z0-9._~-]*)*$\"" . into ()) ;
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackAllowlistUploadHostsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackAllowlistUploadHostsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackAllowlistUploadHostsItem {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "`PolicyPackApproval`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct PolicyPackApproval {
    #[doc = "Whether the machine may fall back to reading the screen when the accessibility tree does not expose a control. Off by default."]
    #[serde(default)]
    pub allow_vision_fallback: bool,
    #[doc = "How long the native approval window waits. On expiry the job degrades to a resolvable state instead of proceeding unapproved."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub overlay_timeout_s: ::std::option::Option<::std::num::NonZeroU64>,
    #[doc = "What to do when a job writes, deletes or sends something outward. `deny` refuses every such effect — the off switch, and what a machine that was never approved for `file.write` receives. `ask` suspends the job until a person approves it in the native approval window. `grant` means the folders the person already handed over ARE the authorisation: a write whose every path resolved inside a `read_write` grant proceeds without a prompt, which is what lets a scheduled download run at night with nobody sitting at the machine. `grant` widens nothing else — the host resolves and grant-checks every write path BEFORE it reads this field, so a path outside every grant is still `grant_miss` and a symlink that escapes a root is still refused, and a delete or an outbound send still asks a person. So there is still no value that approves an effect the grants do not already cover."]
    pub write_effects: PolicyPackApprovalWriteEffects,
}
#[doc = "What to do when a job writes, deletes or sends something outward. `deny` refuses every such effect — the off switch, and what a machine that was never approved for `file.write` receives. `ask` suspends the job until a person approves it in the native approval window. `grant` means the folders the person already handed over ARE the authorisation: a write whose every path resolved inside a `read_write` grant proceeds without a prompt, which is what lets a scheduled download run at night with nobody sitting at the machine. `grant` widens nothing else — the host resolves and grant-checks every write path BEFORE it reads this field, so a path outside every grant is still `grant_miss` and a symlink that escapes a root is still refused, and a delete or an outbound send still asks a person. So there is still no value that approves an effect the grants do not already cover."]
#[derive(
    :: serde :: Deserialize,
    :: serde :: Serialize,
    Clone,
    Copy,
    Debug,
    Eq,
    Hash,
    Ord,
    PartialEq,
    PartialOrd,
)]
pub enum PolicyPackApprovalWriteEffects {
    #[serde(rename = "ask")]
    Ask,
    #[serde(rename = "deny")]
    Deny,
    #[serde(rename = "grant")]
    Grant,
}
impl ::std::fmt::Display for PolicyPackApprovalWriteEffects {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Ask => f.write_str("ask"),
            Self::Deny => f.write_str("deny"),
            Self::Grant => f.write_str("grant"),
        }
    }
}
impl ::std::str::FromStr for PolicyPackApprovalWriteEffects {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "ask" => Ok(Self::Ask),
            "deny" => Ok(Self::Deny),
            "grant" => Ok(Self::Grant),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackApprovalWriteEffects {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackApprovalWriteEffects {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "L0–L5. L3 and above is never auto-approved on the machine."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct PolicyPackDelegationLevel(pub i64);
impl ::std::ops::Deref for PolicyPackDelegationLevel {
    type Target = i64;
    fn deref(&self) -> &i64 {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackDelegationLevel> for i64 {
    fn from(value: PolicyPackDelegationLevel) -> Self {
        value.0
    }
}
impl ::std::convert::From<i64> for PolicyPackDelegationLevel {
    fn from(value: i64) -> Self {
        Self(value)
    }
}
impl ::std::fmt::Display for PolicyPackDelegationLevel {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        self.0.fmt(f)
    }
}
impl ::std::str::FromStr for PolicyPackDelegationLevel {
    type Err = <i64 as ::std::str::FromStr>::Err;
    fn from_str(value: &str) -> ::std::result::Result<Self, Self::Err> {
        Ok(Self(value.parse()?))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackDelegationLevel {
    type Error = <i64 as ::std::str::FromStr>::Err;
    fn try_from(value: &str) -> ::std::result::Result<Self, Self::Error> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<String> for PolicyPackDelegationLevel {
    type Error = <i64 as ::std::str::FromStr>::Err;
    fn try_from(value: String) -> ::std::result::Result<Self, Self::Error> {
        value.parse()
    }
}
#[doc = "One folder the user handed to the client through a native dialog. The host resolves every path to its real location before comparing it against `root`, rejecting `..`, empty and dot-prefixed names, symlinks that escape the root, and Windows reparse points; comparison is case-insensitive on Windows and macOS."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct PolicyPackGrant {
    pub id: PolicyPackGrantId,
    #[doc = "Per-file size cap. Enforced while streaming the hash, not from a declared size, so a crafted file cannot exhaust memory."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max_bytes: ::std::option::Option<::std::num::NonZeroU64>,
    pub mode: PolicyPackGrantMode,
    #[doc = "Optional glob narrowing inside the root, e.g. `*.xlsx`. Empty or absent means every file under the root, subject to `mode`."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub patterns: ::std::vec::Vec<PolicyPackGrantPatternsItem>,
    #[doc = "Absolute directory on the user's machine."]
    pub root: PolicyPackGrantRoot,
}
#[doc = "`PolicyPackGrantId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackGrantId(::std::string::String);
impl ::std::ops::Deref for PolicyPackGrantId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackGrantId> for ::std::string::String {
    fn from(value: PolicyPackGrantId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackGrantId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackGrantId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackGrantId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackGrantId {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "Read-only by default; write access is granted explicitly per folder. `read_write` is what `approval.write_effects: \"grant\"` leans on: it is the one place a write authority can come from, and it only ever appears because a person picked that folder in a native dialog."]
#[derive(
    :: serde :: Deserialize,
    :: serde :: Serialize,
    Clone,
    Copy,
    Debug,
    Eq,
    Hash,
    Ord,
    PartialEq,
    PartialOrd,
)]
pub enum PolicyPackGrantMode {
    #[serde(rename = "read")]
    Read,
    #[serde(rename = "read_write")]
    ReadWrite,
}
impl ::std::fmt::Display for PolicyPackGrantMode {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Read => f.write_str("read"),
            Self::ReadWrite => f.write_str("read_write"),
        }
    }
}
impl ::std::str::FromStr for PolicyPackGrantMode {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "read" => Ok(Self::Read),
            "read_write" => Ok(Self::ReadWrite),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackGrantMode {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackGrantMode {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`PolicyPackGrantPatternsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackGrantPatternsItem(::std::string::String);
impl ::std::ops::Deref for PolicyPackGrantPatternsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackGrantPatternsItem> for ::std::string::String {
    fn from(value: PolicyPackGrantPatternsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackGrantPatternsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackGrantPatternsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackGrantPatternsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackGrantPatternsItem {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "Absolute directory on the user's machine."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackGrantRoot(::std::string::String);
impl ::std::ops::Deref for PolicyPackGrantRoot {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackGrantRoot> for ::std::string::String {
    fn from(value: PolicyPackGrantRoot) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackGrantRoot {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackGrantRoot {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackGrantRoot {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackGrantRoot {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "Who the pack applies to. Both members null means a tenant-wide pack."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct PolicyPackScope {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub device_id: ::std::option::Option<PolicyPackScopeDeviceId>,
    #[doc = "The owner identity: the Keycloak `preferred_username` the server records as the machine's owner (`Principal.username`, `edge_devices.user_sub`) — NOT the Keycloak `sub` UUID. The host compares it with the owner it stored at link time."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub user_sub: ::std::option::Option<::std::string::String>,
}
#[doc = "`PolicyPackScopeDeviceId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackScopeDeviceId(::std::string::String);
impl ::std::ops::Deref for PolicyPackScopeDeviceId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackScopeDeviceId> for ::std::string::String {
    fn from(value: PolicyPackScopeDeviceId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackScopeDeviceId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^dev_[0-9a-f]{8,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^dev_[0-9a-f]{8,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackScopeDeviceId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackScopeDeviceId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackScopeDeviceId {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "Detached signature over the canonical JSON form of this pack with `signature` removed. Both sides must serialise canonically or verification fails for the wrong reason."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct PolicyPackSignature {
    #[doc = "EdDSA only. The edge layer has its own signing key; it deliberately does not reuse the shared vault key, so one compromised pod cannot mint policy for every machine."]
    pub alg: PolicyPackSignatureAlg,
    pub kid: PolicyPackSignatureKid,
    #[doc = "base64url, unpadded."]
    pub sig: PolicyPackSignatureSig,
}
#[doc = "EdDSA only. The edge layer has its own signing key; it deliberately does not reuse the shared vault key, so one compromised pod cannot mint policy for every machine."]
#[derive(
    :: serde :: Deserialize,
    :: serde :: Serialize,
    Clone,
    Copy,
    Debug,
    Eq,
    Hash,
    Ord,
    PartialEq,
    PartialOrd,
)]
pub enum PolicyPackSignatureAlg {
    Ed25519,
}
impl ::std::fmt::Display for PolicyPackSignatureAlg {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Ed25519 => f.write_str("Ed25519"),
        }
    }
}
impl ::std::str::FromStr for PolicyPackSignatureAlg {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "Ed25519" => Ok(Self::Ed25519),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackSignatureAlg {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackSignatureAlg {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`PolicyPackSignatureKid`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackSignatureKid(::std::string::String);
impl ::std::ops::Deref for PolicyPackSignatureKid {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackSignatureKid> for ::std::string::String {
    fn from(value: PolicyPackSignatureKid) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackSignatureKid {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackSignatureKid {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackSignatureKid {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackSignatureKid {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "base64url, unpadded."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackSignatureSig(::std::string::String);
impl ::std::ops::Deref for PolicyPackSignatureSig {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackSignatureSig> for ::std::string::String {
    fn from(value: PolicyPackSignatureSig) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackSignatureSig {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackSignatureSig {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackSignatureSig {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackSignatureSig {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = "`PolicyPackTenantId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct PolicyPackTenantId(::std::string::String);
impl ::std::ops::Deref for PolicyPackTenantId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<PolicyPackTenantId> for ::std::string::String {
    fn from(value: PolicyPackTenantId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for PolicyPackTenantId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for PolicyPackTenantId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for PolicyPackTenantId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for PolicyPackTenantId {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        ::std::string::String::deserialize(deserializer)?
            .parse()
            .map_err(|e: self::error::ConversionError| {
                <D::Error as ::serde::de::Error>::custom(e.to_string())
            })
    }
}
#[doc = " Error types."]
pub mod error {
    #[doc = r" Error from a `TryFrom` or `FromStr` implementation."]
    pub struct ConversionError(::std::borrow::Cow<'static, str>);
    impl ::std::error::Error for ConversionError {}
    impl ::std::fmt::Display for ConversionError {
        fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> Result<(), ::std::fmt::Error> {
            ::std::fmt::Display::fmt(&self.0, f)
        }
    }
    impl ::std::fmt::Debug for ConversionError {
        fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> Result<(), ::std::fmt::Error> {
            ::std::fmt::Debug::fmt(&self.0, f)
        }
    }
    impl From<&'static str> for ConversionError {
        fn from(value: &'static str) -> Self {
            Self(value.into())
        }
    }
    impl From<String> for ConversionError {
        fn from(value: String) -> Self {
            Self(value.into())
        }
    }
}
