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
    pub chat_card: ::std::option::Option<ChatCard>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub edge_frame: ::std::option::Option<EdgeFrame>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub edge_job: ::std::option::Option<EdgeJob>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub policy_pack: ::std::option::Option<PolicyPack>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub process_ir: ::std::option::Option<ProcessIr>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub recording_param_schema: ::std::option::Option<RecordingParamSchema>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub rule_ir: ::std::option::Option<RuleIr>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub skill_spec: ::std::option::Option<SkillSpec>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub teach_skill_loop: ::std::option::Option<TeachSkillLoop>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub vendor_profile: ::std::option::Option<VendorProfile>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub worker_pack: ::std::option::Option<WorkerPack>,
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
#[doc = "A card rendered by a conversational surface (Cowork). Closed union: an unknown card is skipped by the client."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(tag = "card", deny_unknown_fields)]
pub enum ChatCard {
    #[serde(rename = "thinking")]
    Thinking { text: ::std::string::String },
    #[serde(rename = "citation")]
    Citation {
        doc_id: ::std::string::String,
        section: ::std::string::String,
        title: ::std::string::String,
        #[serde(deserialize_with = "::std::option::Option::deserialize")]
        url: ::std::option::Option<::std::string::String>,
    },
    #[serde(rename = "clarify")]
    Clarify {
        allow_free_text: bool,
        options: ::std::vec::Vec<ChatCardOptionsItem>,
        question: ::std::string::String,
        reason: ChatCardReason,
        turn_id: ::std::string::String,
    },
    #[serde(rename = "next_steps")]
    NextSteps {
        options: ::std::vec::Vec<ChatCardOptionsItem>,
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        turn_id: ::std::option::Option<::std::string::String>,
    },
    #[serde(rename = "form")]
    Form {
        advanced: ::std::vec::Vec<ChatCardAdvancedItem>,
        fields: ::std::vec::Vec<ChatCardFieldsItem>,
        form_id: ::std::string::String,
        plan_hash: ::std::string::String,
        submit_label: ::std::string::String,
        title: ::std::string::String,
        turn_id: ::std::string::String,
    },
    #[serde(rename = "confirm")]
    Confirm {
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        auto_confirm: ::std::option::Option<bool>,
        cancel_label: ::std::string::String,
        confirm_label: ::std::string::String,
        delegation_level: ChatCardDelegationLevel,
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        edit_form: ::std::option::Option<ChatCardEditForm>,
        effects: ChatCardEffects,
        plan_hash: ::std::string::String,
        rows: ::std::vec::Vec<ChatCardRowsItem>,
        title: ::std::string::String,
        turn_id: ::std::string::String,
    },
    #[serde(rename = "run_status")]
    RunStatus {
        artifacts: ::std::vec::Vec<::std::string::String>,
        #[serde(deserialize_with = "::std::option::Option::deserialize")]
        degraded_reason: ::std::option::Option<::std::string::String>,
        phase: ChatCardPhase,
        run_id: ::std::string::String,
        status_text: ::std::string::String,
        #[serde(deserialize_with = "::std::option::Option::deserialize")]
        step_id: ::std::option::Option<::std::string::String>,
        step_index: u64,
        steps_total: u64,
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        wait_for: ::std::option::Option<::std::string::String>,
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        wait_kind: ::std::option::Option<ChatCardWaitKind>,
        workflow_id: ::std::string::String,
    },
    #[serde(rename = "approval")]
    Approval {
        approval_id: ::std::string::String,
        approver_display: ::std::string::String,
        approver_role: ::std::string::String,
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        blocked_reason: ::std::option::Option<::std::string::String>,
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        can_decide: ::std::option::Option<bool>,
        #[serde(deserialize_with = "::std::option::Option::deserialize")]
        comment: ::std::option::Option<::std::string::String>,
        #[serde(deserialize_with = "::std::option::Option::deserialize")]
        decided_at: ::std::option::Option<::std::string::String>,
        #[serde(deserialize_with = "::std::option::Option::deserialize")]
        decided_by: ::std::option::Option<::std::string::String>,
        manager_source: ChatCardManagerSource,
        requested_at: ::std::string::String,
        run_id: ::std::string::String,
        state: ChatCardState,
    },
    #[serde(rename = "held")]
    Held {
        reason: ChatCardReason,
        text: ::std::string::String,
    },
    #[serde(rename = "run_result")]
    RunResult {
        artifacts: ::std::vec::Vec<ChatCardArtifactsItem>,
        #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
        diff: ::std::vec::Vec<ChatCardDiffItem>,
        #[doc = "Non-null ONLY when narrative_status is 'verified' (held/none text is never shipped; enforced server-side by validate_card)."]
        #[serde(deserialize_with = "::std::option::Option::deserialize")]
        narrative: ::std::option::Option<::std::string::String>,
        narrative_status: ChatCardNarrativeStatus,
        numbers: ChatCardNumbers,
        #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
        results: ::std::vec::Vec<RunResultTable>,
        run_id: ::std::string::String,
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        summary: ::std::option::Option<ChatCardSummary>,
    },
    #[serde(rename = "work_plan")]
    WorkPlan {
        file: ChatCardFile,
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        plan_hash: ::std::option::Option<::std::string::String>,
        plan_id: ::std::string::String,
        readiness: ChatCardReadiness,
        steps: ::std::vec::Vec<ChatCardStepsItem>,
    },
    #[serde(rename = "sheet_preview")]
    SheetPreview {
        attachment_id: ::std::string::String,
        columns: ::std::vec::Vec<ChatCardColumnsItem>,
        filename: ::std::string::String,
        #[serde(deserialize_with = "::std::option::Option::deserialize")]
        link_column: ::std::option::Option<::std::string::String>,
        row_count: u64,
        sample_rows: ::std::vec::Vec<::std::vec::Vec<::std::string::String>>,
        #[serde(deserialize_with = "::std::option::Option::deserialize")]
        sheet: ::std::option::Option<::std::string::String>,
        sheets: ::std::vec::Vec<::std::string::String>,
    },
    #[serde(rename = "permission_request")]
    PermissionRequest {
        level: ChatCardLevel,
        origin: ChatCardOrigin,
        reason: ::std::string::String,
        request_id: ::std::string::String,
        scope: ChatCardScope,
    },
    #[serde(rename = "error_recovery")]
    ErrorRecovery {
        actions: ::std::vec::Vec<ChatCardActionsItem>,
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        failed_rows: ::std::option::Option<u64>,
        reason_text: ::std::string::String,
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        run_id: ::std::option::Option<::std::string::String>,
        title: ::std::string::String,
    },
}
#[doc = "`ChatCardActionsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardActionsItem {
    pub id: ::std::string::String,
    pub kind: ChatCardActionsItemKind,
    pub label: ::std::string::String,
}
#[doc = "`ChatCardActionsItemKind`"]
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
pub enum ChatCardActionsItemKind {
    #[serde(rename = "retry_failed")]
    RetryFailed,
    #[serde(rename = "open_login")]
    OpenLogin,
    #[serde(rename = "reteach")]
    Reteach,
    #[serde(rename = "dismiss")]
    Dismiss,
}
impl ::std::fmt::Display for ChatCardActionsItemKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::RetryFailed => f.write_str("retry_failed"),
            Self::OpenLogin => f.write_str("open_login"),
            Self::Reteach => f.write_str("reteach"),
            Self::Dismiss => f.write_str("dismiss"),
        }
    }
}
impl ::std::str::FromStr for ChatCardActionsItemKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "retry_failed" => Ok(Self::RetryFailed),
            "open_login" => Ok(Self::OpenLogin),
            "reteach" => Ok(Self::Reteach),
            "dismiss" => Ok(Self::Dismiss),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardActionsItemKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardActionsItemKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardAdvancedItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardAdvancedItem {
    pub label: ::std::string::String,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max: ::std::option::Option<f64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max_length: ::std::option::Option<i64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub min: ::std::option::Option<f64>,
    pub name: ::std::string::String,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub note: ::std::option::Option<::std::string::String>,
    pub required: bool,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sample: ::std::option::Option<ChatCardAdvancedItemSample>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub source: ::std::option::Option<ChatCardAdvancedItemSource>,
    #[serde(rename = "type")]
    pub type_: ChatCardAdvancedItemType,
    pub value: ChatCardAdvancedItemValue,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub value_hints: ::std::vec::Vec<::std::option::Option<::std::string::String>>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub values: ::std::vec::Vec<::std::string::String>,
}
#[doc = "`ChatCardAdvancedItemSample`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardAdvancedItemSample {
    pub filename: ::std::string::String,
    pub input_name: ::std::string::String,
    pub version: ::std::num::NonZeroU64,
    pub workflow_id: ::std::string::String,
}
#[doc = "`ChatCardAdvancedItemSource`"]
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
pub enum ChatCardAdvancedItemSource {
    #[serde(rename = "derived")]
    Derived,
    #[serde(rename = "user")]
    User,
    #[serde(rename = "default")]
    Default,
}
impl ::std::fmt::Display for ChatCardAdvancedItemSource {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Derived => f.write_str("derived"),
            Self::User => f.write_str("user"),
            Self::Default => f.write_str("default"),
        }
    }
}
impl ::std::str::FromStr for ChatCardAdvancedItemSource {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "derived" => Ok(Self::Derived),
            "user" => Ok(Self::User),
            "default" => Ok(Self::Default),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardAdvancedItemSource {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardAdvancedItemSource {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardAdvancedItemType`"]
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
pub enum ChatCardAdvancedItemType {
    #[serde(rename = "text")]
    Text,
    #[serde(rename = "number")]
    Number,
    #[serde(rename = "integer")]
    Integer,
    #[serde(rename = "date")]
    Date,
    #[serde(rename = "datetime")]
    Datetime,
    #[serde(rename = "enum")]
    Enum,
    #[serde(rename = "boolean")]
    Boolean,
    #[serde(rename = "file")]
    File,
}
impl ::std::fmt::Display for ChatCardAdvancedItemType {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Text => f.write_str("text"),
            Self::Number => f.write_str("number"),
            Self::Integer => f.write_str("integer"),
            Self::Date => f.write_str("date"),
            Self::Datetime => f.write_str("datetime"),
            Self::Enum => f.write_str("enum"),
            Self::Boolean => f.write_str("boolean"),
            Self::File => f.write_str("file"),
        }
    }
}
impl ::std::str::FromStr for ChatCardAdvancedItemType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "text" => Ok(Self::Text),
            "number" => Ok(Self::Number),
            "integer" => Ok(Self::Integer),
            "date" => Ok(Self::Date),
            "datetime" => Ok(Self::Datetime),
            "enum" => Ok(Self::Enum),
            "boolean" => Ok(Self::Boolean),
            "file" => Ok(Self::File),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardAdvancedItemType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardAdvancedItemType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardAdvancedItemValue`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum ChatCardAdvancedItemValue {
    Null,
    Boolean(bool),
    Number(f64),
    String(::std::string::String),
}
impl ::std::convert::From<bool> for ChatCardAdvancedItemValue {
    fn from(value: bool) -> Self {
        Self::Boolean(value)
    }
}
impl ::std::convert::From<f64> for ChatCardAdvancedItemValue {
    fn from(value: f64) -> Self {
        Self::Number(value)
    }
}
#[doc = "`ChatCardArtifactsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardArtifactsItem {
    pub artifact_id: ::std::num::NonZeroU64,
    pub name: ::std::string::String,
}
#[doc = "`ChatCardColumnsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardColumnsItem {
    pub filled: u64,
    pub kind: ChatCardColumnsItemKind,
    pub name: ::std::string::String,
}
#[doc = "`ChatCardColumnsItemKind`"]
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
pub enum ChatCardColumnsItemKind {
    #[serde(rename = "url")]
    Url,
    #[serde(rename = "number")]
    Number,
    #[serde(rename = "date")]
    Date,
    #[serde(rename = "text")]
    Text,
    #[serde(rename = "empty")]
    Empty,
}
impl ::std::fmt::Display for ChatCardColumnsItemKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Url => f.write_str("url"),
            Self::Number => f.write_str("number"),
            Self::Date => f.write_str("date"),
            Self::Text => f.write_str("text"),
            Self::Empty => f.write_str("empty"),
        }
    }
}
impl ::std::str::FromStr for ChatCardColumnsItemKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "url" => Ok(Self::Url),
            "number" => Ok(Self::Number),
            "date" => Ok(Self::Date),
            "text" => Ok(Self::Text),
            "empty" => Ok(Self::Empty),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardColumnsItemKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardColumnsItemKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardDelegationLevel`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ChatCardDelegationLevel(::std::string::String);
impl ::std::ops::Deref for ChatCardDelegationLevel {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ChatCardDelegationLevel> for ::std::string::String {
    fn from(value: ChatCardDelegationLevel) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ChatCardDelegationLevel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^L[0-5]$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^L[0-5]$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardDelegationLevel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardDelegationLevel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ChatCardDelegationLevel {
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
#[doc = "`ChatCardDiffItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardDiffItem {
    pub approx: bool,
    pub field: ::std::string::String,
    pub label: ::std::string::String,
    pub new: ChatCardDiffItemNew,
    pub note: ::std::string::String,
    pub old: ChatCardDiffItemOld,
    pub row_key: ::std::string::String,
}
#[doc = "`ChatCardDiffItemNew`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum ChatCardDiffItemNew {
    Null,
    Number(f64),
    String(::std::string::String),
}
impl ::std::convert::From<f64> for ChatCardDiffItemNew {
    fn from(value: f64) -> Self {
        Self::Number(value)
    }
}
#[doc = "`ChatCardDiffItemOld`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum ChatCardDiffItemOld {
    Null,
    Number(f64),
    String(::std::string::String),
}
impl ::std::convert::From<f64> for ChatCardDiffItemOld {
    fn from(value: f64) -> Self {
        Self::Number(value)
    }
}
#[doc = "`ChatCardEditForm`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardEditForm {
    pub advanced: ::std::vec::Vec<ChatCardEditFormAdvancedItem>,
    pub card: ChatCardEditFormCard,
    pub fields: ::std::vec::Vec<ChatCardEditFormFieldsItem>,
    pub form_id: ::std::string::String,
    pub plan_hash: ::std::string::String,
    pub submit_label: ::std::string::String,
    pub title: ::std::string::String,
    pub turn_id: ::std::string::String,
}
#[doc = "`ChatCardEditFormAdvancedItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardEditFormAdvancedItem {
    pub label: ::std::string::String,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max: ::std::option::Option<f64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max_length: ::std::option::Option<i64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub min: ::std::option::Option<f64>,
    pub name: ::std::string::String,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub note: ::std::option::Option<::std::string::String>,
    pub required: bool,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sample: ::std::option::Option<ChatCardEditFormAdvancedItemSample>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub source: ::std::option::Option<ChatCardEditFormAdvancedItemSource>,
    #[serde(rename = "type")]
    pub type_: ChatCardEditFormAdvancedItemType,
    pub value: ChatCardEditFormAdvancedItemValue,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub value_hints: ::std::vec::Vec<::std::option::Option<::std::string::String>>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub values: ::std::vec::Vec<::std::string::String>,
}
#[doc = "`ChatCardEditFormAdvancedItemSample`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardEditFormAdvancedItemSample {
    pub filename: ::std::string::String,
    pub input_name: ::std::string::String,
    pub version: ::std::num::NonZeroU64,
    pub workflow_id: ::std::string::String,
}
#[doc = "`ChatCardEditFormAdvancedItemSource`"]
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
pub enum ChatCardEditFormAdvancedItemSource {
    #[serde(rename = "derived")]
    Derived,
    #[serde(rename = "user")]
    User,
    #[serde(rename = "default")]
    Default,
}
impl ::std::fmt::Display for ChatCardEditFormAdvancedItemSource {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Derived => f.write_str("derived"),
            Self::User => f.write_str("user"),
            Self::Default => f.write_str("default"),
        }
    }
}
impl ::std::str::FromStr for ChatCardEditFormAdvancedItemSource {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "derived" => Ok(Self::Derived),
            "user" => Ok(Self::User),
            "default" => Ok(Self::Default),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardEditFormAdvancedItemSource {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardEditFormAdvancedItemSource {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardEditFormAdvancedItemType`"]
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
pub enum ChatCardEditFormAdvancedItemType {
    #[serde(rename = "text")]
    Text,
    #[serde(rename = "number")]
    Number,
    #[serde(rename = "integer")]
    Integer,
    #[serde(rename = "date")]
    Date,
    #[serde(rename = "datetime")]
    Datetime,
    #[serde(rename = "enum")]
    Enum,
    #[serde(rename = "boolean")]
    Boolean,
    #[serde(rename = "file")]
    File,
}
impl ::std::fmt::Display for ChatCardEditFormAdvancedItemType {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Text => f.write_str("text"),
            Self::Number => f.write_str("number"),
            Self::Integer => f.write_str("integer"),
            Self::Date => f.write_str("date"),
            Self::Datetime => f.write_str("datetime"),
            Self::Enum => f.write_str("enum"),
            Self::Boolean => f.write_str("boolean"),
            Self::File => f.write_str("file"),
        }
    }
}
impl ::std::str::FromStr for ChatCardEditFormAdvancedItemType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "text" => Ok(Self::Text),
            "number" => Ok(Self::Number),
            "integer" => Ok(Self::Integer),
            "date" => Ok(Self::Date),
            "datetime" => Ok(Self::Datetime),
            "enum" => Ok(Self::Enum),
            "boolean" => Ok(Self::Boolean),
            "file" => Ok(Self::File),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardEditFormAdvancedItemType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardEditFormAdvancedItemType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardEditFormAdvancedItemValue`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum ChatCardEditFormAdvancedItemValue {
    Null,
    Boolean(bool),
    Number(f64),
    String(::std::string::String),
}
impl ::std::convert::From<bool> for ChatCardEditFormAdvancedItemValue {
    fn from(value: bool) -> Self {
        Self::Boolean(value)
    }
}
impl ::std::convert::From<f64> for ChatCardEditFormAdvancedItemValue {
    fn from(value: f64) -> Self {
        Self::Number(value)
    }
}
#[doc = "`ChatCardEditFormCard`"]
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
pub enum ChatCardEditFormCard {
    #[serde(rename = "form")]
    Form,
}
impl ::std::fmt::Display for ChatCardEditFormCard {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Form => f.write_str("form"),
        }
    }
}
impl ::std::str::FromStr for ChatCardEditFormCard {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "form" => Ok(Self::Form),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardEditFormCard {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardEditFormCard {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardEditFormFieldsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardEditFormFieldsItem {
    pub label: ::std::string::String,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max: ::std::option::Option<f64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max_length: ::std::option::Option<i64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub min: ::std::option::Option<f64>,
    pub name: ::std::string::String,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub note: ::std::option::Option<::std::string::String>,
    pub required: bool,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sample: ::std::option::Option<ChatCardEditFormFieldsItemSample>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub source: ::std::option::Option<ChatCardEditFormFieldsItemSource>,
    #[serde(rename = "type")]
    pub type_: ChatCardEditFormFieldsItemType,
    pub value: ChatCardEditFormFieldsItemValue,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub value_hints: ::std::vec::Vec<::std::option::Option<::std::string::String>>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub values: ::std::vec::Vec<::std::string::String>,
}
#[doc = "`ChatCardEditFormFieldsItemSample`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardEditFormFieldsItemSample {
    pub filename: ::std::string::String,
    pub input_name: ::std::string::String,
    pub version: ::std::num::NonZeroU64,
    pub workflow_id: ::std::string::String,
}
#[doc = "`ChatCardEditFormFieldsItemSource`"]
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
pub enum ChatCardEditFormFieldsItemSource {
    #[serde(rename = "derived")]
    Derived,
    #[serde(rename = "user")]
    User,
    #[serde(rename = "default")]
    Default,
}
impl ::std::fmt::Display for ChatCardEditFormFieldsItemSource {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Derived => f.write_str("derived"),
            Self::User => f.write_str("user"),
            Self::Default => f.write_str("default"),
        }
    }
}
impl ::std::str::FromStr for ChatCardEditFormFieldsItemSource {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "derived" => Ok(Self::Derived),
            "user" => Ok(Self::User),
            "default" => Ok(Self::Default),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardEditFormFieldsItemSource {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardEditFormFieldsItemSource {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardEditFormFieldsItemType`"]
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
pub enum ChatCardEditFormFieldsItemType {
    #[serde(rename = "text")]
    Text,
    #[serde(rename = "number")]
    Number,
    #[serde(rename = "integer")]
    Integer,
    #[serde(rename = "date")]
    Date,
    #[serde(rename = "datetime")]
    Datetime,
    #[serde(rename = "enum")]
    Enum,
    #[serde(rename = "boolean")]
    Boolean,
    #[serde(rename = "file")]
    File,
}
impl ::std::fmt::Display for ChatCardEditFormFieldsItemType {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Text => f.write_str("text"),
            Self::Number => f.write_str("number"),
            Self::Integer => f.write_str("integer"),
            Self::Date => f.write_str("date"),
            Self::Datetime => f.write_str("datetime"),
            Self::Enum => f.write_str("enum"),
            Self::Boolean => f.write_str("boolean"),
            Self::File => f.write_str("file"),
        }
    }
}
impl ::std::str::FromStr for ChatCardEditFormFieldsItemType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "text" => Ok(Self::Text),
            "number" => Ok(Self::Number),
            "integer" => Ok(Self::Integer),
            "date" => Ok(Self::Date),
            "datetime" => Ok(Self::Datetime),
            "enum" => Ok(Self::Enum),
            "boolean" => Ok(Self::Boolean),
            "file" => Ok(Self::File),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardEditFormFieldsItemType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardEditFormFieldsItemType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardEditFormFieldsItemValue`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum ChatCardEditFormFieldsItemValue {
    Null,
    Boolean(bool),
    Number(f64),
    String(::std::string::String),
}
impl ::std::convert::From<bool> for ChatCardEditFormFieldsItemValue {
    fn from(value: bool) -> Self {
        Self::Boolean(value)
    }
}
impl ::std::convert::From<f64> for ChatCardEditFormFieldsItemValue {
    fn from(value: f64) -> Self {
        Self::Number(value)
    }
}
#[doc = "`ChatCardEffects`"]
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
pub enum ChatCardEffects {
    #[serde(rename = "read")]
    Read,
    #[serde(rename = "write")]
    Write,
    #[serde(rename = "irreversible_external")]
    IrreversibleExternal,
}
impl ::std::fmt::Display for ChatCardEffects {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Read => f.write_str("read"),
            Self::Write => f.write_str("write"),
            Self::IrreversibleExternal => f.write_str("irreversible_external"),
        }
    }
}
impl ::std::str::FromStr for ChatCardEffects {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "read" => Ok(Self::Read),
            "write" => Ok(Self::Write),
            "irreversible_external" => Ok(Self::IrreversibleExternal),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardEffects {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardEffects {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardFieldsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardFieldsItem {
    pub label: ::std::string::String,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max: ::std::option::Option<f64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max_length: ::std::option::Option<i64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub min: ::std::option::Option<f64>,
    pub name: ::std::string::String,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub note: ::std::option::Option<::std::string::String>,
    pub required: bool,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sample: ::std::option::Option<ChatCardFieldsItemSample>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub source: ::std::option::Option<ChatCardFieldsItemSource>,
    #[serde(rename = "type")]
    pub type_: ChatCardFieldsItemType,
    pub value: ChatCardFieldsItemValue,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub value_hints: ::std::vec::Vec<::std::option::Option<::std::string::String>>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub values: ::std::vec::Vec<::std::string::String>,
}
#[doc = "`ChatCardFieldsItemSample`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardFieldsItemSample {
    pub filename: ::std::string::String,
    pub input_name: ::std::string::String,
    pub version: ::std::num::NonZeroU64,
    pub workflow_id: ::std::string::String,
}
#[doc = "`ChatCardFieldsItemSource`"]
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
pub enum ChatCardFieldsItemSource {
    #[serde(rename = "derived")]
    Derived,
    #[serde(rename = "user")]
    User,
    #[serde(rename = "default")]
    Default,
}
impl ::std::fmt::Display for ChatCardFieldsItemSource {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Derived => f.write_str("derived"),
            Self::User => f.write_str("user"),
            Self::Default => f.write_str("default"),
        }
    }
}
impl ::std::str::FromStr for ChatCardFieldsItemSource {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "derived" => Ok(Self::Derived),
            "user" => Ok(Self::User),
            "default" => Ok(Self::Default),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardFieldsItemSource {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardFieldsItemSource {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardFieldsItemType`"]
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
pub enum ChatCardFieldsItemType {
    #[serde(rename = "text")]
    Text,
    #[serde(rename = "number")]
    Number,
    #[serde(rename = "integer")]
    Integer,
    #[serde(rename = "date")]
    Date,
    #[serde(rename = "datetime")]
    Datetime,
    #[serde(rename = "enum")]
    Enum,
    #[serde(rename = "boolean")]
    Boolean,
    #[serde(rename = "file")]
    File,
}
impl ::std::fmt::Display for ChatCardFieldsItemType {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Text => f.write_str("text"),
            Self::Number => f.write_str("number"),
            Self::Integer => f.write_str("integer"),
            Self::Date => f.write_str("date"),
            Self::Datetime => f.write_str("datetime"),
            Self::Enum => f.write_str("enum"),
            Self::Boolean => f.write_str("boolean"),
            Self::File => f.write_str("file"),
        }
    }
}
impl ::std::str::FromStr for ChatCardFieldsItemType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "text" => Ok(Self::Text),
            "number" => Ok(Self::Number),
            "integer" => Ok(Self::Integer),
            "date" => Ok(Self::Date),
            "datetime" => Ok(Self::Datetime),
            "enum" => Ok(Self::Enum),
            "boolean" => Ok(Self::Boolean),
            "file" => Ok(Self::File),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardFieldsItemType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardFieldsItemType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardFieldsItemValue`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum ChatCardFieldsItemValue {
    Null,
    Boolean(bool),
    Number(f64),
    String(::std::string::String),
}
impl ::std::convert::From<bool> for ChatCardFieldsItemValue {
    fn from(value: bool) -> Self {
        Self::Boolean(value)
    }
}
impl ::std::convert::From<f64> for ChatCardFieldsItemValue {
    fn from(value: f64) -> Self {
        Self::Number(value)
    }
}
#[doc = "`ChatCardFile`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardFile {
    pub attachment_id: ::std::string::String,
    pub filename: ::std::string::String,
    pub hosts: ::std::vec::Vec<ChatCardFileHostsItem>,
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub link_column: ::std::option::Option<::std::string::String>,
    pub rows: u64,
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub sheet: ::std::option::Option<::std::string::String>,
}
#[doc = "`ChatCardFileHostsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardFileHostsItem {
    pub count: u64,
    pub host: ::std::string::String,
}
#[doc = "`ChatCardLevel`"]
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
pub enum ChatCardLevel {
    Q1,
    Q2,
}
impl ::std::fmt::Display for ChatCardLevel {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Q1 => f.write_str("Q1"),
            Self::Q2 => f.write_str("Q2"),
        }
    }
}
impl ::std::str::FromStr for ChatCardLevel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "Q1" => Ok(Self::Q1),
            "Q2" => Ok(Self::Q2),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardLevel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardLevel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardManagerSource`"]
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
pub enum ChatCardManagerSource {
    #[serde(rename = "keycloak")]
    Keycloak,
    #[serde(rename = "hrm")]
    Hrm,
    #[serde(rename = "user_override")]
    UserOverride,
}
impl ::std::fmt::Display for ChatCardManagerSource {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Keycloak => f.write_str("keycloak"),
            Self::Hrm => f.write_str("hrm"),
            Self::UserOverride => f.write_str("user_override"),
        }
    }
}
impl ::std::str::FromStr for ChatCardManagerSource {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "keycloak" => Ok(Self::Keycloak),
            "hrm" => Ok(Self::Hrm),
            "user_override" => Ok(Self::UserOverride),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardManagerSource {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardManagerSource {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardNarrativeStatus`"]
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
pub enum ChatCardNarrativeStatus {
    #[serde(rename = "verified")]
    Verified,
    #[serde(rename = "held")]
    Held,
    #[serde(rename = "none")]
    None,
}
impl ::std::fmt::Display for ChatCardNarrativeStatus {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Verified => f.write_str("verified"),
            Self::Held => f.write_str("held"),
            Self::None => f.write_str("none"),
        }
    }
}
impl ::std::str::FromStr for ChatCardNarrativeStatus {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "verified" => Ok(Self::Verified),
            "held" => Ok(Self::Held),
            "none" => Ok(Self::None),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardNarrativeStatus {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardNarrativeStatus {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardNumbers`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardNumbers {
    pub counts: ::std::collections::HashMap<::std::string::String, u64>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub rules: ::std::vec::Vec<ChatCardNumbersRulesItem>,
}
#[doc = "`ChatCardNumbersRulesItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardNumbersRulesItem {
    pub label: ::std::string::String,
    pub rows_after: u64,
    pub rows_before: u64,
    pub rule_id: ::std::string::String,
}
#[doc = "`ChatCardOptionsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardOptionsItem {
    pub label: ::std::string::String,
    pub p: f64,
    pub title: ::std::string::String,
}
#[doc = "`ChatCardOptionsItemKind`"]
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
pub enum ChatCardOptionsItemKind {
    #[serde(rename = "chip")]
    Chip,
    #[serde(rename = "link")]
    Link,
}
impl ::std::fmt::Display for ChatCardOptionsItemKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Chip => f.write_str("chip"),
            Self::Link => f.write_str("link"),
        }
    }
}
impl ::std::str::FromStr for ChatCardOptionsItemKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "chip" => Ok(Self::Chip),
            "link" => Ok(Self::Link),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardOptionsItemKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardOptionsItemKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardOrigin`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ChatCardOrigin(::std::string::String);
impl ::std::ops::Deref for ChatCardOrigin {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ChatCardOrigin> for ::std::string::String {
    fn from(value: ChatCardOrigin) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ChatCardOrigin {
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
impl ::std::convert::TryFrom<&str> for ChatCardOrigin {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardOrigin {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ChatCardOrigin {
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
#[doc = "`ChatCardPhase`"]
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
pub enum ChatCardPhase {
    #[serde(rename = "pending")]
    Pending,
    #[serde(rename = "running")]
    Running,
    #[serde(rename = "awaiting_approval")]
    AwaitingApproval,
    #[serde(rename = "awaiting_login")]
    AwaitingLogin,
    #[serde(rename = "degraded")]
    Degraded,
    #[serde(rename = "succeeded")]
    Succeeded,
    #[serde(rename = "partially_failed")]
    PartiallyFailed,
    #[serde(rename = "failed")]
    Failed,
    #[serde(rename = "cancelled")]
    Cancelled,
}
impl ::std::fmt::Display for ChatCardPhase {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Pending => f.write_str("pending"),
            Self::Running => f.write_str("running"),
            Self::AwaitingApproval => f.write_str("awaiting_approval"),
            Self::AwaitingLogin => f.write_str("awaiting_login"),
            Self::Degraded => f.write_str("degraded"),
            Self::Succeeded => f.write_str("succeeded"),
            Self::PartiallyFailed => f.write_str("partially_failed"),
            Self::Failed => f.write_str("failed"),
            Self::Cancelled => f.write_str("cancelled"),
        }
    }
}
impl ::std::str::FromStr for ChatCardPhase {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "pending" => Ok(Self::Pending),
            "running" => Ok(Self::Running),
            "awaiting_approval" => Ok(Self::AwaitingApproval),
            "awaiting_login" => Ok(Self::AwaitingLogin),
            "degraded" => Ok(Self::Degraded),
            "succeeded" => Ok(Self::Succeeded),
            "partially_failed" => Ok(Self::PartiallyFailed),
            "failed" => Ok(Self::Failed),
            "cancelled" => Ok(Self::Cancelled),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardPhase {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardPhase {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardReadiness`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardReadiness {
    pub missing: ::std::vec::Vec<ChatCardReadinessMissingItem>,
    pub ok: bool,
}
#[doc = "`ChatCardReadinessMissingItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardReadinessMissingItem {
    pub step_key: ::std::string::String,
    pub text: ::std::string::String,
}
#[doc = "`ChatCardReason`"]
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
pub enum ChatCardReason {
    #[serde(rename = "ambiguous")]
    Ambiguous,
    #[serde(rename = "low_confidence")]
    LowConfidence,
    #[serde(rename = "missing_params")]
    MissingParams,
    #[serde(rename = "tier_unavailable")]
    TierUnavailable,
}
impl ::std::fmt::Display for ChatCardReason {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Ambiguous => f.write_str("ambiguous"),
            Self::LowConfidence => f.write_str("low_confidence"),
            Self::MissingParams => f.write_str("missing_params"),
            Self::TierUnavailable => f.write_str("tier_unavailable"),
        }
    }
}
impl ::std::str::FromStr for ChatCardReason {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "ambiguous" => Ok(Self::Ambiguous),
            "low_confidence" => Ok(Self::LowConfidence),
            "missing_params" => Ok(Self::MissingParams),
            "tier_unavailable" => Ok(Self::TierUnavailable),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardReason {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardReason {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardRowsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardRowsItem {
    pub label: ::std::string::String,
    pub value: ::std::string::String,
}
#[doc = "`ChatCardScope`"]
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
pub enum ChatCardScope {
    #[serde(rename = "read")]
    Read,
    #[serde(rename = "write")]
    Write,
}
impl ::std::fmt::Display for ChatCardScope {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Read => f.write_str("read"),
            Self::Write => f.write_str("write"),
        }
    }
}
impl ::std::str::FromStr for ChatCardScope {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "read" => Ok(Self::Read),
            "write" => Ok(Self::Write),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardScope {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardScope {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardState`"]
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
pub enum ChatCardState {
    #[serde(rename = "pending")]
    Pending,
    #[serde(rename = "approved")]
    Approved,
    #[serde(rename = "rejected")]
    Rejected,
}
impl ::std::fmt::Display for ChatCardState {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Pending => f.write_str("pending"),
            Self::Approved => f.write_str("approved"),
            Self::Rejected => f.write_str("rejected"),
        }
    }
}
impl ::std::str::FromStr for ChatCardState {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "pending" => Ok(Self::Pending),
            "approved" => Ok(Self::Approved),
            "rejected" => Ok(Self::Rejected),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardState {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardState {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardStepsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardStepsItem {
    pub badge: ChatCardStepsItemBadge,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub origin: ::std::option::Option<::std::string::String>,
    pub permission_level: ChatCardStepsItemPermissionLevel,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub reader: ::std::option::Option<::std::string::String>,
    pub step_key: ::std::string::String,
    pub text: ::std::string::String,
}
#[doc = "`ChatCardStepsItemBadge`"]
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
pub enum ChatCardStepsItemBadge {
    #[serde(rename = "self")]
    Self_,
    #[serde(rename = "teach")]
    Teach,
    #[serde(rename = "permission")]
    Permission,
}
impl ::std::fmt::Display for ChatCardStepsItemBadge {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Self_ => f.write_str("self"),
            Self::Teach => f.write_str("teach"),
            Self::Permission => f.write_str("permission"),
        }
    }
}
impl ::std::str::FromStr for ChatCardStepsItemBadge {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "self" => Ok(Self::Self_),
            "teach" => Ok(Self::Teach),
            "permission" => Ok(Self::Permission),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardStepsItemBadge {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardStepsItemBadge {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardStepsItemPermissionLevel`"]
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
pub enum ChatCardStepsItemPermissionLevel {
    Q0,
    Q1,
    Q2,
    Q3,
}
impl ::std::fmt::Display for ChatCardStepsItemPermissionLevel {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Q0 => f.write_str("Q0"),
            Self::Q1 => f.write_str("Q1"),
            Self::Q2 => f.write_str("Q2"),
            Self::Q3 => f.write_str("Q3"),
        }
    }
}
impl ::std::str::FromStr for ChatCardStepsItemPermissionLevel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "Q0" => Ok(Self::Q0),
            "Q1" => Ok(Self::Q1),
            "Q2" => Ok(Self::Q2),
            "Q3" => Ok(Self::Q3),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardStepsItemPermissionLevel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardStepsItemPermissionLevel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ChatCardSummary`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ChatCardSummary {
    pub failed: u64,
    pub ok: u64,
    pub partial: u64,
    pub total: u64,
}
#[doc = "`ChatCardWaitKind`"]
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
pub enum ChatCardWaitKind {
    #[serde(rename = "session")]
    Session,
    #[serde(rename = "connection")]
    Connection,
}
impl ::std::fmt::Display for ChatCardWaitKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Session => f.write_str("session"),
            Self::Connection => f.write_str("connection"),
        }
    }
}
impl ::std::str::FromStr for ChatCardWaitKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "session" => Ok(Self::Session),
            "connection" => Ok(Self::Connection),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ChatCardWaitKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ChatCardWaitKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Every message on the device channel — the outbound WebSocket and its long-poll fallback — between the Edge Gateway (Rust) and the Cowork host (Rust). One schema for all ten frame types (B-P1-03), and the job and policy-pack bodies are referenced from their own files rather than copied, so there is exactly one shape per concept. Unknown members are rejected on purpose: a frame the other side does not understand fails loudly instead of being silently half-applied. The machine always dials out; the server never opens a port into a user's machine."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum EdgeFrame {
    Challenge(EdgeFrameChallenge),
    Auth(EdgeFrameAuth),
    Hello(EdgeFrameHello),
    Job(EdgeFrameJob),
    Ack(EdgeFrameAck),
    Heartbeat(EdgeFrameHeartbeat),
    PolicyPack(EdgeFramePolicyPack),
    ApprovalRequest(EdgeFrameApprovalRequest),
    ApprovalResult(EdgeFrameApprovalResult),
    Revoke(EdgeFrameRevoke),
}
impl ::std::convert::From<EdgeFrameChallenge> for EdgeFrame {
    fn from(value: EdgeFrameChallenge) -> Self {
        Self::Challenge(value)
    }
}
impl ::std::convert::From<EdgeFrameAuth> for EdgeFrame {
    fn from(value: EdgeFrameAuth) -> Self {
        Self::Auth(value)
    }
}
impl ::std::convert::From<EdgeFrameHello> for EdgeFrame {
    fn from(value: EdgeFrameHello) -> Self {
        Self::Hello(value)
    }
}
impl ::std::convert::From<EdgeFrameJob> for EdgeFrame {
    fn from(value: EdgeFrameJob) -> Self {
        Self::Job(value)
    }
}
impl ::std::convert::From<EdgeFrameAck> for EdgeFrame {
    fn from(value: EdgeFrameAck) -> Self {
        Self::Ack(value)
    }
}
impl ::std::convert::From<EdgeFrameHeartbeat> for EdgeFrame {
    fn from(value: EdgeFrameHeartbeat) -> Self {
        Self::Heartbeat(value)
    }
}
impl ::std::convert::From<EdgeFramePolicyPack> for EdgeFrame {
    fn from(value: EdgeFramePolicyPack) -> Self {
        Self::PolicyPack(value)
    }
}
impl ::std::convert::From<EdgeFrameApprovalRequest> for EdgeFrame {
    fn from(value: EdgeFrameApprovalRequest) -> Self {
        Self::ApprovalRequest(value)
    }
}
impl ::std::convert::From<EdgeFrameApprovalResult> for EdgeFrame {
    fn from(value: EdgeFrameApprovalResult) -> Self {
        Self::ApprovalResult(value)
    }
}
impl ::std::convert::From<EdgeFrameRevoke> for EdgeFrame {
    fn from(value: EdgeFrameRevoke) -> Self {
        Self::Revoke(value)
    }
}
#[doc = "Either side confirming it durably took a sequence. Unacknowledged frames stay in the per-device outbox, so pulling the network cable loses nothing. **Durably** is the whole content of this frame, and it is a promise about disk, not about memory: the sender may only ack once the frame survives its own process dying — the machine writes the job and the sequence mark to its job journal and fsyncs them first (`apps/cowork/src-tauri/src/journal.rs`, ordered by `supervisor::take_durably_then_ack`). Acking a frame that is only in RAM hands away the other side's only copy: the server retires the outbox entry, nothing ever reports the job, and the run waits for `timeout_at`. A machine that cannot write the job down does NOT ack it; it reports the job failed instead, so the run ends with a reason. After a restart the machine sends a terminal report for every job its journal still owes one for (`error = \"host_restarted\"`), and the durable sequence mark is what keeps an already-handled frame from being handled twice."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeFrameAck {
    #[doc = "Set when the acknowledgement is about one job's frame."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub job_id: ::std::option::Option<EdgeFrameAckJobId>,
    pub seq: EdgeFrameSeq,
    pub t: EdgeFrameAckT,
    pub v: EdgeFrameVersion,
}
#[doc = "Set when the acknowledgement is about one job's frame."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeFrameAckJobId(::std::string::String);
impl ::std::ops::Deref for EdgeFrameAckJobId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameAckJobId> for ::std::string::String {
    fn from(value: EdgeFrameAckJobId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeFrameAckJobId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^ej_[0-9a-f]{8,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^ej_[0-9a-f]{8,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameAckJobId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameAckJobId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeFrameAckJobId {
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
#[doc = "`EdgeFrameAckT`"]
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
pub enum EdgeFrameAckT {
    #[serde(rename = "ack")]
    Ack,
}
impl ::std::fmt::Display for EdgeFrameAckT {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Ack => f.write_str("ack"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameAckT {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "ack" => Ok(Self::Ack),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameAckT {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameAckT {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Device to server when the local enforcer decides a job needs a person: the server mirrors it as a human task so the same approval is visible in the portal and in the machine's native window. Approving on either surface resolves both. `level` is the job's delegation level and `effect` is what the job would do if approved — together they are why approval is being asked for."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeFrameApprovalRequest {
    #[doc = "Target application for a desktop job."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub app_id: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub decision_hash: ::std::option::Option<EdgeJobSha256Hex>,
    pub effect: EdgeFrameEffect,
    #[doc = "When the request lapses. On expiry the job degrades to a resolvable state; it never proceeds unapproved."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub expires_at: ::std::option::Option<::chrono::DateTime<::chrono::offset::Utc>>,
    pub job_id: EdgeFrameApprovalRequestJobId,
    pub kind: EdgeJobKind,
    pub level: PolicyPackDelegationLevel,
    #[doc = "Web origin for a browser job."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub origin: ::std::option::Option<::std::string::String>,
    #[doc = "Files or folders the job would touch, already checked against the grants."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub paths: ::std::vec::Vec<::std::string::String>,
    pub seq: EdgeFrameSeq,
    #[doc = "Plain-language description of the action shown to the person. Redacted; never raw page content."]
    pub summary: EdgeFrameApprovalRequestSummary,
    pub t: EdgeFrameApprovalRequestT,
    pub v: EdgeFrameVersion,
}
#[doc = "`EdgeFrameApprovalRequestJobId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeFrameApprovalRequestJobId(::std::string::String);
impl ::std::ops::Deref for EdgeFrameApprovalRequestJobId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameApprovalRequestJobId> for ::std::string::String {
    fn from(value: EdgeFrameApprovalRequestJobId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeFrameApprovalRequestJobId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^ej_[0-9a-f]{8,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^ej_[0-9a-f]{8,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameApprovalRequestJobId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameApprovalRequestJobId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeFrameApprovalRequestJobId {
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
#[doc = "Plain-language description of the action shown to the person. Redacted; never raw page content."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeFrameApprovalRequestSummary(::std::string::String);
impl ::std::ops::Deref for EdgeFrameApprovalRequestSummary {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameApprovalRequestSummary> for ::std::string::String {
    fn from(value: EdgeFrameApprovalRequestSummary) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeFrameApprovalRequestSummary {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 1024usize {
            return Err("longer than 1024 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameApprovalRequestSummary {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameApprovalRequestSummary {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeFrameApprovalRequestSummary {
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
#[doc = "`EdgeFrameApprovalRequestT`"]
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
pub enum EdgeFrameApprovalRequestT {
    #[serde(rename = "approval_request")]
    ApprovalRequest,
}
impl ::std::fmt::Display for EdgeFrameApprovalRequestT {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::ApprovalRequest => f.write_str("approval_request"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameApprovalRequestT {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "approval_request" => Ok(Self::ApprovalRequest),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameApprovalRequestT {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameApprovalRequestT {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Server to device: a person decided. The machine continues or cancels — it does not re-evaluate the decision, and it will not accept a result whose arguments differ from the request it raised."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeFrameApprovalResult {
    #[doc = "Spec mcp-enablement R-13. Present only with `decision = approved` for a job whose level is above the pack's `max_level` (a recorded form submit, L3): the server-signed reference that is the ONLY thing letting the host run that job past its ceiling. The host verifies it on its own (pinned key, bindings, expiry) — an approved result without a valid reference is refused (`write_ref_invalid`), never trusted on the strength of `decision`."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub approval_ref: ::std::option::Option<EdgeWriteApprovalRef>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub decided_at: ::std::option::Option<::chrono::DateTime<::chrono::offset::Utc>>,
    #[doc = "Keycloak `sub` of the approver."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub decided_by: ::std::option::Option<::std::string::String>,
    pub decision: EdgeFrameApprovalResultDecision,
    #[doc = "Echo of the hash from the request. A mismatch means the arguments changed after the person approved, so the machine must refuse."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub decision_hash: ::std::option::Option<EdgeJobSha256Hex>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub human_task_id: ::std::option::Option<::std::string::String>,
    pub job_id: EdgeFrameApprovalResultJobId,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub reason: ::std::option::Option<::std::string::String>,
    pub seq: EdgeFrameSeq,
    pub t: EdgeFrameApprovalResultT,
    pub v: EdgeFrameVersion,
}
#[doc = "`EdgeFrameApprovalResultDecision`"]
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
pub enum EdgeFrameApprovalResultDecision {
    #[serde(rename = "approved")]
    Approved,
    #[serde(rename = "rejected")]
    Rejected,
    #[serde(rename = "expired")]
    Expired,
}
impl ::std::fmt::Display for EdgeFrameApprovalResultDecision {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Approved => f.write_str("approved"),
            Self::Rejected => f.write_str("rejected"),
            Self::Expired => f.write_str("expired"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameApprovalResultDecision {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "approved" => Ok(Self::Approved),
            "rejected" => Ok(Self::Rejected),
            "expired" => Ok(Self::Expired),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameApprovalResultDecision {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameApprovalResultDecision {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`EdgeFrameApprovalResultJobId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeFrameApprovalResultJobId(::std::string::String);
impl ::std::ops::Deref for EdgeFrameApprovalResultJobId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameApprovalResultJobId> for ::std::string::String {
    fn from(value: EdgeFrameApprovalResultJobId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeFrameApprovalResultJobId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^ej_[0-9a-f]{8,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^ej_[0-9a-f]{8,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameApprovalResultJobId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameApprovalResultJobId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeFrameApprovalResultJobId {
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
#[doc = "`EdgeFrameApprovalResultT`"]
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
pub enum EdgeFrameApprovalResultT {
    #[serde(rename = "approval_result")]
    ApprovalResult,
}
impl ::std::fmt::Display for EdgeFrameApprovalResultT {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::ApprovalResult => f.write_str("approval_result"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameApprovalResultT {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "approval_result" => Ok(Self::ApprovalResult),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameApprovalResultT {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameApprovalResultT {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Device to server: the Ed25519 signature over the challenge, plus where the device left off in each direction. A bad signature closes the socket with 4001; a device that is not active closes with 4003. `last_seq_in` is the highest sequence the device received, so the server can replay its outbox from there; `last_seq_out` is the highest it sent, so the server can say what to resend."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeFrameAuth {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub last_seq_in: ::std::option::Option<EdgeFrameSeq>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub last_seq_out: ::std::option::Option<EdgeFrameSeq>,
    #[doc = "base64url Ed25519 signature over `nonce || lease_hint`. Possession of the key — not possession of the credential — is what authenticates the machine."]
    pub sig: EdgeFrameAuthSig,
    pub t: EdgeFrameAuthT,
    pub v: EdgeFrameVersion,
}
#[doc = "base64url Ed25519 signature over `nonce || lease_hint`. Possession of the key — not possession of the credential — is what authenticates the machine."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeFrameAuthSig(::std::string::String);
impl ::std::ops::Deref for EdgeFrameAuthSig {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameAuthSig> for ::std::string::String {
    fn from(value: EdgeFrameAuthSig) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeFrameAuthSig {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameAuthSig {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameAuthSig {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeFrameAuthSig {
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
#[doc = "`EdgeFrameAuthT`"]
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
pub enum EdgeFrameAuthT {
    #[serde(rename = "auth")]
    Auth,
}
impl ::std::fmt::Display for EdgeFrameAuthT {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Auth => f.write_str("auth"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameAuthT {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "auth" => Ok(Self::Auth),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameAuthT {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameAuthT {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Server to device, first frame after the credential checks out: prove you hold the private key. Authentication finishes before the connection is accepted, not after."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeFrameChallenge {
    #[doc = "Opaque hint the device signs together with the nonce, binding the proof to this connection attempt."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub lease_hint: ::std::option::Option<::std::string::String>,
    #[doc = "Single-use random value, base64url. Replaying an old nonce is rejected."]
    pub nonce: EdgeFrameChallengeNonce,
    pub t: EdgeFrameChallengeT,
    pub v: EdgeFrameVersion,
}
#[doc = "Single-use random value, base64url. Replaying an old nonce is rejected."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeFrameChallengeNonce(::std::string::String);
impl ::std::ops::Deref for EdgeFrameChallengeNonce {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameChallengeNonce> for ::std::string::String {
    fn from(value: EdgeFrameChallengeNonce) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeFrameChallengeNonce {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 16usize {
            return Err("shorter than 16 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameChallengeNonce {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameChallengeNonce {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeFrameChallengeNonce {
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
#[doc = "`EdgeFrameChallengeT`"]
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
pub enum EdgeFrameChallengeT {
    #[serde(rename = "challenge")]
    Challenge,
}
impl ::std::fmt::Display for EdgeFrameChallengeT {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Challenge => f.write_str("challenge"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameChallengeT {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "challenge" => Ok(Self::Challenge),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameChallengeT {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameChallengeT {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Effect class of a job, used by the enforcer and shown in the approval window. Anything other than `read` is an approval trigger under the default policy."]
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
pub enum EdgeFrameEffect {
    #[serde(rename = "read")]
    Read,
    #[serde(rename = "write")]
    Write,
    #[serde(rename = "delete")]
    Delete,
    #[serde(rename = "send_external")]
    SendExternal,
}
impl ::std::fmt::Display for EdgeFrameEffect {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Read => f.write_str("read"),
            Self::Write => f.write_str("write"),
            Self::Delete => f.write_str("delete"),
            Self::SendExternal => f.write_str("send_external"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameEffect {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "read" => Ok(Self::Read),
            "write" => Ok(Self::Write),
            "delete" => Ok(Self::Delete),
            "send_external" => Ok(Self::SendExternal),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameEffect {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameEffect {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Device to server on a short timer: renews the lease and keeps the connection alive through proxies. Missing heartbeats expire the lease, and the machine reconnects to whichever pod is available. Any further members belong in THIS schema, not in an ad-hoc extension."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeFrameHeartbeat {
    #[doc = "How many jobs the machine currently holds — lets the gateway notice a stuck host without asking."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub jobs_in_flight: ::std::option::Option<u64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sent_at: ::std::option::Option<::chrono::DateTime<::chrono::offset::Utc>>,
    pub t: EdgeFrameHeartbeatT,
    pub v: EdgeFrameVersion,
}
#[doc = "`EdgeFrameHeartbeatT`"]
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
pub enum EdgeFrameHeartbeatT {
    #[serde(rename = "heartbeat")]
    Heartbeat,
}
impl ::std::fmt::Display for EdgeFrameHeartbeatT {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Heartbeat => f.write_str("heartbeat"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameHeartbeatT {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "heartbeat" => Ok(Self::Heartbeat),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameHeartbeatT {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameHeartbeatT {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Server to device, connection accepted: here is your lease, your current policy and the point to resume from."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeFrameHello {
    #[doc = "Identifies this connection's hold on the device. Only the pod holding the lease reads that device's outbox, so a job can never be delivered to a pod that is not attached to the machine."]
    pub lease_id: EdgeFrameHelloLeaseId,
    #[doc = "Current signed pack. Null means the device has no valid policy yet, which denies every job — fail closed, not open."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub policy_pack: ::std::option::Option<PolicyPack>,
    #[doc = "The sequence the device should resend from after a reconnect."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub resume_from: ::std::option::Option<EdgeFrameSeq>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub server_time: ::std::option::Option<::chrono::DateTime<::chrono::offset::Utc>>,
    pub t: EdgeFrameHelloT,
    pub v: EdgeFrameVersion,
}
#[doc = "Identifies this connection's hold on the device. Only the pod holding the lease reads that device's outbox, so a job can never be delivered to a pod that is not attached to the machine."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeFrameHelloLeaseId(::std::string::String);
impl ::std::ops::Deref for EdgeFrameHelloLeaseId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameHelloLeaseId> for ::std::string::String {
    fn from(value: EdgeFrameHelloLeaseId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeFrameHelloLeaseId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameHelloLeaseId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameHelloLeaseId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeFrameHelloLeaseId {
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
#[doc = "`EdgeFrameHelloT`"]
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
pub enum EdgeFrameHelloT {
    #[serde(rename = "hello")]
    Hello,
}
impl ::std::fmt::Display for EdgeFrameHelloT {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Hello => f.write_str("hello"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameHelloT {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "hello" => Ok(Self::Hello),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameHelloT {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameHelloT {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Dispatch and report, same body both ways. Server to device carries a queued job; device to server carries the same job with progress or its terminal state, which is what the gateway turns into the single workflow signal. Using one body in both directions is deliberate: there is no second 'job result' shape that could drift from the job itself."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeFrameJob {
    #[doc = "Artifacts the machine produced, sent with the terminal report: names, hashes, sizes and object keys — never file bytes. Its own schema (evidence-manifest) is added to contracts/schemas/ by the task that implements the Cowork host; it is referenced loosely here so this stage does not invent a shape the host has not been written against yet."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub evidence_manifest:
        ::std::option::Option<::serde_json::Map<::std::string::String, ::serde_json::Value>>,
    pub job: EdgeJob,
    pub seq: EdgeFrameSeq,
    pub t: EdgeFrameJobT,
    pub v: EdgeFrameVersion,
}
#[doc = "`EdgeFrameJobT`"]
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
pub enum EdgeFrameJobT {
    #[serde(rename = "job")]
    Job,
}
impl ::std::fmt::Display for EdgeFrameJobT {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Job => f.write_str("job"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameJobT {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "job" => Ok(Self::Job),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameJobT {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameJobT {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Server to device: policy changed, apply this pack now. Pushing it instead of waiting for the next poll is what makes a tightened rule take effect in seconds."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeFramePolicyPack {
    pub policy_pack: PolicyPack,
    pub seq: EdgeFrameSeq,
    pub t: EdgeFramePolicyPackT,
    pub v: EdgeFrameVersion,
}
#[doc = "`EdgeFramePolicyPackT`"]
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
pub enum EdgeFramePolicyPackT {
    #[serde(rename = "policy_pack")]
    PolicyPack,
}
impl ::std::fmt::Display for EdgeFramePolicyPackT {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::PolicyPack => f.write_str("policy_pack"),
        }
    }
}
impl ::std::str::FromStr for EdgeFramePolicyPackT {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "policy_pack" => Ok(Self::PolicyPack),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFramePolicyPackT {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFramePolicyPackT {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Server to device: this credential is dead. The socket closes, running jobs degrade, and the host wipes the sealed secrets it held. Revocation also drops the identity-provider session, otherwise a lost laptop keeps calling the API as its user."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeFrameRevoke {
    pub device_id: EdgeFrameRevokeDeviceId,
    #[doc = "Key id of the revoked device credential."]
    pub kid: EdgeFrameRevokeKid,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub reason: ::std::option::Option<::std::string::String>,
    pub t: EdgeFrameRevokeT,
    pub v: EdgeFrameVersion,
}
#[doc = "`EdgeFrameRevokeDeviceId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeFrameRevokeDeviceId(::std::string::String);
impl ::std::ops::Deref for EdgeFrameRevokeDeviceId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameRevokeDeviceId> for ::std::string::String {
    fn from(value: EdgeFrameRevokeDeviceId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeFrameRevokeDeviceId {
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
impl ::std::convert::TryFrom<&str> for EdgeFrameRevokeDeviceId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameRevokeDeviceId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeFrameRevokeDeviceId {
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
#[doc = "Key id of the revoked device credential."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeFrameRevokeKid(::std::string::String);
impl ::std::ops::Deref for EdgeFrameRevokeKid {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameRevokeKid> for ::std::string::String {
    fn from(value: EdgeFrameRevokeKid) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeFrameRevokeKid {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameRevokeKid {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameRevokeKid {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeFrameRevokeKid {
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
#[doc = "`EdgeFrameRevokeT`"]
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
pub enum EdgeFrameRevokeT {
    #[serde(rename = "revoke")]
    Revoke,
}
impl ::std::fmt::Display for EdgeFrameRevokeT {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Revoke => f.write_str("revoke"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameRevokeT {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "revoke" => Ok(Self::Revoke),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameRevokeT {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameRevokeT {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Per-direction, per-device counter, 64-bit so it never wraps. A frame at or below the peer's high-water mark is a duplicate: drop it, count it, do not error."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct EdgeFrameSeq(pub u64);
impl ::std::ops::Deref for EdgeFrameSeq {
    type Target = u64;
    fn deref(&self) -> &u64 {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameSeq> for u64 {
    fn from(value: EdgeFrameSeq) -> Self {
        value.0
    }
}
impl ::std::convert::From<u64> for EdgeFrameSeq {
    fn from(value: u64) -> Self {
        Self(value)
    }
}
impl ::std::fmt::Display for EdgeFrameSeq {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        self.0.fmt(f)
    }
}
impl ::std::str::FromStr for EdgeFrameSeq {
    type Err = <u64 as ::std::str::FromStr>::Err;
    fn from_str(value: &str) -> ::std::result::Result<Self, Self::Err> {
        Ok(Self(value.parse()?))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameSeq {
    type Error = <u64 as ::std::str::FromStr>::Err;
    fn try_from(value: &str) -> ::std::result::Result<Self, Self::Error> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<String> for EdgeFrameSeq {
    type Error = <u64 as ::std::str::FromStr>::Err;
    fn try_from(value: String) -> ::std::result::Result<Self, Self::Error> {
        value.parse()
    }
}
#[doc = "The closed set of frame types. A new kind of work does NOT get a new frame type — the personal notebook, for instance, rides on file_read / file_write jobs with a purpose marker in the payload."]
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
pub enum EdgeFrameType {
    #[serde(rename = "challenge")]
    Challenge,
    #[serde(rename = "auth")]
    Auth,
    #[serde(rename = "hello")]
    Hello,
    #[serde(rename = "job")]
    Job,
    #[serde(rename = "ack")]
    Ack,
    #[serde(rename = "heartbeat")]
    Heartbeat,
    #[serde(rename = "policy_pack")]
    PolicyPack,
    #[serde(rename = "approval_request")]
    ApprovalRequest,
    #[serde(rename = "approval_result")]
    ApprovalResult,
    #[serde(rename = "revoke")]
    Revoke,
}
impl ::std::fmt::Display for EdgeFrameType {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Challenge => f.write_str("challenge"),
            Self::Auth => f.write_str("auth"),
            Self::Hello => f.write_str("hello"),
            Self::Job => f.write_str("job"),
            Self::Ack => f.write_str("ack"),
            Self::Heartbeat => f.write_str("heartbeat"),
            Self::PolicyPack => f.write_str("policy_pack"),
            Self::ApprovalRequest => f.write_str("approval_request"),
            Self::ApprovalResult => f.write_str("approval_result"),
            Self::Revoke => f.write_str("revoke"),
        }
    }
}
impl ::std::str::FromStr for EdgeFrameType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "challenge" => Ok(Self::Challenge),
            "auth" => Ok(Self::Auth),
            "hello" => Ok(Self::Hello),
            "job" => Ok(Self::Job),
            "ack" => Ok(Self::Ack),
            "heartbeat" => Ok(Self::Heartbeat),
            "policy_pack" => Ok(Self::PolicyPack),
            "approval_request" => Ok(Self::ApprovalRequest),
            "approval_result" => Ok(Self::ApprovalResult),
            "revoke" => Ok(Self::Revoke),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeFrameType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeFrameType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Protocol version. Present on every frame so an old client is rejected at the handshake instead of misreading a newer frame."]
#[derive(:: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct EdgeFrameVersion(i64);
impl ::std::ops::Deref for EdgeFrameVersion {
    type Target = i64;
    fn deref(&self) -> &i64 {
        &self.0
    }
}
impl ::std::convert::From<EdgeFrameVersion> for i64 {
    fn from(value: EdgeFrameVersion) -> Self {
        value.0
    }
}
impl ::std::convert::TryFrom<i64> for EdgeFrameVersion {
    type Error = self::error::ConversionError;
    fn try_from(value: i64) -> ::std::result::Result<Self, self::error::ConversionError> {
        if ![1_i64].contains(&value) {
            Err("invalid value".into())
        } else {
            Ok(Self(value))
        }
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeFrameVersion {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        Self::try_from(<i64>::deserialize(deserializer)?)
            .map_err(|e| <D::Error as ::serde::de::Error>::custom(e.to_string()))
    }
}
#[doc = "ONE unit of work handed to a paired user workstation. This file is the single owner of the job shape (B-P1-03): the Edge Gateway (Rust), the Cowork host (Rust), the Temporal worker (Python) and the portal (TypeScript) all use types generated from here, so no side hand-writes a second copy. Field names and value sets mirror the edge_jobs table exactly (SDD ch.5 §5.3) — if one changes, both change in the same merge request. Server->device frames carry a freshly dispatched job; device->server frames carry the same job with its progress or terminal state filled in."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeJob {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub created_at: ::std::option::Option<::chrono::DateTime<::chrono::offset::Utc>>,
    #[doc = "Hash of the enforcer's allow/ask decision input, written into evidence (ch.4 §4.7 step 7)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub decision_hash: ::std::option::Option<EdgeJobSha256Hex>,
    #[doc = "Why the job degraded instead of failing outright — for example `login_required`, `grant_miss`, `approval_timeout`. A degraded job is resolvable by a person, not a dead end."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub degrade_reason: ::std::option::Option<::std::string::String>,
    #[doc = "Null until the gateway picks a machine. Set means the job is pinned to that machine."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub device_id: ::std::option::Option<EdgeJobDeviceId>,
    #[doc = "Terminal failure reason. Redacted before it is stored."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub error: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub finished_at: ::std::option::Option<::chrono::DateTime<::chrono::offset::Utc>>,
    pub job_id: EdgeJobId,
    pub kind: EdgeJobKind,
    #[doc = "Inputs already resolved by the server. Never carries a plaintext secret: a secret destined for the machine is sealed to the device public key before it enters the payload. The per-kind payload shape is owned by the task that implements that kind (ch.4 / ch.5) and is added HERE, in $defs, rather than in a second schema. Every payload carries `level` — the step's delegation level (integer 0–5, the scale of PolicyPack.max_level) — see $defs/EdgeJobLevel; set by the server (`edge_dispatch`: the step's `inputs.level`, else the per-kind default, else the dispatch is refused); the host denies a job above the pack's `max_level` and treats a missing level as 5 (fail-closed). A recorded form submit (spec mcp-enablement R-13) also carries `confirm` — see $defs/EdgeJobWriteConfirm: the only way such a job runs past the ceiling is a server-signed EdgeWriteApprovalRef (edge-frame.schema.json) for exactly this summary. A `replay_web` / `replay_test` job whose recording has a `download` step also carries `download_dir` — see $defs/EdgeJobDownloadDir."]
    pub payload: ::serde_json::Map<::std::string::String, ::serde_json::Value>,
    #[doc = "Version of the policy pack the machine enforced for this job. Pinned into evidence so a decision can be replayed against the rules that were actually in force."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub policy_version: ::std::option::Option<::std::num::NonZeroU64>,
    #[doc = "The `device_session_probes` row (spec D-11): always set on `session_probe` and on `open_login` (an `open_login` is raised from a probe only — a shift parked in `awaiting_login` shows the person the sign-in box instead; review DEV-14). When set, `run_id` on the wire carries this id."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub probe_id: ::std::option::Option<EdgeJobProbeId>,
    #[doc = "Which Chrome profile the machine runs this job in (spec teach-recorded-workflow-e2e R-20). The server always sets it on `replay_web`, `replay_test`, `session_probe` and `open_login`; a host that knows R-20 refuses such a job without it with `profile_missing` (fail-loud, never a guess). Optional on the wire so jobs from an older server and file/desktop kinds stay valid."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub profile: ::std::option::Option<EdgeJobProfile>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub result_ref: ::std::option::Option<EdgeJobResultRef>,
    #[doc = "The shift ('Ca làm') this job belongs to. For a job that belongs to no shift (`replay_test`, `session_probe`, and `open_login` raised from a probe) the `edge_jobs.run_id` column is NULL and no fake run exists; on the wire this field then carries the job's correlation id (`test_replay_id` or `probe_id`) so it stays a non-empty string for every consumer. A consumer MUST branch on `kind` (or on `test_replay_id` / `probe_id` being set) before treating it as a shift — e.g. the gateway never signals a workflow for these jobs."]
    pub run_id: EdgeJobRunId,
    #[doc = "Highest device->server frame sequence accepted for this job. 64-bit, so it never wraps. The server drops a report at or below it as a duplicate (the internal report answers `accepted: false, duplicate: true`, nothing is re-applied or re-audited) — not an error. Reset to 0 when the job is requeued, because device->server sequences are per machine; the machine-wide high-water mark is `edge_devices.seq_in`."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub seq_last: ::std::option::Option<u64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub started_at: ::std::option::Option<::chrono::DateTime<::chrono::offset::Utc>>,
    pub status: EdgeJobStatus,
    #[doc = "Step within the workflow definition. (run_id, step_id) is unique, so a retry never forks into two jobs."]
    pub step_id: EdgeJobStepId,
    #[doc = "Set on `replay_test` only: the `edge_test_replays` row this job proves (spec D-6). A test replay is NOT a run — no `runs` row exists; `run_id` on the wire then carries this same id."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub test_replay_id: ::std::option::Option<EdgeJobTestReplayId>,
    #[doc = "Hard deadline. Past it the gateway degrades the job rather than waiting forever."]
    pub timeout_at: ::chrono::DateTime<::chrono::offset::Utc>,
    #[doc = "Keycloak `sub` the job may run for when no device is pinned — any active device of that person can lease it."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub user_scope: ::std::option::Option<::std::string::String>,
}
#[doc = "Null until the gateway picks a machine. Set means the job is pinned to that machine."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobDeviceId(::std::string::String);
impl ::std::ops::Deref for EdgeJobDeviceId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobDeviceId> for ::std::string::String {
    fn from(value: EdgeJobDeviceId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobDeviceId {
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
impl ::std::convert::TryFrom<&str> for EdgeJobDeviceId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobDeviceId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobDeviceId {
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
#[doc = "`payload.download_dir` (TD-1135, B 2026-10-23) — the folder a downloaded file is moved into on the machine: the `root` of a `read_write` PolicyPackGrant in the pack in force for the machine the job is pinned to (`job.device_id`), verbatim — the absolute device path the person picked (`routes_device_grants.py`). Set by the server (`services/runtime/devices/replay_payload.py::download_target`) on every `replay_web` / `replay_test` job whose recording has a `download` step, and on no other; with no `read_write` grant on any eligible machine the server refuses with `download_grant_missing` and queues nothing. The host puts it in the job's write set before the browser is told anything and moves the file from the person's download folder into it through the WRITE grant check (`browser_job.rs::upload_download`; missing ⇒ `payload:download_dir_missing`). Never forwarded to the browser extension. Kept out of `payload.required` for the same reason as EdgeJobLevel."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobDownloadDir(::std::string::String);
impl ::std::ops::Deref for EdgeJobDownloadDir {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobDownloadDir> for ::std::string::String {
    fn from(value: EdgeJobDownloadDir) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobDownloadDir {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 1024usize {
            return Err("longer than 1024 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobDownloadDir {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobDownloadDir {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobDownloadDir {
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
#[doc = "What the person is asked to confirm: which workflow and step, which site, and every field with the value the machine filled in. The same object is stored with the confirmation (`edge_write_confirmations.summary`) for audit, for manual and standing approvals alike."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeJobFormSummary {
    pub fields: ::std::vec::Vec<EdgeJobFormSummaryFieldsItem>,
    #[doc = "`scheme://host[:port]` of the form."]
    pub origin: ::std::string::String,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub page_url: ::std::option::Option<::std::string::String>,
    pub step_name: ::std::string::String,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub workflow_id: ::std::option::Option<::std::string::String>,
    pub workflow_name: ::std::string::String,
}
#[doc = "`EdgeJobFormSummaryFieldsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeJobFormSummaryFieldsItem {
    pub label: EdgeJobFormSummaryFieldsItemLabel,
    pub sensitive: bool,
    pub seq: u64,
    #[doc = "The resolved value typed or selected; null for a field recorded as sensitive (shown as hidden, never sent here)."]
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub value: ::std::option::Option<EdgeJobFormSummaryFieldsItemValue>,
}
#[doc = "`EdgeJobFormSummaryFieldsItemLabel`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobFormSummaryFieldsItemLabel(::std::string::String);
impl ::std::ops::Deref for EdgeJobFormSummaryFieldsItemLabel {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobFormSummaryFieldsItemLabel> for ::std::string::String {
    fn from(value: EdgeJobFormSummaryFieldsItemLabel) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobFormSummaryFieldsItemLabel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 200usize {
            return Err("longer than 200 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobFormSummaryFieldsItemLabel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobFormSummaryFieldsItemLabel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobFormSummaryFieldsItemLabel {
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
#[doc = "The resolved value typed or selected; null for a field recorded as sensitive (shown as hidden, never sent here)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobFormSummaryFieldsItemValue(::std::string::String);
impl ::std::ops::Deref for EdgeJobFormSummaryFieldsItemValue {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobFormSummaryFieldsItemValue> for ::std::string::String {
    fn from(value: EdgeJobFormSummaryFieldsItemValue) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobFormSummaryFieldsItemValue {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 2000usize {
            return Err("longer than 2000 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobFormSummaryFieldsItemValue {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobFormSummaryFieldsItemValue {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobFormSummaryFieldsItemValue {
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
#[doc = "`EdgeJobId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobId(::std::string::String);
impl ::std::ops::Deref for EdgeJobId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobId> for ::std::string::String {
    fn from(value: EdgeJobId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^ej_[0-9a-f]{8,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^ej_[0-9a-f]{8,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobId {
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
#[doc = "What the machine is asked to do. There is deliberately NO `op` kind: no interpreter is installed on a user machine, so deterministic operations run on the cluster and the machine only does the things that need to be there — the browser, the filesystem and the desktop (decisions 2026-10-14 §3). Adding `op` back would require reversing that decision in an ADR. Note this is a different vocabulary from a device *capability* (`file.read`, `screen`, …), which the user approves on their own machine. Spec teach-recorded-workflow-e2e adds three browser kinds that belong to no shift: `replay_test` — replay one recording with sample values to check it (R-6); read-only by construction: the host stops before any submit point and never sends. `session_probe` — open an origin in the given profile, detect a sign-in page, close the tab if signed in, report `ok` or `login_required` (R-13, L0). `open_login` — open the sign-in page of an origin in the given profile for the person to sign in themselves (R-8 / R-20c, L0)."]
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
pub enum EdgeJobKind {
    #[serde(rename = "replay_web")]
    ReplayWeb,
    #[serde(rename = "record_web")]
    RecordWeb,
    #[serde(rename = "file_read")]
    FileRead,
    #[serde(rename = "file_write")]
    FileWrite,
    #[serde(rename = "desktop_action")]
    DesktopAction,
    #[serde(rename = "replay_test")]
    ReplayTest,
    #[serde(rename = "session_probe")]
    SessionProbe,
    #[serde(rename = "open_login")]
    OpenLogin,
}
impl ::std::fmt::Display for EdgeJobKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::ReplayWeb => f.write_str("replay_web"),
            Self::RecordWeb => f.write_str("record_web"),
            Self::FileRead => f.write_str("file_read"),
            Self::FileWrite => f.write_str("file_write"),
            Self::DesktopAction => f.write_str("desktop_action"),
            Self::ReplayTest => f.write_str("replay_test"),
            Self::SessionProbe => f.write_str("session_probe"),
            Self::OpenLogin => f.write_str("open_login"),
        }
    }
}
impl ::std::str::FromStr for EdgeJobKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "replay_web" => Ok(Self::ReplayWeb),
            "record_web" => Ok(Self::RecordWeb),
            "file_read" => Ok(Self::FileRead),
            "file_write" => Ok(Self::FileWrite),
            "desktop_action" => Ok(Self::DesktopAction),
            "replay_test" => Ok(Self::ReplayTest),
            "session_probe" => Ok(Self::SessionProbe),
            "open_login" => Ok(Self::OpenLogin),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`payload.level` — delegation level of the step (L0–L5, the scale of PolicyPack.max_level). Kept out of `payload.required` on purpose: a typed payload would make the generated Rust/TS clients drop every other payload member. The server always sets it (services/runtime/activities/edge_dispatch.py) and the host treats a missing value as 5."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct EdgeJobLevel(pub i64);
impl ::std::ops::Deref for EdgeJobLevel {
    type Target = i64;
    fn deref(&self) -> &i64 {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobLevel> for i64 {
    fn from(value: EdgeJobLevel) -> Self {
        value.0
    }
}
impl ::std::convert::From<i64> for EdgeJobLevel {
    fn from(value: i64) -> Self {
        Self(value)
    }
}
impl ::std::fmt::Display for EdgeJobLevel {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        self.0.fmt(f)
    }
}
impl ::std::str::FromStr for EdgeJobLevel {
    type Err = <i64 as ::std::str::FromStr>::Err;
    fn from_str(value: &str) -> ::std::result::Result<Self, Self::Err> {
        Ok(Self(value.parse()?))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobLevel {
    type Error = <i64 as ::std::str::FromStr>::Err;
    fn try_from(value: &str) -> ::std::result::Result<Self, Self::Error> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<String> for EdgeJobLevel {
    type Error = <i64 as ::std::str::FromStr>::Err;
    fn try_from(value: String) -> ::std::result::Result<Self, Self::Error> {
        value.parse()
    }
}
#[doc = "The `device_session_probes` row (spec D-11): always set on `session_probe` and on `open_login` (an `open_login` is raised from a probe only — a shift parked in `awaiting_login` shows the person the sign-in box instead; review DEV-14). When set, `run_id` on the wire carries this id."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobProbeId(::std::string::String);
impl ::std::ops::Deref for EdgeJobProbeId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobProbeId> for ::std::string::String {
    fn from(value: EdgeJobProbeId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobProbeId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^dsp_[0-9a-f]{8,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^dsp_[0-9a-f]{8,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobProbeId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobProbeId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobProbeId {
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
#[doc = "Browser profile rule (spec teach-recorded-workflow-e2e R-20, B 2026-10-21). `default` = the person's own everyday Chrome profile — used for a machine step that runs once (not inside a map), so a site the person is already signed in to never asks again. `isolated` = a Cowork-managed profile (its own `--user-data-dir`, mode 0700 in the Cowork data area) for ONE row of a map step whose rows are different accounts: never shared between rows, kept across runs (one sign-in per period), deleted when the row or the workflow is deleted. The host refuses an `isolated` job whose profile cannot run the Cowork extension with `profile_unavailable` and never falls back to the default profile."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeJobProfile {
    #[doc = "Required when `mode` = `isolated`, null for `default` (the host refuses a mismatch with `profile_missing`). `sha256(tenant, workflow_id, step_id, row_key)` computed by the server — an opaque hash, NEVER an account name, branch name or login. The host uses it as the profile directory name."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub key: ::std::option::Option<EdgeJobSha256Hex>,
    #[doc = "Label the host shows on the sign-in prompt (`Đăng nhập cho: Đà Nẵng`) — the param-set row label, business data, never a credential."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub label: ::std::option::Option<EdgeJobProfileLabel>,
    pub mode: EdgeJobProfileMode,
}
#[doc = "Label the host shows on the sign-in prompt (`Đăng nhập cho: Đà Nẵng`) — the param-set row label, business data, never a credential."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobProfileLabel(::std::string::String);
impl ::std::ops::Deref for EdgeJobProfileLabel {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobProfileLabel> for ::std::string::String {
    fn from(value: EdgeJobProfileLabel) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobProfileLabel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 120usize {
            return Err("longer than 120 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobProfileLabel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobProfileLabel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobProfileLabel {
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
#[doc = "`EdgeJobProfileMode`"]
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
pub enum EdgeJobProfileMode {
    #[serde(rename = "default")]
    Default,
    #[serde(rename = "isolated")]
    Isolated,
}
impl ::std::fmt::Display for EdgeJobProfileMode {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Default => f.write_str("default"),
            Self::Isolated => f.write_str("isolated"),
        }
    }
}
impl ::std::str::FromStr for EdgeJobProfileMode {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "default" => Ok(Self::Default),
            "isolated" => Ok(Self::Isolated),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobProfileMode {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobProfileMode {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Where the job's output landed in the object store. The bytes never travel through the control channel."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeJobResultRef {
    pub bytes: u64,
    pub object_key: EdgeJobResultRefObjectKey,
    pub sha256: EdgeJobSha256Hex,
}
#[doc = "`EdgeJobResultRefObjectKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobResultRefObjectKey(::std::string::String);
impl ::std::ops::Deref for EdgeJobResultRefObjectKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobResultRefObjectKey> for ::std::string::String {
    fn from(value: EdgeJobResultRefObjectKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobResultRefObjectKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobResultRefObjectKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobResultRefObjectKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobResultRefObjectKey {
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
#[doc = "The shift ('Ca làm') this job belongs to. For a job that belongs to no shift (`replay_test`, `session_probe`, and `open_login` raised from a probe) the `edge_jobs.run_id` column is NULL and no fake run exists; on the wire this field then carries the job's correlation id (`test_replay_id` or `probe_id`) so it stays a non-empty string for every consumer. A consumer MUST branch on `kind` (or on `test_replay_id` / `probe_id` being set) before treating it as a shift — e.g. the gateway never signals a workflow for these jobs."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobRunId(::std::string::String);
impl ::std::ops::Deref for EdgeJobRunId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobRunId> for ::std::string::String {
    fn from(value: EdgeJobRunId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobRunId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 64usize {
            return Err("longer than 64 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobRunId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobRunId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobRunId {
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
#[doc = "Lower-case hex SHA-256."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobSha256Hex(::std::string::String);
impl ::std::ops::Deref for EdgeJobSha256Hex {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobSha256Hex> for ::std::string::String {
    fn from(value: EdgeJobSha256Hex) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobSha256Hex {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[0-9a-f]{64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[0-9a-f]{64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobSha256Hex {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobSha256Hex {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobSha256Hex {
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
#[doc = "Full lifecycle, matching the edge_jobs CHECK constraint. `degraded` and `resolved` exist so a job that needs a person (a login, a missing grant) is visibly waiting on a human instead of being reported as a failure."]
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
pub enum EdgeJobStatus {
    #[serde(rename = "queued")]
    Queued,
    #[serde(rename = "leased")]
    Leased,
    #[serde(rename = "running")]
    Running,
    #[serde(rename = "succeeded")]
    Succeeded,
    #[serde(rename = "failed")]
    Failed,
    #[serde(rename = "degraded")]
    Degraded,
    #[serde(rename = "resolved")]
    Resolved,
    #[serde(rename = "cancelled")]
    Cancelled,
}
impl ::std::fmt::Display for EdgeJobStatus {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Queued => f.write_str("queued"),
            Self::Leased => f.write_str("leased"),
            Self::Running => f.write_str("running"),
            Self::Succeeded => f.write_str("succeeded"),
            Self::Failed => f.write_str("failed"),
            Self::Degraded => f.write_str("degraded"),
            Self::Resolved => f.write_str("resolved"),
            Self::Cancelled => f.write_str("cancelled"),
        }
    }
}
impl ::std::str::FromStr for EdgeJobStatus {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "queued" => Ok(Self::Queued),
            "leased" => Ok(Self::Leased),
            "running" => Ok(Self::Running),
            "succeeded" => Ok(Self::Succeeded),
            "failed" => Ok(Self::Failed),
            "degraded" => Ok(Self::Degraded),
            "resolved" => Ok(Self::Resolved),
            "cancelled" => Ok(Self::Cancelled),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobStatus {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobStatus {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Step within the workflow definition. (run_id, step_id) is unique, so a retry never forks into two jobs."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobStepId(::std::string::String);
impl ::std::ops::Deref for EdgeJobStepId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobStepId> for ::std::string::String {
    fn from(value: EdgeJobStepId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobStepId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 128usize {
            return Err("longer than 128 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobStepId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobStepId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobStepId {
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
#[doc = "Set on `replay_test` only: the `edge_test_replays` row this job proves (spec D-6). A test replay is NOT a run — no `runs` row exists; `run_id` on the wire then carries this same id."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeJobTestReplayId(::std::string::String);
impl ::std::ops::Deref for EdgeJobTestReplayId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeJobTestReplayId> for ::std::string::String {
    fn from(value: EdgeJobTestReplayId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeJobTestReplayId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^etr_[0-9a-f]{8,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^etr_[0-9a-f]{8,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeJobTestReplayId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeJobTestReplayId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeJobTestReplayId {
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
#[doc = "`payload.confirm` (spec mcp-enablement R-13, B 2026-10-21). Present on every `replay_web` job whose recording is classified `write` — or never classified, which is treated as `write` (B 2026-10-21, TD-0674) — whether or not it reads a result back; never on a `read` one. The machine runs every step whose `seq` is below `before_seq` (fills the form), pauses, raises an `approval_request` whose `decision_hash` is `summary_hash`, and runs `before_seq` onwards (the submit and the read-back) ONLY after an `approval_result{approved}` carrying an EdgeWriteApprovalRef bound to this job and this hash. Built by the server from the same substituted steps it sends (`services/runtime/devices/write_approvals.py`); the host checks `summary_hash = sha256(canonical_json(summary))` and that every filled value equals `summary.fields[].value` before it asks. Kept out of `payload.required` for the same reason as EdgeJobLevel."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeJobWriteConfirm {
    #[doc = "`seq` of the commit step — the EARLIEST state-changing step once filling begins: a step marked `submits`, a click / navigate / download / new_page / close_page, or an input/select that navigates (TD-0675; with no field, the first state-changing step after the opening navigations): nothing from here on runs before a valid reference."]
    pub before_seq: u64,
    pub summary: EdgeJobFormSummary,
    pub summary_hash: EdgeJobSha256Hex,
    #[doc = "How long the paused machine waits for a decision before it cancels the submit (`write_confirm_timeout`). Never longer than the job's own `timeout_at`."]
    pub timeout_s: i64,
}
#[doc = "Spec mcp-enablement R-13 (B 2026-10-21, OQ-R8-1). A person (or their standing approval) said yes to ONE write on ONE machine: the server signs this, the host checks it before it lets a job above the pack's `max_level` do its submit. Signed like a policy pack, with the same Edge signing key (`services/runtime/devices/credentials.sign_bytes`) and the same canonical form (`policy_pack.canonical_json` ⇄ host `policy.rs::canonical_json`): Ed25519 over the object WITHOUT its `signature` member, sorted keys, no whitespace, UTF-8 kept. Every binding is checked by the host against the job it is running: `job_id`/`run_id`/`step_id` = the job, `device_id` = this machine, `level` = `payload.level`, `summary_hash` = `payload.confirm.summary_hash` = SHA-256 of the canonical summary the machine actually filled, `expires_at` in the future."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeWriteApprovalRef {
    #[doc = "The confirmation row (`edge_write_confirmations.confirmation_id`) this reference was issued for — manual or automatic, every write has one, so the stored form summary is always findable from the job."]
    pub approval_id: EdgeWriteApprovalRefApprovalId,
    pub device_id: EdgeWriteApprovalRefDeviceId,
    #[doc = "A reference is single-use and short-lived: past this the host refuses it even if everything else matches."]
    pub expires_at: ::chrono::DateTime<::chrono::offset::Utc>,
    pub issued_at: ::chrono::DateTime<::chrono::offset::Utc>,
    pub job_id: EdgeWriteApprovalRefJobId,
    pub level: EdgeJobLevel,
    #[doc = "`manual` = a person pressed Xác nhận for this run; `standing` = issued automatically under a standing approval (`standing_id`) for this workflow step, user and machine."]
    pub mode: EdgeWriteApprovalRefMode,
    pub run_id: EdgeWriteApprovalRefRunId,
    pub signature: EdgeWriteApprovalRefSignature,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub standing_id: ::std::option::Option<EdgeWriteApprovalRefStandingId>,
    pub step_id: EdgeWriteApprovalRefStepId,
    pub summary_hash: EdgeJobSha256Hex,
    pub tenant_id: EdgeWriteApprovalRefTenantId,
    pub v: EdgeWriteApprovalRefV,
}
#[doc = "The confirmation row (`edge_write_confirmations.confirmation_id`) this reference was issued for — manual or automatic, every write has one, so the stored form summary is always findable from the job."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeWriteApprovalRefApprovalId(::std::string::String);
impl ::std::ops::Deref for EdgeWriteApprovalRefApprovalId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeWriteApprovalRefApprovalId> for ::std::string::String {
    fn from(value: EdgeWriteApprovalRefApprovalId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefApprovalId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^dwc_[0-9a-f]{8,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^dwc_[0-9a-f]{8,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefApprovalId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefApprovalId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeWriteApprovalRefApprovalId {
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
#[doc = "`EdgeWriteApprovalRefDeviceId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeWriteApprovalRefDeviceId(::std::string::String);
impl ::std::ops::Deref for EdgeWriteApprovalRefDeviceId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeWriteApprovalRefDeviceId> for ::std::string::String {
    fn from(value: EdgeWriteApprovalRefDeviceId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefDeviceId {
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
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefDeviceId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefDeviceId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeWriteApprovalRefDeviceId {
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
#[doc = "`EdgeWriteApprovalRefJobId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeWriteApprovalRefJobId(::std::string::String);
impl ::std::ops::Deref for EdgeWriteApprovalRefJobId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeWriteApprovalRefJobId> for ::std::string::String {
    fn from(value: EdgeWriteApprovalRefJobId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefJobId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^ej_[0-9a-f]{8,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^ej_[0-9a-f]{8,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefJobId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefJobId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeWriteApprovalRefJobId {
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
#[doc = "`manual` = a person pressed Xác nhận for this run; `standing` = issued automatically under a standing approval (`standing_id`) for this workflow step, user and machine."]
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
pub enum EdgeWriteApprovalRefMode {
    #[serde(rename = "manual")]
    Manual,
    #[serde(rename = "standing")]
    Standing,
}
impl ::std::fmt::Display for EdgeWriteApprovalRefMode {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Manual => f.write_str("manual"),
            Self::Standing => f.write_str("standing"),
        }
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefMode {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "manual" => Ok(Self::Manual),
            "standing" => Ok(Self::Standing),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefMode {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefMode {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`EdgeWriteApprovalRefRunId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeWriteApprovalRefRunId(::std::string::String);
impl ::std::ops::Deref for EdgeWriteApprovalRefRunId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeWriteApprovalRefRunId> for ::std::string::String {
    fn from(value: EdgeWriteApprovalRefRunId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefRunId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 64usize {
            return Err("longer than 64 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefRunId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefRunId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeWriteApprovalRefRunId {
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
#[doc = "`EdgeWriteApprovalRefSignature`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct EdgeWriteApprovalRefSignature {
    pub alg: EdgeWriteApprovalRefSignatureAlg,
    pub kid: EdgeWriteApprovalRefSignatureKid,
    #[doc = "base64url Ed25519 signature."]
    pub sig: EdgeWriteApprovalRefSignatureSig,
}
#[doc = "`EdgeWriteApprovalRefSignatureAlg`"]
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
pub enum EdgeWriteApprovalRefSignatureAlg {
    Ed25519,
}
impl ::std::fmt::Display for EdgeWriteApprovalRefSignatureAlg {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Ed25519 => f.write_str("Ed25519"),
        }
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefSignatureAlg {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "Ed25519" => Ok(Self::Ed25519),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefSignatureAlg {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefSignatureAlg {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`EdgeWriteApprovalRefSignatureKid`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeWriteApprovalRefSignatureKid(::std::string::String);
impl ::std::ops::Deref for EdgeWriteApprovalRefSignatureKid {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeWriteApprovalRefSignatureKid> for ::std::string::String {
    fn from(value: EdgeWriteApprovalRefSignatureKid) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefSignatureKid {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefSignatureKid {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefSignatureKid {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeWriteApprovalRefSignatureKid {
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
#[doc = "base64url Ed25519 signature."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeWriteApprovalRefSignatureSig(::std::string::String);
impl ::std::ops::Deref for EdgeWriteApprovalRefSignatureSig {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeWriteApprovalRefSignatureSig> for ::std::string::String {
    fn from(value: EdgeWriteApprovalRefSignatureSig) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefSignatureSig {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefSignatureSig {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefSignatureSig {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeWriteApprovalRefSignatureSig {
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
#[doc = "`EdgeWriteApprovalRefStandingId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeWriteApprovalRefStandingId(::std::string::String);
impl ::std::ops::Deref for EdgeWriteApprovalRefStandingId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeWriteApprovalRefStandingId> for ::std::string::String {
    fn from(value: EdgeWriteApprovalRefStandingId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefStandingId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^dsa_[0-9a-f]{8,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^dsa_[0-9a-f]{8,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefStandingId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefStandingId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeWriteApprovalRefStandingId {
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
#[doc = "`EdgeWriteApprovalRefStepId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeWriteApprovalRefStepId(::std::string::String);
impl ::std::ops::Deref for EdgeWriteApprovalRefStepId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeWriteApprovalRefStepId> for ::std::string::String {
    fn from(value: EdgeWriteApprovalRefStepId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefStepId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 128usize {
            return Err("longer than 128 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefStepId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefStepId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeWriteApprovalRefStepId {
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
#[doc = "`EdgeWriteApprovalRefTenantId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct EdgeWriteApprovalRefTenantId(::std::string::String);
impl ::std::ops::Deref for EdgeWriteApprovalRefTenantId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<EdgeWriteApprovalRefTenantId> for ::std::string::String {
    fn from(value: EdgeWriteApprovalRefTenantId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for EdgeWriteApprovalRefTenantId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for EdgeWriteApprovalRefTenantId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for EdgeWriteApprovalRefTenantId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeWriteApprovalRefTenantId {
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
#[doc = "`EdgeWriteApprovalRefV`"]
#[derive(:: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct EdgeWriteApprovalRefV(i64);
impl ::std::ops::Deref for EdgeWriteApprovalRefV {
    type Target = i64;
    fn deref(&self) -> &i64 {
        &self.0
    }
}
impl ::std::convert::From<EdgeWriteApprovalRefV> for i64 {
    fn from(value: EdgeWriteApprovalRefV) -> Self {
        value.0
    }
}
impl ::std::convert::TryFrom<i64> for EdgeWriteApprovalRefV {
    type Error = self::error::ConversionError;
    fn try_from(value: i64) -> ::std::result::Result<Self, self::error::ConversionError> {
        if ![1_i64].contains(&value) {
            Err("invalid value".into())
        } else {
            Ok(Self(value))
        }
    }
}
impl<'de> ::serde::Deserialize<'de> for EdgeWriteApprovalRefV {
    fn deserialize<D>(deserializer: D) -> ::std::result::Result<Self, D::Error>
    where
        D: ::serde::Deserializer<'de>,
    {
        Self::try_from(<i64>::deserialize(deserializer)?)
            .map_err(|e| <D::Error as ::serde::de::Error>::custom(e.to_string()))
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
#[doc = "Process IR v2.1 (spec teach-compose-v2 R-1, D-2; v2.1 = D-29, R-17/R-20) — the typed intermediate representation of a process taught by chat. The LLM only FILLS elements of this closed schema (one small extraction call per element kind); it never writes nodes or edges. The DAG is produced by the deterministic IR compiler (D-5, `compile_ir`), whose node id is the IR element id, so ids stay stable across clarification patches. Every element except Question carries `evidence[]` (minItems 1): an element without evidence is never compiled. Turn evidence is a verbatim `quote` of the teacher's instruction text of one chat turn; `start`/`end` are NOT written by the model — the IR assembler computes them deterministically by substring match on the REDACTED instruction text of that turn (the same text the model saw), which is why they are optional here and absent from the narrowed request-time schema. Column names, normalizer names and channel names are plain strings in this static contract; the request-time schema injects their enums. Persisted (v2 sessions only) at `team_sessions.data.process_ir = {ir: ProcessIr, patches: [...]}` (D-20). v2.1 adds two OPTIONAL, platform-owned fields on the four skill elements (Source, Step, Output, Notification): `letter` (the stable display letter, D-21) and `review` (the skill state of the teaching loop, D-22). Neither is ever written by the model: the request-time extraction schema strips them and the element/IR digests ignore them. A reader accepts `ir_version` 2.0 and 2.1; a 2.0 document is upgraded deterministically (assemble.upgrade_ir: version → 2.1, letters assigned in topological order). Every object is closed (`additionalProperties: false`) — asserted by services/tests/test_process_ir_schema.py, which also asserts no `nodes`/`edges` field exists anywhere in the IR."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIr {
    #[doc = "Only sentences classified as asking for approval (intent `approve`, D-9)."]
    pub approvals: ::std::vec::Vec<ProcessIrApproval>,
    #[doc = "Shape version of this contract. Writers emit 2.1; a reader accepts 2.0 and 2.1 (2.0 is upgraded deterministically, never rejected) and refuses any other value."]
    pub ir_version: ProcessIrIrVersion,
    pub notifications: ::std::vec::Vec<ProcessIrNotification>,
    #[doc = "Declared deliverables only. Empty = no report node (R-8b)."]
    pub outputs: ::std::vec::Vec<ProcessIrOutput>,
    pub params: ::std::vec::Vec<ProcessIrParam>,
    #[doc = "Open clarification questions, each tied to one element (R-9)."]
    pub questions: ::std::vec::Vec<ProcessIrQuestion>,
    #[doc = "Where the data comes from, each with its columns (the stream headers)."]
    pub sources: ::std::vec::Vec<ProcessIrSource>,
    #[doc = "Processing steps in compile order (node order follows this list — D-5)."]
    pub steps: ::std::vec::Vec<ProcessIrStep>,
}
#[doc = "`ProcessIrAcquire`"]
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
pub enum ProcessIrAcquire {
    #[serde(rename = "device_recording")]
    DeviceRecording,
    #[serde(rename = "upload")]
    Upload,
    #[serde(rename = "mcp")]
    Mcp,
    #[serde(rename = "api")]
    Api,
}
impl ::std::fmt::Display for ProcessIrAcquire {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::DeviceRecording => f.write_str("device_recording"),
            Self::Upload => f.write_str("upload"),
            Self::Mcp => f.write_str("mcp"),
            Self::Api => f.write_str("api"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrAcquire {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "device_recording" => Ok(Self::DeviceRecording),
            "upload" => Ok(Self::Upload),
            "mcp" => Ok(Self::Mcp),
            "api" => Ok(Self::Api),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrAcquire {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrAcquire {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ProcessIrApproval`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrApproval {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub approver: ::std::option::Option<ProcessIrLabel>,
    pub before_step: ProcessIrElementRef,
    pub evidence: ProcessIrEvidenceList,
    pub id: ProcessIrApprovalId,
    #[doc = "Only `approve` is kept; notify/output/none sentences are not approvals (D-9)."]
    pub intent: ::serde_json::Value,
}
#[doc = "`ProcessIrApprovalId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrApprovalId(::std::string::String);
impl ::std::ops::Deref for ProcessIrApprovalId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrApprovalId> for ::std::string::String {
    fn from(value: ProcessIrApprovalId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrApprovalId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^apr_[a-z0-9_]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^apr_[a-z0-9_]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrApprovalId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrApprovalId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrApprovalId {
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
#[doc = "`ProcessIrCellEvidence`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrCellEvidence {
    #[doc = "Header of the cell's column."]
    pub column: ProcessIrCellEvidenceColumn,
    #[doc = "Sample file name as attached to the session."]
    pub file: ProcessIrCellEvidenceFile,
    #[doc = "0-based data row index (header excluded)."]
    pub row: u64,
}
#[doc = "Header of the cell's column."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrCellEvidenceColumn(::std::string::String);
impl ::std::ops::Deref for ProcessIrCellEvidenceColumn {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrCellEvidenceColumn> for ::std::string::String {
    fn from(value: ProcessIrCellEvidenceColumn) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrCellEvidenceColumn {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrCellEvidenceColumn {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrCellEvidenceColumn {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrCellEvidenceColumn {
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
#[doc = "Sample file name as attached to the session."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrCellEvidenceFile(::std::string::String);
impl ::std::ops::Deref for ProcessIrCellEvidenceFile {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrCellEvidenceFile> for ::std::string::String {
    fn from(value: ProcessIrCellEvidenceFile) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrCellEvidenceFile {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrCellEvidenceFile {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrCellEvidenceFile {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrCellEvidenceFile {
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
#[doc = "A column header of a stream (enum injected in the request-time schema)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrColumnName(::std::string::String);
impl ::std::ops::Deref for ProcessIrColumnName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrColumnName> for ::std::string::String {
    fn from(value: ProcessIrColumnName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrColumnName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrColumnName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrColumnName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrColumnName {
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
#[doc = "Lower-case hex SHA-256 of canonical JSON (element_digest / input_digest / test_digest / ir_digest, D-22)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrDigest(::std::string::String);
impl ::std::ops::Deref for ProcessIrDigest {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrDigest> for ::std::string::String {
    fn from(value: ProcessIrDigest) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrDigest {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[0-9a-f]{64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[0-9a-f]{64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrDigest {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrDigest {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrDigest {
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
#[doc = "Id of another element of the same IR (source, step or output)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrElementRef(::std::string::String);
impl ::std::ops::Deref for ProcessIrElementRef {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrElementRef> for ::std::string::String {
    fn from(value: ProcessIrElementRef) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrElementRef {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrElementRef {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrElementRef {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrElementRef {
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
#[doc = "Pointer to where an element is grounded: a chat-turn quote, or a cell of a sample file."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum ProcessIrEvidence {
    TurnEvidence(ProcessIrTurnEvidence),
    CellEvidence(ProcessIrCellEvidence),
}
impl ::std::convert::From<ProcessIrTurnEvidence> for ProcessIrEvidence {
    fn from(value: ProcessIrTurnEvidence) -> Self {
        Self::TurnEvidence(value)
    }
}
impl ::std::convert::From<ProcessIrCellEvidence> for ProcessIrEvidence {
    fn from(value: ProcessIrCellEvidence) -> Self {
        Self::CellEvidence(value)
    }
}
#[doc = "`ProcessIrEvidenceList`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct ProcessIrEvidenceList(pub ::std::vec::Vec<ProcessIrEvidence>);
impl ::std::ops::Deref for ProcessIrEvidenceList {
    type Target = ::std::vec::Vec<ProcessIrEvidence>;
    fn deref(&self) -> &::std::vec::Vec<ProcessIrEvidence> {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrEvidenceList> for ::std::vec::Vec<ProcessIrEvidence> {
    fn from(value: ProcessIrEvidenceList) -> Self {
        value.0
    }
}
impl ::std::convert::From<::std::vec::Vec<ProcessIrEvidence>> for ProcessIrEvidenceList {
    fn from(value: ::std::vec::Vec<ProcessIrEvidence>) -> Self {
        Self(value)
    }
}
#[doc = "Shape version of this contract. Writers emit 2.1; a reader accepts 2.0 and 2.1 (2.0 is upgraded deterministically, never rejected) and refuses any other value."]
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
pub enum ProcessIrIrVersion {
    #[serde(rename = "2.0")]
    X20,
    #[serde(rename = "2.1")]
    X21,
}
impl ::std::fmt::Display for ProcessIrIrVersion {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::X20 => f.write_str("2.0"),
            Self::X21 => f.write_str("2.1"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrIrVersion {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "2.0" => Ok(Self::X20),
            "2.1" => Ok(Self::X21),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrIrVersion {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrIrVersion {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ProcessIrJoinHow`"]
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
pub enum ProcessIrJoinHow {
    #[serde(rename = "inner")]
    Inner,
    #[serde(rename = "left")]
    Left,
    #[serde(rename = "right")]
    Right,
    #[serde(rename = "outer")]
    Outer,
}
impl ::std::fmt::Display for ProcessIrJoinHow {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Inner => f.write_str("inner"),
            Self::Left => f.write_str("left"),
            Self::Right => f.write_str("right"),
            Self::Outer => f.write_str("outer"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrJoinHow {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "inner" => Ok(Self::Inner),
            "left" => Ok(Self::Left),
            "right" => Ok(Self::Right),
            "outer" => Ok(Self::Outer),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrJoinHow {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrJoinHow {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ProcessIrJoinSpec`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrJoinSpec {
    pub how: ProcessIrJoinHow,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub key_normalize: ::std::vec::Vec<ProcessIrKeyNormalizer>,
    pub left_on: ::std::vec::Vec<ProcessIrColumnName>,
    pub right_on: ::std::vec::Vec<ProcessIrColumnName>,
}
#[doc = "Executor key-normalizer name (enum injected in the request-time schema)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrKeyNormalizer(::std::string::String);
impl ::std::ops::Deref for ProcessIrKeyNormalizer {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrKeyNormalizer> for ::std::string::String {
    fn from(value: ProcessIrKeyNormalizer) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrKeyNormalizer {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrKeyNormalizer {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrKeyNormalizer {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrKeyNormalizer {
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
#[doc = "Free text in the product language (display name, value, recipient, approver)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrLabel(::std::string::String);
impl ::std::ops::Deref for ProcessIrLabel {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrLabel> for ::std::string::String {
    fn from(value: ProcessIrLabel) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrLabel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrLabel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrLabel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrLabel {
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
#[doc = "The source is acquired once per value of a parameter (a map around the device step + a concat merge with `expected_parts`)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrMapSpec {
    #[doc = "Header of the `from_input` file whose cells (hyperlink target first) are the items. Required with `from_input`. Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub column: ::std::option::Option<ProcessIrColumnName>,
    #[doc = "Number of parts the fan-in merge must receive; defaults to len(values) at compile time."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub expected_parts: ::std::option::Option<::std::num::NonZeroU64>,
    #[doc = "Id of an earlier `upload` source: the items are the rows of that RUN file's `column` (H6 `over = {input, column, key: sheet_row}`) instead of `values`. Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub from_input: ::std::option::Option<ProcessIrElementRef>,
    #[doc = "Absent = `fail` (the compiler's default). `fail` = one failed item fails the step; `collect` = a failed item becomes a failure part and the run ends `partially_failed` (OQ-2). Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub on_item_error: ::std::option::Option<ProcessIrMapSpecOnItemError>,
    #[doc = "`key` of the iterated parameter (a ProcessIrParam whose param.mode is `iterate`)."]
    pub over_param: ProcessIrMapSpecOverParam,
    #[doc = "Values named by the teacher, when given."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub values: ::std::vec::Vec<ProcessIrLabel>,
}
#[doc = "Absent = `fail` (the compiler's default). `fail` = one failed item fails the step; `collect` = a failed item becomes a failure part and the run ends `partially_failed` (OQ-2). Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`)."]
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
pub enum ProcessIrMapSpecOnItemError {
    #[serde(rename = "fail")]
    Fail,
    #[serde(rename = "collect")]
    Collect,
}
impl ::std::fmt::Display for ProcessIrMapSpecOnItemError {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Fail => f.write_str("fail"),
            Self::Collect => f.write_str("collect"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrMapSpecOnItemError {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "fail" => Ok(Self::Fail),
            "collect" => Ok(Self::Collect),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrMapSpecOnItemError {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrMapSpecOnItemError {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`key` of the iterated parameter (a ProcessIrParam whose param.mode is `iterate`)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrMapSpecOverParam(::std::string::String);
impl ::std::ops::Deref for ProcessIrMapSpecOverParam {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrMapSpecOverParam> for ::std::string::String {
    fn from(value: ProcessIrMapSpecOverParam) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrMapSpecOverParam {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[A-Za-z][A-Za-z0-9_]{0,63}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z][A-Za-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrMapSpecOverParam {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrMapSpecOverParam {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrMapSpecOverParam {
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
#[doc = "A notification. `after` omitted = end of the flow. Recipients are resolved through notify_recipient_policy, never taken from sample cells (R-13)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrNotification {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub after: ::std::option::Option<ProcessIrElementRef>,
    #[doc = "Channel name from the channel registry (data); the evidence must contain a phrase matching it (R-8c)."]
    pub channel: ProcessIrNotificationChannel,
    pub evidence: ProcessIrEvidenceList,
    pub id: ProcessIrNotificationId,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub letter: ::std::option::Option<ProcessIrSkillLetter>,
    #[doc = "Recipients as named in the instruction; resolved through notify_recipient_policy, never taken from sample cells (R-13)."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub recipients: ::std::vec::Vec<ProcessIrLabel>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub review: ::std::option::Option<ProcessIrSkillReview>,
}
#[doc = "Channel name from the channel registry (data); the evidence must contain a phrase matching it (R-8c)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrNotificationChannel(::std::string::String);
impl ::std::ops::Deref for ProcessIrNotificationChannel {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrNotificationChannel> for ::std::string::String {
    fn from(value: ProcessIrNotificationChannel) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrNotificationChannel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrNotificationChannel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrNotificationChannel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrNotificationChannel {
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
#[doc = "`ProcessIrNotificationId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrNotificationId(::std::string::String);
impl ::std::ops::Deref for ProcessIrNotificationId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrNotificationId> for ::std::string::String {
    fn from(value: ProcessIrNotificationId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrNotificationId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^ntf_[a-z0-9_]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^ntf_[a-z0-9_]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrNotificationId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrNotificationId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrNotificationId {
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
#[doc = "`ProcessIrOutput`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrOutput {
    #[doc = "Report projection; omitted = every column of the input."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub columns: ::std::vec::Vec<ProcessIrColumnName>,
    pub evidence: ProcessIrEvidenceList,
    pub format: ProcessIrOutputFormat,
    pub id: ProcessIrOutputId,
    pub input: ProcessIrElementRef,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub letter: ::std::option::Option<ProcessIrSkillLetter>,
    pub name: ProcessIrLabel,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub review: ::std::option::Option<ProcessIrSkillReview>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub template: ::std::option::Option<ProcessIrOutputTemplate>,
}
#[doc = "Formats the report executor writes (operations/report.py)."]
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
pub enum ProcessIrOutputFormat {
    #[serde(rename = "xlsx")]
    Xlsx,
    #[serde(rename = "csv")]
    Csv,
}
impl ::std::fmt::Display for ProcessIrOutputFormat {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Xlsx => f.write_str("xlsx"),
            Self::Csv => f.write_str("csv"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrOutputFormat {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "xlsx" => Ok(Self::Xlsx),
            "csv" => Ok(Self::Csv),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrOutputFormat {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrOutputFormat {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ProcessIrOutputId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrOutputId(::std::string::String);
impl ::std::ops::Deref for ProcessIrOutputId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrOutputId> for ::std::string::String {
    fn from(value: ProcessIrOutputId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrOutputId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^out_[a-z0-9_]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^out_[a-z0-9_]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrOutputId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrOutputId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrOutputId {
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
#[doc = "The workbook an xlsx Output writes into: a COPY of the run file of the upload source `source` (compiled to the report deliverable `template`, `input` = that source's run-input name — `operation_kinds.schema.json` `params_report.deliverables[].template` validates the rest). Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrOutputTemplate {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub key: ::std::option::Option<ProcessIrTemplateKey>,
    #[doc = "Absent = `fill` (the deliverable's default)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub mode: ::std::option::Option<ProcessIrOutputTemplateMode>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub note: ::std::option::Option<ProcessIrTemplateNote>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub set: ::std::vec::Vec<ProcessIrTemplateSet>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sheet: ::std::option::Option<ProcessIrOutputTemplateSheet>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sheet_pattern: ::std::option::Option<ProcessIrOutputTemplateSheetPattern>,
    #[doc = "Id of an earlier `upload` source."]
    pub source: ProcessIrElementRef,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub stamp: ::std::option::Option<ProcessIrTemplateStamp>,
}
#[doc = "Absent = `fill` (the deliverable's default)."]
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
pub enum ProcessIrOutputTemplateMode {
    #[serde(rename = "fill")]
    Fill,
    #[serde(rename = "update_by_key")]
    UpdateByKey,
}
impl ::std::fmt::Display for ProcessIrOutputTemplateMode {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Fill => f.write_str("fill"),
            Self::UpdateByKey => f.write_str("update_by_key"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrOutputTemplateMode {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "fill" => Ok(Self::Fill),
            "update_by_key" => Ok(Self::UpdateByKey),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrOutputTemplateMode {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrOutputTemplateMode {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ProcessIrOutputTemplateSheet`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrOutputTemplateSheet(::std::string::String);
impl ::std::ops::Deref for ProcessIrOutputTemplateSheet {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrOutputTemplateSheet> for ::std::string::String {
    fn from(value: ProcessIrOutputTemplateSheet) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrOutputTemplateSheet {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrOutputTemplateSheet {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrOutputTemplateSheet {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrOutputTemplateSheet {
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
#[doc = "`ProcessIrOutputTemplateSheetPattern`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrOutputTemplateSheetPattern(::std::string::String);
impl ::std::ops::Deref for ProcessIrOutputTemplateSheetPattern {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrOutputTemplateSheetPattern> for ::std::string::String {
    fn from(value: ProcessIrOutputTemplateSheetPattern) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrOutputTemplateSheetPattern {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrOutputTemplateSheetPattern {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrOutputTemplateSheetPattern {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrOutputTemplateSheetPattern {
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
#[doc = "A process parameter; `param` is the SAME type as a recording parameter, not redefined (D-2)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrParam {
    pub evidence: ProcessIrEvidenceList,
    pub id: ProcessIrParamId,
    pub param: RecordingParam,
}
#[doc = "`ProcessIrParamId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrParamId(::std::string::String);
impl ::std::ops::Deref for ProcessIrParamId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrParamId> for ::std::string::String {
    fn from(value: ProcessIrParamId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrParamId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^prm_[a-z0-9_]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^prm_[a-z0-9_]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrParamId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrParamId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrParamId {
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
#[doc = "Why an element is pending (D-6). Shared by pending nodes and questions. `nothing_extracted`: no source, step or output was grounded at all; the question sits on the `step` kind and blocks activation. `sample_unbound`: a source has no uploaded sample file bound to it and more than one uploaded file could be it; the question names the uploaded files. `ir_field_ungrounded`: a value leaf written by a model (Rule IR literal, tolerance, amount, date, param default, recipient, channel, output file name) has no evidence in a teacher turn of that skill nor in a sample cell (D-34) — the value is reverted / nulled and the question asks to keep or fix it. `executor_error`: the step failed on the sample for a reason no other value names (not a missing column); the question quotes the executor's message."]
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
pub enum ProcessIrPendingReason {
    #[serde(rename = "rule_not_expressible")]
    RuleNotExpressible,
    #[serde(rename = "rule_needs_values")]
    RuleNeedsValues,
    #[serde(rename = "schema_invalid")]
    SchemaInvalid,
    #[serde(rename = "evidence_missing")]
    EvidenceMissing,
    #[serde(rename = "rule_no_effect")]
    RuleNoEffect,
    #[serde(rename = "column_missing")]
    ColumnMissing,
    #[serde(rename = "business_check_failed")]
    BusinessCheckFailed,
    #[serde(rename = "nothing_extracted")]
    NothingExtracted,
    #[serde(rename = "sample_unbound")]
    SampleUnbound,
    #[serde(rename = "ir_field_ungrounded")]
    IrFieldUngrounded,
    #[serde(rename = "executor_error")]
    ExecutorError,
}
impl ::std::fmt::Display for ProcessIrPendingReason {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::RuleNotExpressible => f.write_str("rule_not_expressible"),
            Self::RuleNeedsValues => f.write_str("rule_needs_values"),
            Self::SchemaInvalid => f.write_str("schema_invalid"),
            Self::EvidenceMissing => f.write_str("evidence_missing"),
            Self::RuleNoEffect => f.write_str("rule_no_effect"),
            Self::ColumnMissing => f.write_str("column_missing"),
            Self::BusinessCheckFailed => f.write_str("business_check_failed"),
            Self::NothingExtracted => f.write_str("nothing_extracted"),
            Self::SampleUnbound => f.write_str("sample_unbound"),
            Self::IrFieldUngrounded => f.write_str("ir_field_ungrounded"),
            Self::ExecutorError => f.write_str("executor_error"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrPendingReason {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "rule_not_expressible" => Ok(Self::RuleNotExpressible),
            "rule_needs_values" => Ok(Self::RuleNeedsValues),
            "schema_invalid" => Ok(Self::SchemaInvalid),
            "evidence_missing" => Ok(Self::EvidenceMissing),
            "rule_no_effect" => Ok(Self::RuleNoEffect),
            "column_missing" => Ok(Self::ColumnMissing),
            "business_check_failed" => Ok(Self::BusinessCheckFailed),
            "nothing_extracted" => Ok(Self::NothingExtracted),
            "sample_unbound" => Ok(Self::SampleUnbound),
            "ir_field_ungrounded" => Ok(Self::IrFieldUngrounded),
            "executor_error" => Ok(Self::ExecutorError),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrPendingReason {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrPendingReason {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ProcessIrQuestion`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrQuestion {
    pub element_id: ProcessIrElementRef,
    pub id: ProcessIrQuestionId,
    pub reason: ProcessIrPendingReason,
    #[doc = "Question shown to the teacher, product language."]
    pub text: ProcessIrQuestionText,
}
#[doc = "`ProcessIrQuestionId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrQuestionId(::std::string::String);
impl ::std::ops::Deref for ProcessIrQuestionId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrQuestionId> for ::std::string::String {
    fn from(value: ProcessIrQuestionId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrQuestionId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^q_[a-z0-9_]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^q_[a-z0-9_]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrQuestionId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrQuestionId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrQuestionId {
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
#[doc = "Question shown to the teacher, product language."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrQuestionText(::std::string::String);
impl ::std::ops::Deref for ProcessIrQuestionText {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrQuestionText> for ::std::string::String {
    fn from(value: ProcessIrQuestionText) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrQuestionText {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrQuestionText {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrQuestionText {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrQuestionText {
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
#[doc = "`ProcessIrReconcileSpec`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrReconcileSpec {
    pub compare_fields: ::std::vec::Vec<ProcessIrColumnName>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub key_normalize: ::std::vec::Vec<ProcessIrKeyNormalizer>,
    #[doc = "Reconciliation key columns; must cover every key column in the evidence (R-7a)."]
    pub keys: ::std::vec::Vec<ProcessIrColumnName>,
    #[doc = "Absolute tolerance; must equal the quoted amount (R-7b)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub tolerance: ::std::option::Option<f64>,
}
#[doc = "Stable display letter of a skill (A…Z, AA…), assigned once in proposal (topological) order and never reused after a removal (D-21). The teacher wires skills by letter (D-26)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrSkillLetter(::std::string::String);
impl ::std::ops::Deref for ProcessIrSkillLetter {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrSkillLetter> for ::std::string::String {
    fn from(value: ProcessIrSkillLetter) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrSkillLetter {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Z]{1,3}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Z]{1,3}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrSkillLetter {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrSkillLetter {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrSkillLetter {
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
#[doc = "Teaching-loop review of one skill element (IR 2.1, D-22). Platform-owned: set only through a typed IrEdit (lock / unlock / invalidate, D-25), never by the model. Invariant enforced by the skill loop (not expressible for every generator): state `locked` ⇒ test_digest, locked_at and locked_by present."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrSkillReview {
    #[doc = "When the teacher locked the skill (UTC ISO 8601)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub locked_at: ::std::option::Option<::chrono::DateTime<::chrono::offset::Utc>>,
    #[doc = "Actor (user id) who locked the skill."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub locked_by: ::std::option::Option<ProcessIrSkillReviewLockedBy>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub stale_reason: ::std::option::Option<ProcessIrSkillStaleReason>,
    pub state: ProcessIrSkillState,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub test_digest: ::std::option::Option<ProcessIrDigest>,
}
#[doc = "Actor (user id) who locked the skill."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrSkillReviewLockedBy(::std::string::String);
impl ::std::ops::Deref for ProcessIrSkillReviewLockedBy {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrSkillReviewLockedBy> for ::std::string::String {
    fn from(value: ProcessIrSkillReviewLockedBy) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrSkillReviewLockedBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrSkillReviewLockedBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrSkillReviewLockedBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrSkillReviewLockedBy {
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
#[doc = "Why a skill left `locked` back to `proposed` (D-22): an explicit unlock, a change of its input frame (propagates downstream like INV-1 stale), or a wiring change of its inputs."]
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
pub enum ProcessIrSkillStaleReason {
    #[serde(rename = "unlocked")]
    Unlocked,
    #[serde(rename = "upstream_changed")]
    UpstreamChanged,
    #[serde(rename = "wiring_changed")]
    WiringChanged,
}
impl ::std::fmt::Display for ProcessIrSkillStaleReason {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Unlocked => f.write_str("unlocked"),
            Self::UpstreamChanged => f.write_str("upstream_changed"),
            Self::WiringChanged => f.write_str("wiring_changed"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrSkillStaleReason {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "unlocked" => Ok(Self::Unlocked),
            "upstream_changed" => Ok(Self::UpstreamChanged),
            "wiring_changed" => Ok(Self::WiringChanged),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrSkillStaleReason {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrSkillStaleReason {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "State of one skill in the teaching loop (D-22): proposed = explained, no test result for the current digest; testing = test table shown, waiting for the teacher; locked = test_digest pinned, immutable to edits aimed at other elements."]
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
pub enum ProcessIrSkillState {
    #[serde(rename = "proposed")]
    Proposed,
    #[serde(rename = "testing")]
    Testing,
    #[serde(rename = "locked")]
    Locked,
}
impl ::std::fmt::Display for ProcessIrSkillState {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Proposed => f.write_str("proposed"),
            Self::Testing => f.write_str("testing"),
            Self::Locked => f.write_str("locked"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrSkillState {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "proposed" => Ok(Self::Proposed),
            "testing" => Ok(Self::Testing),
            "locked" => Ok(Self::Locked),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrSkillState {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrSkillState {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ProcessIrSource`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrSource {
    pub acquire: ProcessIrAcquire,
    #[doc = "Stream headers; they become the injected `RuleIrCol.col` enum for steps reading this source."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub columns: ::std::vec::Vec<ProcessIrColumnName>,
    pub evidence: ProcessIrEvidenceList,
    pub id: ProcessIrSourceId,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub letter: ::std::option::Option<ProcessIrSkillLetter>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub map_over: ::std::option::Option<ProcessIrMapSpec>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub name: ::std::option::Option<ProcessIrLabel>,
    #[doc = "Page-reader profile id (H3, `services/runtime/page_readers/profiles/<id>.json`) of a `device_recording` source that captures a page: the compiler sets it on the device fetch op, so the captured page becomes its one-row read table (H4). Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub page_reader: ::std::option::Option<ProcessIrSourcePageReader>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub review: ::std::option::Option<ProcessIrSkillReview>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sample_file: ::std::option::Option<ProcessIrLabel>,
}
#[doc = "`ProcessIrSourceId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrSourceId(::std::string::String);
impl ::std::ops::Deref for ProcessIrSourceId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrSourceId> for ::std::string::String {
    fn from(value: ProcessIrSourceId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrSourceId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^src_[a-z0-9_]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^src_[a-z0-9_]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrSourceId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrSourceId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrSourceId {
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
#[doc = "Page-reader profile id (H3, `services/runtime/page_readers/profiles/<id>.json`) of a `device_recording` source that captures a page: the compiler sets it on the device fetch op, so the captured page becomes its one-row read table (H4). Platform-composed (spec cowork-sheet-row-enrich, `ai/page_read_plan`): never offered to the model — the request-time schema drops it (`prompts.PLATFORM_COMPOSED_FIELDS`)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrSourcePageReader(::std::string::String);
impl ::std::ops::Deref for ProcessIrSourcePageReader {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrSourcePageReader> for ::std::string::String {
    fn from(value: ProcessIrSourcePageReader) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrSourcePageReader {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z0-9-]{2,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z0-9-]{2,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrSourcePageReader {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrSourcePageReader {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrSourcePageReader {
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
#[doc = "One processing step. `rule` (Rule IR) carries the cleaning logic of kind `clean`; `join` is required for kind `join` and `reconcile` for kind `reconcile` (validator, not expressible here)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrStep {
    pub evidence: ProcessIrEvidenceList,
    pub id: ProcessIrStepId,
    #[doc = "Ids of the sources / steps this step reads, in order."]
    pub inputs: ::std::vec::Vec<ProcessIrElementRef>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub join: ::std::option::Option<ProcessIrJoinSpec>,
    pub kind: ProcessIrStepKind,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub letter: ::std::option::Option<ProcessIrSkillLetter>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub name: ::std::option::Option<ProcessIrLabel>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub reconcile: ::std::option::Option<ProcessIrReconcileSpec>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub review: ::std::option::Option<ProcessIrSkillReview>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub rule: ::std::option::Option<RuleIr>,
}
#[doc = "`ProcessIrStepId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrStepId(::std::string::String);
impl ::std::ops::Deref for ProcessIrStepId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrStepId> for ::std::string::String {
    fn from(value: ProcessIrStepId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrStepId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^stp_[a-z0-9_]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^stp_[a-z0-9_]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrStepId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrStepId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrStepId {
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
#[doc = "`ProcessIrStepKind`"]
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
pub enum ProcessIrStepKind {
    #[serde(rename = "clean")]
    Clean,
    #[serde(rename = "merge_concat")]
    MergeConcat,
    #[serde(rename = "join")]
    Join,
    #[serde(rename = "aggregate")]
    Aggregate,
    #[serde(rename = "reconcile")]
    Reconcile,
}
impl ::std::fmt::Display for ProcessIrStepKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Clean => f.write_str("clean"),
            Self::MergeConcat => f.write_str("merge_concat"),
            Self::Join => f.write_str("join"),
            Self::Aggregate => f.write_str("aggregate"),
            Self::Reconcile => f.write_str("reconcile"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrStepKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "clean" => Ok(Self::Clean),
            "merge_concat" => Ok(Self::MergeConcat),
            "join" => Ok(Self::Join),
            "aggregate" => Ok(Self::Aggregate),
            "reconcile" => Ok(Self::Reconcile),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrStepKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrStepKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Which row a record updates (`update_by_key`): `from` = the frame column holding `r<excel_row>`."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrTemplateKey {
    pub from: ProcessIrTemplateKeyFrom,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub header: ::std::option::Option<::std::string::String>,
    pub kind: ::std::string::String,
}
#[doc = "`ProcessIrTemplateKeyFrom`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrTemplateKeyFrom(::std::string::String);
impl ::std::ops::Deref for ProcessIrTemplateKeyFrom {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrTemplateKeyFrom> for ::std::string::String {
    fn from(value: ProcessIrTemplateKeyFrom) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrTemplateKeyFrom {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrTemplateKeyFrom {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrTemplateKeyFrom {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrTemplateKeyFrom {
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
#[doc = "Note column (✅/⚠/❌ per row); `create` adds it after the last header when absent."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrTemplateNote {
    #[doc = "Absent = false."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub create: ::std::option::Option<bool>,
    pub header: ProcessIrTemplateNoteHeader,
}
#[doc = "`ProcessIrTemplateNoteHeader`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrTemplateNoteHeader(::std::string::String);
impl ::std::ops::Deref for ProcessIrTemplateNoteHeader {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrTemplateNoteHeader> for ::std::string::String {
    fn from(value: ProcessIrTemplateNoteHeader) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrTemplateNoteHeader {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrTemplateNoteHeader {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrTemplateNoteHeader {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrTemplateNoteHeader {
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
#[doc = "One cell per row: column `header` ← frame field `from` (+ its `__approx`/`__reason` columns); `label` = the diff label."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrTemplateSet {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub approx_from: ::std::option::Option<ProcessIrTemplateSetApproxFrom>,
    pub from: ProcessIrTemplateSetFrom,
    pub header: ProcessIrTemplateSetHeader,
    #[doc = "`text` ⇒ the cell is written as text (no number rules, formula-guarded); absent ⇒ number."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub kind: ::std::option::Option<ProcessIrTemplateSetKind>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub label: ::std::option::Option<ProcessIrTemplateSetLabel>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub reason_from: ::std::option::Option<ProcessIrTemplateSetReasonFrom>,
}
#[doc = "`ProcessIrTemplateSetApproxFrom`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrTemplateSetApproxFrom(::std::string::String);
impl ::std::ops::Deref for ProcessIrTemplateSetApproxFrom {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrTemplateSetApproxFrom> for ::std::string::String {
    fn from(value: ProcessIrTemplateSetApproxFrom) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrTemplateSetApproxFrom {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrTemplateSetApproxFrom {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrTemplateSetApproxFrom {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrTemplateSetApproxFrom {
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
#[doc = "`ProcessIrTemplateSetFrom`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrTemplateSetFrom(::std::string::String);
impl ::std::ops::Deref for ProcessIrTemplateSetFrom {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrTemplateSetFrom> for ::std::string::String {
    fn from(value: ProcessIrTemplateSetFrom) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrTemplateSetFrom {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrTemplateSetFrom {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrTemplateSetFrom {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrTemplateSetFrom {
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
#[doc = "`ProcessIrTemplateSetHeader`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrTemplateSetHeader(::std::string::String);
impl ::std::ops::Deref for ProcessIrTemplateSetHeader {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrTemplateSetHeader> for ::std::string::String {
    fn from(value: ProcessIrTemplateSetHeader) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrTemplateSetHeader {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrTemplateSetHeader {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrTemplateSetHeader {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrTemplateSetHeader {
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
#[doc = "`text` ⇒ the cell is written as text (no number rules, formula-guarded); absent ⇒ number."]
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
pub enum ProcessIrTemplateSetKind {
    #[serde(rename = "number")]
    Number,
    #[serde(rename = "text")]
    Text,
}
impl ::std::fmt::Display for ProcessIrTemplateSetKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Number => f.write_str("number"),
            Self::Text => f.write_str("text"),
        }
    }
}
impl ::std::str::FromStr for ProcessIrTemplateSetKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "number" => Ok(Self::Number),
            "text" => Ok(Self::Text),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrTemplateSetKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrTemplateSetKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`ProcessIrTemplateSetLabel`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrTemplateSetLabel(::std::string::String);
impl ::std::ops::Deref for ProcessIrTemplateSetLabel {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrTemplateSetLabel> for ::std::string::String {
    fn from(value: ProcessIrTemplateSetLabel) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrTemplateSetLabel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrTemplateSetLabel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrTemplateSetLabel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrTemplateSetLabel {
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
#[doc = "`ProcessIrTemplateSetReasonFrom`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrTemplateSetReasonFrom(::std::string::String);
impl ::std::ops::Deref for ProcessIrTemplateSetReasonFrom {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrTemplateSetReasonFrom> for ::std::string::String {
    fn from(value: ProcessIrTemplateSetReasonFrom) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrTemplateSetReasonFrom {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrTemplateSetReasonFrom {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrTemplateSetReasonFrom {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrTemplateSetReasonFrom {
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
#[doc = "Time column stamped when at least one number of the row was written."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrTemplateStamp {
    pub header: ProcessIrTemplateStampHeader,
}
#[doc = "`ProcessIrTemplateStampHeader`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrTemplateStampHeader(::std::string::String);
impl ::std::ops::Deref for ProcessIrTemplateStampHeader {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrTemplateStampHeader> for ::std::string::String {
    fn from(value: ProcessIrTemplateStampHeader) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrTemplateStampHeader {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrTemplateStampHeader {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrTemplateStampHeader {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrTemplateStampHeader {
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
#[doc = "`ProcessIrTurnEvidence`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct ProcessIrTurnEvidence {
    #[doc = "Exclusive end offset (start + len(quote)). Computed by the IR assembler, never by the model."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub end: ::std::option::Option<u64>,
    #[doc = "Verbatim substring of that turn's redacted instruction text (never of a pasted data block — `ir_evidence_in_data`)."]
    pub quote: ProcessIrTurnEvidenceQuote,
    #[doc = "Character offset of `quote` in the redacted instruction text. Computed by the IR assembler, never by the model."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub start: ::std::option::Option<u64>,
    #[doc = "Index of the chat turn whose instruction text is quoted."]
    pub turn: u64,
}
#[doc = "Verbatim substring of that turn's redacted instruction text (never of a pasted data block — `ir_evidence_in_data`)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct ProcessIrTurnEvidenceQuote(::std::string::String);
impl ::std::ops::Deref for ProcessIrTurnEvidenceQuote {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<ProcessIrTurnEvidenceQuote> for ::std::string::String {
    fn from(value: ProcessIrTurnEvidenceQuote) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for ProcessIrTurnEvidenceQuote {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for ProcessIrTurnEvidenceQuote {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for ProcessIrTurnEvidenceQuote {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for ProcessIrTurnEvidenceQuote {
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
#[doc = "`RecordingParam`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RecordingParam {
    #[doc = "Which recorded step receives the value. A parameter with neither `bind` nor `check` is refused (validator: it would do nothing)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub bind: ::std::option::Option<RecordingParamBind>,
    #[doc = "Account check (R-8): the value read from the page at `step_seq` must satisfy `op` against this parameter's value, else the replay stops with `account_mismatch` before any download."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub check: ::std::option::Option<RecordingParamCheck>,
    #[doc = "`fixed`: the value always used. `runtime`: pre-filled in the run form. `relative`: a RecordingParamRelative resolved at each firing in the schedule's time zone (Q2 default for `date_from`/`date_to` = last month: `M-1:SOM` / `M-1:EOM`). `iterate`: unused — the value comes from the map's param-set row."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub default: ::std::option::Option<RecordingParamDefault>,
    #[doc = "Allowed values when `type` = `enum` (required non-empty then; validator). A value outside the list is `param_invalid`."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub enum_values: ::std::option::Option<::std::vec::Vec<RecordingParamEnumValuesItem>>,
    #[doc = "Output format typed into the page for `date` / `datetime` (`dd/MM/yyyy`, `dd/MM/yyyy HH:mm`); ignored for other types. Values travel ISO 8601 and are formatted only when substituted into the step."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub format: ::std::option::Option<RecordingParamFormat>,
    #[doc = "Machine name, ASCII identifier — new keys are snake_case (rules §13.1 — never a transliterated label); upper-case letters are accepted only so legacy placeholder keys such as `from_Date` stay readable and editable (spec teach-recorded-workflow-e2e D-19, S1-I). Becomes the workflow input name and the `{{key}}` placeholder of the bound step."]
    pub key: RecordingParamKey,
    #[doc = "Display label in the product language (`Từ ngày`)."]
    pub label: RecordingParamLabel,
    #[doc = "Inclusive upper bound for `number` / `integer`."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max: ::std::option::Option<f64>,
    #[doc = "Inclusive lower bound for `number` / `integer`."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub min: ::std::option::Option<f64>,
    pub mode: RecordingParamMode,
    pub required: bool,
    #[serde(rename = "type")]
    pub type_: RecordingParamType,
}
#[doc = "`RecordingParamBind`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RecordingParamBind {
    #[doc = "Which attribute of the step is substituted: the typed/selected `value`, or the `url` of a navigate step."]
    pub field: RecordingParamBindField,
    #[doc = "`seq` of the recorded step (stable within one recording version; a new version re-validates every bind)."]
    pub step_seq: u64,
}
#[doc = "Which attribute of the step is substituted: the typed/selected `value`, or the `url` of a navigate step."]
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
pub enum RecordingParamBindField {
    #[serde(rename = "value")]
    Value,
    #[serde(rename = "url")]
    Url,
}
impl ::std::fmt::Display for RecordingParamBindField {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Value => f.write_str("value"),
            Self::Url => f.write_str("url"),
        }
    }
}
impl ::std::str::FromStr for RecordingParamBindField {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "value" => Ok(Self::Value),
            "url" => Ok(Self::Url),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamBindField {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamBindField {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`RecordingParamCheck`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RecordingParamCheck {
    #[doc = "Comparison after trimming and Unicode NFC normalisation; case-sensitive."]
    pub op: RecordingParamCheckOp,
    #[doc = "`seq` of a read step after the sign-in boundary whose text is compared."]
    pub step_seq: u64,
}
#[doc = "Comparison after trimming and Unicode NFC normalisation; case-sensitive."]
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
pub enum RecordingParamCheckOp {
    #[serde(rename = "equals")]
    Equals,
    #[serde(rename = "contains")]
    Contains,
}
impl ::std::fmt::Display for RecordingParamCheckOp {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Equals => f.write_str("equals"),
            Self::Contains => f.write_str("contains"),
        }
    }
}
impl ::std::str::FromStr for RecordingParamCheckOp {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "equals" => Ok(Self::Equals),
            "contains" => Ok(Self::Contains),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamCheckOp {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamCheckOp {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`fixed`: the value always used. `runtime`: pre-filled in the run form. `relative`: a RecordingParamRelative resolved at each firing in the schedule's time zone (Q2 default for `date_from`/`date_to` = last month: `M-1:SOM` / `M-1:EOM`). `iterate`: unused — the value comes from the map's param-set row."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum RecordingParamDefault {
    String(RecordingParamDefaultString),
    Number(f64),
    Boolean(bool),
    RecordingParamRelative(RecordingParamRelative),
    Null,
}
impl ::std::convert::From<RecordingParamDefaultString> for RecordingParamDefault {
    fn from(value: RecordingParamDefaultString) -> Self {
        Self::String(value)
    }
}
impl ::std::convert::From<f64> for RecordingParamDefault {
    fn from(value: f64) -> Self {
        Self::Number(value)
    }
}
impl ::std::convert::From<bool> for RecordingParamDefault {
    fn from(value: bool) -> Self {
        Self::Boolean(value)
    }
}
impl ::std::convert::From<RecordingParamRelative> for RecordingParamDefault {
    fn from(value: RecordingParamRelative) -> Self {
        Self::RecordingParamRelative(value)
    }
}
#[doc = "`RecordingParamDefaultString`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct RecordingParamDefaultString(::std::string::String);
impl ::std::ops::Deref for RecordingParamDefaultString {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<RecordingParamDefaultString> for ::std::string::String {
    fn from(value: RecordingParamDefaultString) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for RecordingParamDefaultString {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 512usize {
            return Err("longer than 512 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamDefaultString {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamDefaultString {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for RecordingParamDefaultString {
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
#[doc = "`RecordingParamEnumValuesItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct RecordingParamEnumValuesItem(::std::string::String);
impl ::std::ops::Deref for RecordingParamEnumValuesItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<RecordingParamEnumValuesItem> for ::std::string::String {
    fn from(value: RecordingParamEnumValuesItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for RecordingParamEnumValuesItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 200usize {
            return Err("longer than 200 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamEnumValuesItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamEnumValuesItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for RecordingParamEnumValuesItem {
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
#[doc = "Declared at teach time (proposed from the sample file the person attached, editable). The diff is deterministic (spec D-6)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct RecordingParamExpectations {
    #[doc = "True when every parameter with a `check` must pass for the replay to pass."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub account_check: ::std::option::Option<bool>,
    #[doc = "Kind of the downloaded file; null = not checked."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub file_kind: ::std::option::Option<RecordingParamExpectationsFileKind>,
    #[doc = "Header names that must be present after `load_download_frame` (exact match after trim)."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub required_columns: ::std::vec::Vec<RecordingParamExpectationsRequiredColumnsItem>,
    #[doc = "Inclusive bounds on data rows; a null bound is open."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub row_range: ::std::option::Option<RecordingParamExpectationsRowRange>,
}
#[doc = "Kind of the downloaded file; null = not checked."]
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
pub enum RecordingParamExpectationsFileKind {
    #[serde(rename = "xlsx")]
    Xlsx,
    #[serde(rename = "xls")]
    Xls,
    #[serde(rename = "csv")]
    Csv,
    #[serde(rename = "pdf")]
    Pdf,
    #[serde(rename = "json")]
    Json,
}
impl ::std::fmt::Display for RecordingParamExpectationsFileKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Xlsx => f.write_str("xlsx"),
            Self::Xls => f.write_str("xls"),
            Self::Csv => f.write_str("csv"),
            Self::Pdf => f.write_str("pdf"),
            Self::Json => f.write_str("json"),
        }
    }
}
impl ::std::str::FromStr for RecordingParamExpectationsFileKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "xlsx" => Ok(Self::Xlsx),
            "xls" => Ok(Self::Xls),
            "csv" => Ok(Self::Csv),
            "pdf" => Ok(Self::Pdf),
            "json" => Ok(Self::Json),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamExpectationsFileKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamExpectationsFileKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`RecordingParamExpectationsRequiredColumnsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct RecordingParamExpectationsRequiredColumnsItem(::std::string::String);
impl ::std::ops::Deref for RecordingParamExpectationsRequiredColumnsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<RecordingParamExpectationsRequiredColumnsItem> for ::std::string::String {
    fn from(value: RecordingParamExpectationsRequiredColumnsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for RecordingParamExpectationsRequiredColumnsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 200usize {
            return Err("longer than 200 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamExpectationsRequiredColumnsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for RecordingParamExpectationsRequiredColumnsItem
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for RecordingParamExpectationsRequiredColumnsItem {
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
#[doc = "`RecordingParamExpectationsRowRange`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct RecordingParamExpectationsRowRange {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max: ::std::option::Option<u64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub min: ::std::option::Option<u64>,
}
#[doc = "Output format typed into the page for `date` / `datetime` (`dd/MM/yyyy`, `dd/MM/yyyy HH:mm`); ignored for other types. Values travel ISO 8601 and are formatted only when substituted into the step."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct RecordingParamFormat(::std::string::String);
impl ::std::ops::Deref for RecordingParamFormat {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<RecordingParamFormat> for ::std::string::String {
    fn from(value: RecordingParamFormat) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for RecordingParamFormat {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 32usize {
            return Err("longer than 32 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamFormat {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamFormat {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for RecordingParamFormat {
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
#[doc = "Machine name, ASCII identifier — new keys are snake_case (rules §13.1 — never a transliterated label); upper-case letters are accepted only so legacy placeholder keys such as `from_Date` stay readable and editable (spec teach-recorded-workflow-e2e D-19, S1-I). Becomes the workflow input name and the `{{key}}` placeholder of the bound step."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct RecordingParamKey(::std::string::String);
impl ::std::ops::Deref for RecordingParamKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<RecordingParamKey> for ::std::string::String {
    fn from(value: RecordingParamKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for RecordingParamKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[A-Za-z][A-Za-z0-9_]{0,63}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z][A-Za-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for RecordingParamKey {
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
#[doc = "Display label in the product language (`Từ ngày`)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct RecordingParamLabel(::std::string::String);
impl ::std::ops::Deref for RecordingParamLabel {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<RecordingParamLabel> for ::std::string::String {
    fn from(value: RecordingParamLabel) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for RecordingParamLabel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 120usize {
            return Err("longer than 120 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamLabel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamLabel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for RecordingParamLabel {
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
#[doc = "Where the value comes from: `fixed` = `default`, always · `runtime` = the person / the run input · `relative` = a date descriptor resolved per firing · `iterate` = one row of the map step's param set (R-7)."]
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
pub enum RecordingParamMode {
    #[serde(rename = "fixed")]
    Fixed,
    #[serde(rename = "runtime")]
    Runtime,
    #[serde(rename = "relative")]
    Relative,
    #[serde(rename = "iterate")]
    Iterate,
}
impl ::std::fmt::Display for RecordingParamMode {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Fixed => f.write_str("fixed"),
            Self::Runtime => f.write_str("runtime"),
            Self::Relative => f.write_str("relative"),
            Self::Iterate => f.write_str("iterate"),
        }
    }
}
impl ::std::str::FromStr for RecordingParamMode {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "fixed" => Ok(Self::Fixed),
            "runtime" => Ok(Self::Runtime),
            "relative" => Ok(Self::Relative),
            "iterate" => Ok(Self::Iterate),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamMode {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamMode {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`RecordingParamRelative`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RecordingParamRelative {
    #[doc = "Grammar of `services/runtime/relative_date.py`: `<UNIT D|W|M|Y><±N>[:ANCHOR]` plus the aliases of `recording_params._RELATIVE_ALIASES`. Last month = `M-1:SOM` … `M-1:EOM`."]
    pub relative: RecordingParamRelativeRelative,
}
#[doc = "Grammar of `services/runtime/relative_date.py`: `<UNIT D|W|M|Y><±N>[:ANCHOR]` plus the aliases of `recording_params._RELATIVE_ALIASES`. Last month = `M-1:SOM` … `M-1:EOM`."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct RecordingParamRelativeRelative(::std::string::String);
impl ::std::ops::Deref for RecordingParamRelativeRelative {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<RecordingParamRelativeRelative> for ::std::string::String {
    fn from(value: RecordingParamRelativeRelative) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for RecordingParamRelativeRelative {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> = ::std::sync::LazyLock::new(
            || {
                :: regress :: Regex :: new ("^(TODAY|YESTERDAY|MTD|WTD|YTD|[DWMY]([+-]?[0-9]+)?(:(SOM|EOM|SOY|EOY|SOW|EOW))?)$") . unwrap ()
            },
        );
        if PATTERN.find(value).is_none() {
            return Err ("doesn't match pattern \"^(TODAY|YESTERDAY|MTD|WTD|YTD|[DWMY]([+-]?[0-9]+)?(:(SOM|EOM|SOY|EOY|SOW|EOW))?)$\"" . into ()) ;
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamRelativeRelative {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamRelativeRelative {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for RecordingParamRelativeRelative {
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
#[doc = "Typed dynamic-parameter schema of ONE recording (spec teach-recorded-workflow-e2e D-5, R-5) — stored in `skill_recordings.dynamic_param_config` (JSONB, no new column) and served by `GET/PUT /recordings/{recording_id}/params`. ONE validator owns it (`services/runtime/recording_params.py`); the run form, the schedule, the chat form card and the map step all read this same object, so a parameter is typed once and checked in one place. `schema_version` 2 is this shape; the validator still READS the legacy v1 shape (`params[] = {key, mode: fixed|runtime|relative, value?, relative?}` or a bare list of names) and upgrades it on the next write. Values are business data (dates, branch codes, expected account labels) — never a password, OTP or captcha: sign-in is done by the person in their own browser (R-8) and a recording never stores the value of a password field."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RecordingParamSchema {
    #[doc = "What a correct test replay (R-6) produces. The deterministic diff expected ↔ actual is computed from this; null = only 'every step ran' is checked."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub expectations: ::std::option::Option<RecordingParamExpectations>,
    #[doc = "Declared parameters, in display order. `key` is unique within the array (validator, not expressible here)."]
    pub params: ::std::vec::Vec<RecordingParam>,
    #[doc = "Shape version. 2 = typed (this file)."]
    pub schema_version: ::serde_json::Value,
}
#[doc = "Server checks (one place): text ≤ 512 chars, no control characters · number/integer with optional min/max · date/datetime ISO 8601 in, `format` out · enum ∈ enum_values · boolean true/false. `number` and `datetime` are also added to the chat card FIELD_TYPES (T-2)."]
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
pub enum RecordingParamType {
    #[serde(rename = "text")]
    Text,
    #[serde(rename = "number")]
    Number,
    #[serde(rename = "integer")]
    Integer,
    #[serde(rename = "date")]
    Date,
    #[serde(rename = "datetime")]
    Datetime,
    #[serde(rename = "enum")]
    Enum,
    #[serde(rename = "boolean")]
    Boolean,
}
impl ::std::fmt::Display for RecordingParamType {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Text => f.write_str("text"),
            Self::Number => f.write_str("number"),
            Self::Integer => f.write_str("integer"),
            Self::Date => f.write_str("date"),
            Self::Datetime => f.write_str("datetime"),
            Self::Enum => f.write_str("enum"),
            Self::Boolean => f.write_str("boolean"),
        }
    }
}
impl ::std::str::FromStr for RecordingParamType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "text" => Ok(Self::Text),
            "number" => Ok(Self::Number),
            "integer" => Ok(Self::Integer),
            "date" => Ok(Self::Date),
            "datetime" => Ok(Self::Datetime),
            "enum" => Ok(Self::Enum),
            "boolean" => Ok(Self::Boolean),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RecordingParamType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RecordingParamType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Rule IR (spec teach-compose-v2 R-2, D-3) — a CLOSED, typed AST for one cleaning rule of a teach session: an ordered list of row steps whose conditions and expressions are built only from the node kinds below. The LLM fills this shape; it never writes a predicate string. The deterministic Rule IR compiler (D-4) lowers it onto the EXISTING executor vocabulary (transform rules keep_rows/drop_rows/rename/derive/normalize/dedupe/select, op aggregate; expression engine incl. dt_add_days and the run_date context). Column names and normalizer names are plain strings here: the request-time schema sent to the model narrows `RuleIrCol.col` to the stream's headers and `RuleIrNormalize.normalizer` to the executor's normalizer table (injected enums). `clamp` is `max(min(…))`; there is no separate node. Adding a node kind is a contract change plus a short ADR (D-19). Every object is closed (`additionalProperties: false`) — asserted by services/tests/test_process_ir_schema.py."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIr {
    #[doc = "Row steps applied IN THIS ORDER (transform / aggregate interleave as written — D-4)."]
    pub steps: ::std::vec::Vec<RuleIrRowStep>,
}
#[doc = "Mirrors the executor aggregate `func` vocabulary (operations/aggregate.py)."]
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
pub enum RuleIrAggFn {
    #[serde(rename = "sum")]
    Sum,
    #[serde(rename = "count")]
    Count,
    #[serde(rename = "mean")]
    Mean,
    #[serde(rename = "min")]
    Min,
    #[serde(rename = "max")]
    Max,
    #[serde(rename = "nunique")]
    Nunique,
    #[serde(rename = "first")]
    First,
    #[serde(rename = "last")]
    Last,
}
impl ::std::fmt::Display for RuleIrAggFn {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Sum => f.write_str("sum"),
            Self::Count => f.write_str("count"),
            Self::Mean => f.write_str("mean"),
            Self::Min => f.write_str("min"),
            Self::Max => f.write_str("max"),
            Self::Nunique => f.write_str("nunique"),
            Self::First => f.write_str("first"),
            Self::Last => f.write_str("last"),
        }
    }
}
impl ::std::str::FromStr for RuleIrAggFn {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "sum" => Ok(Self::Sum),
            "count" => Ok(Self::Count),
            "mean" => Ok(Self::Mean),
            "min" => Ok(Self::Min),
            "max" => Ok(Self::Max),
            "nunique" => Ok(Self::Nunique),
            "first" => Ok(Self::First),
            "last" => Ok(Self::Last),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RuleIrAggFn {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RuleIrAggFn {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`RuleIrAggregate`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrAggregate {
    pub aggregate: RuleIrAggregateSpec,
}
#[doc = "`RuleIrAggregateSpec`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrAggregateSpec {
    #[doc = "Grouping columns; empty = one global row."]
    pub group_by: ::std::vec::Vec<RuleIrColumnName>,
    pub measures: ::std::vec::Vec<RuleIrMeasure>,
}
#[doc = "`RuleIrAnd`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrAnd {
    pub and: ::std::vec::Vec<RuleIrCond>,
}
#[doc = "`RuleIrArith`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrArith {
    #[doc = "Folded left to right: sub(a, b, c) = (a − b) − c."]
    pub args: ::std::vec::Vec<RuleIrExpr>,
    pub op: RuleIrArithOp,
}
#[doc = "`RuleIrArithOp`"]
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
pub enum RuleIrArithOp {
    #[serde(rename = "add")]
    Add,
    #[serde(rename = "sub")]
    Sub,
    #[serde(rename = "mul")]
    Mul,
    #[serde(rename = "div")]
    Div,
}
impl ::std::fmt::Display for RuleIrArithOp {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Add => f.write_str("add"),
            Self::Sub => f.write_str("sub"),
            Self::Mul => f.write_str("mul"),
            Self::Div => f.write_str("div"),
        }
    }
}
impl ::std::str::FromStr for RuleIrArithOp {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "add" => Ok(Self::Add),
            "sub" => Ok(Self::Sub),
            "mul" => Ok(Self::Mul),
            "div" => Ok(Self::Div),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RuleIrArithOp {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RuleIrArithOp {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Binary comparison. For `in`, `right` is a `lit` holding a list."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrCmp {
    pub cmp: RuleIrCmpOp,
    pub left: RuleIrExpr,
    pub right: RuleIrExpr,
}
#[doc = "`RuleIrCmpOp`"]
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
pub enum RuleIrCmpOp {
    #[serde(rename = "eq")]
    Eq,
    #[serde(rename = "ne")]
    Ne,
    #[serde(rename = "gt")]
    Gt,
    #[serde(rename = "ge")]
    Ge,
    #[serde(rename = "lt")]
    Lt,
    #[serde(rename = "le")]
    Le,
    #[serde(rename = "contains")]
    Contains,
    #[serde(rename = "in")]
    In,
}
impl ::std::fmt::Display for RuleIrCmpOp {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Eq => f.write_str("eq"),
            Self::Ne => f.write_str("ne"),
            Self::Gt => f.write_str("gt"),
            Self::Ge => f.write_str("ge"),
            Self::Lt => f.write_str("lt"),
            Self::Le => f.write_str("le"),
            Self::Contains => f.write_str("contains"),
            Self::In => f.write_str("in"),
        }
    }
}
impl ::std::str::FromStr for RuleIrCmpOp {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "eq" => Ok(Self::Eq),
            "ne" => Ok(Self::Ne),
            "gt" => Ok(Self::Gt),
            "ge" => Ok(Self::Ge),
            "lt" => Ok(Self::Lt),
            "le" => Ok(Self::Le),
            "contains" => Ok(Self::Contains),
            "in" => Ok(Self::In),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RuleIrCmpOp {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RuleIrCmpOp {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`RuleIrCol`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrCol {
    pub col: RuleIrColumnName,
}
#[doc = "A column header of the stream. Narrowed to an enum of the stream's headers in the request-time schema."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct RuleIrColumnName(::std::string::String);
impl ::std::ops::Deref for RuleIrColumnName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<RuleIrColumnName> for ::std::string::String {
    fn from(value: RuleIrColumnName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for RuleIrColumnName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for RuleIrColumnName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RuleIrColumnName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for RuleIrColumnName {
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
#[doc = "A boolean condition. Exactly one node kind per object."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum RuleIrCond {
    Cmp(::std::boxed::Box<RuleIrCmp>),
    Test(RuleIrTest),
    And(RuleIrAnd),
    Or(RuleIrOr),
    Not(RuleIrNot),
}
impl ::std::convert::From<::std::boxed::Box<RuleIrCmp>> for RuleIrCond {
    fn from(value: ::std::boxed::Box<RuleIrCmp>) -> Self {
        Self::Cmp(value)
    }
}
impl ::std::convert::From<RuleIrTest> for RuleIrCond {
    fn from(value: RuleIrTest) -> Self {
        Self::Test(value)
    }
}
impl ::std::convert::From<RuleIrAnd> for RuleIrCond {
    fn from(value: RuleIrAnd) -> Self {
        Self::And(value)
    }
}
impl ::std::convert::From<RuleIrOr> for RuleIrCond {
    fn from(value: RuleIrOr) -> Self {
        Self::Or(value)
    }
}
impl ::std::convert::From<RuleIrNot> for RuleIrCond {
    fn from(value: RuleIrNot) -> Self {
        Self::Not(value)
    }
}
#[doc = "`RuleIrDateAdd`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrDateAdd {
    pub date_add: RuleIrDateAddArgs,
}
#[doc = "`RuleIrDateAddArgs`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrDateAddArgs {
    #[doc = "Signed day offset (lowered to dt_add_days)."]
    pub days: i64,
    pub x: ::std::boxed::Box<RuleIrExpr>,
}
#[doc = "`RuleIrDedupe`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrDedupe {
    pub dedupe: RuleIrDedupeSpec,
}
#[doc = "`RuleIrDedupeKeep`"]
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
pub enum RuleIrDedupeKeep {
    #[serde(rename = "first")]
    First,
    #[serde(rename = "last")]
    Last,
}
impl ::std::fmt::Display for RuleIrDedupeKeep {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::First => f.write_str("first"),
            Self::Last => f.write_str("last"),
        }
    }
}
impl ::std::str::FromStr for RuleIrDedupeKeep {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "first" => Ok(Self::First),
            "last" => Ok(Self::Last),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RuleIrDedupeKeep {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RuleIrDedupeKeep {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`RuleIrDedupeSpec`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrDedupeSpec {
    pub keep: RuleIrDedupeKeep,
    #[doc = "Key columns; empty = whole row."]
    pub keys: ::std::vec::Vec<RuleIrColumnName>,
}
#[doc = "`RuleIrDerive`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrDerive {
    pub derive: RuleIrDeriveSpec,
}
#[doc = "`as` = target column (new or overwritten)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrDeriveSpec {
    #[serde(rename = "as")]
    pub as_: RuleIrColumnName,
    pub expr: RuleIrExpr,
}
#[doc = "`RuleIrDropRows`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrDropRows {
    pub drop_rows: RuleIrCond,
}
#[doc = "A value expression. Exactly one node kind per object."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum RuleIrExpr {
    Col(RuleIrCol),
    Lit(RuleIrLit),
    RunDate(RuleIrRunDate),
    DateAdd(RuleIrDateAdd),
    Arith(RuleIrArith),
    MinMax(RuleIrMinMax),
    If(RuleIrIf),
}
impl ::std::convert::From<RuleIrCol> for RuleIrExpr {
    fn from(value: RuleIrCol) -> Self {
        Self::Col(value)
    }
}
impl ::std::convert::From<RuleIrLit> for RuleIrExpr {
    fn from(value: RuleIrLit) -> Self {
        Self::Lit(value)
    }
}
impl ::std::convert::From<RuleIrRunDate> for RuleIrExpr {
    fn from(value: RuleIrRunDate) -> Self {
        Self::RunDate(value)
    }
}
impl ::std::convert::From<RuleIrDateAdd> for RuleIrExpr {
    fn from(value: RuleIrDateAdd) -> Self {
        Self::DateAdd(value)
    }
}
impl ::std::convert::From<RuleIrArith> for RuleIrExpr {
    fn from(value: RuleIrArith) -> Self {
        Self::Arith(value)
    }
}
impl ::std::convert::From<RuleIrMinMax> for RuleIrExpr {
    fn from(value: RuleIrMinMax) -> Self {
        Self::MinMax(value)
    }
}
impl ::std::convert::From<RuleIrIf> for RuleIrExpr {
    fn from(value: RuleIrIf) -> Self {
        Self::If(value)
    }
}
#[doc = "`RuleIrIf`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrIf {
    #[serde(rename = "else")]
    pub else_: ::std::boxed::Box<RuleIrExpr>,
    #[serde(rename = "if")]
    pub if_: RuleIrCond,
    pub then: ::std::boxed::Box<RuleIrExpr>,
}
#[doc = "`RuleIrKeepRows`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrKeepRows {
    pub keep_rows: RuleIrCond,
}
#[doc = "`RuleIrLit`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrLit {
    pub lit: RuleIrLitValue,
}
#[doc = "A literal: number, string, boolean, or a list of numbers/strings (the right-hand side of `in`)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum RuleIrLitValue {
    Number(f64),
    String(::std::string::String),
    Boolean(bool),
    Array(::std::vec::Vec<RuleIrScalar>),
}
impl ::std::convert::From<f64> for RuleIrLitValue {
    fn from(value: f64) -> Self {
        Self::Number(value)
    }
}
impl ::std::convert::From<bool> for RuleIrLitValue {
    fn from(value: bool) -> Self {
        Self::Boolean(value)
    }
}
impl ::std::convert::From<::std::vec::Vec<RuleIrScalar>> for RuleIrLitValue {
    fn from(value: ::std::vec::Vec<RuleIrScalar>) -> Self {
        Self::Array(value)
    }
}
#[doc = "`RuleIrMeasure`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrMeasure {
    #[serde(rename = "as")]
    pub as_: RuleIrColumnName,
    pub col: RuleIrColumnName,
    #[serde(rename = "fn")]
    pub fn_: RuleIrAggFn,
}
#[doc = "`RuleIrMinMax`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrMinMax {
    pub args: ::std::vec::Vec<RuleIrExpr>,
    #[serde(rename = "fn")]
    pub fn_: RuleIrMinMaxFn,
}
#[doc = "`RuleIrMinMaxFn`"]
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
pub enum RuleIrMinMaxFn {
    #[serde(rename = "min")]
    Min,
    #[serde(rename = "max")]
    Max,
}
impl ::std::fmt::Display for RuleIrMinMaxFn {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Min => f.write_str("min"),
            Self::Max => f.write_str("max"),
        }
    }
}
impl ::std::str::FromStr for RuleIrMinMaxFn {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "min" => Ok(Self::Min),
            "max" => Ok(Self::Max),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RuleIrMinMaxFn {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RuleIrMinMaxFn {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`RuleIrNormalize`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrNormalize {
    pub normalize: RuleIrNormalizeSpec,
}
#[doc = "Normalize one column with one executor normalizer; `as` omitted = in place."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrNormalizeSpec {
    #[serde(rename = "as", skip_serializing_if = "::std::option::Option::is_none")]
    pub as_: ::std::option::Option<RuleIrColumnName>,
    pub column: RuleIrColumnName,
    #[doc = "Executor normalizer name. Narrowed to the executor's normalizer table in the request-time schema; a name outside it is a business-check question (D-8), never silently dropped."]
    pub normalizer: RuleIrNormalizeSpecNormalizer,
}
#[doc = "Executor normalizer name. Narrowed to the executor's normalizer table in the request-time schema; a name outside it is a business-check question (D-8), never silently dropped."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct RuleIrNormalizeSpecNormalizer(::std::string::String);
impl ::std::ops::Deref for RuleIrNormalizeSpecNormalizer {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<RuleIrNormalizeSpecNormalizer> for ::std::string::String {
    fn from(value: RuleIrNormalizeSpecNormalizer) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for RuleIrNormalizeSpecNormalizer {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for RuleIrNormalizeSpecNormalizer {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RuleIrNormalizeSpecNormalizer {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for RuleIrNormalizeSpecNormalizer {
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
#[doc = "`RuleIrNot`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrNot {
    pub not: ::std::boxed::Box<RuleIrCond>,
}
#[doc = "`RuleIrOr`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrOr {
    pub or: ::std::vec::Vec<RuleIrCond>,
}
#[doc = "`RuleIrRename`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrRename {
    pub rename: ::std::vec::Vec<RuleIrRenamePair>,
}
#[doc = "`RuleIrRenamePair`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrRenamePair {
    pub from: RuleIrColumnName,
    pub to: RuleIrColumnName,
}
#[doc = "One row step. Exactly one step kind per object."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum RuleIrRowStep {
    KeepRows(RuleIrKeepRows),
    DropRows(RuleIrDropRows),
    SelectColumns(RuleIrSelectColumns),
    Rename(RuleIrRename),
    Derive(RuleIrDerive),
    Normalize(RuleIrNormalize),
    Dedupe(RuleIrDedupe),
    Aggregate(RuleIrAggregate),
}
impl ::std::convert::From<RuleIrKeepRows> for RuleIrRowStep {
    fn from(value: RuleIrKeepRows) -> Self {
        Self::KeepRows(value)
    }
}
impl ::std::convert::From<RuleIrDropRows> for RuleIrRowStep {
    fn from(value: RuleIrDropRows) -> Self {
        Self::DropRows(value)
    }
}
impl ::std::convert::From<RuleIrSelectColumns> for RuleIrRowStep {
    fn from(value: RuleIrSelectColumns) -> Self {
        Self::SelectColumns(value)
    }
}
impl ::std::convert::From<RuleIrRename> for RuleIrRowStep {
    fn from(value: RuleIrRename) -> Self {
        Self::Rename(value)
    }
}
impl ::std::convert::From<RuleIrDerive> for RuleIrRowStep {
    fn from(value: RuleIrDerive) -> Self {
        Self::Derive(value)
    }
}
impl ::std::convert::From<RuleIrNormalize> for RuleIrRowStep {
    fn from(value: RuleIrNormalize) -> Self {
        Self::Normalize(value)
    }
}
impl ::std::convert::From<RuleIrDedupe> for RuleIrRowStep {
    fn from(value: RuleIrDedupe) -> Self {
        Self::Dedupe(value)
    }
}
impl ::std::convert::From<RuleIrAggregate> for RuleIrRowStep {
    fn from(value: RuleIrAggregate) -> Self {
        Self::Aggregate(value)
    }
}
#[doc = "`RuleIrRunDate`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrRunDate {
    #[doc = "The run's business date, bound by the executor in the transform context (never the wall clock at compile time)."]
    pub run_date: ::serde_json::Value,
}
#[doc = "One element of a list literal."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum RuleIrScalar {
    Number(f64),
    String(::std::string::String),
}
impl ::std::fmt::Display for RuleIrScalar {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match self {
            Self::Number(x) => x.fmt(f),
            Self::String(x) => x.fmt(f),
        }
    }
}
impl ::std::convert::From<f64> for RuleIrScalar {
    fn from(value: f64) -> Self {
        Self::Number(value)
    }
}
#[doc = "`RuleIrSelectColumns`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrSelectColumns {
    #[doc = "Columns kept, in output order."]
    pub select_columns: ::std::vec::Vec<RuleIrColumnName>,
}
#[doc = "`RuleIrTest`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RuleIrTest {
    pub arg: ::std::boxed::Box<RuleIrExpr>,
    pub test: RuleIrTestOp,
}
#[doc = "Unary tests — a separate branch with no `right`."]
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
pub enum RuleIrTestOp {
    #[serde(rename = "is_empty")]
    IsEmpty,
    #[serde(rename = "not_empty")]
    NotEmpty,
}
impl ::std::fmt::Display for RuleIrTestOp {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::IsEmpty => f.write_str("is_empty"),
            Self::NotEmpty => f.write_str("not_empty"),
        }
    }
}
impl ::std::str::FromStr for RuleIrTestOp {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "is_empty" => Ok(Self::IsEmpty),
            "not_empty" => Ok(Self::NotEmpty),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for RuleIrTestOp {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for RuleIrTestOp {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`RunResultTable`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct RunResultTable {
    #[doc = "Aligned with columns; null = no declared label."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub column_labels: ::std::vec::Vec<::std::option::Option<::std::string::String>>,
    #[doc = "Aligned with columns, set by the server: \"page\" = read from a web page on the person's machine, null = other source. Absent = unknown."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub column_sources: ::std::vec::Vec<::std::option::Option<::std::string::String>>,
    pub columns: ::std::vec::Vec<::std::string::String>,
    #[doc = "The conclusion column (first table)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub headline_column: ::std::option::Option<::std::string::String>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub key_columns: ::std::vec::Vec<::std::string::String>,
    pub row_count: u64,
    pub rows: ::std::vec::Vec<::std::vec::Vec<::serde_json::Value>>,
    pub status: ::std::string::String,
    pub step_id: ::std::string::String,
    pub title: ::std::string::String,
    pub truncated: bool,
    #[doc = "column -> {raw cell value -> label}."]
    #[serde(
        default,
        skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
    )]
    pub value_labels: ::std::collections::HashMap<
        ::std::string::String,
        ::std::collections::HashMap<::std::string::String, ::std::string::String>,
    >,
}
#[doc = "Versioned, schema-validated description of ONE skill's detailed work. It captures requirement logic as PARAMETERS (merging six files becomes expected_parts: 6 plus on_missing_part: 'fail') rather than as prose labels, so the runtime can execute it faithfully and the trial can assert the acceptance criteria instead of a human eyeballing the output. This is the AgentOS successor of the v2 `agent_spec`: a node is a SKILL, not a persona — personas live only on workers.display_name (spec D-4b). Stored in skill_versions.spec_json; a published version is immutable, so a change always produces a new version."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct SkillSpec {
    #[doc = "Deterministic checks the trial asserts. This is how a skill is proven, instead of trusting that it looked right once."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub acceptance_criteria: ::std::vec::Vec<SkillSpecAcceptanceCriterion>,
    #[doc = "Explicit tool allow-list. When omitted the skill inherits its skill type's default tools. Deny-by-default: a tool outside the resolved list is rejected both when the spec is captured and again at runtime, so an edit cannot quietly widen reach."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub allowed_tools: ::std::option::Option<::std::vec::Vec<SkillSpecAllowedToolsItem>>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub code_gen: ::std::option::Option<SkillSpecCodeGen>,
    #[doc = "Hash of the generated implementation, used to tell a real change from a re-save."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub code_hash: ::std::option::Option<::std::string::String>,
    #[doc = "Everything the skill needs before it can run. An input that cannot be resolved produces a resolvable error for a person, not a guess."]
    pub inputs: ::std::vec::Vec<SkillSpecInput>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub iteration: ::std::option::Option<SkillSpecIteration>,
    #[doc = "One sentence on why this skill exists, shown to the person reviewing it."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub mission: ::std::option::Option<::std::string::String>,
    #[doc = "Human-readable name of the work. A skill never carries a person's name."]
    pub name: SkillSpecName,
    #[doc = "The ordered deterministic steps this skill performs. Each item is validated server-side against the operation-kind catalog (today services/runtime/specs/schemas/operation_kinds.schema.json), which stays the single owner of the operation vocabulary and moves into contracts/schemas/ as one unit in its own task. It is referenced loosely here rather than copied, because a second copy of that catalogue is exactly the drift this directory exists to prevent."]
    pub operations: ::std::vec::Vec<SkillSpecOperation>,
    #[doc = "What the skill produces. At least one, otherwise the step cannot be verified or chained."]
    pub outputs: ::std::vec::Vec<SkillSpecOutput>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub provenance: ::std::option::Option<SkillSpecProvenance>,
    #[doc = "Identifier of this skill WITHIN a workflow definition — the key other steps bind to. This is not the skills table row id used on the /skills paths; that one is server-generated and opaque. Keeping them distinct is deliberate: the definition-local name has to stay stable and readable inside a definition, while the row id has to stay globally unique."]
    pub skill_id: SkillSpecSkillId,
    #[doc = "Authoring vocabulary for what kind of work this is — what v2 called an archetype. Validated DYNAMICALLY in the semantic layer against the persisted skill-type registry, deliberately NOT a static enum here, so a newly approved skill type works without a contract bump."]
    pub skill_type: SkillSpecSkillType,
    #[doc = "Spec revision counter. The published semantic version of the skill lives on the skill_versions row."]
    pub version: ::std::num::NonZeroU64,
}
#[doc = "`SkillSpecAcceptanceCriterion`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct SkillSpecAcceptanceCriterion {
    pub expect: SkillSpecAcceptanceCriterionExpect,
    pub id: SkillSpecAcceptanceCriterionId,
    pub kind: SkillSpecAcceptanceKind,
    #[doc = "Business rules this criterion came from, so a check can be traced back to the requirement that asked for it."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub source_br: ::std::vec::Vec<::std::string::String>,
}
#[doc = "`SkillSpecAcceptanceCriterionExpect`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecAcceptanceCriterionExpect(::std::string::String);
impl ::std::ops::Deref for SkillSpecAcceptanceCriterionExpect {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecAcceptanceCriterionExpect> for ::std::string::String {
    fn from(value: SkillSpecAcceptanceCriterionExpect) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecAcceptanceCriterionExpect {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecAcceptanceCriterionExpect {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecAcceptanceCriterionExpect {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecAcceptanceCriterionExpect {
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
#[doc = "`SkillSpecAcceptanceCriterionId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecAcceptanceCriterionId(::std::string::String);
impl ::std::ops::Deref for SkillSpecAcceptanceCriterionId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecAcceptanceCriterionId> for ::std::string::String {
    fn from(value: SkillSpecAcceptanceCriterionId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecAcceptanceCriterionId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecAcceptanceCriterionId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecAcceptanceCriterionId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecAcceptanceCriterionId {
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
#[doc = "`SkillSpecAcceptanceKind`"]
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
pub enum SkillSpecAcceptanceKind {
    #[serde(rename = "output_schema")]
    OutputSchema,
    #[serde(rename = "no_nulls")]
    NoNulls,
    #[serde(rename = "invariant")]
    Invariant,
    #[serde(rename = "row_count")]
    RowCount,
    #[serde(rename = "value_range")]
    ValueRange,
    #[serde(rename = "custom")]
    Custom,
}
impl ::std::fmt::Display for SkillSpecAcceptanceKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::OutputSchema => f.write_str("output_schema"),
            Self::NoNulls => f.write_str("no_nulls"),
            Self::Invariant => f.write_str("invariant"),
            Self::RowCount => f.write_str("row_count"),
            Self::ValueRange => f.write_str("value_range"),
            Self::Custom => f.write_str("custom"),
        }
    }
}
impl ::std::str::FromStr for SkillSpecAcceptanceKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "output_schema" => Ok(Self::OutputSchema),
            "no_nulls" => Ok(Self::NoNulls),
            "invariant" => Ok(Self::Invariant),
            "row_count" => Ok(Self::RowCount),
            "value_range" => Ok(Self::ValueRange),
            "custom" => Ok(Self::Custom),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecAcceptanceKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecAcceptanceKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`SkillSpecAllowedToolsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecAllowedToolsItem(::std::string::String);
impl ::std::ops::Deref for SkillSpecAllowedToolsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecAllowedToolsItem> for ::std::string::String {
    fn from(value: SkillSpecAllowedToolsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecAllowedToolsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecAllowedToolsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecAllowedToolsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecAllowedToolsItem {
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
#[doc = "Escape hatch for work the operation catalog cannot express. Off by default and visible in review, because custom code is the part no catalog check can verify."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct SkillSpecCodeGen {
    #[doc = "Runs on the cluster only. No interpreter is shipped to a user machine."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub custom_python: ::std::option::Option<::std::string::String>,
    #[serde(default)]
    pub escape_hatch: bool,
}
#[doc = "`SkillSpecInput`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct SkillSpecInput {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub accept: ::std::option::Option<SkillSpecInputAccept>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub constraint: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub default: ::std::option::Option<::serde_json::Value>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub description: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub format: ::std::option::Option<::std::string::String>,
    pub name: SkillSpecInputName,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub required: ::std::option::Option<bool>,
    #[serde(default, skip_serializing_if = "::serde_json::Map::is_empty")]
    pub schema: ::serde_json::Map<::std::string::String, ::serde_json::Value>,
    #[doc = "Workbook upload: the exact sheet to read."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sheet: ::std::option::Option<SkillSpecInputSheet>,
    #[doc = "Workbook upload: confirmed period pattern for a sheet that gets renamed every month ('*' matches one run of digits)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sheet_pattern: ::std::option::Option<SkillSpecInputSheetPattern>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub source: ::std::option::Option<SkillSpecInputSource>,
    #[serde(rename = "type")]
    pub type_: SkillSpecInputType,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub values: ::std::vec::Vec<::serde_json::Value>,
}
#[doc = "`SkillSpecInputAccept`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum SkillSpecInputAccept {
    String(::std::string::String),
    Array(::std::vec::Vec<::serde_json::Value>),
}
impl ::std::convert::From<::std::vec::Vec<::serde_json::Value>> for SkillSpecInputAccept {
    fn from(value: ::std::vec::Vec<::serde_json::Value>) -> Self {
        Self::Array(value)
    }
}
#[doc = "`SkillSpecInputName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecInputName(::std::string::String);
impl ::std::ops::Deref for SkillSpecInputName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecInputName> for ::std::string::String {
    fn from(value: SkillSpecInputName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecInputName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecInputName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecInputName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecInputName {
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
#[doc = "Workbook upload: the exact sheet to read."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecInputSheet(::std::string::String);
impl ::std::ops::Deref for SkillSpecInputSheet {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecInputSheet> for ::std::string::String {
    fn from(value: SkillSpecInputSheet) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecInputSheet {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecInputSheet {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecInputSheet {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecInputSheet {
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
#[doc = "Workbook upload: confirmed period pattern for a sheet that gets renamed every month ('*' matches one run of digits)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecInputSheetPattern(::std::string::String);
impl ::std::ops::Deref for SkillSpecInputSheetPattern {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecInputSheetPattern> for ::std::string::String {
    fn from(value: SkillSpecInputSheetPattern) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecInputSheetPattern {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecInputSheetPattern {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecInputSheetPattern {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecInputSheetPattern {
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
#[doc = "Where the value comes from. `skill` means another skill's output in the same workflow — this replaces the v2 value `agent`, since a node is a skill now."]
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
pub enum SkillSpecInputSource {
    #[serde(rename = "user")]
    User,
    #[serde(rename = "skill")]
    Skill,
    #[serde(rename = "fetch")]
    Fetch,
    #[serde(rename = "upload")]
    Upload,
    #[serde(rename = "const")]
    Const,
}
impl ::std::fmt::Display for SkillSpecInputSource {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::User => f.write_str("user"),
            Self::Skill => f.write_str("skill"),
            Self::Fetch => f.write_str("fetch"),
            Self::Upload => f.write_str("upload"),
            Self::Const => f.write_str("const"),
        }
    }
}
impl ::std::str::FromStr for SkillSpecInputSource {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "user" => Ok(Self::User),
            "skill" => Ok(Self::Skill),
            "fetch" => Ok(Self::Fetch),
            "upload" => Ok(Self::Upload),
            "const" => Ok(Self::Const),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecInputSource {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecInputSource {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`SkillSpecInputType`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecInputType(::std::string::String);
impl ::std::ops::Deref for SkillSpecInputType {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecInputType> for ::std::string::String {
    fn from(value: SkillSpecInputType) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecInputType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecInputType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecInputType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecInputType {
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
#[doc = "Run this skill's operations once per item in a list. Each pass's outputs are fanned out under a per-item suffix, and a failure on one item is reported rather than fatal, so one bad branch does not discard the work that succeeded."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct SkillSpecIteration {
    #[doc = "Loop variable injected into each pass's inputs and context."]
    #[serde(rename = "as")]
    pub as_: SkillSpecIterationAs,
    #[doc = "Resolve a captured browser session per pass by matching this dimension."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub bind_session_by: ::std::option::Option<SkillSpecIterationBindSessionBy>,
    #[doc = "Template for the per-item output suffix; defaults to `__<item>`."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub output_suffix: ::std::option::Option<::std::string::String>,
    #[doc = "An explicit list of items, or the name of a list-typed input to iterate."]
    pub over: SkillSpecIterationOver,
}
#[doc = "Loop variable injected into each pass's inputs and context."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecIterationAs(::std::string::String);
impl ::std::ops::Deref for SkillSpecIterationAs {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecIterationAs> for ::std::string::String {
    fn from(value: SkillSpecIterationAs) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecIterationAs {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]*$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]*$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecIterationAs {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecIterationAs {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecIterationAs {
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
#[doc = "Resolve a captured browser session per pass by matching this dimension."]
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
pub enum SkillSpecIterationBindSessionBy {
    #[serde(rename = "entity")]
    Entity,
}
impl ::std::fmt::Display for SkillSpecIterationBindSessionBy {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Entity => f.write_str("entity"),
        }
    }
}
impl ::std::str::FromStr for SkillSpecIterationBindSessionBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "entity" => Ok(Self::Entity),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecIterationBindSessionBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecIterationBindSessionBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "An explicit list of items, or the name of a list-typed input to iterate."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum SkillSpecIterationOver {
    Array(::std::vec::Vec<SkillSpecIterationOverArrayItem>),
    String(SkillSpecIterationOverString),
}
impl ::std::convert::From<::std::vec::Vec<SkillSpecIterationOverArrayItem>>
    for SkillSpecIterationOver
{
    fn from(value: ::std::vec::Vec<SkillSpecIterationOverArrayItem>) -> Self {
        Self::Array(value)
    }
}
impl ::std::convert::From<SkillSpecIterationOverString> for SkillSpecIterationOver {
    fn from(value: SkillSpecIterationOverString) -> Self {
        Self::String(value)
    }
}
#[doc = "`SkillSpecIterationOverArrayItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecIterationOverArrayItem(::std::string::String);
impl ::std::ops::Deref for SkillSpecIterationOverArrayItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecIterationOverArrayItem> for ::std::string::String {
    fn from(value: SkillSpecIterationOverArrayItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecIterationOverArrayItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecIterationOverArrayItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecIterationOverArrayItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecIterationOverArrayItem {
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
#[doc = "`SkillSpecIterationOverString`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecIterationOverString(::std::string::String);
impl ::std::ops::Deref for SkillSpecIterationOverString {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecIterationOverString> for ::std::string::String {
    fn from(value: SkillSpecIterationOverString) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecIterationOverString {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecIterationOverString {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecIterationOverString {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecIterationOverString {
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
#[doc = "Human-readable name of the work. A skill never carries a person's name."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecName(::std::string::String);
impl ::std::ops::Deref for SkillSpecName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecName> for ::std::string::String {
    fn from(value: SkillSpecName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecName {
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
#[doc = "One deterministic operation. `kind` selects the entry in the operation-kind catalog, and the remaining members are that kind's parameters, validated against the catalog server-side."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
pub struct SkillSpecOperation {
    pub kind: SkillSpecOperationKind,
}
#[doc = "`SkillSpecOperationKind`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecOperationKind(::std::string::String);
impl ::std::ops::Deref for SkillSpecOperationKind {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecOperationKind> for ::std::string::String {
    fn from(value: SkillSpecOperationKind) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecOperationKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecOperationKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecOperationKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecOperationKind {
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
#[doc = "`SkillSpecOutput`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct SkillSpecOutput {
    pub name: SkillSpecOutputName,
    #[serde(default, skip_serializing_if = "::serde_json::Map::is_empty")]
    pub schema: ::serde_json::Map<::std::string::String, ::serde_json::Value>,
    #[serde(rename = "type")]
    pub type_: SkillSpecOutputType,
}
#[doc = "`SkillSpecOutputName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecOutputName(::std::string::String);
impl ::std::ops::Deref for SkillSpecOutputName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecOutputName> for ::std::string::String {
    fn from(value: SkillSpecOutputName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecOutputName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecOutputName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecOutputName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecOutputName {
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
#[doc = "`SkillSpecOutputType`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecOutputType(::std::string::String);
impl ::std::ops::Deref for SkillSpecOutputType {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecOutputType> for ::std::string::String {
    fn from(value: SkillSpecOutputType) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecOutputType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecOutputType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecOutputType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecOutputType {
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
#[doc = "Where this spec came from — which business rules, which generator, how confident. Kept so a wrong result can be traced to the decision that produced the spec."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
pub struct SkillSpecProvenance {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub confidence: ::std::option::Option<f64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub generated_by: ::std::option::Option<::std::string::String>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub source_br: ::std::vec::Vec<::std::string::String>,
}
#[doc = "Identifier of this skill WITHIN a workflow definition — the key other steps bind to. This is not the skills table row id used on the /skills paths; that one is server-generated and opaque. Keeping them distinct is deliberate: the definition-local name has to stay stable and readable inside a definition, while the row id has to stay globally unique."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecSkillId(::std::string::String);
impl ::std::ops::Deref for SkillSpecSkillId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecSkillId> for ::std::string::String {
    fn from(value: SkillSpecSkillId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecSkillId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]*$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]*$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecSkillId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecSkillId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecSkillId {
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
#[doc = "Authoring vocabulary for what kind of work this is — what v2 called an archetype. Validated DYNAMICALLY in the semantic layer against the persisted skill-type registry, deliberately NOT a static enum here, so a newly approved skill type works without a contract bump."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct SkillSpecSkillType(::std::string::String);
impl ::std::ops::Deref for SkillSpecSkillType {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<SkillSpecSkillType> for ::std::string::String {
    fn from(value: SkillSpecSkillType) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for SkillSpecSkillType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for SkillSpecSkillType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for SkillSpecSkillType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for SkillSpecSkillType {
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
#[doc = "Teaching-loop contracts (spec teach-compose-v2 D-29, R-17…R-23, R-27). The ROOT type is the LoopView: everything the Portal (and the simulated student, D-27) sees of a v3 teaching session — phase, cursor, one card per skill with its deterministic explanation and per-row test table, the wiring proposal and the exam result. It deliberately carries no Process IR (the student must not read it). $defs also hold the server-side IrEdit, the durable lesson state (TeachSkillLoopLessonState, D-32 — team_sessions.data.process_ir.loop) and the shared enums. Cell values are for the teacher only and never enter a prompt (R-27). Every object is closed except the explicit value maps (RowReason.values, RowKey, LessonState.skills)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoop {
    #[doc = "element_id of the skill being taught; null outside the skills phase or when every skill is locked."]
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub cursor: ::std::option::Option<TeachSkillLoopCursor>,
    #[doc = "team_sessions draft_version — send back as expect_version on lock/unlock/confirm."]
    pub draft_version: u64,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub exam: ::std::option::Option<TeachSkillLoopExamResult>,
    pub ir_digest: ProcessIrDigest,
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub pending_route: ::std::option::Option<TeachSkillLoopPendingRoute>,
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub pending_unlock: ::std::option::Option<TeachSkillLoopPendingUnlock>,
    pub phase: TeachSkillLoopPhase,
    pub resume: TeachSkillLoopResume,
    #[doc = "In proposal (topological) order."]
    pub skills: ::std::vec::Vec<TeachSkillLoopSkillView>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub wiring: ::std::option::Option<TeachSkillLoopWiringProposal>,
}
#[doc = "One cell value as read from the executor frame (JSON-safe: NaN/NaT → null). Shown to the teacher only; never sent to a model (R-27)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum TeachSkillLoopCell {
    Null,
    Boolean(bool),
    Number(f64),
    String(::std::string::String),
}
impl ::std::convert::From<bool> for TeachSkillLoopCell {
    fn from(value: bool) -> Self {
        Self::Boolean(value)
    }
}
impl ::std::convert::From<f64> for TeachSkillLoopCell {
    fn from(value: f64) -> Self {
        Self::Number(value)
    }
}
#[doc = "element_id of the skill being taught; null outside the skills phase or when every skill is locked."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopCursor(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopCursor {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopCursor> for ::std::string::String {
    fn from(value: TeachSkillLoopCursor) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopCursor {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopCursor {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopCursor {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopCursor {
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
#[doc = "One edge [from, to] by skill letter. Maps onto an existing IR reference field (Step.inputs, Output.input, Notification.after, Approval.before_step) — never a new edge structure."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct TeachSkillLoopEdge(pub [ProcessIrSkillLetter; 2usize]);
impl ::std::ops::Deref for TeachSkillLoopEdge {
    type Target = [ProcessIrSkillLetter; 2usize];
    fn deref(&self) -> &[ProcessIrSkillLetter; 2usize] {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopEdge> for [ProcessIrSkillLetter; 2usize] {
    fn from(value: TeachSkillLoopEdge) -> Self {
        value.0
    }
}
impl ::std::convert::From<[ProcessIrSkillLetter; 2usize]> for TeachSkillLoopEdge {
    fn from(value: [ProcessIrSkillLetter; 2usize]) -> Self {
        Self(value)
    }
}
#[doc = "Named refusals of the long-lesson harness (R-30…R-32). CONTEXT_BUDGET_EXCEEDED: the required context part of a call is over its budget — no model call, a split-the-skill question instead (D-33). LOCKED_ELEMENT_TOUCHED: an edit with model provenance changes the element_digest of a locked skill — the whole edit is refused, surfaced as HTTP 409 SKILL_LOCKED (D-35). IR_UNGROUNDED: the exam refuses an IR with value leaves no evidence points at — HTTP 409 (D-34)."]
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
pub enum TeachSkillLoopErrorCode {
    #[serde(rename = "CONTEXT_BUDGET_EXCEEDED")]
    ContextBudgetExceeded,
    #[serde(rename = "LOCKED_ELEMENT_TOUCHED")]
    LockedElementTouched,
    #[serde(rename = "IR_UNGROUNDED")]
    IrUngrounded,
}
impl ::std::fmt::Display for TeachSkillLoopErrorCode {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::ContextBudgetExceeded => f.write_str("CONTEXT_BUDGET_EXCEEDED"),
            Self::LockedElementTouched => f.write_str("LOCKED_ELEMENT_TOUCHED"),
            Self::IrUngrounded => f.write_str("IR_UNGROUNDED"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopErrorCode {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "CONTEXT_BUDGET_EXCEEDED" => Ok(Self::ContextBudgetExceeded),
            "LOCKED_ELEMENT_TOUCHED" => Ok(Self::LockedElementTouched),
            "IR_UNGROUNDED" => Ok(Self::IrUngrounded),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopErrorCode {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopErrorCode {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Per-field grounding audit of the IR the exam ran on (D-34, R-34 b). An exam is refused (IR_UNGROUNDED) while ungrounded > 0, so a stored result carries 0; the long-lesson scorer sums it."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopExamGrounding {
    #[doc = "Value leaves without evidence."]
    pub ungrounded: u64,
    #[doc = "Value leaves audited."]
    pub value_leaves: u64,
}
#[doc = "Final exam (R-23): full-DAG dry run vs the expected result, compared by _intake_golden.compute_golden_diff. Activation of a v3 session requires result = pass at the current ir_digest."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopExamResult {
    pub extra: ::std::vec::Vec<TeachSkillLoopRowKey>,
    pub grounding: TeachSkillLoopExamGrounding,
    pub ir_digest: ProcessIrDigest,
    #[doc = "Why the comparison could not key the two tables (result = key_error)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub key_error: ::std::option::Option<::std::string::String>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub keys: ::std::vec::Vec<::std::string::String>,
    #[doc = "null on key_error (never a silent 0/100 %)."]
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub match_pct: ::std::option::Option<f64>,
    #[doc = "Expected rows absent from the actual result (capped, see truncated)."]
    pub missing: ::std::vec::Vec<TeachSkillLoopRowKey>,
    #[doc = "Expected columns the actual result lacks (accent/case folded, keys excluded) — named by the exam so the Portal can show 'thiếu cột X' (AD-X6-1); a non-empty list forces result = fail. Absent on results written before it existed."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub missing_columns: ::std::vec::Vec<TeachSkillLoopExamResultMissingColumnsItem>,
    pub result: TeachSkillLoopExamVerdict,
    #[doc = "Last skill writing each differing column, by deterministic column lineage."]
    pub suspects: ::std::vec::Vec<ProcessIrSkillLetter>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub truncated: ::std::option::Option<bool>,
    pub value_differs: ::std::vec::Vec<TeachSkillLoopValueDiffer>,
}
#[doc = "`TeachSkillLoopExamResultMissingColumnsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopExamResultMissingColumnsItem(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopExamResultMissingColumnsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopExamResultMissingColumnsItem> for ::std::string::String {
    fn from(value: TeachSkillLoopExamResultMissingColumnsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopExamResultMissingColumnsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopExamResultMissingColumnsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopExamResultMissingColumnsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopExamResultMissingColumnsItem {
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
#[doc = "Final exam verdict (R-23) and `result` label of agentos_teach_exam_total (D-28). pass = 100 % match, no missing/extra row, no key_error."]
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
pub enum TeachSkillLoopExamVerdict {
    #[serde(rename = "pass")]
    Pass,
    #[serde(rename = "fail")]
    Fail,
    #[serde(rename = "key_error")]
    KeyError,
}
impl ::std::fmt::Display for TeachSkillLoopExamVerdict {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Pass => f.write_str("pass"),
            Self::Fail => f.write_str("fail"),
            Self::KeyError => f.write_str("key_error"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopExamVerdict {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "pass" => Ok(Self::Pass),
            "fail" => Ok(Self::Fail),
            "key_error" => Ok(Self::KeyError),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopExamVerdict {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopExamVerdict {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Tím's explanation of a skill, generated deterministically from the IR (D-24): it always describes exactly what will run."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopExplanation {
    pub inputs: ::std::vec::Vec<TeachSkillLoopExplanationInput>,
    #[doc = "Output columns from the compiled column schema."]
    pub output: ::std::vec::Vec<::std::string::String>,
    #[doc = "Deterministic verbalisation of the element's rule (process_ir/verbalize.py) — never LLM text."]
    pub rule_text: ::std::string::String,
}
#[doc = "One input of a skill as the explanation names it (D-24)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopExplanationInput {
    #[doc = "Columns of that input the skill uses."]
    pub columns: ::std::vec::Vec<::std::string::String>,
    pub letter: ProcessIrSkillLetter,
    pub name: TeachSkillLoopExplanationInputName,
}
#[doc = "`TeachSkillLoopExplanationInputName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopExplanationInputName(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopExplanationInputName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopExplanationInputName> for ::std::string::String {
    fn from(value: TeachSkillLoopExplanationInputName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopExplanationInputName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopExplanationInputName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopExplanationInputName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopExplanationInputName {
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
#[doc = "Evidence for one IR leaf an edit wrote (D-34, IrEdit.grounding). The `by` member discriminates (TeachSkillLoopGroundingBy): turn ⇒ `turn`; cell ⇒ file/row/column; enum | schema ⇒ nothing else. A value leaf with no grounding is never stored: it is reverted (or nulled) and becomes an ir_field_ungrounded question."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum TeachSkillLoopGrounding {
    Turn(TeachSkillLoopGroundingTurn),
    Cell(TeachSkillLoopGroundingCell),
    Vocabulary(TeachSkillLoopGroundingVocabulary),
}
impl ::std::convert::From<TeachSkillLoopGroundingTurn> for TeachSkillLoopGrounding {
    fn from(value: TeachSkillLoopGroundingTurn) -> Self {
        Self::Turn(value)
    }
}
impl ::std::convert::From<TeachSkillLoopGroundingCell> for TeachSkillLoopGrounding {
    fn from(value: TeachSkillLoopGroundingCell) -> Self {
        Self::Cell(value)
    }
}
impl ::std::convert::From<TeachSkillLoopGroundingVocabulary> for TeachSkillLoopGrounding {
    fn from(value: TeachSkillLoopGroundingVocabulary) -> Self {
        Self::Vocabulary(value)
    }
}
#[doc = "What grounds one leaf (D-34): a span in the redacted instruction text of a teacher turn routed to this skill (or one of its evidence turns), a real sample cell, a closed enum built from data (headers, existing skills), or the schema's closed vocabulary."]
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
pub enum TeachSkillLoopGroundingBy {
    #[serde(rename = "turn")]
    Turn,
    #[serde(rename = "cell")]
    Cell,
    #[serde(rename = "enum")]
    Enum,
    #[serde(rename = "schema")]
    Schema,
}
impl ::std::fmt::Display for TeachSkillLoopGroundingBy {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Turn => f.write_str("turn"),
            Self::Cell => f.write_str("cell"),
            Self::Enum => f.write_str("enum"),
            Self::Schema => f.write_str("schema"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopGroundingBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "turn" => Ok(Self::Turn),
            "cell" => Ok(Self::Cell),
            "enum" => Ok(Self::Enum),
            "schema" => Ok(Self::Schema),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopGroundingBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopGroundingBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "A leaf grounded on a real sample cell (D-34; same coordinates as ProcessIrCellEvidence)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopGroundingCell {
    pub by: TeachSkillLoopGroundingCellBy,
    pub column: TeachSkillLoopGroundingCellColumn,
    pub file: TeachSkillLoopGroundingCellFile,
    pub leaf: TeachSkillLoopLeafKind,
    #[doc = "JSON Pointer (RFC 6901) of the leaf in the IR."]
    pub path: ::std::string::String,
    #[doc = "0-based data row index (header excluded)."]
    pub row: u64,
}
#[doc = "`TeachSkillLoopGroundingCellBy`"]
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
pub enum TeachSkillLoopGroundingCellBy {
    #[serde(rename = "cell")]
    Cell,
}
impl ::std::fmt::Display for TeachSkillLoopGroundingCellBy {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Cell => f.write_str("cell"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopGroundingCellBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "cell" => Ok(Self::Cell),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopGroundingCellBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopGroundingCellBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`TeachSkillLoopGroundingCellColumn`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopGroundingCellColumn(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopGroundingCellColumn {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopGroundingCellColumn> for ::std::string::String {
    fn from(value: TeachSkillLoopGroundingCellColumn) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopGroundingCellColumn {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopGroundingCellColumn {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopGroundingCellColumn {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopGroundingCellColumn {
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
#[doc = "`TeachSkillLoopGroundingCellFile`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopGroundingCellFile(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopGroundingCellFile {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopGroundingCellFile> for ::std::string::String {
    fn from(value: TeachSkillLoopGroundingCellFile) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopGroundingCellFile {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopGroundingCellFile {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopGroundingCellFile {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopGroundingCellFile {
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
#[doc = "A leaf grounded on a teacher turn (D-34)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopGroundingTurn {
    pub by: TeachSkillLoopGroundingTurnBy,
    pub leaf: TeachSkillLoopLeafKind,
    #[doc = "JSON Pointer (RFC 6901) of the leaf in the IR."]
    pub path: ::std::string::String,
    #[doc = "Index into process_ir.turns (original index, never renumbered)."]
    pub turn: u64,
}
#[doc = "`TeachSkillLoopGroundingTurnBy`"]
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
pub enum TeachSkillLoopGroundingTurnBy {
    #[serde(rename = "turn")]
    Turn,
}
impl ::std::fmt::Display for TeachSkillLoopGroundingTurnBy {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Turn => f.write_str("turn"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopGroundingTurnBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "turn" => Ok(Self::Turn),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopGroundingTurnBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopGroundingTurnBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "A ref / structure leaf grounded on a closed vocabulary: a data enum (headers, existing skills) or the schema (D-34)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopGroundingVocabulary {
    pub by: TeachSkillLoopGroundingVocabularyBy,
    pub leaf: TeachSkillLoopLeafKind,
    #[doc = "JSON Pointer (RFC 6901) of the leaf in the IR."]
    pub path: ::std::string::String,
}
#[doc = "`TeachSkillLoopGroundingVocabularyBy`"]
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
pub enum TeachSkillLoopGroundingVocabularyBy {
    #[serde(rename = "enum")]
    Enum,
    #[serde(rename = "schema")]
    Schema,
}
impl ::std::fmt::Display for TeachSkillLoopGroundingVocabularyBy {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Enum => f.write_str("enum"),
            Self::Schema => f.write_str("schema"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopGroundingVocabularyBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "enum" => Ok(Self::Enum),
            "schema" => Ok(Self::Schema),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopGroundingVocabularyBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopGroundingVocabularyBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "A typed IR edit with provenance (D-25) — the ONLY way the IR changes in a v3 session. Stored in process_ir.patches; one audit event each."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopIrEdit {
    pub actor: TeachSkillLoopIrEditActor,
    pub after_digest: ProcessIrDigest,
    pub at: ::chrono::DateTime<::chrono::offset::Utc>,
    pub before_digest: ProcessIrDigest,
    pub element_id: ProcessIrElementRef,
    #[doc = "Teacher words the edit is grounded on."]
    pub evidence: ::std::vec::Vec<ProcessIrTurnEvidence>,
    #[doc = "Per-leaf evidence of every leaf this edit added or changed (D-34); [] for lock / unlock / invalidate."]
    pub grounding: ::std::vec::Vec<TeachSkillLoopGrounding>,
    pub op: TeachSkillLoopIrEditOp,
    pub patch: ::std::vec::Vec<TeachSkillLoopJsonPatchOp>,
    #[doc = "Increasing within the session."]
    pub seq: ::std::num::NonZeroU64,
    pub source: TeachSkillLoopIrEditSource,
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub turn: ::std::option::Option<u64>,
}
#[doc = "`TeachSkillLoopIrEditActor`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopIrEditActor(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopIrEditActor {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopIrEditActor> for ::std::string::String {
    fn from(value: TeachSkillLoopIrEditActor) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopIrEditActor {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopIrEditActor {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopIrEditActor {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopIrEditActor {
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
#[doc = "IrEdit kind (D-25). lock / unlock / invalidate touch `review` only."]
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
pub enum TeachSkillLoopIrEditOp {
    #[serde(rename = "replace_element")]
    ReplaceElement,
    #[serde(rename = "add_element")]
    AddElement,
    #[serde(rename = "remove_element")]
    RemoveElement,
    #[serde(rename = "set_inputs")]
    SetInputs,
    #[serde(rename = "set_name")]
    SetName,
    #[serde(rename = "lock")]
    Lock,
    #[serde(rename = "unlock")]
    Unlock,
    #[serde(rename = "invalidate")]
    Invalidate,
}
impl ::std::fmt::Display for TeachSkillLoopIrEditOp {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::ReplaceElement => f.write_str("replace_element"),
            Self::AddElement => f.write_str("add_element"),
            Self::RemoveElement => f.write_str("remove_element"),
            Self::SetInputs => f.write_str("set_inputs"),
            Self::SetName => f.write_str("set_name"),
            Self::Lock => f.write_str("lock"),
            Self::Unlock => f.write_str("unlock"),
            Self::Invalidate => f.write_str("invalidate"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopIrEditOp {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "replace_element" => Ok(Self::ReplaceElement),
            "add_element" => Ok(Self::AddElement),
            "remove_element" => Ok(Self::RemoveElement),
            "set_inputs" => Ok(Self::SetInputs),
            "set_name" => Ok(Self::SetName),
            "lock" => Ok(Self::Lock),
            "unlock" => Ok(Self::Unlock),
            "invalidate" => Ok(Self::Invalidate),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopIrEditOp {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopIrEditOp {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Provenance of an IrEdit (D-25)."]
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
pub enum TeachSkillLoopIrEditSource {
    #[serde(rename = "teacher_turn")]
    TeacherTurn,
    #[serde(rename = "wiring_grammar")]
    WiringGrammar,
    #[serde(rename = "wiring_llm_confirmed")]
    WiringLlmConfirmed,
    #[serde(rename = "tim_proposal")]
    TimProposal,
    #[serde(rename = "upstream_change")]
    UpstreamChange,
    #[serde(rename = "runtime_adaptation")]
    RuntimeAdaptation,
}
impl ::std::fmt::Display for TeachSkillLoopIrEditSource {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::TeacherTurn => f.write_str("teacher_turn"),
            Self::WiringGrammar => f.write_str("wiring_grammar"),
            Self::WiringLlmConfirmed => f.write_str("wiring_llm_confirmed"),
            Self::TimProposal => f.write_str("tim_proposal"),
            Self::UpstreamChange => f.write_str("upstream_change"),
            Self::RuntimeAdaptation => f.write_str("runtime_adaptation"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopIrEditSource {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "teacher_turn" => Ok(Self::TeacherTurn),
            "wiring_grammar" => Ok(Self::WiringGrammar),
            "wiring_llm_confirmed" => Ok(Self::WiringLlmConfirmed),
            "tim_proposal" => Ok(Self::TimProposal),
            "upstream_change" => Ok(Self::UpstreamChange),
            "runtime_adaptation" => Ok(Self::RuntimeAdaptation),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopIrEditSource {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopIrEditSource {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "One RFC 6902 operation (as produced by clarify.ops_between)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopJsonPatchOp {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub from: ::std::option::Option<::std::string::String>,
    pub op: TeachSkillLoopJsonPatchOpOp,
    #[doc = "JSON Pointer (RFC 6901)."]
    pub path: ::std::string::String,
    #[doc = "Any JSON value."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub value: ::std::option::Option<::serde_json::Value>,
}
#[doc = "`TeachSkillLoopJsonPatchOpOp`"]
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
pub enum TeachSkillLoopJsonPatchOpOp {
    #[serde(rename = "add")]
    Add,
    #[serde(rename = "remove")]
    Remove,
    #[serde(rename = "replace")]
    Replace,
    #[serde(rename = "move")]
    Move,
    #[serde(rename = "copy")]
    Copy,
    #[serde(rename = "test")]
    Test,
}
impl ::std::fmt::Display for TeachSkillLoopJsonPatchOpOp {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Add => f.write_str("add"),
            Self::Remove => f.write_str("remove"),
            Self::Replace => f.write_str("replace"),
            Self::Move => f.write_str("move"),
            Self::Copy => f.write_str("copy"),
            Self::Test => f.write_str("test"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopJsonPatchOpOp {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "add" => Ok(Self::Add),
            "remove" => Ok(Self::Remove),
            "replace" => Ok(Self::Replace),
            "move" => Ok(Self::Move),
            "copy" => Ok(Self::Copy),
            "test" => Ok(Self::Test),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopJsonPatchOpOp {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopJsonPatchOpOp {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Cache key of a skill's latest test (D-22)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopLastTest {
    pub at: ::chrono::DateTime<::chrono::offset::Utc>,
    pub result: TeachSkillLoopTestResult,
    pub test_digest: ProcessIrDigest,
}
#[doc = "Class of an IR leaf for the per-field grounding gate (D-34): value = a literal the model could invent (Rule IR lit, tolerance, amount, date, param default, recipient, channel, output file name); ref = a column name or skill letter/id (closed enum of headers / existing skills); structure = kind, operator, keep, how (closed schema vocabulary)."]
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
pub enum TeachSkillLoopLeafKind {
    #[serde(rename = "value")]
    Value,
    #[serde(rename = "ref")]
    Ref,
    #[serde(rename = "structure")]
    Structure,
}
impl ::std::fmt::Display for TeachSkillLoopLeafKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Value => f.write_str("value"),
            Self::Ref => f.write_str("ref"),
            Self::Structure => f.write_str("structure"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopLeafKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "value" => Ok(Self::Value),
            "ref" => Ok(Self::Ref),
            "structure" => Ok(Self::Structure),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopLeafKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopLeafKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Cache of the last exam (D-32)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopLessonExam {
    pub at: ::chrono::DateTime<::chrono::offset::Utc>,
    pub ir_digest: ProcessIrDigest,
    pub result: TeachSkillLoopExamVerdict,
}
#[doc = "Per-skill lesson bookkeeping (D-32), keyed by element_id."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopLessonSkill {
    #[doc = "Teacher corrections applied (no cap in v3, AD-SPEC4-1)."]
    pub corrections: u64,
    #[doc = "sha256 of the canonical element without review/letter (D-22) — at lock time for a locked skill (R-31)."]
    pub element_digest: ProcessIrDigest,
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub last_test: ::std::option::Option<TeachSkillLoopLastTest>,
    #[doc = "Ids of the IR questions still open on this skill."]
    pub open_questions: ::std::vec::Vec<TeachSkillLoopLessonSkillOpenQuestionsItem>,
}
#[doc = "element_id → per-skill bookkeeping."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct TeachSkillLoopLessonSkillMap(
    pub ::std::collections::HashMap<::std::string::String, TeachSkillLoopLessonSkill>,
);
impl ::std::ops::Deref for TeachSkillLoopLessonSkillMap {
    type Target = ::std::collections::HashMap<::std::string::String, TeachSkillLoopLessonSkill>;
    fn deref(
        &self,
    ) -> &::std::collections::HashMap<::std::string::String, TeachSkillLoopLessonSkill> {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopLessonSkillMap>
    for ::std::collections::HashMap<::std::string::String, TeachSkillLoopLessonSkill>
{
    fn from(value: TeachSkillLoopLessonSkillMap) -> Self {
        value.0
    }
}
impl
    ::std::convert::From<
        ::std::collections::HashMap<::std::string::String, TeachSkillLoopLessonSkill>,
    > for TeachSkillLoopLessonSkillMap
{
    fn from(
        value: ::std::collections::HashMap<::std::string::String, TeachSkillLoopLessonSkill>,
    ) -> Self {
        Self(value)
    }
}
#[doc = "`TeachSkillLoopLessonSkillOpenQuestionsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopLessonSkillOpenQuestionsItem(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopLessonSkillOpenQuestionsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopLessonSkillOpenQuestionsItem> for ::std::string::String {
    fn from(value: TeachSkillLoopLessonSkillOpenQuestionsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopLessonSkillOpenQuestionsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^q_[a-z0-9_]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^q_[a-z0-9_]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopLessonSkillOpenQuestionsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopLessonSkillOpenQuestionsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopLessonSkillOpenQuestionsItem {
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
#[doc = "Durable lesson state (D-32, R-28/R-29): team_sessions.data.process_ir.loop, next to ir / patches / turns. Together with the IR it is the SoT of a v3 lesson — the chat transcript is display only and no prompt ever receives it. Written only through mutate_draft with expect_version (lesson_state.save, T-33); a v2 session without it is upgraded deterministically (phase plan, empty index)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopLessonState {
    #[doc = "element_id of the skill being taught."]
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub cursor: ::std::option::Option<TeachSkillLoopLessonStateCursor>,
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub exam: ::std::option::Option<TeachSkillLoopLessonExam>,
    #[doc = "Cursors pushed by a temporary topic switch (D-36); popped when the switched-to skill is locked or the teacher goes back."]
    pub focus_stack: ::std::vec::Vec<ProcessIrElementRef>,
    #[doc = "Shape version of this object."]
    pub lesson_schema: TeachSkillLoopLessonStateLessonSchema,
    #[doc = "Highest skill letter ever assigned in this lesson, so a removed skill's letter is never reused (D-21, AD-T16-2)."]
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub letter_high_water: ::std::option::Option<ProcessIrSkillLetter>,
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub pending_route: ::std::option::Option<TeachSkillLoopPendingRoute>,
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub pending_unlock: ::std::option::Option<TeachSkillLoopPendingUnlock>,
    pub phase: TeachSkillLoopPhase,
    pub resume: TeachSkillLoopResume,
    pub skills: TeachSkillLoopLessonSkillMap,
    #[doc = "One entry per teacher turn, in turn order (idempotent by message_id)."]
    pub turn_index: ::std::vec::Vec<TeachSkillLoopTurnIndexEntry>,
    pub wiring: TeachSkillLoopLessonWiring,
}
#[doc = "element_id of the skill being taught."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopLessonStateCursor(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopLessonStateCursor {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopLessonStateCursor> for ::std::string::String {
    fn from(value: TeachSkillLoopLessonStateCursor) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopLessonStateCursor {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopLessonStateCursor {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopLessonStateCursor {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopLessonStateCursor {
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
#[doc = "Shape version of this object."]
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
pub enum TeachSkillLoopLessonStateLessonSchema {
    #[serde(rename = "1")]
    X1,
}
impl ::std::fmt::Display for TeachSkillLoopLessonStateLessonSchema {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::X1 => f.write_str("1"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopLessonStateLessonSchema {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "1" => Ok(Self::X1),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopLessonStateLessonSchema {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopLessonStateLessonSchema {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Wiring bookkeeping (D-32). `pending` holds the last unconfirmed proposal's plan (the LLM reading is not reproducible, so the plan — not the text — is what wiring.confirm applies)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopLessonWiring {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub confirmed_digest: ::std::option::Option<ProcessIrDigest>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub pending: ::std::option::Option<TeachSkillLoopWiringPending>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub proposal_digest: ::std::option::Option<ProcessIrDigest>,
}
#[doc = "A topic-classifier proposal waiting for the teacher (D-36): nothing is applied until it is confirmed."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopPendingRoute {
    #[doc = "Skills offered as buttons (the proposal first)."]
    pub candidates: ::std::vec::Vec<ProcessIrElementRef>,
    pub proposed: ProcessIrElementRef,
    #[doc = "The routed turn (index into process_ir.turns)."]
    pub turn: u64,
}
#[doc = "A correction aimed at a locked skill: Tím asks to unlock it (D-35). Only the teacher's confirmation (or a Portal click) produces the unlock edit — never model output."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopPendingUnlock {
    pub element_id: ProcessIrElementRef,
    #[doc = "The correction turn to apply after the unlock."]
    pub turn: u64,
}
#[doc = "Session phase of the teaching loop (D-22). plan = whole-IR extraction (propose_v2); skills = one skill at a time; wiring = wiring + deterministic checks; exam = final exam; ready = exam passed at the current ir_digest (activation gate). Any IrEdit that changes ir_digest returns the phase to skills."]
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
pub enum TeachSkillLoopPhase {
    #[serde(rename = "plan")]
    Plan,
    #[serde(rename = "skills")]
    Skills,
    #[serde(rename = "wiring")]
    Wiring,
    #[serde(rename = "exam")]
    Exam,
    #[serde(rename = "ready")]
    Ready,
}
impl ::std::fmt::Display for TeachSkillLoopPhase {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Plan => f.write_str("plan"),
            Self::Skills => f.write_str("skills"),
            Self::Wiring => f.write_str("wiring"),
            Self::Exam => f.write_str("exam"),
            Self::Ready => f.write_str("ready"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopPhase {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "plan" => Ok(Self::Plan),
            "skills" => Ok(Self::Skills),
            "wiring" => Ok(Self::Wiring),
            "exam" => Ok(Self::Exam),
            "ready" => Ok(Self::Ready),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopPhase {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopPhase {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "An operand value of a reason: one cell, or a list of cells (e.g. the member sample rows of an aggregate group)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum TeachSkillLoopReasonValue {
    TeachSkillLoopCell(TeachSkillLoopCell),
    Array(::std::vec::Vec<TeachSkillLoopCell>),
}
impl ::std::convert::From<TeachSkillLoopCell> for TeachSkillLoopReasonValue {
    fn from(value: TeachSkillLoopCell) -> Self {
        Self::TeachSkillLoopCell(value)
    }
}
impl ::std::convert::From<::std::vec::Vec<TeachSkillLoopCell>> for TeachSkillLoopReasonValue {
    fn from(value: ::std::vec::Vec<TeachSkillLoopCell>) -> Self {
        Self::Array(value)
    }
}
#[doc = "Who last wrote the lesson and at which draft version (D-32) — what a new session / device resumes from (R-28)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopResume {
    #[doc = "team_sessions draft_version of that write."]
    pub draft_version: u64,
    pub updated_at: ::chrono::DateTime<::chrono::offset::Utc>,
    #[doc = "Actor of the last write; null for a state upgraded from a session that predates the lesson state."]
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub updated_by: ::std::option::Option<TeachSkillLoopResumeUpdatedBy>,
}
#[doc = "Actor of the last write; null for a state upgraded from a session that predates the lesson state."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopResumeUpdatedBy(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopResumeUpdatedBy {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopResumeUpdatedBy> for ::std::string::String {
    fn from(value: TeachSkillLoopResumeUpdatedBy) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopResumeUpdatedBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopResumeUpdatedBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopResumeUpdatedBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopResumeUpdatedBy {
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
#[doc = "How a teacher turn was routed to a skill (D-36), written to loop.turn_index BEFORE any model call. cursor = no reference, the turn is about the skill under the cursor; explicit = exactly one deterministic reference (letter, name, id — process_ir/refs.py); classifier_confirmed = the topic classifier proposed a skill and the teacher confirmed; wiring = ≥ 2 references that the wiring grammar parsed (D-26); general = a question that changes nothing; ambiguous = unresolved, Tím asks which skill (nothing applied). Turns routed general/ambiguous are never context for any skill (AD-SPEC4-4). Also the `route` label of agentos_teach_route_total."]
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
pub enum TeachSkillLoopRouteKind {
    #[serde(rename = "cursor")]
    Cursor,
    #[serde(rename = "explicit")]
    Explicit,
    #[serde(rename = "classifier_confirmed")]
    ClassifierConfirmed,
    #[serde(rename = "wiring")]
    Wiring,
    #[serde(rename = "general")]
    General,
    #[serde(rename = "ambiguous")]
    Ambiguous,
}
impl ::std::fmt::Display for TeachSkillLoopRouteKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Cursor => f.write_str("cursor"),
            Self::Explicit => f.write_str("explicit"),
            Self::ClassifierConfirmed => f.write_str("classifier_confirmed"),
            Self::Wiring => f.write_str("wiring"),
            Self::General => f.write_str("general"),
            Self::Ambiguous => f.write_str("ambiguous"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopRouteKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "cursor" => Ok(Self::Cursor),
            "explicit" => Ok(Self::Explicit),
            "classifier_confirmed" => Ok(Self::ClassifierConfirmed),
            "wiring" => Ok(Self::Wiring),
            "general" => Ok(Self::General),
            "ambiguous" => Ok(Self::Ambiguous),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopRouteKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopRouteKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Raw key values of a row, by the teacher's key column names (compute_golden_diff `_present_key`)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct TeachSkillLoopRowKey(
    pub ::std::collections::HashMap<::std::string::String, TeachSkillLoopCell>,
);
impl ::std::ops::Deref for TeachSkillLoopRowKey {
    type Target = ::std::collections::HashMap<::std::string::String, TeachSkillLoopCell>;
    fn deref(&self) -> &::std::collections::HashMap<::std::string::String, TeachSkillLoopCell> {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopRowKey>
    for ::std::collections::HashMap<::std::string::String, TeachSkillLoopCell>
{
    fn from(value: TeachSkillLoopRowKey) -> Self {
        value.0
    }
}
impl ::std::convert::From<::std::collections::HashMap<::std::string::String, TeachSkillLoopCell>>
    for TeachSkillLoopRowKey
{
    fn from(value: ::std::collections::HashMap<::std::string::String, TeachSkillLoopCell>) -> Self {
        Self(value)
    }
}
#[doc = "Per-row outcome of a skill test (R-18): kept / dropped / changed / added for row steps, and the reconcile executor's own `_match` values (operations/reconcile.py) verbatim for reconcile."]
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
pub enum TeachSkillLoopRowOutcome {
    #[serde(rename = "kept")]
    Kept,
    #[serde(rename = "dropped")]
    Dropped,
    #[serde(rename = "changed")]
    Changed,
    #[serde(rename = "added")]
    Added,
    #[serde(rename = "match")]
    Match,
    #[serde(rename = "mismatch")]
    Mismatch,
    #[serde(rename = "missing_left")]
    MissingLeft,
    #[serde(rename = "missing_right")]
    MissingRight,
}
impl ::std::fmt::Display for TeachSkillLoopRowOutcome {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Kept => f.write_str("kept"),
            Self::Dropped => f.write_str("dropped"),
            Self::Changed => f.write_str("changed"),
            Self::Added => f.write_str("added"),
            Self::Match => f.write_str("match"),
            Self::Mismatch => f.write_str("mismatch"),
            Self::MissingLeft => f.write_str("missing_left"),
            Self::MissingRight => f.write_str("missing_right"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopRowOutcome {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "kept" => Ok(Self::Kept),
            "dropped" => Ok(Self::Dropped),
            "changed" => Ok(Self::Changed),
            "added" => Ok(Self::Added),
            "match" => Ok(Self::Match),
            "mismatch" => Ok(Self::Mismatch),
            "missing_left" => Ok(Self::MissingLeft),
            "missing_right" => Ok(Self::MissingRight),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopRowOutcome {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopRowOutcome {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "One deterministic reason for a row's outcome, produced from the executor's own evaluation (D-23) — never by an LLM and never fed to a prompt (R-19, R-27)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopRowReason {
    #[doc = "Reason code (D-23); the vocabulary and its copy are owned by process_ir/explain_copy.py."]
    pub code: TeachSkillLoopRowReasonCode,
    #[doc = "Platform copy rendered from code + values (vi-VN number format), e.g. 'dòng 3 bị loại vì Chênh lệch = 1.500 > 1.000'. Never model text."]
    pub text: TeachSkillLoopRowReasonText,
    #[doc = "Real operand values read from the executor frames, by operand name."]
    pub values: ::std::collections::HashMap<::std::string::String, TeachSkillLoopReasonValue>,
}
#[doc = "Reason code (D-23); the vocabulary and its copy are owned by process_ir/explain_copy.py."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopRowReasonCode(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopRowReasonCode {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopRowReasonCode> for ::std::string::String {
    fn from(value: TeachSkillLoopRowReasonCode) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopRowReasonCode {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopRowReasonCode {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopRowReasonCode {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopRowReasonCode {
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
#[doc = "Platform copy rendered from code + values (vi-VN number format), e.g. 'dòng 3 bị loại vì Chênh lệch = 1.500 > 1.000'. Never model text."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopRowReasonText(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopRowReasonText {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopRowReasonText> for ::std::string::String {
    fn from(value: TeachSkillLoopRowReasonText) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopRowReasonText {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopRowReasonText {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopRowReasonText {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopRowReasonText {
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
#[doc = "What a skill is (D-21): a Source, a Step of one ProcessIrStepKind, an Output or a Notification. Param and Approval are not skills. Also the `step_kind` label of agentos_teach_skill_corrections (D-28)."]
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
pub enum TeachSkillLoopSkillKind {
    #[serde(rename = "source")]
    Source,
    #[serde(rename = "clean")]
    Clean,
    #[serde(rename = "merge_concat")]
    MergeConcat,
    #[serde(rename = "join")]
    Join,
    #[serde(rename = "aggregate")]
    Aggregate,
    #[serde(rename = "reconcile")]
    Reconcile,
    #[serde(rename = "output")]
    Output,
    #[serde(rename = "notification")]
    Notification,
}
impl ::std::fmt::Display for TeachSkillLoopSkillKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Source => f.write_str("source"),
            Self::Clean => f.write_str("clean"),
            Self::MergeConcat => f.write_str("merge_concat"),
            Self::Join => f.write_str("join"),
            Self::Aggregate => f.write_str("aggregate"),
            Self::Reconcile => f.write_str("reconcile"),
            Self::Output => f.write_str("output"),
            Self::Notification => f.write_str("notification"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopSkillKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "source" => Ok(Self::Source),
            "clean" => Ok(Self::Clean),
            "merge_concat" => Ok(Self::MergeConcat),
            "join" => Ok(Self::Join),
            "aggregate" => Ok(Self::Aggregate),
            "reconcile" => Ok(Self::Reconcile),
            "output" => Ok(Self::Output),
            "notification" => Ok(Self::Notification),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopSkillKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopSkillKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Result of running ONE skill's compiled node through the real executor on the sample rows (R-18). test_digest = sha256(element_digest ‖ input_digest ‖ run_clock); a lock must send the current one (R-20)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopSkillTest {
    pub result: TeachSkillLoopTestResult,
    pub rows_after: u64,
    pub rows_before: u64,
    pub table: TeachSkillLoopTestTable,
    pub test_digest: ProcessIrDigest,
    #[doc = "True when the table was cut at EXPLAIN_MAX_ROWS or the test ran on the first SAMPLE_MAX_ROWS rows of a longer sample (rows_before of a Source = rows of the file); stated, never silent."]
    pub truncated: bool,
}
#[doc = "One skill card (D-29): an IR element (Source/Step/Output/Notification) with its stable letter, state, explanation and latest test."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopSkillView {
    #[doc = "Teacher corrections applied to this skill (report only; no cap in v3, AD-SPEC4-1)."]
    pub corrections: u64,
    #[doc = "Opaque digest of the element (D-22). The long-lesson scorer compares it between observations to detect unintended changes to a locked skill (R-34 a)."]
    pub element_digest: ProcessIrDigest,
    pub element_id: ProcessIrElementRef,
    pub explanation: TeachSkillLoopExplanation,
    pub kind: TeachSkillLoopSkillKind,
    pub letter: ProcessIrSkillLetter,
    #[doc = "IR `name`, or the platform default name of the kind when the element has none."]
    pub name: TeachSkillLoopSkillViewName,
    #[doc = "Every question still open on this skill (resume shows them, R-28); `question` is the one Tím asks now."]
    pub open_questions: ::std::vec::Vec<ProcessIrQuestion>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub question: ::std::option::Option<ProcessIrQuestion>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub stale_reason: ::std::option::Option<ProcessIrSkillStaleReason>,
    pub state: ProcessIrSkillState,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub test: ::std::option::Option<TeachSkillLoopSkillTest>,
}
#[doc = "IR `name`, or the platform default name of the kind when the element has none."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopSkillViewName(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopSkillViewName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopSkillViewName> for ::std::string::String {
    fn from(value: TeachSkillLoopSkillViewName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopSkillViewName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopSkillViewName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopSkillViewName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopSkillViewName {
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
#[doc = "Result of one skill test on the real sample rows (R-18/R-19, D-28). Only `pass` (or `no_effect` confirmed by the teacher) is lockable; `explain_mismatch` = the per-row reasons did not reproduce the executor's own result, so no reason is shown and the skill cannot be locked (fail-loud)."]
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
pub enum TeachSkillLoopTestResult {
    #[serde(rename = "pass")]
    Pass,
    #[serde(rename = "fail")]
    Fail,
    #[serde(rename = "no_rows")]
    NoRows,
    #[serde(rename = "pending")]
    Pending,
    #[serde(rename = "no_effect")]
    NoEffect,
    #[serde(rename = "explain_mismatch")]
    ExplainMismatch,
}
impl ::std::fmt::Display for TeachSkillLoopTestResult {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Pass => f.write_str("pass"),
            Self::Fail => f.write_str("fail"),
            Self::NoRows => f.write_str("no_rows"),
            Self::Pending => f.write_str("pending"),
            Self::NoEffect => f.write_str("no_effect"),
            Self::ExplainMismatch => f.write_str("explain_mismatch"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopTestResult {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "pass" => Ok(Self::Pass),
            "fail" => Ok(Self::Fail),
            "no_rows" => Ok(Self::NoRows),
            "pending" => Ok(Self::Pending),
            "no_effect" => Ok(Self::NoEffect),
            "explain_mismatch" => Ok(Self::ExplainMismatch),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopTestResult {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopTestResult {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "One row of the before/after table of a skill test."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopTestRow {
    #[doc = "Values in the order of table.columns."]
    pub cells: ::std::vec::Vec<TeachSkillLoopCell>,
    pub outcome: TeachSkillLoopRowOutcome,
    #[doc = "≥ 1 per row when result ≠ explain_mismatch; empty when the reasons were withheld."]
    pub reasons: ::std::vec::Vec<TeachSkillLoopRowReason>,
    #[doc = "1-based sample row number the teacher sees (the hidden __row). For a row the step creates (aggregate group, join/reconcile pair) it is the 1-based position in the step output; its source rows are in the reasons' values."]
    pub row: ::std::num::NonZeroU64,
}
#[doc = "The before/after table of a skill test, at most EXPLAIN_MAX_ROWS rows (see SkillTest.truncated)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopTestTable {
    pub columns: ::std::vec::Vec<::std::string::String>,
    pub rows: ::std::vec::Vec<TeachSkillLoopTestRow>,
}
#[doc = "Which skill(s) one teacher turn belongs to (D-32/D-36). Points at the chat message by id; never copies chat text."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopTurnIndexEntry {
    pub at: ::chrono::DateTime<::chrono::offset::Utc>,
    #[doc = "team_chat_messages id of the turn (null when the turn did not come through chat, e.g. the plan description)."]
    #[serde(deserialize_with = "::std::option::Option::deserialize")]
    pub message_id: ::std::option::Option<TeachSkillLoopTurnIndexEntryMessageId>,
    pub route: TeachSkillLoopRouteKind,
    #[doc = "Skills this turn is context for (D-33); one for cursor/explicit/classifier_confirmed, the wired skills for wiring, empty for general/ambiguous."]
    pub skill_ids: ::std::vec::Vec<ProcessIrElementRef>,
    #[doc = "Index into process_ir.turns."]
    pub turn: u64,
}
#[doc = "team_chat_messages id of the turn (null when the turn did not come through chat, e.g. the plan description)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopTurnIndexEntryMessageId(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopTurnIndexEntryMessageId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopTurnIndexEntryMessageId> for ::std::string::String {
    fn from(value: TeachSkillLoopTurnIndexEntryMessageId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopTurnIndexEntryMessageId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^tcm_[0-9a-z]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^tcm_[0-9a-z]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopTurnIndexEntryMessageId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopTurnIndexEntryMessageId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopTurnIndexEntryMessageId {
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
#[doc = "One differing cell (compute_golden_diff value_differs item)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopValueDiffer {
    pub actual: TeachSkillLoopCell,
    pub col: ::std::string::String,
    pub expected: TeachSkillLoopCell,
    pub key: TeachSkillLoopRowKey,
}
#[doc = "The element an approval of a wiring proposal gates."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct TeachSkillLoopWiringApprovalTarget(pub ProcessIrElementRef);
impl ::std::ops::Deref for TeachSkillLoopWiringApprovalTarget {
    type Target = ProcessIrElementRef;
    fn deref(&self) -> &ProcessIrElementRef {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopWiringApprovalTarget> for ProcessIrElementRef {
    fn from(value: TeachSkillLoopWiringApprovalTarget) -> Self {
        value.0
    }
}
impl ::std::convert::From<ProcessIrElementRef> for TeachSkillLoopWiringApprovalTarget {
    fn from(value: ProcessIrElementRef) -> Self {
        Self(value)
    }
}
impl ::std::fmt::Display for TeachSkillLoopWiringApprovalTarget {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        self.0.fmt(f)
    }
}
impl ::std::str::FromStr for TeachSkillLoopWiringApprovalTarget {
    type Err = <ProcessIrElementRef as ::std::str::FromStr>::Err;
    fn from_str(value: &str) -> ::std::result::Result<Self, Self::Err> {
        Ok(Self(value.parse()?))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopWiringApprovalTarget {
    type Error = <ProcessIrElementRef as ::std::str::FromStr>::Err;
    fn try_from(value: &str) -> ::std::result::Result<Self, Self::Error> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<String> for TeachSkillLoopWiringApprovalTarget {
    type Error = <ProcessIrElementRef as ::std::str::FromStr>::Err;
    fn try_from(value: String) -> ::std::result::Result<Self, Self::Error> {
        value.parse()
    }
}
#[doc = "Outcome of one deterministic wiring check."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopWiringCheck {
    pub code: TeachSkillLoopWiringCheckCode,
    #[doc = "Skills the check is about (named in the message on failure)."]
    pub letters: ::std::vec::Vec<ProcessIrSkillLetter>,
    pub ok: bool,
    #[doc = "Platform copy naming the letters."]
    pub text: ::std::string::String,
}
#[doc = "Deterministic wiring checks of R-22: no cycle; upstream output columns ⊇ columns the downstream skill needs; join keys on both inputs; reconcile has exactly two sides with keys/compare columns on both; every skill reaches an output; an approval points at an existing step."]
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
pub enum TeachSkillLoopWiringCheckCode {
    #[serde(rename = "no_cycle")]
    NoCycle,
    #[serde(rename = "columns_available")]
    ColumnsAvailable,
    #[serde(rename = "join_keys_present")]
    JoinKeysPresent,
    #[serde(rename = "reconcile_sides")]
    ReconcileSides,
    #[serde(rename = "reaches_output")]
    ReachesOutput,
    #[serde(rename = "approval_target")]
    ApprovalTarget,
}
impl ::std::fmt::Display for TeachSkillLoopWiringCheckCode {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::NoCycle => f.write_str("no_cycle"),
            Self::ColumnsAvailable => f.write_str("columns_available"),
            Self::JoinKeysPresent => f.write_str("join_keys_present"),
            Self::ReconcileSides => f.write_str("reconcile_sides"),
            Self::ReachesOutput => f.write_str("reaches_output"),
            Self::ApprovalTarget => f.write_str("approval_target"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopWiringCheckCode {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "no_cycle" => Ok(Self::NoCycle),
            "columns_available" => Ok(Self::ColumnsAvailable),
            "join_keys_present" => Ok(Self::JoinKeysPresent),
            "reconcile_sides" => Ok(Self::ReconcileSides),
            "reaches_output" => Ok(Self::ReachesOutput),
            "approval_target" => Ok(Self::ApprovalTarget),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopWiringCheckCode {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopWiringCheckCode {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "The input element ids a wiring proposal gives one target, in order."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct TeachSkillLoopWiringInputs(pub ::std::vec::Vec<ProcessIrElementRef>);
impl ::std::ops::Deref for TeachSkillLoopWiringInputs {
    type Target = ::std::vec::Vec<ProcessIrElementRef>;
    fn deref(&self) -> &::std::vec::Vec<ProcessIrElementRef> {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopWiringInputs> for ::std::vec::Vec<ProcessIrElementRef> {
    fn from(value: TeachSkillLoopWiringInputs) -> Self {
        value.0
    }
}
impl ::std::convert::From<::std::vec::Vec<ProcessIrElementRef>> for TeachSkillLoopWiringInputs {
    fn from(value: ::std::vec::Vec<ProcessIrElementRef>) -> Self {
        Self(value)
    }
}
#[doc = "`outcome` label of agentos_teach_wiring_parse_total (D-28)."]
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
pub enum TeachSkillLoopWiringOutcome {
    #[serde(rename = "applied")]
    Applied,
    #[serde(rename = "proposed")]
    Proposed,
    #[serde(rename = "rejected")]
    Rejected,
    #[serde(rename = "unparsed")]
    Unparsed,
}
impl ::std::fmt::Display for TeachSkillLoopWiringOutcome {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Applied => f.write_str("applied"),
            Self::Proposed => f.write_str("proposed"),
            Self::Rejected => f.write_str("rejected"),
            Self::Unparsed => f.write_str("unparsed"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopWiringOutcome {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "applied" => Ok(Self::Applied),
            "proposed" => Ok(Self::Proposed),
            "rejected" => Ok(Self::Rejected),
            "unparsed" => Ok(Self::Unparsed),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopWiringOutcome {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopWiringOutcome {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "A wiring proposal awaiting the teacher's confirmation (wiring.WiringPlan.state(), D-26/D-35): wiring.confirm_edits re-plans it against the current IR and refuses with WIRING_STALE when proposal_digest no longer matches."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopWiringPending {
    #[doc = "Approval element id → the element it gates."]
    pub approvals: ::std::collections::HashMap<
        TeachSkillLoopWiringPendingApprovalsKey,
        TeachSkillLoopWiringApprovalTarget,
    >,
    #[doc = "Target element id → its input element ids, in order."]
    pub assign: ::std::collections::HashMap<
        TeachSkillLoopWiringPendingAssignKey,
        TeachSkillLoopWiringInputs,
    >,
    pub proposal_digest: ProcessIrDigest,
    pub source: TeachSkillLoopWiringSource,
}
#[doc = "`TeachSkillLoopWiringPendingApprovalsKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopWiringPendingApprovalsKey(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopWiringPendingApprovalsKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopWiringPendingApprovalsKey> for ::std::string::String {
    fn from(value: TeachSkillLoopWiringPendingApprovalsKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopWiringPendingApprovalsKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopWiringPendingApprovalsKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopWiringPendingApprovalsKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopWiringPendingApprovalsKey {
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
#[doc = "`TeachSkillLoopWiringPendingAssignKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct TeachSkillLoopWiringPendingAssignKey(::std::string::String);
impl ::std::ops::Deref for TeachSkillLoopWiringPendingAssignKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<TeachSkillLoopWiringPendingAssignKey> for ::std::string::String {
    fn from(value: TeachSkillLoopWiringPendingAssignKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for TeachSkillLoopWiringPendingAssignKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopWiringPendingAssignKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopWiringPendingAssignKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for TeachSkillLoopWiringPendingAssignKey {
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
#[doc = "A wiring proposal (D-26) — the `wiring` member of the loop view. Confirmable only when every check is ok."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct TeachSkillLoopWiringProposal {
    pub checks: ::std::vec::Vec<TeachSkillLoopWiringCheck>,
    #[doc = "True once the teacher confirmed it (wiring.confirm with proposal_digest); an LLM proposal is never applied unconfirmed."]
    pub confirmed: bool,
    pub edges: ::std::vec::Vec<TeachSkillLoopEdge>,
    pub proposal_digest: ProcessIrDigest,
    #[doc = "Deterministic read-back, e.g. 'Em hiểu: A → B, …'."]
    pub readback: ::std::string::String,
    pub source: TeachSkillLoopWiringSource,
}
#[doc = "Who produced a wiring proposal (D-26): the deterministic grammar, the LLM fallback (proposal only, needs confirmation), or Tím from the IR's existing edges. Also the `source` label of agentos_teach_wiring_parse_total."]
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
pub enum TeachSkillLoopWiringSource {
    #[serde(rename = "grammar")]
    Grammar,
    #[serde(rename = "llm")]
    Llm,
    #[serde(rename = "tim")]
    Tim,
}
impl ::std::fmt::Display for TeachSkillLoopWiringSource {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Grammar => f.write_str("grammar"),
            Self::Llm => f.write_str("llm"),
            Self::Tim => f.write_str("tim"),
        }
    }
}
impl ::std::str::FromStr for TeachSkillLoopWiringSource {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "grammar" => Ok(Self::Grammar),
            "llm" => Ok(Self::Llm),
            "tim" => Ok(Self::Tim),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for TeachSkillLoopWiringSource {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for TeachSkillLoopWiringSource {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "One vendor plugged into the external MCP gateway as DATA (spec mcp-external-gateway R-13). Stored platform-level in vendor_profiles.profile (services/runtime/tools/vendor_profiles.py validates against this file, then applies the semantic rules the schema cannot express: every *_by_env URL passes the R-12 URL guard, app_ref_by_env.<env> names exactly that environment's app in vault scope mcp-ext, path templates carry no host or '..', egress_classes respect the data-class egress policy, no secret-shaped value). No secret ever lives here — app id/secret are vault references, tokens live in mcp_credentials."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfile {
    pub account_kinds: ::std::vec::Vec<VendorProfileAccountKind>,
    #[doc = "Value of the {api_version} placeholder in tool paths."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub api_version: ::std::option::Option<VendorProfileApiVersion>,
    pub auth: VendorProfileAuth,
    #[doc = "vendor_rest: API base per environment; its host must be in that environment's mcp_endpoints.allowed_hosts (vendor_profiles.profile_host_gaps)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub base_url_by_env: ::std::option::Option<VendorProfileUrlByEnv>,
    #[doc = "Label of the 'Kết nối' button in the Portal."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub display_name: ::std::option::Option<VendorProfileDisplayName>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub errors: ::std::option::Option<VendorProfileErrors>,
    pub kind: VendorProfileKind,
    #[doc = "vendor_mcp only: the vendor's MCP endpoint per environment (relay mode)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub mcp_url_by_env: ::std::option::Option<VendorProfileUrlByEnv>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub rate_limit: ::std::option::Option<VendorProfileRateLimit>,
    #[doc = "Lowercase kebab-case, no '_' (the gateway's target prefix separator). Same key as mcp_servers / mcp_endpoints / the catalog fixture."]
    pub server_key: VendorProfileServerKey,
    #[doc = "A fictitious vendor used only by tests/E2E (R-13 proof)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub synthetic: ::std::option::Option<bool>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub timeout_s: ::std::option::Option<::std::num::NonZeroU64>,
    #[doc = "vendor_rest only: tool name -> HTTP mapping."]
    #[serde(
        default,
        skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
    )]
    pub tools: ::std::collections::HashMap<VendorProfileToolsKey, VendorProfileTool>,
    #[doc = "Values of path/query placeholders that are constant per vendor (e.g. api_version)."]
    #[serde(
        default,
        skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
    )]
    pub vars: ::std::collections::HashMap<VendorProfileVarsKey, VendorProfileVarsValue>,
}
#[doc = "`VendorProfileAccountKind`"]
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
pub enum VendorProfileAccountKind {
    #[serde(rename = "page")]
    Page,
    #[serde(rename = "ig_account")]
    IgAccount,
    #[serde(rename = "waba_phone")]
    WabaPhone,
    #[serde(rename = "oa")]
    Oa,
    #[serde(rename = "shop")]
    Shop,
    #[serde(rename = "ad_account")]
    AdAccount,
}
impl ::std::fmt::Display for VendorProfileAccountKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Page => f.write_str("page"),
            Self::IgAccount => f.write_str("ig_account"),
            Self::WabaPhone => f.write_str("waba_phone"),
            Self::Oa => f.write_str("oa"),
            Self::Shop => f.write_str("shop"),
            Self::AdAccount => f.write_str("ad_account"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileAccountKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "page" => Ok(Self::Page),
            "ig_account" => Ok(Self::IgAccount),
            "waba_phone" => Ok(Self::WabaPhone),
            "oa" => Ok(Self::Oa),
            "shop" => Ok(Self::Shop),
            "ad_account" => Ok(Self::AdAccount),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileAccountKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileAccountKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Value of the {api_version} placeholder in tool paths."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileApiVersion(::std::string::String);
impl ::std::ops::Deref for VendorProfileApiVersion {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileApiVersion> for ::std::string::String {
    fn from(value: VendorProfileApiVersion) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileApiVersion {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileApiVersion {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileApiVersion {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileApiVersion {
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
#[doc = "vault:mcp-ext/<server_key>/app/<env> — one app per environment; ci/uat may never reference the prod app (R-11)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileAppRefByEnv {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub ci: ::std::option::Option<VendorProfileAppRefByEnvCi>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub prod: ::std::option::Option<VendorProfileAppRefByEnvProd>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub uat: ::std::option::Option<VendorProfileAppRefByEnvUat>,
}
#[doc = "`VendorProfileAppRefByEnvCi`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileAppRefByEnvCi(::std::string::String);
impl ::std::ops::Deref for VendorProfileAppRefByEnvCi {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileAppRefByEnvCi> for ::std::string::String {
    fn from(value: VendorProfileAppRefByEnvCi) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileAppRefByEnvCi {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^vault:mcp-ext/[a-z0-9-]+/app/ci$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^vault:mcp-ext/[a-z0-9-]+/app/ci$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileAppRefByEnvCi {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileAppRefByEnvCi {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileAppRefByEnvCi {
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
#[doc = "`VendorProfileAppRefByEnvProd`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileAppRefByEnvProd(::std::string::String);
impl ::std::ops::Deref for VendorProfileAppRefByEnvProd {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileAppRefByEnvProd> for ::std::string::String {
    fn from(value: VendorProfileAppRefByEnvProd) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileAppRefByEnvProd {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^vault:mcp-ext/[a-z0-9-]+/app/prod$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^vault:mcp-ext/[a-z0-9-]+/app/prod$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileAppRefByEnvProd {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileAppRefByEnvProd {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileAppRefByEnvProd {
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
#[doc = "`VendorProfileAppRefByEnvUat`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileAppRefByEnvUat(::std::string::String);
impl ::std::ops::Deref for VendorProfileAppRefByEnvUat {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileAppRefByEnvUat> for ::std::string::String {
    fn from(value: VendorProfileAppRefByEnvUat) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileAppRefByEnvUat {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^vault:mcp-ext/[a-z0-9-]+/app/uat$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^vault:mcp-ext/[a-z0-9-]+/app/uat$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileAppRefByEnvUat {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileAppRefByEnvUat {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileAppRefByEnvUat {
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
#[doc = "`VendorProfileAudience`"]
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
pub enum VendorProfileAudience {
    #[serde(rename = "public")]
    Public,
    #[serde(rename = "direct")]
    Direct,
    #[serde(rename = "none")]
    None,
}
impl ::std::fmt::Display for VendorProfileAudience {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Public => f.write_str("public"),
            Self::Direct => f.write_str("direct"),
            Self::None => f.write_str("none"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileAudience {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "public" => Ok(Self::Public),
            "direct" => Ok(Self::Direct),
            "none" => Ok(Self::None),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileAudience {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileAudience {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileAuth`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileAuth {
    #[doc = "Header carrying the connected account_ref."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub account_header: ::std::option::Option<VendorProfileAuthAccountHeader>,
    pub app_ref_by_env: VendorProfileAppRefByEnv,
    #[doc = "static_header / hmac_sha256_signed: the vendor's own header or parameter that carries the token."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub header_name: ::std::option::Option<VendorProfileAuthHeaderName>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub oauth: ::std::option::Option<VendorProfileOauth>,
    pub scheme: VendorProfileAuthScheme,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub signing: ::std::option::Option<VendorProfileSigning>,
    #[doc = "Header (named in mcp_servers.credential_headers) on which the hub hands the adapter the vendor token."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub token_header: ::std::option::Option<VendorProfileAuthTokenHeader>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub token_placement: ::std::option::Option<VendorProfileTokenPlacement>,
}
#[doc = "Header carrying the connected account_ref."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileAuthAccountHeader(::std::string::String);
impl ::std::ops::Deref for VendorProfileAuthAccountHeader {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileAuthAccountHeader> for ::std::string::String {
    fn from(value: VendorProfileAuthAccountHeader) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileAuthAccountHeader {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileAuthAccountHeader {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileAuthAccountHeader {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileAuthAccountHeader {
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
#[doc = "static_header / hmac_sha256_signed: the vendor's own header or parameter that carries the token."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileAuthHeaderName(::std::string::String);
impl ::std::ops::Deref for VendorProfileAuthHeaderName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileAuthHeaderName> for ::std::string::String {
    fn from(value: VendorProfileAuthHeaderName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileAuthHeaderName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileAuthHeaderName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileAuthHeaderName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileAuthHeaderName {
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
#[doc = "`VendorProfileAuthScheme`"]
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
pub enum VendorProfileAuthScheme {
    #[serde(rename = "oauth2_bearer")]
    Oauth2Bearer,
    #[serde(rename = "oauth2_query_token")]
    Oauth2QueryToken,
    #[serde(rename = "hmac_sha256_signed")]
    HmacSha256Signed,
    #[serde(rename = "static_header")]
    StaticHeader,
}
impl ::std::fmt::Display for VendorProfileAuthScheme {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Oauth2Bearer => f.write_str("oauth2_bearer"),
            Self::Oauth2QueryToken => f.write_str("oauth2_query_token"),
            Self::HmacSha256Signed => f.write_str("hmac_sha256_signed"),
            Self::StaticHeader => f.write_str("static_header"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileAuthScheme {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "oauth2_bearer" => Ok(Self::Oauth2Bearer),
            "oauth2_query_token" => Ok(Self::Oauth2QueryToken),
            "hmac_sha256_signed" => Ok(Self::HmacSha256Signed),
            "static_header" => Ok(Self::StaticHeader),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileAuthScheme {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileAuthScheme {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Header (named in mcp_servers.credential_headers) on which the hub hands the adapter the vendor token."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileAuthTokenHeader(::std::string::String);
impl ::std::ops::Deref for VendorProfileAuthTokenHeader {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileAuthTokenHeader> for ::std::string::String {
    fn from(value: VendorProfileAuthTokenHeader) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileAuthTokenHeader {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileAuthTokenHeader {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileAuthTokenHeader {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileAuthTokenHeader {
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
#[doc = "`VendorProfileClassBucket`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileClassBucket {
    pub burst: ::std::num::NonZeroU64,
    pub requests_per_s: f64,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub scope: ::std::option::Option<VendorProfileLimitScope>,
}
#[doc = "Label of the 'Kết nối' button in the Portal."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileDisplayName(::std::string::String);
impl ::std::ops::Deref for VendorProfileDisplayName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileDisplayName> for ::std::string::String {
    fn from(value: VendorProfileDisplayName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileDisplayName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 80usize {
            return Err("longer than 80 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileDisplayName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileDisplayName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileDisplayName {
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
#[doc = "`VendorProfileEnvironment`"]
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
pub enum VendorProfileEnvironment {
    #[serde(rename = "ci")]
    Ci,
    #[serde(rename = "uat")]
    Uat,
    #[serde(rename = "prod")]
    Prod,
}
impl ::std::fmt::Display for VendorProfileEnvironment {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Ci => f.write_str("ci"),
            Self::Uat => f.write_str("uat"),
            Self::Prod => f.write_str("prod"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileEnvironment {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "ci" => Ok(Self::Ci),
            "uat" => Ok(Self::Uat),
            "prod" => Ok(Self::Prod),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileEnvironment {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileEnvironment {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "How the adapter reads a vendor error body and maps vendor codes to its closed reason set."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileErrors {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub code_path: ::std::option::Option<VendorProfileErrorsCodePath>,
    #[serde(
        default,
        skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
    )]
    pub map: ::std::collections::HashMap<VendorProfileErrorsMapKey, VendorProfileErrorsMapValue>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub success_codes: ::std::vec::Vec<VendorProfileErrorsSuccessCodesItem>,
}
#[doc = "`VendorProfileErrorsCodePath`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileErrorsCodePath(::std::string::String);
impl ::std::ops::Deref for VendorProfileErrorsCodePath {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileErrorsCodePath> for ::std::string::String {
    fn from(value: VendorProfileErrorsCodePath) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileErrorsCodePath {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z0-9_]+)+$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^\\$(\\.[A-Za-z0-9_]+)+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileErrorsCodePath {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileErrorsCodePath {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileErrorsCodePath {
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
#[doc = "`VendorProfileErrorsMapKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileErrorsMapKey(::std::string::String);
impl ::std::ops::Deref for VendorProfileErrorsMapKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileErrorsMapKey> for ::std::string::String {
    fn from(value: VendorProfileErrorsMapKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileErrorsMapKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_.-]{1,32}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_.-]{1,32}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileErrorsMapKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileErrorsMapKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileErrorsMapKey {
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
#[doc = "`VendorProfileErrorsMapValue`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileErrorsMapValue(::std::string::String);
impl ::std::ops::Deref for VendorProfileErrorsMapValue {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileErrorsMapValue> for ::std::string::String {
    fn from(value: VendorProfileErrorsMapValue) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileErrorsMapValue {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z_]{1,40}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z_]{1,40}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileErrorsMapValue {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileErrorsMapValue {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileErrorsMapValue {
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
#[doc = "`VendorProfileErrorsSuccessCodesItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum VendorProfileErrorsSuccessCodesItem {
    Integer(i64),
    String(::std::string::String),
}
impl ::std::fmt::Display for VendorProfileErrorsSuccessCodesItem {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match self {
            Self::Integer(x) => x.fmt(f),
            Self::String(x) => x.fmt(f),
        }
    }
}
impl ::std::convert::From<i64> for VendorProfileErrorsSuccessCodesItem {
    fn from(value: i64) -> Self {
        Self::Integer(value)
    }
}
#[doc = "`VendorProfileHttpMethod`"]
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
pub enum VendorProfileHttpMethod {
    #[serde(rename = "GET")]
    Get,
    #[serde(rename = "POST")]
    Post,
    #[serde(rename = "PUT")]
    Put,
    #[serde(rename = "PATCH")]
    Patch,
    #[serde(rename = "DELETE")]
    Delete,
}
impl ::std::fmt::Display for VendorProfileHttpMethod {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Get => f.write_str("GET"),
            Self::Post => f.write_str("POST"),
            Self::Put => f.write_str("PUT"),
            Self::Patch => f.write_str("PATCH"),
            Self::Delete => f.write_str("DELETE"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileHttpMethod {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "GET" => Ok(Self::Get),
            "POST" => Ok(Self::Post),
            "PUT" => Ok(Self::Put),
            "PATCH" => Ok(Self::Patch),
            "DELETE" => Ok(Self::Delete),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileHttpMethod {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileHttpMethod {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileIdempotency`"]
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
pub enum VendorProfileIdempotency {
    #[serde(rename = "required")]
    Required,
    #[serde(rename = "none")]
    None,
}
impl ::std::fmt::Display for VendorProfileIdempotency {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Required => f.write_str("required"),
            Self::None => f.write_str("none"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileIdempotency {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "required" => Ok(Self::Required),
            "none" => Ok(Self::None),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileIdempotency {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileIdempotency {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileKind`"]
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
pub enum VendorProfileKind {
    #[serde(rename = "vendor_rest")]
    VendorRest,
    #[serde(rename = "vendor_mcp")]
    VendorMcp,
}
impl ::std::fmt::Display for VendorProfileKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::VendorRest => f.write_str("vendor_rest"),
            Self::VendorMcp => f.write_str("vendor_mcp"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "vendor_rest" => Ok(Self::VendorRest),
            "vendor_mcp" => Ok(Self::VendorMcp),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileLimitScope`"]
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
pub enum VendorProfileLimitScope {
    #[serde(rename = "server")]
    Server,
    #[serde(rename = "account")]
    Account,
}
impl ::std::fmt::Display for VendorProfileLimitScope {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Server => f.write_str("server"),
            Self::Account => f.write_str("account"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileLimitScope {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "server" => Ok(Self::Server),
            "account" => Ok(Self::Account),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileLimitScope {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileLimitScope {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileOauth`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileOauth {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub accounts: ::std::option::Option<VendorProfileOauthAccounts>,
    #[doc = "Query parameters of the authorize URL. Refs: $.client_id, $.redirect_uri, $.state, $.scope, $.code_challenge, $.code_challenge_method. Absent = standard OAuth 2.0 (RFC 6749 + RFC 7636)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub authorize_params: ::std::option::Option<VendorProfileTemplate>,
    pub authorize_url_by_env: VendorProfileUrlByEnv,
    #[doc = "Extra query parameters the vendor adds to the redirect (e.g. an account id); exposed to templates as $.callback.<name>."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub callback_params:
        ::std::option::Option<::std::vec::Vec<VendorProfileOauthCallbackParamsItem>>,
    #[doc = "Authorization code → token. Absent = standard form POST to token_url."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub exchange: ::std::option::Option<VendorProfileOauthRequest>,
    #[serde(default = "defaults::default_bool::<true>")]
    pub pkce: bool,
    pub refresh: VendorProfileRefresh,
    #[doc = "Refresh token → new token pair. Absent = standard form POST to token_url (when refresh ≠ none)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub refresh_request: ::std::option::Option<VendorProfileOauthRequest>,
    #[doc = "Optional vendor-side revocation of a token on disconnect."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub revoke: ::std::option::Option<VendorProfileOauthRequest>,
    #[doc = "How the scopes are joined into the authorize URL's scope parameter."]
    #[serde(default = "defaults::vendor_profile_oauth_scope_separator")]
    pub scope_separator: VendorProfileOauthScopeSeparator,
    pub scopes: ::std::vec::Vec<VendorProfileOauthScopesItem>,
    #[doc = "Seconds; 0 = the vendor issues non-expiring tokens."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub token_ttl_hint_s: ::std::option::Option<i64>,
    pub token_url_by_env: VendorProfileUrlByEnv,
    #[doc = "Optional second step on the exchanged token (e.g. short → long-lived)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub upgrade: ::std::option::Option<VendorProfileOauthRequest>,
}
#[doc = "How one OAuth grant becomes one connection per vendor account (page, shop, OA…)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileOauthAccounts {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub account_kind: ::std::option::Option<VendorProfileAccountKind>,
    pub from: VendorProfileOauthAccountsFrom,
    #[doc = "A list (or one object) of accounts."]
    pub list: VendorProfileOauthAccountsList,
    pub map: VendorProfileOauthAccountsMap,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub request: ::std::option::Option<VendorProfileOauthAccountsRequest>,
}
#[doc = "`VendorProfileOauthAccountsFrom`"]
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
pub enum VendorProfileOauthAccountsFrom {
    #[serde(rename = "request")]
    Request,
    #[serde(rename = "token_answer")]
    TokenAnswer,
    #[serde(rename = "callback")]
    Callback,
}
impl ::std::fmt::Display for VendorProfileOauthAccountsFrom {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Request => f.write_str("request"),
            Self::TokenAnswer => f.write_str("token_answer"),
            Self::Callback => f.write_str("callback"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileOauthAccountsFrom {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "request" => Ok(Self::Request),
            "token_answer" => Ok(Self::TokenAnswer),
            "callback" => Ok(Self::Callback),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthAccountsFrom {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthAccountsFrom {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "A list (or one object) of accounts."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthAccountsList(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthAccountsList {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthAccountsList> for ::std::string::String {
    fn from(value: VendorProfileOauthAccountsList) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthAccountsList {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthAccountsList {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthAccountsList {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthAccountsList {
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
#[doc = "`VendorProfileOauthAccountsMap`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileOauthAccountsMap {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub access_token: ::std::option::Option<VendorProfileOauthAccountsMapAccessToken>,
    pub account_ref: VendorProfileOauthAccountsMapAccountRef,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub display_name: ::std::option::Option<VendorProfileOauthAccountsMapDisplayName>,
}
#[doc = "`VendorProfileOauthAccountsMapAccessToken`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthAccountsMapAccessToken(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthAccountsMapAccessToken {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthAccountsMapAccessToken> for ::std::string::String {
    fn from(value: VendorProfileOauthAccountsMapAccessToken) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthAccountsMapAccessToken {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthAccountsMapAccessToken {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthAccountsMapAccessToken {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthAccountsMapAccessToken {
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
#[doc = "`VendorProfileOauthAccountsMapAccountRef`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthAccountsMapAccountRef(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthAccountsMapAccountRef {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthAccountsMapAccountRef> for ::std::string::String {
    fn from(value: VendorProfileOauthAccountsMapAccountRef) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthAccountsMapAccountRef {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthAccountsMapAccountRef {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthAccountsMapAccountRef {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthAccountsMapAccountRef {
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
#[doc = "`VendorProfileOauthAccountsMapDisplayName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthAccountsMapDisplayName(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthAccountsMapDisplayName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthAccountsMapDisplayName> for ::std::string::String {
    fn from(value: VendorProfileOauthAccountsMapDisplayName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthAccountsMapDisplayName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthAccountsMapDisplayName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthAccountsMapDisplayName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthAccountsMapDisplayName {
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
#[doc = "GET on base_url with the granted token placed + signed like a tool call."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileOauthAccountsRequest {
    pub path: VendorProfileOauthAccountsRequestPath,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub query: ::std::option::Option<VendorProfileTemplate>,
}
#[doc = "`VendorProfileOauthAccountsRequestPath`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthAccountsRequestPath(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthAccountsRequestPath {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthAccountsRequestPath> for ::std::string::String {
    fn from(value: VendorProfileOauthAccountsRequestPath) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthAccountsRequestPath {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^(/[A-Za-z0-9_~{}-][A-Za-z0-9_.~{}-]*)+/?$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^(/[A-Za-z0-9_~{}-][A-Za-z0-9_.~{}-]*)+/?$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthAccountsRequestPath {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthAccountsRequestPath {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthAccountsRequestPath {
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
#[doc = "`VendorProfileOauthCallbackParamsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthCallbackParamsItem(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthCallbackParamsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthCallbackParamsItem> for ::std::string::String {
    fn from(value: VendorProfileOauthCallbackParamsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthCallbackParamsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,31}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,31}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthCallbackParamsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthCallbackParamsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthCallbackParamsItem {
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
#[doc = "`VendorProfileOauthRequest`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileOauthRequest {
    #[doc = "Where params go. Default: query for GET/DELETE, form for POST."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub encoding: ::std::option::Option<VendorProfileOauthRequestEncoding>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub error_code_path: ::std::option::Option<VendorProfileOauthRequestErrorCodePath>,
    #[serde(
        default,
        skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
    )]
    pub headers: ::std::collections::HashMap<
        VendorProfileOauthRequestHeadersKey,
        VendorProfileOauthRequestHeadersValue,
    >,
    pub method: VendorProfileOauthRequestMethod,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub params: ::std::option::Option<VendorProfileTemplate>,
    #[doc = "Replaces the token URL path / is appended to the base URL. No '..'."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub path: ::std::option::Option<VendorProfileOauthRequestPath>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub returns: ::std::option::Option<VendorProfileOauthReturns>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub success_codes: ::std::vec::Vec<VendorProfileOauthRequestSuccessCodesItem>,
    #[doc = "Host of the request: the environment's token_url_by_env or base_url_by_env (no other URL)."]
    #[serde(default = "defaults::vendor_profile_oauth_request_url_from")]
    pub url_from: VendorProfileOauthRequestUrlFrom,
}
#[doc = "Where params go. Default: query for GET/DELETE, form for POST."]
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
pub enum VendorProfileOauthRequestEncoding {
    #[serde(rename = "query")]
    Query,
    #[serde(rename = "form")]
    Form,
    #[serde(rename = "json")]
    Json,
}
impl ::std::fmt::Display for VendorProfileOauthRequestEncoding {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Query => f.write_str("query"),
            Self::Form => f.write_str("form"),
            Self::Json => f.write_str("json"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileOauthRequestEncoding {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "query" => Ok(Self::Query),
            "form" => Ok(Self::Form),
            "json" => Ok(Self::Json),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthRequestEncoding {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthRequestEncoding {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileOauthRequestErrorCodePath`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthRequestErrorCodePath(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthRequestErrorCodePath {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthRequestErrorCodePath> for ::std::string::String {
    fn from(value: VendorProfileOauthRequestErrorCodePath) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthRequestErrorCodePath {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthRequestErrorCodePath {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthRequestErrorCodePath {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthRequestErrorCodePath {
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
#[doc = "`VendorProfileOauthRequestHeadersKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthRequestHeadersKey(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthRequestHeadersKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthRequestHeadersKey> for ::std::string::String {
    fn from(value: VendorProfileOauthRequestHeadersKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthRequestHeadersKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthRequestHeadersKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthRequestHeadersKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthRequestHeadersKey {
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
#[doc = "`VendorProfileOauthRequestHeadersValue`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthRequestHeadersValue(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthRequestHeadersValue {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthRequestHeadersValue> for ::std::string::String {
    fn from(value: VendorProfileOauthRequestHeadersValue) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthRequestHeadersValue {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthRequestHeadersValue {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthRequestHeadersValue {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthRequestHeadersValue {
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
#[doc = "`VendorProfileOauthRequestMethod`"]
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
pub enum VendorProfileOauthRequestMethod {
    #[serde(rename = "GET")]
    Get,
    #[serde(rename = "POST")]
    Post,
    #[serde(rename = "DELETE")]
    Delete,
}
impl ::std::fmt::Display for VendorProfileOauthRequestMethod {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Get => f.write_str("GET"),
            Self::Post => f.write_str("POST"),
            Self::Delete => f.write_str("DELETE"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileOauthRequestMethod {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "GET" => Ok(Self::Get),
            "POST" => Ok(Self::Post),
            "DELETE" => Ok(Self::Delete),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthRequestMethod {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthRequestMethod {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Replaces the token URL path / is appended to the base URL. No '..'."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthRequestPath(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthRequestPath {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthRequestPath> for ::std::string::String {
    fn from(value: VendorProfileOauthRequestPath) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthRequestPath {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^(/[A-Za-z0-9_~{}-][A-Za-z0-9_.~{}-]*)+/?$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^(/[A-Za-z0-9_~{}-][A-Za-z0-9_.~{}-]*)+/?$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthRequestPath {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthRequestPath {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthRequestPath {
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
#[doc = "`VendorProfileOauthRequestSuccessCodesItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum VendorProfileOauthRequestSuccessCodesItem {
    Integer(i64),
    String(::std::string::String),
}
impl ::std::fmt::Display for VendorProfileOauthRequestSuccessCodesItem {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match self {
            Self::Integer(x) => x.fmt(f),
            Self::String(x) => x.fmt(f),
        }
    }
}
impl ::std::convert::From<i64> for VendorProfileOauthRequestSuccessCodesItem {
    fn from(value: i64) -> Self {
        Self::Integer(value)
    }
}
#[doc = "Host of the request: the environment's token_url_by_env or base_url_by_env (no other URL)."]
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
pub enum VendorProfileOauthRequestUrlFrom {
    #[serde(rename = "token_url")]
    TokenUrl,
    #[serde(rename = "base_url")]
    BaseUrl,
}
impl ::std::fmt::Display for VendorProfileOauthRequestUrlFrom {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::TokenUrl => f.write_str("token_url"),
            Self::BaseUrl => f.write_str("base_url"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileOauthRequestUrlFrom {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "token_url" => Ok(Self::TokenUrl),
            "base_url" => Ok(Self::BaseUrl),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthRequestUrlFrom {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthRequestUrlFrom {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::default::Default for VendorProfileOauthRequestUrlFrom {
    fn default() -> Self {
        VendorProfileOauthRequestUrlFrom::TokenUrl
    }
}
#[doc = "Where each token field sits in the vendor answer. *_expires_at = epoch seconds; *_expires_in = seconds from now."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileOauthReturns {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub access_token: ::std::option::Option<VendorProfileOauthReturnsAccessToken>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub account_ref: ::std::option::Option<VendorProfileOauthReturnsAccountRef>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub display_name: ::std::option::Option<VendorProfileOauthReturnsDisplayName>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub expires_at: ::std::option::Option<VendorProfileOauthReturnsExpiresAt>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub expires_in: ::std::option::Option<VendorProfileOauthReturnsExpiresIn>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub refresh_expires_at: ::std::option::Option<VendorProfileOauthReturnsRefreshExpiresAt>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub refresh_expires_in: ::std::option::Option<VendorProfileOauthReturnsRefreshExpiresIn>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub refresh_token: ::std::option::Option<VendorProfileOauthReturnsRefreshToken>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub scope: ::std::option::Option<VendorProfileOauthReturnsScope>,
}
#[doc = "`VendorProfileOauthReturnsAccessToken`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthReturnsAccessToken(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthReturnsAccessToken {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthReturnsAccessToken> for ::std::string::String {
    fn from(value: VendorProfileOauthReturnsAccessToken) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthReturnsAccessToken {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthReturnsAccessToken {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthReturnsAccessToken {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthReturnsAccessToken {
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
#[doc = "`VendorProfileOauthReturnsAccountRef`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthReturnsAccountRef(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthReturnsAccountRef {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthReturnsAccountRef> for ::std::string::String {
    fn from(value: VendorProfileOauthReturnsAccountRef) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthReturnsAccountRef {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthReturnsAccountRef {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthReturnsAccountRef {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthReturnsAccountRef {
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
#[doc = "`VendorProfileOauthReturnsDisplayName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthReturnsDisplayName(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthReturnsDisplayName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthReturnsDisplayName> for ::std::string::String {
    fn from(value: VendorProfileOauthReturnsDisplayName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthReturnsDisplayName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthReturnsDisplayName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthReturnsDisplayName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthReturnsDisplayName {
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
#[doc = "`VendorProfileOauthReturnsExpiresAt`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthReturnsExpiresAt(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthReturnsExpiresAt {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthReturnsExpiresAt> for ::std::string::String {
    fn from(value: VendorProfileOauthReturnsExpiresAt) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthReturnsExpiresAt {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthReturnsExpiresAt {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthReturnsExpiresAt {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthReturnsExpiresAt {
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
#[doc = "`VendorProfileOauthReturnsExpiresIn`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthReturnsExpiresIn(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthReturnsExpiresIn {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthReturnsExpiresIn> for ::std::string::String {
    fn from(value: VendorProfileOauthReturnsExpiresIn) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthReturnsExpiresIn {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthReturnsExpiresIn {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthReturnsExpiresIn {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthReturnsExpiresIn {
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
#[doc = "`VendorProfileOauthReturnsRefreshExpiresAt`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthReturnsRefreshExpiresAt(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthReturnsRefreshExpiresAt {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthReturnsRefreshExpiresAt> for ::std::string::String {
    fn from(value: VendorProfileOauthReturnsRefreshExpiresAt) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthReturnsRefreshExpiresAt {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthReturnsRefreshExpiresAt {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthReturnsRefreshExpiresAt {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthReturnsRefreshExpiresAt {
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
#[doc = "`VendorProfileOauthReturnsRefreshExpiresIn`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthReturnsRefreshExpiresIn(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthReturnsRefreshExpiresIn {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthReturnsRefreshExpiresIn> for ::std::string::String {
    fn from(value: VendorProfileOauthReturnsRefreshExpiresIn) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthReturnsRefreshExpiresIn {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthReturnsRefreshExpiresIn {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthReturnsRefreshExpiresIn {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthReturnsRefreshExpiresIn {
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
#[doc = "`VendorProfileOauthReturnsRefreshToken`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthReturnsRefreshToken(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthReturnsRefreshToken {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthReturnsRefreshToken> for ::std::string::String {
    fn from(value: VendorProfileOauthReturnsRefreshToken) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthReturnsRefreshToken {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthReturnsRefreshToken {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthReturnsRefreshToken {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthReturnsRefreshToken {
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
#[doc = "`VendorProfileOauthReturnsScope`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthReturnsScope(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthReturnsScope {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthReturnsScope> for ::std::string::String {
    fn from(value: VendorProfileOauthReturnsScope) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthReturnsScope {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^\\$(\\.[A-Za-z_][A-Za-z0-9_]*(\\[[0-9]+\\])*)*$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthReturnsScope {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthReturnsScope {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthReturnsScope {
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
#[doc = "How the scopes are joined into the authorize URL's scope parameter."]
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
pub enum VendorProfileOauthScopeSeparator {
    #[serde(rename = "space")]
    Space,
    #[serde(rename = "comma")]
    Comma,
}
impl ::std::fmt::Display for VendorProfileOauthScopeSeparator {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Space => f.write_str("space"),
            Self::Comma => f.write_str("comma"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileOauthScopeSeparator {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "space" => Ok(Self::Space),
            "comma" => Ok(Self::Comma),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthScopeSeparator {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthScopeSeparator {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::default::Default for VendorProfileOauthScopeSeparator {
    fn default() -> Self {
        VendorProfileOauthScopeSeparator::Space
    }
}
#[doc = "`VendorProfileOauthScopesItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileOauthScopesItem(::std::string::String);
impl ::std::ops::Deref for VendorProfileOauthScopesItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileOauthScopesItem> for ::std::string::String {
    fn from(value: VendorProfileOauthScopesItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileOauthScopesItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[A-Za-z0-9_.:/-]{1,128}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_.:/-]{1,128}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileOauthScopesItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileOauthScopesItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileOauthScopesItem {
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
#[doc = "At least min_interval_s between two calls of these tools to the same recipient (value of argument arg) of one account."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfilePerRecipient {
    pub arg: VendorProfilePerRecipientArg,
    pub min_interval_s: f64,
    pub tools: ::std::vec::Vec<VendorProfilePerRecipientToolsItem>,
}
#[doc = "`VendorProfilePerRecipientArg`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfilePerRecipientArg(::std::string::String);
impl ::std::ops::Deref for VendorProfilePerRecipientArg {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfilePerRecipientArg> for ::std::string::String {
    fn from(value: VendorProfilePerRecipientArg) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfilePerRecipientArg {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfilePerRecipientArg {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfilePerRecipientArg {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfilePerRecipientArg {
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
#[doc = "`VendorProfilePerRecipientToolsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfilePerRecipientToolsItem(::std::string::String);
impl ::std::ops::Deref for VendorProfilePerRecipientToolsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfilePerRecipientToolsItem> for ::std::string::String {
    fn from(value: VendorProfilePerRecipientToolsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfilePerRecipientToolsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfilePerRecipientToolsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfilePerRecipientToolsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfilePerRecipientToolsItem {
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
#[doc = "`VendorProfileQuota`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileQuota {
    pub class: VendorProfileQuotaClass,
    pub limit: ::std::num::NonZeroU64,
    pub name: VendorProfileQuotaName,
    pub scope: VendorProfileQuotaScope,
    pub window_s: ::std::num::NonZeroU64,
}
#[doc = "`VendorProfileQuotaClass`"]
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
pub enum VendorProfileQuotaClass {
    #[serde(rename = "read")]
    Read,
    #[serde(rename = "write")]
    Write,
    #[serde(rename = "all")]
    All,
}
impl ::std::fmt::Display for VendorProfileQuotaClass {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Read => f.write_str("read"),
            Self::Write => f.write_str("write"),
            Self::All => f.write_str("all"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileQuotaClass {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "read" => Ok(Self::Read),
            "write" => Ok(Self::Write),
            "all" => Ok(Self::All),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileQuotaClass {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileQuotaClass {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileQuotaName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileQuotaName(::std::string::String);
impl ::std::ops::Deref for VendorProfileQuotaName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileQuotaName> for ::std::string::String {
    fn from(value: VendorProfileQuotaName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileQuotaName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileQuotaName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileQuotaName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileQuotaName {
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
#[doc = "`VendorProfileQuotaScope`"]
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
pub enum VendorProfileQuotaScope {
    #[serde(rename = "tenant")]
    Tenant,
    #[serde(rename = "account")]
    Account,
}
impl ::std::fmt::Display for VendorProfileQuotaScope {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Tenant => f.write_str("tenant"),
            Self::Account => f.write_str("account"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileQuotaScope {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "tenant" => Ok(Self::Tenant),
            "account" => Ok(Self::Account),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileQuotaScope {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileQuotaScope {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileRateLimit`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileRateLimit {
    pub burst: ::std::num::NonZeroU64,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub classes: ::std::option::Option<VendorProfileRateLimitClasses>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max_retries: ::std::option::Option<i64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub max_wait_s: ::std::option::Option<f64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub per_recipient: ::std::option::Option<VendorProfilePerRecipient>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub quota_error_codes:
        ::std::option::Option<::std::vec::Vec<VendorProfileRateLimitQuotaErrorCodesItem>>,
    #[doc = "Platform-side request budgets per tenant or per account over a sliding window; over budget = upstream_rate_limited before any request."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub quotas: ::std::vec::Vec<VendorProfileQuota>,
    pub requests_per_s: f64,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub retry_after_header: ::std::option::Option<VendorProfileRateLimitRetryAfterHeader>,
    #[doc = "Vendor usage headers read as retry/backoff hints for READS only (writes are never delayed into a retry or repeated)."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub usage_headers: ::std::vec::Vec<VendorProfileUsageHeader>,
}
#[doc = "Extra token bucket per tool class (read = catalog readOnly, write = the rest); scope server = one per profile, account = one per vendor account (account header)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileRateLimitClasses {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub read: ::std::option::Option<VendorProfileClassBucket>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub write: ::std::option::Option<VendorProfileClassBucket>,
}
#[doc = "`VendorProfileRateLimitQuotaErrorCodesItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileRateLimitQuotaErrorCodesItem(::std::string::String);
impl ::std::ops::Deref for VendorProfileRateLimitQuotaErrorCodesItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileRateLimitQuotaErrorCodesItem> for ::std::string::String {
    fn from(value: VendorProfileRateLimitQuotaErrorCodesItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileRateLimitQuotaErrorCodesItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 64usize {
            return Err("longer than 64 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileRateLimitQuotaErrorCodesItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileRateLimitQuotaErrorCodesItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileRateLimitQuotaErrorCodesItem {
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
#[doc = "`VendorProfileRateLimitRetryAfterHeader`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileRateLimitRetryAfterHeader(::std::string::String);
impl ::std::ops::Deref for VendorProfileRateLimitRetryAfterHeader {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileRateLimitRetryAfterHeader> for ::std::string::String {
    fn from(value: VendorProfileRateLimitRetryAfterHeader) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileRateLimitRetryAfterHeader {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileRateLimitRetryAfterHeader {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileRateLimitRetryAfterHeader {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileRateLimitRetryAfterHeader {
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
#[doc = "`VendorProfileRefresh`"]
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
pub enum VendorProfileRefresh {
    #[serde(rename = "rotating")]
    Rotating,
    #[serde(rename = "reusable")]
    Reusable,
    #[serde(rename = "none")]
    None,
}
impl ::std::fmt::Display for VendorProfileRefresh {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Rotating => f.write_str("rotating"),
            Self::Reusable => f.write_str("reusable"),
            Self::None => f.write_str("none"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileRefresh {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "rotating" => Ok(Self::Rotating),
            "reusable" => Ok(Self::Reusable),
            "none" => Ok(Self::None),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileRefresh {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileRefresh {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Lowercase kebab-case, no '_' (the gateway's target prefix separator). Same key as mcp_servers / mcp_endpoints / the catalog fixture."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileServerKey(::std::string::String);
impl ::std::ops::Deref for VendorProfileServerKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileServerKey> for ::std::string::String {
    fn from(value: VendorProfileServerKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileServerKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z0-9][a-z0-9-]{0,62}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z0-9][a-z0-9-]{0,62}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileServerKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileServerKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileServerKey {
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
#[doc = "`VendorProfileSigning`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileSigning {
    pub algorithm: VendorProfileSigningAlgorithm,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub app_key_param: ::std::option::Option<VendorProfileSigningAppKeyParam>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub exclude_params: ::std::vec::Vec<VendorProfileSigningExcludeParamsItem>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sign_param: ::std::option::Option<VendorProfileSigningSignParam>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub string_to_sign: ::std::vec::Vec<VendorProfileSigningStringToSignItem>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub timestamp_param: ::std::option::Option<VendorProfileSigningTimestampParam>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub wrap_with_secret: ::std::option::Option<bool>,
}
#[doc = "`VendorProfileSigningAlgorithm`"]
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
pub enum VendorProfileSigningAlgorithm {
    #[serde(rename = "hmac_sha256_hex")]
    HmacSha256Hex,
}
impl ::std::fmt::Display for VendorProfileSigningAlgorithm {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::HmacSha256Hex => f.write_str("hmac_sha256_hex"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileSigningAlgorithm {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "hmac_sha256_hex" => Ok(Self::HmacSha256Hex),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileSigningAlgorithm {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileSigningAlgorithm {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileSigningAppKeyParam`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileSigningAppKeyParam(::std::string::String);
impl ::std::ops::Deref for VendorProfileSigningAppKeyParam {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileSigningAppKeyParam> for ::std::string::String {
    fn from(value: VendorProfileSigningAppKeyParam) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileSigningAppKeyParam {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileSigningAppKeyParam {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileSigningAppKeyParam {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileSigningAppKeyParam {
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
#[doc = "`VendorProfileSigningExcludeParamsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileSigningExcludeParamsItem(::std::string::String);
impl ::std::ops::Deref for VendorProfileSigningExcludeParamsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileSigningExcludeParamsItem> for ::std::string::String {
    fn from(value: VendorProfileSigningExcludeParamsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileSigningExcludeParamsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileSigningExcludeParamsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileSigningExcludeParamsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileSigningExcludeParamsItem {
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
#[doc = "`VendorProfileSigningSignParam`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileSigningSignParam(::std::string::String);
impl ::std::ops::Deref for VendorProfileSigningSignParam {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileSigningSignParam> for ::std::string::String {
    fn from(value: VendorProfileSigningSignParam) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileSigningSignParam {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileSigningSignParam {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileSigningSignParam {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileSigningSignParam {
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
#[doc = "`VendorProfileSigningStringToSignItem`"]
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
pub enum VendorProfileSigningStringToSignItem {
    #[serde(rename = "path")]
    Path,
    #[serde(rename = "sorted_params")]
    SortedParams,
    #[serde(rename = "body")]
    Body,
}
impl ::std::fmt::Display for VendorProfileSigningStringToSignItem {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Path => f.write_str("path"),
            Self::SortedParams => f.write_str("sorted_params"),
            Self::Body => f.write_str("body"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileSigningStringToSignItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "path" => Ok(Self::Path),
            "sorted_params" => Ok(Self::SortedParams),
            "body" => Ok(Self::Body),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileSigningStringToSignItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileSigningStringToSignItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileSigningTimestampParam`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileSigningTimestampParam(::std::string::String);
impl ::std::ops::Deref for VendorProfileSigningTimestampParam {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileSigningTimestampParam> for ::std::string::String {
    fn from(value: VendorProfileSigningTimestampParam) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileSigningTimestampParam {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileSigningTimestampParam {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileSigningTimestampParam {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileSigningTimestampParam {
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
#[doc = "Mapping template (vr_mapping language: \"$.ref\", {\"$const\": v}, {\"$json\": …}, nested objects)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct VendorProfileTemplate(pub ::serde_json::Map<::std::string::String, ::serde_json::Value>);
impl ::std::ops::Deref for VendorProfileTemplate {
    type Target = ::serde_json::Map<::std::string::String, ::serde_json::Value>;
    fn deref(&self) -> &::serde_json::Map<::std::string::String, ::serde_json::Value> {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileTemplate>
    for ::serde_json::Map<::std::string::String, ::serde_json::Value>
{
    fn from(value: VendorProfileTemplate) -> Self {
        value.0
    }
}
impl ::std::convert::From<::serde_json::Map<::std::string::String, ::serde_json::Value>>
    for VendorProfileTemplate
{
    fn from(value: ::serde_json::Map<::std::string::String, ::serde_json::Value>) -> Self {
        Self(value)
    }
}
#[doc = "Where the adapter puts the vendor token on each request (T-5 IR-2, T-1: four styles)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileTokenPlacement {
    #[serde(rename = "in")]
    pub in_: VendorProfileTokenPlacementIn,
    pub name: VendorProfileTokenPlacementName,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub prefix: ::std::option::Option<VendorProfileTokenPlacementPrefix>,
}
#[doc = "`VendorProfileTokenPlacementIn`"]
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
pub enum VendorProfileTokenPlacementIn {
    #[serde(rename = "header")]
    Header,
    #[serde(rename = "query")]
    Query,
}
impl ::std::fmt::Display for VendorProfileTokenPlacementIn {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Header => f.write_str("header"),
            Self::Query => f.write_str("query"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileTokenPlacementIn {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "header" => Ok(Self::Header),
            "query" => Ok(Self::Query),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileTokenPlacementIn {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileTokenPlacementIn {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`VendorProfileTokenPlacementName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileTokenPlacementName(::std::string::String);
impl ::std::ops::Deref for VendorProfileTokenPlacementName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileTokenPlacementName> for ::std::string::String {
    fn from(value: VendorProfileTokenPlacementName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileTokenPlacementName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileTokenPlacementName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileTokenPlacementName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileTokenPlacementName {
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
#[doc = "`VendorProfileTokenPlacementPrefix`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileTokenPlacementPrefix(::std::string::String);
impl ::std::ops::Deref for VendorProfileTokenPlacementPrefix {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileTokenPlacementPrefix> for ::std::string::String {
    fn from(value: VendorProfileTokenPlacementPrefix) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileTokenPlacementPrefix {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 32usize {
            return Err("longer than 32 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileTokenPlacementPrefix {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileTokenPlacementPrefix {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileTokenPlacementPrefix {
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
#[doc = "`VendorProfileTool`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileTool {
    pub audience: VendorProfileAudience,
    #[serde(default, skip_serializing_if = "::serde_json::Map::is_empty")]
    pub body: ::serde_json::Map<::std::string::String, ::serde_json::Value>,
    #[doc = "Data classes allowed out; default []. A write with audience public/direct must declare ≥1."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub egress_classes: ::std::option::Option<::std::vec::Vec<VendorProfileToolEgressClassesItem>>,
    #[doc = "Default none; a tool with audience public/direct or method PUT/PATCH/DELETE must say required (read/write itself comes from the catalog readOnlyHint; conformance --strict covers the rest)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub idempotency: ::std::option::Option<VendorProfileIdempotency>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub idempotency_header: ::std::option::Option<VendorProfileToolIdempotencyHeader>,
    pub method: VendorProfileHttpMethod,
    #[doc = "Path template; {name} placeholders only; no host, query or '..'."]
    pub path: VendorProfileToolPath,
    #[serde(
        default,
        skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
    )]
    pub query: ::std::collections::HashMap<VendorProfileToolQueryKey, VendorProfileToolQueryValue>,
    #[doc = "Name of the input argument that identifies who receives the message. Required when audience is direct (validated: it must be an argument the tool's path/query/body reads); the egress guard binds the recipient's own personal data to it."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub recipient_arg: ::std::option::Option<VendorProfileToolRecipientArg>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub requires_consent: ::std::option::Option<bool>,
    #[serde(default, skip_serializing_if = "::serde_json::Map::is_empty")]
    pub returns: ::serde_json::Map<::std::string::String, ::serde_json::Value>,
    #[doc = "Output carries user-generated vendor content ⇒ provenance external_untrusted (R-7)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub untrusted_content: ::std::option::Option<bool>,
}
#[doc = "`VendorProfileToolEgressClassesItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileToolEgressClassesItem(::std::string::String);
impl ::std::ops::Deref for VendorProfileToolEgressClassesItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileToolEgressClassesItem> for ::std::string::String {
    fn from(value: VendorProfileToolEgressClassesItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileToolEgressClassesItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileToolEgressClassesItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileToolEgressClassesItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileToolEgressClassesItem {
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
#[doc = "`VendorProfileToolIdempotencyHeader`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileToolIdempotencyHeader(::std::string::String);
impl ::std::ops::Deref for VendorProfileToolIdempotencyHeader {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileToolIdempotencyHeader> for ::std::string::String {
    fn from(value: VendorProfileToolIdempotencyHeader) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileToolIdempotencyHeader {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileToolIdempotencyHeader {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileToolIdempotencyHeader {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileToolIdempotencyHeader {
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
#[doc = "Path template; {name} placeholders only; no host, query or '..'."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileToolPath(::std::string::String);
impl ::std::ops::Deref for VendorProfileToolPath {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileToolPath> for ::std::string::String {
    fn from(value: VendorProfileToolPath) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileToolPath {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^/[A-Za-z0-9_.{}/-]{0,300}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^/[A-Za-z0-9_.{}/-]{0,300}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileToolPath {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileToolPath {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileToolPath {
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
#[doc = "`VendorProfileToolQueryKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileToolQueryKey(::std::string::String);
impl ::std::ops::Deref for VendorProfileToolQueryKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileToolQueryKey> for ::std::string::String {
    fn from(value: VendorProfileToolQueryKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileToolQueryKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9_.-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_.-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileToolQueryKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileToolQueryKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileToolQueryKey {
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
#[doc = "`VendorProfileToolQueryValue`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum VendorProfileToolQueryValue {
    String(VendorProfileToolQueryValueString),
    Object(::serde_json::Map<::std::string::String, ::serde_json::Value>),
}
impl ::std::convert::From<VendorProfileToolQueryValueString> for VendorProfileToolQueryValue {
    fn from(value: VendorProfileToolQueryValueString) -> Self {
        Self::String(value)
    }
}
impl ::std::convert::From<::serde_json::Map<::std::string::String, ::serde_json::Value>>
    for VendorProfileToolQueryValue
{
    fn from(value: ::serde_json::Map<::std::string::String, ::serde_json::Value>) -> Self {
        Self::Object(value)
    }
}
#[doc = "`VendorProfileToolQueryValueString`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileToolQueryValueString(::std::string::String);
impl ::std::ops::Deref for VendorProfileToolQueryValueString {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileToolQueryValueString> for ::std::string::String {
    fn from(value: VendorProfileToolQueryValueString) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileToolQueryValueString {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 200usize {
            return Err("longer than 200 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileToolQueryValueString {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileToolQueryValueString {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileToolQueryValueString {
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
#[doc = "Name of the input argument that identifies who receives the message. Required when audience is direct (validated: it must be an argument the tool's path/query/body reads); the egress guard binds the recipient's own personal data to it."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileToolRecipientArg(::std::string::String);
impl ::std::ops::Deref for VendorProfileToolRecipientArg {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileToolRecipientArg> for ::std::string::String {
    fn from(value: VendorProfileToolRecipientArg) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileToolRecipientArg {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z_][a-z0-9_]{0,63}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z_][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileToolRecipientArg {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileToolRecipientArg {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileToolRecipientArg {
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
#[doc = "`VendorProfileToolsKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileToolsKey(::std::string::String);
impl ::std::ops::Deref for VendorProfileToolsKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileToolsKey> for ::std::string::String {
    fn from(value: VendorProfileToolsKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileToolsKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileToolsKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileToolsKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileToolsKey {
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
#[doc = "`VendorProfileUrlByEnv`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileUrlByEnv {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub ci: ::std::option::Option<VendorProfileUrlByEnvCi>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub prod: ::std::option::Option<VendorProfileUrlByEnvProd>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub uat: ::std::option::Option<VendorProfileUrlByEnvUat>,
}
#[doc = "`VendorProfileUrlByEnvCi`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileUrlByEnvCi(::std::string::String);
impl ::std::ops::Deref for VendorProfileUrlByEnvCi {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileUrlByEnvCi> for ::std::string::String {
    fn from(value: VendorProfileUrlByEnvCi) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileUrlByEnvCi {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 500usize {
            return Err("longer than 500 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileUrlByEnvCi {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileUrlByEnvCi {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileUrlByEnvCi {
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
#[doc = "`VendorProfileUrlByEnvProd`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileUrlByEnvProd(::std::string::String);
impl ::std::ops::Deref for VendorProfileUrlByEnvProd {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileUrlByEnvProd> for ::std::string::String {
    fn from(value: VendorProfileUrlByEnvProd) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileUrlByEnvProd {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 500usize {
            return Err("longer than 500 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileUrlByEnvProd {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileUrlByEnvProd {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileUrlByEnvProd {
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
#[doc = "`VendorProfileUrlByEnvUat`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileUrlByEnvUat(::std::string::String);
impl ::std::ops::Deref for VendorProfileUrlByEnvUat {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileUrlByEnvUat> for ::std::string::String {
    fn from(value: VendorProfileUrlByEnvUat) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileUrlByEnvUat {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 500usize {
            return Err("longer than 500 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileUrlByEnvUat {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileUrlByEnvUat {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileUrlByEnvUat {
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
#[doc = "A response header holding JSON; every numeric wait_field anywhere in it is a time to regain access."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct VendorProfileUsageHeader {
    pub header: VendorProfileUsageHeaderHeader,
    pub wait_field: VendorProfileUsageHeaderWaitField,
    pub wait_unit: VendorProfileWaitUnit,
}
#[doc = "`VendorProfileUsageHeaderHeader`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileUsageHeaderHeader(::std::string::String);
impl ::std::ops::Deref for VendorProfileUsageHeaderHeader {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileUsageHeaderHeader> for ::std::string::String {
    fn from(value: VendorProfileUsageHeaderHeader) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileUsageHeaderHeader {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileUsageHeaderHeader {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileUsageHeaderHeader {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileUsageHeaderHeader {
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
#[doc = "`VendorProfileUsageHeaderWaitField`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileUsageHeaderWaitField(::std::string::String);
impl ::std::ops::Deref for VendorProfileUsageHeaderWaitField {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileUsageHeaderWaitField> for ::std::string::String {
    fn from(value: VendorProfileUsageHeaderWaitField) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileUsageHeaderWaitField {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[A-Za-z_][A-Za-z0-9_]{0,63}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z_][A-Za-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileUsageHeaderWaitField {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileUsageHeaderWaitField {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileUsageHeaderWaitField {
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
#[doc = "`VendorProfileVarsKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileVarsKey(::std::string::String);
impl ::std::ops::Deref for VendorProfileVarsKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileVarsKey> for ::std::string::String {
    fn from(value: VendorProfileVarsKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileVarsKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z_][a-z0-9_]{0,63}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z_][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileVarsKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileVarsKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileVarsKey {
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
#[doc = "`VendorProfileVarsValue`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct VendorProfileVarsValue(::std::string::String);
impl ::std::ops::Deref for VendorProfileVarsValue {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<VendorProfileVarsValue> for ::std::string::String {
    fn from(value: VendorProfileVarsValue) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for VendorProfileVarsValue {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[A-Za-z0-9._-]{1,64}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9._-]{1,64}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileVarsValue {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileVarsValue {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for VendorProfileVarsValue {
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
#[doc = "`VendorProfileWaitUnit`"]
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
pub enum VendorProfileWaitUnit {
    #[serde(rename = "s")]
    S,
    #[serde(rename = "min")]
    Min,
}
impl ::std::fmt::Display for VendorProfileWaitUnit {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::S => f.write_str("s"),
            Self::Min => f.write_str("min"),
        }
    }
}
impl ::std::str::FromStr for VendorProfileWaitUnit {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "s" => Ok(Self::S),
            "min" => Ok(Self::Min),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for VendorProfileWaitUnit {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for VendorProfileWaitUnit {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "A seed pack: DATA that installs one digital worker (and its workflows) or a set of shared skill-library definitions through the ONE loader services/runtime/workforce_seed/loader.py::seed_worker_pack (spec digital-worker-factory R-2, R-19). One format, three closed shapes told apart by the `schema` key: v1 (no `schema`, or `schema: 1`) is the original single-`workflow` pack and stays valid unchanged; v2 worker (`schema: 2` + `worker` + `workflows[]`) whose skill steps only REFERENCE library definitions (`skill_ref` + `params`); v2 library (`schema: 2` + `skills[]`, no worker) that publishes the shared definitions. A pack never carries a secret: an MCP skill only declares `credential: required`, and the owner binds a credential to each skill usage after seeding (token_strategy `skill_owner_secret`, mcp-enabler R-6/R-7)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum WorkerPack {
    V1(WorkerPackV1),
    V2(WorkerPackV2),
    Library(WorkerPackLibrary),
}
impl ::std::convert::From<WorkerPackV1> for WorkerPack {
    fn from(value: WorkerPackV1) -> Self {
        Self::V1(value)
    }
}
impl ::std::convert::From<WorkerPackV2> for WorkerPack {
    fn from(value: WorkerPackV2) -> Self {
        Self::V2(value)
    }
}
impl ::std::convert::From<WorkerPackLibrary> for WorkerPack {
    fn from(value: WorkerPackLibrary) -> Self {
        Self::Library(value)
    }
}
#[doc = "Free-text notes for the person reading the pack. Ignored by the loader."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct WorkerPackComment(pub ::std::vec::Vec<::std::string::String>);
impl ::std::ops::Deref for WorkerPackComment {
    type Target = ::std::vec::Vec<::std::string::String>;
    fn deref(&self) -> &::std::vec::Vec<::std::string::String> {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackComment> for ::std::vec::Vec<::std::string::String> {
    fn from(value: WorkerPackComment) -> Self {
        value.0
    }
}
impl ::std::convert::From<::std::vec::Vec<::std::string::String>> for WorkerPackComment {
    fn from(value: ::std::vec::Vec<::std::string::String>) -> Self {
        Self(value)
    }
}
#[doc = "One credential header name, e.g. X-Jira-Token. A name, never a value."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackCredentialHeader(::std::string::String);
impl ::std::ops::Deref for WorkerPackCredentialHeader {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackCredentialHeader> for ::std::string::String {
    fn from(value: WorkerPackCredentialHeader) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackCredentialHeader {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[A-Za-z0-9][A-Za-z0-9-]{0,63}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackCredentialHeader {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackCredentialHeader {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackCredentialHeader {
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
#[doc = "A gap the pack cannot infer from its own shape (spec wf-readiness R-5): a missing capability, a structure waiting for a real file, data or a file not yet obtained. Written by the author in the overlay (`packs/authoring/`), carried into the finished pack unchanged, listed by scripts/wf_readiness.py under its `owner`."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackDeclaredGap {
    pub kind: WorkerPackDeclaredGapKind,
    #[doc = "Who closes the gap (the readiness tool's closed owner set)."]
    pub owner: WorkerPackDeclaredGapOwner,
    #[doc = "Optional repo path or document that tracks the gap."]
    #[serde(rename = "ref", skip_serializing_if = "::std::option::Option::is_none")]
    pub ref_: ::std::option::Option<WorkerPackDeclaredGapRef>,
    #[doc = "What is missing, one sentence."]
    pub text: WorkerPackDeclaredGapText,
}
#[doc = "`WorkerPackDeclaredGapKind`"]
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
pub enum WorkerPackDeclaredGapKind {
    #[serde(rename = "capability")]
    Capability,
    #[serde(rename = "structure")]
    Structure,
    #[serde(rename = "data")]
    Data,
    #[serde(rename = "file")]
    File,
    #[serde(rename = "other")]
    Other,
}
impl ::std::fmt::Display for WorkerPackDeclaredGapKind {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Capability => f.write_str("capability"),
            Self::Structure => f.write_str("structure"),
            Self::Data => f.write_str("data"),
            Self::File => f.write_str("file"),
            Self::Other => f.write_str("other"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackDeclaredGapKind {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "capability" => Ok(Self::Capability),
            "structure" => Ok(Self::Structure),
            "data" => Ok(Self::Data),
            "file" => Ok(Self::File),
            "other" => Ok(Self::Other),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDeclaredGapKind {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDeclaredGapKind {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Who closes the gap (the readiness tool's closed owner set)."]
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
pub enum WorkerPackDeclaredGapOwner {
    #[serde(rename = "agentos")]
    Agentos,
    #[serde(rename = "mcp_team")]
    McpTeam,
    #[serde(rename = "data_owner")]
    DataOwner,
    #[serde(rename = "business")]
    Business,
    #[serde(rename = "devops")]
    Devops,
    #[serde(rename = "builder")]
    Builder,
}
impl ::std::fmt::Display for WorkerPackDeclaredGapOwner {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Agentos => f.write_str("agentos"),
            Self::McpTeam => f.write_str("mcp_team"),
            Self::DataOwner => f.write_str("data_owner"),
            Self::Business => f.write_str("business"),
            Self::Devops => f.write_str("devops"),
            Self::Builder => f.write_str("builder"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackDeclaredGapOwner {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "agentos" => Ok(Self::Agentos),
            "mcp_team" => Ok(Self::McpTeam),
            "data_owner" => Ok(Self::DataOwner),
            "business" => Ok(Self::Business),
            "devops" => Ok(Self::Devops),
            "builder" => Ok(Self::Builder),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDeclaredGapOwner {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDeclaredGapOwner {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Optional repo path or document that tracks the gap."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDeclaredGapRef(::std::string::String);
impl ::std::ops::Deref for WorkerPackDeclaredGapRef {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDeclaredGapRef> for ::std::string::String {
    fn from(value: WorkerPackDeclaredGapRef) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDeclaredGapRef {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDeclaredGapRef {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDeclaredGapRef {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDeclaredGapRef {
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
#[doc = "What is missing, one sentence."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDeclaredGapText(::std::string::String);
impl ::std::ops::Deref for WorkerPackDeclaredGapText {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDeclaredGapText> for ::std::string::String {
    fn from(value: WorkerPackDeclaredGapText) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDeclaredGapText {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDeclaredGapText {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDeclaredGapText {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDeclaredGapText {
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
#[doc = "Workflow definition in the spec_workflow shape. Only `steps` is pinned here; next_steps, tenant_timezone… stay owned by the definition compiler. `inputs[]` is open (the compiler owns its attributes) except the two provenance fields a file input may carry (spec wf-readiness R-5)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
pub struct WorkerPackDefinition {
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub inputs: ::std::vec::Vec<WorkerPackWorkflowInput>,
    #[doc = "Optional (spec ams-inc-08-1-aegis T-15): THIS definition's steps whose table output the run result page shows as the \"Kết quả\" card, in this order (GET /runs/{id}/summary `results`). An item is a step id, or {\"step\": id, \"columns\": [..]} declaring the table's column display order (AD-26: declared columns first — one the table lacks is still listed, empty; the table's other columns follow in stored order). A step that is not in the definition, or one named twice ⇒ install / lint fail (workforce_seed/pack_checks.check_result_steps)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub result_steps: ::std::option::Option<::std::vec::Vec<WorkerPackDefinitionResultStepsItem>>,
    pub steps: ::std::vec::Vec<WorkerPackStep>,
}
#[doc = "`WorkerPackDefinitionResultStepsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged, deny_unknown_fields)]
pub enum WorkerPackDefinitionResultStepsItem {
    WorkerPackId(WorkerPackId),
    Object {
        #[doc = "Column display order of this step's result table."]
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        columns: ::std::option::Option<
            ::std::vec::Vec<WorkerPackDefinitionResultStepsItemObjectColumnsItem>,
        >,
        #[doc = "Optional: true shows ONLY the declared `columns` (undeclared stored columns are hidden). Needs `columns` (pack_checks.check_result_steps)."]
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        columns_only: ::std::option::Option<bool>,
        #[doc = "Optional, FIRST item only: the column whose cell is the run's conclusion sentence (the chat shows it verbatim as \"Kết luận: …\"). Must be in this item's `columns` (pack_checks.check_result_steps)."]
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        headline: ::std::option::Option<WorkerPackDefinitionResultStepsItemObjectHeadline>,
        #[doc = "Optional, FIRST item only and only with `headline`: the key fields the chat shows under the conclusion, in this order. Each must be in this item's `columns` (pack_checks.check_result_steps)."]
        #[serde(skip_serializing_if = "::std::option::Option::is_none")]
        key_columns: ::std::option::Option<
            ::std::vec::Vec<WorkerPackDefinitionResultStepsItemObjectKeyColumnsItem>,
        >,
        #[doc = "Optional (spec chat-run-result-tables §1): column -> display label, shown by the run page and the chat. Needs `columns`; every column named must be in this item's `columns` (cross-field rule — pack_checks.check_result_steps)."]
        #[serde(
            default,
            skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
        )]
        labels: ::std::collections::HashMap<
            ::std::string::String,
            WorkerPackDefinitionResultStepsItemObjectLabelsValue,
        >,
        step: WorkerPackId,
        #[doc = "Optional: column -> {raw cell value -> display label} (a string cell matches whole, an integer cell by its decimal text; anything else is shown raw). Needs `columns`; every column named must be in this item's `columns` (pack_checks.check_result_steps)."]
        #[serde(
            default,
            skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
        )]
        value_labels: ::std::collections::HashMap<
            ::std::string::String,
            ::std::collections::HashMap<
                WorkerPackDefinitionResultStepsItemObjectValueLabelsValueKey,
                WorkerPackDefinitionResultStepsItemObjectValueLabelsValueValue,
            >,
        >,
    },
}
impl ::std::convert::From<WorkerPackId> for WorkerPackDefinitionResultStepsItem {
    fn from(value: WorkerPackId) -> Self {
        Self::WorkerPackId(value)
    }
}
#[doc = "`WorkerPackDefinitionResultStepsItemObjectColumnsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDefinitionResultStepsItemObjectColumnsItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackDefinitionResultStepsItemObjectColumnsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDefinitionResultStepsItemObjectColumnsItem>
    for ::std::string::String
{
    fn from(value: WorkerPackDefinitionResultStepsItemObjectColumnsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDefinitionResultStepsItemObjectColumnsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDefinitionResultStepsItemObjectColumnsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDefinitionResultStepsItemObjectColumnsItem
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDefinitionResultStepsItemObjectColumnsItem {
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
#[doc = "Optional, FIRST item only: the column whose cell is the run's conclusion sentence (the chat shows it verbatim as \"Kết luận: …\"). Must be in this item's `columns` (pack_checks.check_result_steps)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDefinitionResultStepsItemObjectHeadline(::std::string::String);
impl ::std::ops::Deref for WorkerPackDefinitionResultStepsItemObjectHeadline {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDefinitionResultStepsItemObjectHeadline>
    for ::std::string::String
{
    fn from(value: WorkerPackDefinitionResultStepsItemObjectHeadline) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDefinitionResultStepsItemObjectHeadline {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDefinitionResultStepsItemObjectHeadline {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDefinitionResultStepsItemObjectHeadline
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDefinitionResultStepsItemObjectHeadline {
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
#[doc = "`WorkerPackDefinitionResultStepsItemObjectKeyColumnsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDefinitionResultStepsItemObjectKeyColumnsItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackDefinitionResultStepsItemObjectKeyColumnsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDefinitionResultStepsItemObjectKeyColumnsItem>
    for ::std::string::String
{
    fn from(value: WorkerPackDefinitionResultStepsItemObjectKeyColumnsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDefinitionResultStepsItemObjectKeyColumnsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDefinitionResultStepsItemObjectKeyColumnsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDefinitionResultStepsItemObjectKeyColumnsItem
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDefinitionResultStepsItemObjectKeyColumnsItem {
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
#[doc = "`WorkerPackDefinitionResultStepsItemObjectLabelsValue`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDefinitionResultStepsItemObjectLabelsValue(::std::string::String);
impl ::std::ops::Deref for WorkerPackDefinitionResultStepsItemObjectLabelsValue {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDefinitionResultStepsItemObjectLabelsValue>
    for ::std::string::String
{
    fn from(value: WorkerPackDefinitionResultStepsItemObjectLabelsValue) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDefinitionResultStepsItemObjectLabelsValue {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 80usize {
            return Err("longer than 80 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDefinitionResultStepsItemObjectLabelsValue {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDefinitionResultStepsItemObjectLabelsValue
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDefinitionResultStepsItemObjectLabelsValue {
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
#[doc = "`WorkerPackDefinitionResultStepsItemObjectValueLabelsValueKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDefinitionResultStepsItemObjectValueLabelsValueKey(::std::string::String);
impl ::std::ops::Deref for WorkerPackDefinitionResultStepsItemObjectValueLabelsValueKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDefinitionResultStepsItemObjectValueLabelsValueKey>
    for ::std::string::String
{
    fn from(value: WorkerPackDefinitionResultStepsItemObjectValueLabelsValueKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDefinitionResultStepsItemObjectValueLabelsValueKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str>
    for WorkerPackDefinitionResultStepsItemObjectValueLabelsValueKey
{
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDefinitionResultStepsItemObjectValueLabelsValueKey
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de>
    for WorkerPackDefinitionResultStepsItemObjectValueLabelsValueKey
{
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
#[doc = "`WorkerPackDefinitionResultStepsItemObjectValueLabelsValueValue`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDefinitionResultStepsItemObjectValueLabelsValueValue(::std::string::String);
impl ::std::ops::Deref for WorkerPackDefinitionResultStepsItemObjectValueLabelsValueValue {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDefinitionResultStepsItemObjectValueLabelsValueValue>
    for ::std::string::String
{
    fn from(value: WorkerPackDefinitionResultStepsItemObjectValueLabelsValueValue) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDefinitionResultStepsItemObjectValueLabelsValueValue {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 80usize {
            return Err("longer than 80 characters".into());
        }
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str>
    for WorkerPackDefinitionResultStepsItemObjectValueLabelsValueValue
{
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDefinitionResultStepsItemObjectValueLabelsValueValue
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de>
    for WorkerPackDefinitionResultStepsItemObjectValueLabelsValueValue
{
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
#[doc = "`WorkerPackDegrade`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackDegrade {
    #[doc = "Which precondition failed (spec mcp-aegis-jira-confluence R-5/R-16): when the step is skipped, every case whose `when` guard is true on the run's blackboard gives its `reason` (a sentence with `${ref}`s; a list reads `a, b`) instead of the plain `reason` (specs/run_terminal.py)."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub cases: ::std::vec::Vec<WorkerPackDegradeCasesItem>,
    pub reason: WorkerPackDegradeReason,
    #[doc = "The person can remove the cause of this skip themselves (a first sign-in, a connection, a permission) and the SAME request run again may get further: a degraded run whose sentence carries it offers the chat chip «Em đăng nhập rồi, kiểm lại» (GitLab #1828, spec access-request-chat-self-service R-8). Absent/false = a business stop: the run reached its conclusion and a person takes it from here, no chip (specs/run_terminal.py RECHECK_KEY)."]
    #[serde(default)]
    pub recheck: bool,
    #[doc = "The stop is a case the AI was not sure about: a run degraded by it opens a «AI chưa chắc» row (kind needs_review) in the «Cần xử lý» tab of the approvals page instead of a ticket comment; the code names the case (GitLab #2489, spec ams-needs-review-queue; specs/run_terminal.py REVIEW_KEY)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub review: ::std::option::Option<WorkerPackDegradeReview>,
    #[doc = "Expected skip (spec mcp-aegis-jira-confluence R-18): a guard that, true on the run's blackboard, means the step had no job on this run, so its skip does not degrade the run (specs/run_terminal.py)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub unless: ::std::option::Option<WorkerPackDegradeUnless>,
}
#[doc = "`WorkerPackDegradeCasesItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackDegradeCasesItem {
    pub reason: WorkerPackDegradeCasesItemReason,
    #[doc = "Same as the top-level `recheck`, for this case's sentence."]
    #[serde(default)]
    pub recheck: bool,
    #[doc = "Same as the top-level `review`, for this case."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub review: ::std::option::Option<WorkerPackDegradeCasesItemReview>,
    pub when: WorkerPackDegradeCasesItemWhen,
}
#[doc = "`WorkerPackDegradeCasesItemReason`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDegradeCasesItemReason(::std::string::String);
impl ::std::ops::Deref for WorkerPackDegradeCasesItemReason {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDegradeCasesItemReason> for ::std::string::String {
    fn from(value: WorkerPackDegradeCasesItemReason) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDegradeCasesItemReason {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDegradeCasesItemReason {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDegradeCasesItemReason {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDegradeCasesItemReason {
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
#[doc = "Same as the top-level `review`, for this case."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDegradeCasesItemReview(::std::string::String);
impl ::std::ops::Deref for WorkerPackDegradeCasesItemReview {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDegradeCasesItemReview> for ::std::string::String {
    fn from(value: WorkerPackDegradeCasesItemReview) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDegradeCasesItemReview {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z0-9_]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z0-9_]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDegradeCasesItemReview {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDegradeCasesItemReview {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDegradeCasesItemReview {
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
#[doc = "`WorkerPackDegradeCasesItemWhen`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDegradeCasesItemWhen(::std::string::String);
impl ::std::ops::Deref for WorkerPackDegradeCasesItemWhen {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDegradeCasesItemWhen> for ::std::string::String {
    fn from(value: WorkerPackDegradeCasesItemWhen) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDegradeCasesItemWhen {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDegradeCasesItemWhen {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDegradeCasesItemWhen {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDegradeCasesItemWhen {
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
#[doc = "`WorkerPackDegradeReason`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDegradeReason(::std::string::String);
impl ::std::ops::Deref for WorkerPackDegradeReason {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDegradeReason> for ::std::string::String {
    fn from(value: WorkerPackDegradeReason) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDegradeReason {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDegradeReason {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDegradeReason {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDegradeReason {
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
#[doc = "The stop is a case the AI was not sure about: a run degraded by it opens a «AI chưa chắc» row (kind needs_review) in the «Cần xử lý» tab of the approvals page instead of a ticket comment; the code names the case (GitLab #2489, spec ams-needs-review-queue; specs/run_terminal.py REVIEW_KEY)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDegradeReview(::std::string::String);
impl ::std::ops::Deref for WorkerPackDegradeReview {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDegradeReview> for ::std::string::String {
    fn from(value: WorkerPackDegradeReview) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDegradeReview {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z0-9_]+$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z0-9_]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDegradeReview {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDegradeReview {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDegradeReview {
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
#[doc = "Expected skip (spec mcp-aegis-jira-confluence R-18): a guard that, true on the run's blackboard, means the step had no job on this run, so its skip does not degrade the run (specs/run_terminal.py)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDegradeUnless(::std::string::String);
impl ::std::ops::Deref for WorkerPackDegradeUnless {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDegradeUnless> for ::std::string::String {
    fn from(value: WorkerPackDegradeUnless) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDegradeUnless {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDegradeUnless {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDegradeUnless {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDegradeUnless {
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
#[doc = "Mirror of services/runtime/tools/mcp_schema_ddl.py::DELEGATION_LEVELS."]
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
pub enum WorkerPackDelegationLevel {
    L0,
    L1,
    L2,
    L3,
    L4,
    L5,
}
impl ::std::fmt::Display for WorkerPackDelegationLevel {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::L0 => f.write_str("L0"),
            Self::L1 => f.write_str("L1"),
            Self::L2 => f.write_str("L2"),
            Self::L3 => f.write_str("L3"),
            Self::L4 => f.write_str("L4"),
            Self::L5 => f.write_str("L5"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackDelegationLevel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "L0" => Ok(Self::L0),
            "L1" => Ok(Self::L1),
            "L2" => Ok(Self::L2),
            "L3" => Ok(Self::L3),
            "L4" => Ok(Self::L4),
            "L5" => Ok(Self::L5),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDelegationLevel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDelegationLevel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Where the pack is installed (R-14). `tenant` (default) = the pack's `tenant_id`; `ho_shared` = one instance per listed tenant, each with its own data, bindings and intent examples."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum WorkerPackDeployment {
    Tenant(WorkerPackDeploymentTenant),
    HoShared(WorkerPackDeploymentHoShared),
}
impl ::std::convert::From<WorkerPackDeploymentTenant> for WorkerPackDeployment {
    fn from(value: WorkerPackDeploymentTenant) -> Self {
        Self::Tenant(value)
    }
}
impl ::std::convert::From<WorkerPackDeploymentHoShared> for WorkerPackDeployment {
    fn from(value: WorkerPackDeploymentHoShared) -> Self {
        Self::HoShared(value)
    }
}
#[doc = "`WorkerPackDeploymentHoShared`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackDeploymentHoShared {
    pub kind: ::std::string::String,
    #[doc = "Per-tenant install-time parameters (R-14 trigger tenancy): `{tenant: {name: value}}`. A trigger query or step param references one as `${tenant.<name>}`; each instance binds its own tenant's value at install (pack_v2.instance_view). A ticket trigger of an ho_shared pack MUST reference one, and the bound queries must differ per tenant (loader + lint refuse otherwise)."]
    #[serde(
        default,
        skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
    )]
    pub tenant_params: ::std::collections::HashMap<
        WorkerPackDeploymentHoSharedTenantParamsKey,
        ::std::collections::HashMap<
            WorkerPackDeploymentHoSharedTenantParamsValueKey,
            WorkerPackDeploymentHoSharedTenantParamsValueValue,
        >,
    >,
    pub tenants: ::std::vec::Vec<WorkerPackDeploymentHoSharedTenantsItem>,
    #[doc = "Per-workflow tenant scope (R-14, factory S1d G-c): `{workflow id: [tenant, …]}` — a workflow listed here installs ONLY into those tenants (a subset of `tenants`); an unlisted workflow installs into every tenant. Generated from the template's tenant of each use case (scripts/pack_from_template.py); pack_v2.instance_view leaves an out-of-scope workflow out of that tenant's instance."]
    #[serde(
        default,
        skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
    )]
    pub workflow_tenants: ::std::collections::HashMap<
        WorkerPackDeploymentHoSharedWorkflowTenantsKey,
        ::std::vec::Vec<WorkerPackDeploymentHoSharedWorkflowTenantsValueItem>,
    >,
}
#[doc = "`WorkerPackDeploymentHoSharedTenantParamsKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDeploymentHoSharedTenantParamsKey(::std::string::String);
impl ::std::ops::Deref for WorkerPackDeploymentHoSharedTenantParamsKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDeploymentHoSharedTenantParamsKey> for ::std::string::String {
    fn from(value: WorkerPackDeploymentHoSharedTenantParamsKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDeploymentHoSharedTenantParamsKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDeploymentHoSharedTenantParamsKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDeploymentHoSharedTenantParamsKey
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDeploymentHoSharedTenantParamsKey {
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
#[doc = "`WorkerPackDeploymentHoSharedTenantParamsValueKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDeploymentHoSharedTenantParamsValueKey(::std::string::String);
impl ::std::ops::Deref for WorkerPackDeploymentHoSharedTenantParamsValueKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDeploymentHoSharedTenantParamsValueKey>
    for ::std::string::String
{
    fn from(value: WorkerPackDeploymentHoSharedTenantParamsValueKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDeploymentHoSharedTenantParamsValueKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDeploymentHoSharedTenantParamsValueKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDeploymentHoSharedTenantParamsValueKey
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDeploymentHoSharedTenantParamsValueKey {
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
#[doc = "`WorkerPackDeploymentHoSharedTenantParamsValueValue`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDeploymentHoSharedTenantParamsValueValue(::std::string::String);
impl ::std::ops::Deref for WorkerPackDeploymentHoSharedTenantParamsValueValue {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDeploymentHoSharedTenantParamsValueValue>
    for ::std::string::String
{
    fn from(value: WorkerPackDeploymentHoSharedTenantParamsValueValue) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDeploymentHoSharedTenantParamsValueValue {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDeploymentHoSharedTenantParamsValueValue {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDeploymentHoSharedTenantParamsValueValue
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDeploymentHoSharedTenantParamsValueValue {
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
#[doc = "`WorkerPackDeploymentHoSharedTenantsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDeploymentHoSharedTenantsItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackDeploymentHoSharedTenantsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDeploymentHoSharedTenantsItem> for ::std::string::String {
    fn from(value: WorkerPackDeploymentHoSharedTenantsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDeploymentHoSharedTenantsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDeploymentHoSharedTenantsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackDeploymentHoSharedTenantsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDeploymentHoSharedTenantsItem {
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
#[doc = "`WorkerPackDeploymentHoSharedWorkflowTenantsKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDeploymentHoSharedWorkflowTenantsKey(::std::string::String);
impl ::std::ops::Deref for WorkerPackDeploymentHoSharedWorkflowTenantsKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDeploymentHoSharedWorkflowTenantsKey>
    for ::std::string::String
{
    fn from(value: WorkerPackDeploymentHoSharedWorkflowTenantsKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDeploymentHoSharedWorkflowTenantsKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDeploymentHoSharedWorkflowTenantsKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDeploymentHoSharedWorkflowTenantsKey
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDeploymentHoSharedWorkflowTenantsKey {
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
#[doc = "`WorkerPackDeploymentHoSharedWorkflowTenantsValueItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackDeploymentHoSharedWorkflowTenantsValueItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackDeploymentHoSharedWorkflowTenantsValueItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackDeploymentHoSharedWorkflowTenantsValueItem>
    for ::std::string::String
{
    fn from(value: WorkerPackDeploymentHoSharedWorkflowTenantsValueItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackDeploymentHoSharedWorkflowTenantsValueItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackDeploymentHoSharedWorkflowTenantsValueItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackDeploymentHoSharedWorkflowTenantsValueItem
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackDeploymentHoSharedWorkflowTenantsValueItem {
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
#[doc = "`WorkerPackDeploymentTenant`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackDeploymentTenant {
    pub kind: ::std::string::String,
}
#[doc = "Run the step once per item of a list (services/runtime/step_for_each.py): children `<id>[i]`, results collected as `{items, count, succeeded, failed, skipped, report}`; more than max_items ⇒ fail loud; empty list (or a list read from a SKIPPED step) ⇒ count 0; `gather` adds flat lists to the result."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackForEach {
    #[doc = "One `${<as>.<field>}` ref read on each item to the acting person's sub, stamped per child as `_item_actor_sub` for an `item_actor_pat` MCP call (e.g. the ticket's Monitor via `${item.monitor_name}`; spec ams-w1-03-monitor-pat-auto)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub actor_from: ::std::option::Option<WorkerPackForEachActorFrom>,
    #[doc = "Name the current item is bound to (`${item.key}`)."]
    #[serde(rename = "as", default = "defaults::worker_pack_for_each_as")]
    pub as_: WorkerPackForEachAs,
    #[doc = "Fan-in: `{name: path}` — one flat, distinct list per name walked on every succeeded item's result (`*` projects a list), e.g. `{\"groups\": \"actors.*.group\"}`; a name may not be a result key (items, count, succeeded, failed, skipped, report)."]
    #[serde(
        default,
        skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
    )]
    pub gather:
        ::std::collections::HashMap<WorkerPackForEachGatherKey, WorkerPackForEachGatherValue>,
    #[serde(default = "defaults::default_nzu64::<::std::num::NonZeroU64, 50>")]
    pub max_items: ::std::num::NonZeroU64,
    #[doc = "`fail`: run every item, then fail the step when any failed; `continue`: keep a partial result."]
    #[serde(default = "defaults::worker_pack_for_each_on_item_error")]
    pub on_item_error: WorkerPackForEachOnItemError,
    #[doc = "One `${ref}` that resolves to a list (e.g. `${s01_search.issues}`)."]
    pub over: WorkerPackForEachOver,
}
#[doc = "One `${<as>.<field>}` ref read on each item to the acting person's sub, stamped per child as `_item_actor_sub` for an `item_actor_pat` MCP call (e.g. the ticket's Monitor via `${item.monitor_name}`; spec ams-w1-03-monitor-pat-auto)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackForEachActorFrom(::std::string::String);
impl ::std::ops::Deref for WorkerPackForEachActorFrom {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackForEachActorFrom> for ::std::string::String {
    fn from(value: WorkerPackForEachActorFrom) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackForEachActorFrom {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^\\$\\{[^}]+\\}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^\\$\\{[^}]+\\}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackForEachActorFrom {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackForEachActorFrom {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackForEachActorFrom {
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
#[doc = "Name the current item is bound to (`${item.key}`)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackForEachAs(::std::string::String);
impl ::std::ops::Deref for WorkerPackForEachAs {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackForEachAs> for ::std::string::String {
    fn from(value: WorkerPackForEachAs) -> Self {
        value.0
    }
}
impl ::std::default::Default for WorkerPackForEachAs {
    fn default() -> Self {
        WorkerPackForEachAs("item".to_string())
    }
}
impl ::std::str::FromStr for WorkerPackForEachAs {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,31}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,31}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackForEachAs {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackForEachAs {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackForEachAs {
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
#[doc = "`WorkerPackForEachGatherKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackForEachGatherKey(::std::string::String);
impl ::std::ops::Deref for WorkerPackForEachGatherKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackForEachGatherKey> for ::std::string::String {
    fn from(value: WorkerPackForEachGatherKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackForEachGatherKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,31}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,31}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackForEachGatherKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackForEachGatherKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackForEachGatherKey {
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
#[doc = "`WorkerPackForEachGatherValue`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackForEachGatherValue(::std::string::String);
impl ::std::ops::Deref for WorkerPackForEachGatherValue {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackForEachGatherValue> for ::std::string::String {
    fn from(value: WorkerPackForEachGatherValue) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackForEachGatherValue {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[A-Za-z0-9_*]+(\\.[A-Za-z0-9_*]+)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[A-Za-z0-9_*]+(\\.[A-Za-z0-9_*]+)*$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackForEachGatherValue {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackForEachGatherValue {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackForEachGatherValue {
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
#[doc = "`fail`: run every item, then fail the step when any failed; `continue`: keep a partial result."]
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
pub enum WorkerPackForEachOnItemError {
    #[serde(rename = "fail")]
    Fail,
    #[serde(rename = "continue")]
    Continue,
}
impl ::std::fmt::Display for WorkerPackForEachOnItemError {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Fail => f.write_str("fail"),
            Self::Continue => f.write_str("continue"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackForEachOnItemError {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "fail" => Ok(Self::Fail),
            "continue" => Ok(Self::Continue),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackForEachOnItemError {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackForEachOnItemError {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::default::Default for WorkerPackForEachOnItemError {
    fn default() -> Self {
        WorkerPackForEachOnItemError::Fail
    }
}
#[doc = "One `${ref}` that resolves to a list (e.g. `${s01_search.issues}`)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackForEachOver(::std::string::String);
impl ::std::ops::Deref for WorkerPackForEachOver {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackForEachOver> for ::std::string::String {
    fn from(value: WorkerPackForEachOver) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackForEachOver {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^\\$\\{[^}]+\\}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^\\$\\{[^}]+\\}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackForEachOver {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackForEachOver {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackForEachOver {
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
#[doc = "Machine identifier (worker, workflow, skill, step): ASCII lowercase snake_case, English (rules §13.1)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackId(::std::string::String);
impl ::std::ops::Deref for WorkerPackId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackId> for ::std::string::String {
    fn from(value: WorkerPackId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]*$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]*$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackId {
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
#[doc = "Argument (dotted path in the tool arguments) → the definition's `option_exclusions` policy that refuses its value; `value_from` reads the value from a blackboard path instead (copied-permission provenance)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(transparent)]
pub struct WorkerPackInputConstraints(
    pub ::std::collections::HashMap<::std::string::String, WorkerPackInputConstraintsValue>,
);
impl ::std::ops::Deref for WorkerPackInputConstraints {
    type Target =
        ::std::collections::HashMap<::std::string::String, WorkerPackInputConstraintsValue>;
    fn deref(
        &self,
    ) -> &::std::collections::HashMap<::std::string::String, WorkerPackInputConstraintsValue> {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackInputConstraints>
    for ::std::collections::HashMap<::std::string::String, WorkerPackInputConstraintsValue>
{
    fn from(value: WorkerPackInputConstraints) -> Self {
        value.0
    }
}
impl
    ::std::convert::From<
        ::std::collections::HashMap<::std::string::String, WorkerPackInputConstraintsValue>,
    > for WorkerPackInputConstraints
{
    fn from(
        value: ::std::collections::HashMap<::std::string::String, WorkerPackInputConstraintsValue>,
    ) -> Self {
        Self(value)
    }
}
#[doc = "`WorkerPackInputConstraintsValue`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackInputConstraintsValue {
    pub exclude_policy: WorkerPackInputConstraintsValueExcludePolicy,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub value_from: ::std::option::Option<WorkerPackInputConstraintsValueValueFrom>,
}
#[doc = "`WorkerPackInputConstraintsValueExcludePolicy`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackInputConstraintsValueExcludePolicy(::std::string::String);
impl ::std::ops::Deref for WorkerPackInputConstraintsValueExcludePolicy {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackInputConstraintsValueExcludePolicy> for ::std::string::String {
    fn from(value: WorkerPackInputConstraintsValueExcludePolicy) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackInputConstraintsValueExcludePolicy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackInputConstraintsValueExcludePolicy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String>
    for WorkerPackInputConstraintsValueExcludePolicy
{
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackInputConstraintsValueExcludePolicy {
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
#[doc = "`WorkerPackInputConstraintsValueValueFrom`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackInputConstraintsValueValueFrom(::std::string::String);
impl ::std::ops::Deref for WorkerPackInputConstraintsValueValueFrom {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackInputConstraintsValueValueFrom> for ::std::string::String {
    fn from(value: WorkerPackInputConstraintsValueValueFrom) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackInputConstraintsValueValueFrom {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackInputConstraintsValueValueFrom {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackInputConstraintsValueValueFrom {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackInputConstraintsValueValueFrom {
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
#[doc = "Author-written routing examples (R-7), seeded via intent.events.upsert_example(origin='seed', source_ref='pack:<pack_id>')."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackIntent {
    pub examples: ::std::vec::Vec<WorkerPackIntentExamplesItem>,
    pub negative_examples: ::std::vec::Vec<WorkerPackIntentNegativeExamplesItem>,
}
#[doc = "`WorkerPackIntentExamplesItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackIntentExamplesItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackIntentExamplesItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackIntentExamplesItem> for ::std::string::String {
    fn from(value: WorkerPackIntentExamplesItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackIntentExamplesItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackIntentExamplesItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackIntentExamplesItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackIntentExamplesItem {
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
#[doc = "`WorkerPackIntentNegativeExamplesItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackIntentNegativeExamplesItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackIntentNegativeExamplesItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackIntentNegativeExamplesItem> for ::std::string::String {
    fn from(value: WorkerPackIntentNegativeExamplesItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackIntentNegativeExamplesItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackIntentNegativeExamplesItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackIntentNegativeExamplesItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackIntentNegativeExamplesItem {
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
#[doc = "The v1 single workflow. Steps embed `config.skill_spec`; the definition is validated by the loader (spec_workflow shape), not re-described here."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackLegacyWorkflow {
    pub definition: WorkerPackLegacyWorkflowDefinition,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub description: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub domain: ::std::option::Option<::std::string::String>,
    pub id: WorkerPackId,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub name: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub owner_role: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub status: ::std::option::Option<WorkerPackLegacyWorkflowStatus>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub version: ::std::option::Option<WorkerPackSemver>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub visibility: ::std::option::Option<WorkerPackLegacyWorkflowVisibility>,
}
#[doc = "`WorkerPackLegacyWorkflowDefinition`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
pub struct WorkerPackLegacyWorkflowDefinition {
    pub steps: ::std::vec::Vec<::serde_json::Map<::std::string::String, ::serde_json::Value>>,
}
#[doc = "`WorkerPackLegacyWorkflowStatus`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackLegacyWorkflowStatus(::std::string::String);
impl ::std::ops::Deref for WorkerPackLegacyWorkflowStatus {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackLegacyWorkflowStatus> for ::std::string::String {
    fn from(value: WorkerPackLegacyWorkflowStatus) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackLegacyWorkflowStatus {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackLegacyWorkflowStatus {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackLegacyWorkflowStatus {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackLegacyWorkflowStatus {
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
#[doc = "`WorkerPackLegacyWorkflowVisibility`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackLegacyWorkflowVisibility(::std::string::String);
impl ::std::ops::Deref for WorkerPackLegacyWorkflowVisibility {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackLegacyWorkflowVisibility> for ::std::string::String {
    fn from(value: WorkerPackLegacyWorkflowVisibility) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackLegacyWorkflowVisibility {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackLegacyWorkflowVisibility {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackLegacyWorkflowVisibility {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackLegacyWorkflowVisibility {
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
#[doc = "Library pack (packs/library-<system>.json): shared skill definitions only, no worker."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackLibrary {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub built_by: ::std::option::Option<WorkerPackLibraryBuiltBy>,
    #[serde(
        rename = "_comment",
        skip_serializing_if = "::std::option::Option::is_none"
    )]
    pub comment: ::std::option::Option<WorkerPackComment>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub deployment: ::std::option::Option<WorkerPackDeployment>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub mcp_servers: ::std::vec::Vec<WorkerPackV2McpServer>,
    pub pack_id: WorkerPackSlug,
    pub pack_version: WorkerPackSemver,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub requested_by: ::std::option::Option<WorkerPackLibraryRequestedBy>,
    pub schema: i64,
    pub skills: ::std::vec::Vec<WorkerPackSkillDefinition>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub tenant_id: ::std::option::Option<WorkerPackLibraryTenantId>,
}
#[doc = "`WorkerPackLibraryBuiltBy`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackLibraryBuiltBy(::std::string::String);
impl ::std::ops::Deref for WorkerPackLibraryBuiltBy {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackLibraryBuiltBy> for ::std::string::String {
    fn from(value: WorkerPackLibraryBuiltBy) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackLibraryBuiltBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackLibraryBuiltBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackLibraryBuiltBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackLibraryBuiltBy {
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
#[doc = "`WorkerPackLibraryRequestedBy`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackLibraryRequestedBy(::std::string::String);
impl ::std::ops::Deref for WorkerPackLibraryRequestedBy {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackLibraryRequestedBy> for ::std::string::String {
    fn from(value: WorkerPackLibraryRequestedBy) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackLibraryRequestedBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackLibraryRequestedBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackLibraryRequestedBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackLibraryRequestedBy {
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
#[doc = "`WorkerPackLibraryTenantId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackLibraryTenantId(::std::string::String);
impl ::std::ops::Deref for WorkerPackLibraryTenantId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackLibraryTenantId> for ::std::string::String {
    fn from(value: WorkerPackLibraryTenantId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackLibraryTenantId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackLibraryTenantId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackLibraryTenantId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackLibraryTenantId {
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
#[doc = "`WorkerPackManagerOverride`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackManagerOverride {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub manager_display_name: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub manager_email: ::std::option::Option<::std::string::String>,
    pub manager_username: WorkerPackManagerOverrideManagerUsername,
    pub user_username: WorkerPackManagerOverrideUserUsername,
}
#[doc = "`WorkerPackManagerOverrideManagerUsername`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackManagerOverrideManagerUsername(::std::string::String);
impl ::std::ops::Deref for WorkerPackManagerOverrideManagerUsername {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackManagerOverrideManagerUsername> for ::std::string::String {
    fn from(value: WorkerPackManagerOverrideManagerUsername) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackManagerOverrideManagerUsername {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackManagerOverrideManagerUsername {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackManagerOverrideManagerUsername {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackManagerOverrideManagerUsername {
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
#[doc = "`WorkerPackManagerOverrideUserUsername`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackManagerOverrideUserUsername(::std::string::String);
impl ::std::ops::Deref for WorkerPackManagerOverrideUserUsername {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackManagerOverrideUserUsername> for ::std::string::String {
    fn from(value: WorkerPackManagerOverrideUserUsername) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackManagerOverrideUserUsername {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackManagerOverrideUserUsername {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackManagerOverrideUserUsername {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackManagerOverrideUserUsername {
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
#[doc = "An MCP server the pack uses. Closed on purpose: there is no field that can hold a token, key or password. A v2 pack may declare only `server_key` + `allow_tools` and take the tool schemas from the mcp-enabler contract fixture."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackMcpServer {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub allow_tools: ::std::option::Option<::std::vec::Vec<WorkerPackMcpServerAllowToolsItem>>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub base_url: ::std::option::Option<::std::string::String>,
    #[doc = "Servers naming the same system share ONE personal connection (mcp-aegis-jira-confluence R-12), e.g. 'jira'. Mirror of mcp_schema_ddl.py::CREDENTIAL_SYSTEM_PATTERN."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub credential_system: ::std::option::Option<WorkerPackMcpServerCredentialSystem>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub delegation_level: ::std::option::Option<WorkerPackDelegationLevel>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub display_name: ::std::option::Option<::std::string::String>,
    pub server_key: WorkerPackSlug,
    #[doc = "Per mail-worker AD-8, only AgentOS servers built with agentos_mcp_sdk and using transport 'aegis' may declare this. When true, the hub sends the tenant in the reserved _agentos_tenant argument. Absent defaults to false."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub tenant_via_args: ::std::option::Option<bool>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub timeout_s: ::std::option::Option<::std::num::NonZeroU64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub token_strategy: ::std::option::Option<WorkerPackTokenStrategy>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub tools: ::std::vec::Vec<WorkerPackMcpTool>,
    #[doc = "Per-server wire path (spec mcp-aegis-inside R-1): 'aegis' = dialled at its own base_url with unprefixed tool names; absent = the global AGENTOS_MCP_TRANSPORT switch."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub transport: ::std::option::Option<WorkerPackMcpServerTransport>,
}
#[doc = "`WorkerPackMcpServerAllowToolsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackMcpServerAllowToolsItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackMcpServerAllowToolsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackMcpServerAllowToolsItem> for ::std::string::String {
    fn from(value: WorkerPackMcpServerAllowToolsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackMcpServerAllowToolsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackMcpServerAllowToolsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackMcpServerAllowToolsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackMcpServerAllowToolsItem {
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
#[doc = "Servers naming the same system share ONE personal connection (mcp-aegis-jira-confluence R-12), e.g. 'jira'. Mirror of mcp_schema_ddl.py::CREDENTIAL_SYSTEM_PATTERN."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackMcpServerCredentialSystem(::std::string::String);
impl ::std::ops::Deref for WorkerPackMcpServerCredentialSystem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackMcpServerCredentialSystem> for ::std::string::String {
    fn from(value: WorkerPackMcpServerCredentialSystem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackMcpServerCredentialSystem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z0-9][a-z0-9-]{0,62}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z0-9][a-z0-9-]{0,62}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackMcpServerCredentialSystem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackMcpServerCredentialSystem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackMcpServerCredentialSystem {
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
#[doc = "Per-server wire path (spec mcp-aegis-inside R-1): 'aegis' = dialled at its own base_url with unprefixed tool names; absent = the global AGENTOS_MCP_TRANSPORT switch."]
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
pub enum WorkerPackMcpServerTransport {
    #[serde(rename = "aegis")]
    Aegis,
}
impl ::std::fmt::Display for WorkerPackMcpServerTransport {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Aegis => f.write_str("aegis"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackMcpServerTransport {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "aegis" => Ok(Self::Aegis),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackMcpServerTransport {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackMcpServerTransport {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`WorkerPackMcpTool`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackMcpTool {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub annotations: ::std::option::Option<WorkerPackMcpToolAnnotations>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub delegation_level: ::std::option::Option<WorkerPackDelegationLevel>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub description: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub effects: ::std::option::Option<WorkerPackMcpToolEffects>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub idempotency: ::std::option::Option<WorkerPackMcpToolIdempotency>,
    #[serde(default, skip_serializing_if = "::serde_json::Map::is_empty")]
    pub input_schema: ::serde_json::Map<::std::string::String, ::serde_json::Value>,
    pub name: WorkerPackMcpToolName,
    #[serde(default, skip_serializing_if = "::serde_json::Map::is_empty")]
    pub output_schema: ::serde_json::Map<::std::string::String, ::serde_json::Value>,
}
#[doc = "MCP tool hints, as the server publishes them. destructiveHint=false is what lets a declared L0-L2 write keep its level (mcp_catalog_levels.derived_level); absent means destructive."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackMcpToolAnnotations {
    #[serde(
        rename = "destructiveHint",
        skip_serializing_if = "::std::option::Option::is_none"
    )]
    pub destructive_hint: ::std::option::Option<bool>,
    #[serde(
        rename = "idempotentHint",
        skip_serializing_if = "::std::option::Option::is_none"
    )]
    pub idempotent_hint: ::std::option::Option<bool>,
    #[serde(
        rename = "openWorldHint",
        skip_serializing_if = "::std::option::Option::is_none"
    )]
    pub open_world_hint: ::std::option::Option<bool>,
    #[serde(
        rename = "readOnlyHint",
        skip_serializing_if = "::std::option::Option::is_none"
    )]
    pub read_only_hint: ::std::option::Option<bool>,
}
#[doc = "`WorkerPackMcpToolEffects`"]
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
pub enum WorkerPackMcpToolEffects {
    #[serde(rename = "read")]
    Read,
    #[serde(rename = "write")]
    Write,
}
impl ::std::fmt::Display for WorkerPackMcpToolEffects {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Read => f.write_str("read"),
            Self::Write => f.write_str("write"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackMcpToolEffects {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "read" => Ok(Self::Read),
            "write" => Ok(Self::Write),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackMcpToolEffects {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackMcpToolEffects {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`WorkerPackMcpToolIdempotency`"]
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
pub enum WorkerPackMcpToolIdempotency {
    #[serde(rename = "run_step")]
    RunStep,
    #[serde(rename = "none")]
    None,
}
impl ::std::fmt::Display for WorkerPackMcpToolIdempotency {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::RunStep => f.write_str("run_step"),
            Self::None => f.write_str("none"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackMcpToolIdempotency {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "run_step" => Ok(Self::RunStep),
            "none" => Ok(Self::None),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackMcpToolIdempotency {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackMcpToolIdempotency {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`WorkerPackMcpToolName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackMcpToolName(::std::string::String);
impl ::std::ops::Deref for WorkerPackMcpToolName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackMcpToolName> for ::std::string::String {
    fn from(value: WorkerPackMcpToolName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackMcpToolName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackMcpToolName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackMcpToolName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackMcpToolName {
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
#[doc = "Any non-skill step of the closed executable vocabulary (services/runtime/specs/step_vocab.py::EXECUTABLE_STEP_TYPES minus ai_generated): approval, governance_gate, noop, activity. The remaining members follow spec_workflow.build_workflow_definition and are validated by the loader."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
pub struct WorkerPackOtherStep {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub depends_on: ::std::option::Option<::std::vec::Vec<WorkerPackId>>,
    pub id: WorkerPackId,
    #[serde(rename = "type")]
    pub type_: WorkerPackOtherStepType,
}
#[doc = "`WorkerPackOtherStepType`"]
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
pub enum WorkerPackOtherStepType {
    #[serde(rename = "approval")]
    Approval,
    #[serde(rename = "governance_gate")]
    GovernanceGate,
    #[serde(rename = "noop")]
    Noop,
    #[serde(rename = "activity")]
    Activity,
}
impl ::std::fmt::Display for WorkerPackOtherStepType {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Approval => f.write_str("approval"),
            Self::GovernanceGate => f.write_str("governance_gate"),
            Self::Noop => f.write_str("noop"),
            Self::Activity => f.write_str("activity"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackOtherStepType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "approval" => Ok(Self::Approval),
            "governance_gate" => Ok(Self::GovernanceGate),
            "noop" => Ok(Self::Noop),
            "activity" => Ok(Self::Activity),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackOtherStepType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackOtherStepType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "A portal_catalog row the pack owns (spec hr-07b R-21 / AD-16). The installer updates an existing row only on the same host; checks mirrored by workforce_seed/pack_portals.check_portals."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackPortal {
    pub display_name: WorkerPackPortalDisplayName,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub entities: ::std::vec::Vec<WorkerPackPortalEntitiesItem>,
    #[doc = "https URL with a host: the probe target of the portal's sessions."]
    pub login_url: WorkerPackPortalLoginUrl,
    #[doc = "Catalog slug (pack_portals.SLUG_PATTERN)."]
    pub source_system: WorkerPackPortalSourceSystem,
    #[doc = "Regex over the URL that means signed in (validate_success_pattern)."]
    pub success_pattern: WorkerPackPortalSuccessPattern,
}
#[doc = "`WorkerPackPortalDisplayName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackPortalDisplayName(::std::string::String);
impl ::std::ops::Deref for WorkerPackPortalDisplayName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackPortalDisplayName> for ::std::string::String {
    fn from(value: WorkerPackPortalDisplayName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackPortalDisplayName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackPortalDisplayName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackPortalDisplayName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackPortalDisplayName {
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
#[doc = "`WorkerPackPortalEntitiesItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackPortalEntitiesItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackPortalEntitiesItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackPortalEntitiesItem> for ::std::string::String {
    fn from(value: WorkerPackPortalEntitiesItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackPortalEntitiesItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackPortalEntitiesItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackPortalEntitiesItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackPortalEntitiesItem {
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
#[doc = "https URL with a host: the probe target of the portal's sessions."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackPortalLoginUrl(::std::string::String);
impl ::std::ops::Deref for WorkerPackPortalLoginUrl {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackPortalLoginUrl> for ::std::string::String {
    fn from(value: WorkerPackPortalLoginUrl) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackPortalLoginUrl {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^https://[^/?#\\s]+([/?#]\\S*)?$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^https://[^/?#\\s]+([/?#]\\S*)?$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackPortalLoginUrl {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackPortalLoginUrl {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackPortalLoginUrl {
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
#[doc = "Catalog slug (pack_portals.SLUG_PATTERN)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackPortalSourceSystem(::std::string::String);
impl ::std::ops::Deref for WorkerPackPortalSourceSystem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackPortalSourceSystem> for ::std::string::String {
    fn from(value: WorkerPackPortalSourceSystem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackPortalSourceSystem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z0-9]+(_[a-z0-9]+)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z0-9]+(_[a-z0-9]+)*$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackPortalSourceSystem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackPortalSourceSystem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackPortalSourceSystem {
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
#[doc = "Regex over the URL that means signed in (validate_success_pattern)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackPortalSuccessPattern(::std::string::String);
impl ::std::ops::Deref for WorkerPackPortalSuccessPattern {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackPortalSuccessPattern> for ::std::string::String {
    fn from(value: WorkerPackPortalSuccessPattern) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackPortalSuccessPattern {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackPortalSuccessPattern {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackPortalSuccessPattern {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackPortalSuccessPattern {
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
#[doc = "major.minor.patch — the same grammar as services/runtime/skills/versioning.py::parse_semver."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackSemver(::std::string::String);
impl ::std::ops::Deref for WorkerPackSemver {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackSemver> for ::std::string::String {
    fn from(value: WorkerPackSemver) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackSemver {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[0-9]+\\.[0-9]+\\.[0-9]+$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[0-9]+\\.[0-9]+\\.[0-9]+$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackSemver {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackSemver {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackSemver {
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
#[doc = "One shared library definition (R-19 layer 1), stored as skill_versions.spec_json. Same skill_id@version ⇒ same definition_hash in every tenant. Carries `credential: required` but never a credential."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackSkillDefinition {
    #[doc = "`required` ⇒ every usage needs an owner credential binding before publish/run."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub credential: ::std::option::Option<WorkerPackSkillDefinitionCredential>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub delegation_level: ::std::option::Option<WorkerPackDelegationLevel>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub mcp_server: ::std::option::Option<WorkerPackSlug>,
    #[doc = "Library team that maintains the definition."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub owner: ::std::option::Option<WorkerPackSkillDefinitionOwner>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub parameters: ::std::vec::Vec<WorkerPackSkillParameter>,
    pub skill_id: WorkerPackId,
    pub spec: SkillSpec,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub status: ::std::option::Option<WorkerPackSkillDefinitionStatus>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub tools: ::std::option::Option<::std::vec::Vec<WorkerPackSkillDefinitionToolsItem>>,
    pub version: WorkerPackSemver,
}
#[doc = "`required` ⇒ every usage needs an owner credential binding before publish/run."]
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
pub enum WorkerPackSkillDefinitionCredential {
    #[serde(rename = "required")]
    Required,
    #[serde(rename = "none")]
    None,
}
impl ::std::fmt::Display for WorkerPackSkillDefinitionCredential {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Required => f.write_str("required"),
            Self::None => f.write_str("none"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackSkillDefinitionCredential {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "required" => Ok(Self::Required),
            "none" => Ok(Self::None),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackSkillDefinitionCredential {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackSkillDefinitionCredential {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "Library team that maintains the definition."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackSkillDefinitionOwner(::std::string::String);
impl ::std::ops::Deref for WorkerPackSkillDefinitionOwner {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackSkillDefinitionOwner> for ::std::string::String {
    fn from(value: WorkerPackSkillDefinitionOwner) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackSkillDefinitionOwner {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackSkillDefinitionOwner {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackSkillDefinitionOwner {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackSkillDefinitionOwner {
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
#[doc = "`WorkerPackSkillDefinitionStatus`"]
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
pub enum WorkerPackSkillDefinitionStatus {
    #[serde(rename = "draft")]
    Draft,
    #[serde(rename = "published")]
    Published,
    #[serde(rename = "deprecated")]
    Deprecated,
}
impl ::std::fmt::Display for WorkerPackSkillDefinitionStatus {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Draft => f.write_str("draft"),
            Self::Published => f.write_str("published"),
            Self::Deprecated => f.write_str("deprecated"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackSkillDefinitionStatus {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "draft" => Ok(Self::Draft),
            "published" => Ok(Self::Published),
            "deprecated" => Ok(Self::Deprecated),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackSkillDefinitionStatus {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackSkillDefinitionStatus {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`WorkerPackSkillDefinitionToolsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackSkillDefinitionToolsItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackSkillDefinitionToolsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackSkillDefinitionToolsItem> for ::std::string::String {
    fn from(value: WorkerPackSkillDefinitionToolsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackSkillDefinitionToolsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackSkillDefinitionToolsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackSkillDefinitionToolsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackSkillDefinitionToolsItem {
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
#[doc = "A parameter a usage may set through `params`. Anything not declared here cannot be overridden (the op-chain is fixed by the definition)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackSkillParameter {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub default: ::std::option::Option<::serde_json::Value>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub description: ::std::option::Option<::std::string::String>,
    pub name: WorkerPackId,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub required: ::std::option::Option<bool>,
}
#[doc = "A pin on a published library definition: skill_id@version. Resolved by the loader against skill_versions; missing or deprecated ⇒ PackValidationError."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackSkillRef {
    pub skill_id: WorkerPackSkillRefId,
    pub version: WorkerPackSemver,
}
#[doc = "A WorkerPackId, or (ho_shared pack only, hr-12-fptshop-tenant R-2) one with ${tenant.<name>} parts bound per tenant instance from deployment.tenant_params at install, so each tenant pins its own library definition (e.g. mcp_${tenant.hr_inside}_get_resigned_employees). The bound id is a WorkerPackId; the pack validation resolves every tenant's binding."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackSkillRefId(::std::string::String);
impl ::std::ops::Deref for WorkerPackSkillRefId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackSkillRefId> for ::std::string::String {
    fn from(value: WorkerPackSkillRefId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackSkillRefId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new(
                    "^[a-z][a-z0-9_]*(\\$\\{tenant\\.[a-z][a-z0-9_]{0,63}\\}[a-z0-9_]*)*$",
                )
                .unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err ("doesn't match pattern \"^[a-z][a-z0-9_]*(\\$\\{tenant\\.[a-z][a-z0-9_]{0,63}\\}[a-z0-9_]*)*$\"" . into ()) ;
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackSkillRefId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackSkillRefId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackSkillRefId {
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
#[doc = "One USAGE of a library skill in a v2 workflow. Closed: `config` admits only `input_constraints`, so a v2 step cannot embed a `skill_spec` (R-19). `params` may only fill parameters the definition declares — enforced by the loader."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackSkillUsageStep {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub config: ::std::option::Option<WorkerPackSkillUsageStepConfig>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub degrade_when_skipped: ::std::option::Option<WorkerPackDegrade>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub depends_on: ::std::option::Option<::std::vec::Vec<WorkerPackId>>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub for_each: ::std::option::Option<WorkerPackForEach>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub guard: ::std::option::Option<WorkerPackSkillUsageStepGuard>,
    pub id: WorkerPackId,
    #[doc = "Run-time data of the definition's `source: skill|user|upload|fetch` inputs (S1c-data): input name → `${<workflow input>}`, `${<earlier step>.<declared output>[.<i>…]}`, `${table.<pack table>}` (bound at install), `${<for_each as>…}`, a template string or a literal that nests refs (`[{\"k\": \"${x}\"}]` = one-row table). Parameters stay in `params`. Unknown input, type mismatch or a required input left unbound ⇒ install / lint fail (workforce_seed/data_flow.py)."]
    #[serde(
        default,
        skip_serializing_if = ":: std :: collections :: HashMap::is_empty"
    )]
    pub inputs: ::std::collections::HashMap<WorkerPackSkillUsageStepInputsKey, ::serde_json::Value>,
    #[doc = "Usage-specific values for the definition's declared parameters (JQL template, field, key, threshold). Values may use ${…} bindings."]
    #[serde(default, skip_serializing_if = "::serde_json::Map::is_empty")]
    pub params: ::serde_json::Map<::std::string::String, ::serde_json::Value>,
    pub skill_ref: WorkerPackSkillRef,
    #[doc = "Trace back to the template row."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub source_ref: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub title: ::std::option::Option<::std::string::String>,
    #[serde(rename = "type")]
    pub type_: ::std::string::String,
}
#[doc = "Usage-side config. Closed to `input_constraints` only (never a `skill_spec`, R-19): the declared argument constraints the workflow precheck and the hub write guard enforce (#2167 R-4, services/runtime/tools/option_exclusions.py)."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackSkillUsageStepConfig {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub input_constraints: ::std::option::Option<WorkerPackInputConstraints>,
}
#[doc = "`WorkerPackSkillUsageStepGuard`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackSkillUsageStepGuard(::std::string::String);
impl ::std::ops::Deref for WorkerPackSkillUsageStepGuard {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackSkillUsageStepGuard> for ::std::string::String {
    fn from(value: WorkerPackSkillUsageStepGuard) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackSkillUsageStepGuard {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackSkillUsageStepGuard {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackSkillUsageStepGuard {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackSkillUsageStepGuard {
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
#[doc = "`WorkerPackSkillUsageStepInputsKey`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackSkillUsageStepInputsKey(::std::string::String);
impl ::std::ops::Deref for WorkerPackSkillUsageStepInputsKey {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackSkillUsageStepInputsKey> for ::std::string::String {
    fn from(value: WorkerPackSkillUsageStepInputsKey) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackSkillUsageStepInputsKey {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackSkillUsageStepInputsKey {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackSkillUsageStepInputsKey {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackSkillUsageStepInputsKey {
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
#[doc = "Pack identifier: ASCII lowercase kebab-case, English (rules §13.1). Matches the file name without .json."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackSlug(::std::string::String);
impl ::std::ops::Deref for WorkerPackSlug {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackSlug> for ::std::string::String {
    fn from(value: WorkerPackSlug) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackSlug {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z0-9]+(-[a-z0-9]+)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z0-9]+(-[a-z0-9]+)*$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackSlug {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackSlug {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackSlug {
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
#[doc = "`WorkerPackStep`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum WorkerPackStep {
    SkillUsageStep(WorkerPackSkillUsageStep),
    OtherStep(WorkerPackOtherStep),
}
impl ::std::convert::From<WorkerPackSkillUsageStep> for WorkerPackStep {
    fn from(value: WorkerPackSkillUsageStep) -> Self {
        Self::SkillUsageStep(value)
    }
}
impl ::std::convert::From<WorkerPackOtherStep> for WorkerPackStep {
    fn from(value: WorkerPackOtherStep) -> Self {
        Self::OtherStep(value)
    }
}
#[doc = "A small named, versioned reference table (masterdata: role/group names, codes — never a person; S1c-data, workforce_seed/pack_tables.py). Installed per tenant into `pack_tables`, bound by `${table.<name>}`."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackTable {
    pub columns: ::std::vec::Vec<WorkerPackTableColumnsItem>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub description: ::std::option::Option<::std::string::String>,
    #[doc = "Roles allowed to edit this table in the holder's own tenant. An omitted or empty list leaves editing to holders of admin_flags.manage."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub edit_roles: ::std::vec::Vec<WorkerPackTableEditRolesItem>,
    pub name: WorkerPackTableName,
    #[doc = "Team or role that owns the rows (e.g. `hr.c-and-b`) — never a person."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub owner: ::std::option::Option<WorkerPackTableOwner>,
    #[doc = "ho_shared packs only (spec pack-table-owner-tenant, #3213): the one tenant of deployment.tenants that edits this table. The other tenants hold an exact copy, written when the owner saves on the Portal and on pack sync; they cannot edit it. Absent = every tenant edits its own copy."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub owner_tenant: ::std::option::Option<WorkerPackTableOwnerTenant>,
    #[doc = "Where the rows come from (spec wf-readiness R-5): `synthetic` = made up for the mock / golden lane; `real` = taken from the owning system. Absent = unknown — the readiness tool reports it, never guesses. Not part of the content hash."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub provenance: ::std::option::Option<WorkerPackTableProvenance>,
    #[doc = "Columns (string, number, integer or boolean) that identify a row across versions, for the three-way merge of a newer pack version with Portal edits (spec pack-sync-skip-older AD-8). Absent = match by every scalar column of the earlier row; an unmatched row is only added."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub row_key: ::std::option::Option<::std::vec::Vec<WorkerPackTableRowKeyItem>>,
    pub rows: ::std::vec::Vec<::serde_json::Map<::std::string::String, ::serde_json::Value>>,
    pub version: WorkerPackSemver,
}
#[doc = "`WorkerPackTableColumnsItem`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackTableColumnsItem {
    pub name: WorkerPackTableColumnsItemName,
    #[doc = "array = a list of short texts (e.g. Jira labels); account_list = up to 20 mail accounts without the domain, each matching ^[a-z0-9._-]{1,64}$ (the workflow appends the domain)"]
    #[serde(rename = "type")]
    pub type_: WorkerPackTableColumnsItemType,
}
#[doc = "`WorkerPackTableColumnsItemName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTableColumnsItemName(::std::string::String);
impl ::std::ops::Deref for WorkerPackTableColumnsItemName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTableColumnsItemName> for ::std::string::String {
    fn from(value: WorkerPackTableColumnsItemName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTableColumnsItemName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTableColumnsItemName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTableColumnsItemName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTableColumnsItemName {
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
#[doc = "array = a list of short texts (e.g. Jira labels); account_list = up to 20 mail accounts without the domain, each matching ^[a-z0-9._-]{1,64}$ (the workflow appends the domain)"]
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
pub enum WorkerPackTableColumnsItemType {
    #[serde(rename = "string")]
    String,
    #[serde(rename = "number")]
    Number,
    #[serde(rename = "integer")]
    Integer,
    #[serde(rename = "boolean")]
    Boolean,
    #[serde(rename = "array")]
    Array,
    #[serde(rename = "account_list")]
    AccountList,
}
impl ::std::fmt::Display for WorkerPackTableColumnsItemType {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::String => f.write_str("string"),
            Self::Number => f.write_str("number"),
            Self::Integer => f.write_str("integer"),
            Self::Boolean => f.write_str("boolean"),
            Self::Array => f.write_str("array"),
            Self::AccountList => f.write_str("account_list"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackTableColumnsItemType {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "string" => Ok(Self::String),
            "number" => Ok(Self::Number),
            "integer" => Ok(Self::Integer),
            "boolean" => Ok(Self::Boolean),
            "array" => Ok(Self::Array),
            "account_list" => Ok(Self::AccountList),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTableColumnsItemType {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTableColumnsItemType {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`WorkerPackTableEditRolesItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTableEditRolesItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackTableEditRolesItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTableEditRolesItem> for ::std::string::String {
    fn from(value: WorkerPackTableEditRolesItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTableEditRolesItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() > 64usize {
            return Err("longer than 64 characters".into());
        }
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z][a-z0-9_-]*(\\.[a-z][a-z0-9_-]*)+$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err(
                "doesn't match pattern \"^[a-z][a-z0-9_-]*(\\.[a-z][a-z0-9_-]*)+$\"".into(),
            );
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTableEditRolesItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTableEditRolesItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTableEditRolesItem {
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
#[doc = "`WorkerPackTableName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTableName(::std::string::String);
impl ::std::ops::Deref for WorkerPackTableName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTableName> for ::std::string::String {
    fn from(value: WorkerPackTableName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTableName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTableName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTableName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTableName {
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
#[doc = "Team or role that owns the rows (e.g. `hr.c-and-b`) — never a person."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTableOwner(::std::string::String);
impl ::std::ops::Deref for WorkerPackTableOwner {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTableOwner> for ::std::string::String {
    fn from(value: WorkerPackTableOwner) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTableOwner {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTableOwner {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTableOwner {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTableOwner {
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
#[doc = "ho_shared packs only (spec pack-table-owner-tenant, #3213): the one tenant of deployment.tenants that edits this table. The other tenants hold an exact copy, written when the owner saves on the Portal and on pack sync; they cannot edit it. Absent = every tenant edits its own copy."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTableOwnerTenant(::std::string::String);
impl ::std::ops::Deref for WorkerPackTableOwnerTenant {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTableOwnerTenant> for ::std::string::String {
    fn from(value: WorkerPackTableOwnerTenant) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTableOwnerTenant {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTableOwnerTenant {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTableOwnerTenant {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTableOwnerTenant {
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
#[doc = "Where the rows come from (spec wf-readiness R-5): `synthetic` = made up for the mock / golden lane; `real` = taken from the owning system. Absent = unknown — the readiness tool reports it, never guesses. Not part of the content hash."]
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
pub enum WorkerPackTableProvenance {
    #[serde(rename = "synthetic")]
    Synthetic,
    #[serde(rename = "real")]
    Real,
}
impl ::std::fmt::Display for WorkerPackTableProvenance {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Synthetic => f.write_str("synthetic"),
            Self::Real => f.write_str("real"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackTableProvenance {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "synthetic" => Ok(Self::Synthetic),
            "real" => Ok(Self::Real),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTableProvenance {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTableProvenance {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`WorkerPackTableRowKeyItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTableRowKeyItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackTableRowKeyItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTableRowKeyItem> for ::std::string::String {
    fn from(value: WorkerPackTableRowKeyItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTableRowKeyItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^[a-z][a-z0-9_]{0,63}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z][a-z0-9_]{0,63}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTableRowKeyItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTableRowKeyItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTableRowKeyItem {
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
#[doc = "How the client hub authenticates to the server. `skill_owner_secret` (mcp-enabler R-6, new) = the worker owner's registered credential, bound per skill usage after seeding — the pack only names the strategy, never the value. `runner_pat` / `approver_pat` (mcp-aegis-jira-confluence R-11) = the PAT of the person the run acts for / of the approver of the step's gating approval, registered by that person in My connections. `item_actor_sso` uses the per-item actor's SSO bearer for L0 reads, and `approver_sso` uses the gating human approver's SSO bearer or the requester's for reads without an approval gate. Mirror of services/runtime/tools/mcp_schema_ddl.py::TOKEN_STRATEGIES."]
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
pub enum WorkerPackTokenStrategy {
    #[serde(rename = "user")]
    User,
    #[serde(rename = "client_credentials")]
    ClientCredentials,
    #[serde(rename = "skill_owner_secret")]
    SkillOwnerSecret,
    #[serde(rename = "runner_pat")]
    RunnerPat,
    #[serde(rename = "approver_pat")]
    ApproverPat,
    #[serde(rename = "item_actor_pat")]
    ItemActorPat,
    #[serde(rename = "item_actor_sso")]
    ItemActorSso,
    #[serde(rename = "approver_sso")]
    ApproverSso,
}
impl ::std::fmt::Display for WorkerPackTokenStrategy {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::User => f.write_str("user"),
            Self::ClientCredentials => f.write_str("client_credentials"),
            Self::SkillOwnerSecret => f.write_str("skill_owner_secret"),
            Self::RunnerPat => f.write_str("runner_pat"),
            Self::ApproverPat => f.write_str("approver_pat"),
            Self::ItemActorPat => f.write_str("item_actor_pat"),
            Self::ItemActorSso => f.write_str("item_actor_sso"),
            Self::ApproverSso => f.write_str("approver_sso"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackTokenStrategy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "user" => Ok(Self::User),
            "client_credentials" => Ok(Self::ClientCredentials),
            "skill_owner_secret" => Ok(Self::SkillOwnerSecret),
            "runner_pat" => Ok(Self::RunnerPat),
            "approver_pat" => Ok(Self::ApproverPat),
            "item_actor_pat" => Ok(Self::ItemActorPat),
            "item_actor_sso" => Ok(Self::ItemActorSso),
            "approver_sso" => Ok(Self::ApproverSso),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTokenStrategy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTokenStrategy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`WorkerPackTrigger`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(untagged)]
pub enum WorkerPackTrigger {
    Chat(WorkerPackTriggerChat),
    Schedule(WorkerPackTriggerSchedule),
    Handoff(WorkerPackTriggerHandoff),
    Ticket(WorkerPackTriggerTicket),
}
impl ::std::convert::From<WorkerPackTriggerChat> for WorkerPackTrigger {
    fn from(value: WorkerPackTriggerChat) -> Self {
        Self::Chat(value)
    }
}
impl ::std::convert::From<WorkerPackTriggerSchedule> for WorkerPackTrigger {
    fn from(value: WorkerPackTriggerSchedule) -> Self {
        Self::Schedule(value)
    }
}
impl ::std::convert::From<WorkerPackTriggerHandoff> for WorkerPackTrigger {
    fn from(value: WorkerPackTriggerHandoff) -> Self {
        Self::Handoff(value)
    }
}
impl ::std::convert::From<WorkerPackTriggerTicket> for WorkerPackTrigger {
    fn from(value: WorkerPackTriggerTicket) -> Self {
        Self::Ticket(value)
    }
}
#[doc = "`WorkerPackTriggerChat`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackTriggerChat {
    pub kind: ::std::string::String,
}
#[doc = "`WorkerPackTriggerHandoff`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackTriggerHandoff {
    pub from: WorkerPackId,
    pub kind: ::std::string::String,
}
#[doc = "Installed through temporal_schedule.build_scheduled_run_schedule. A ticket poll is a schedule on the poll workflow, which hands each new ticket off to its target."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackTriggerSchedule {
    #[doc = "5-field cron, evaluated in `time_zone` (default: the tenant's)."]
    pub cron: WorkerPackTriggerScheduleCron,
    #[doc = "Default run inputs for each firing."]
    #[serde(default, skip_serializing_if = "::serde_json::Map::is_empty")]
    pub inputs: ::serde_json::Map<::std::string::String, ::serde_json::Value>,
    pub kind: ::std::string::String,
    #[doc = "Optional 5-field cron used INSTEAD of `cron` only in a test environment (AGENTOS_TICKET_POLL_SUMMARY_PREFIXES set), e.g. `*/5 * * * *`; prod/dev ignore it (triggers.arming.effective_cron)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub test_cron: ::std::option::Option<WorkerPackTriggerScheduleTestCron>,
    #[doc = "IANA zone, e.g. Asia/Ho_Chi_Minh."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub time_zone: ::std::option::Option<WorkerPackTriggerScheduleTimeZone>,
}
#[doc = "5-field cron, evaluated in `time_zone` (default: the tenant's)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTriggerScheduleCron(::std::string::String);
impl ::std::ops::Deref for WorkerPackTriggerScheduleCron {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTriggerScheduleCron> for ::std::string::String {
    fn from(value: WorkerPackTriggerScheduleCron) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTriggerScheduleCron {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^\\S+( \\S+){4}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^\\S+( \\S+){4}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTriggerScheduleCron {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTriggerScheduleCron {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTriggerScheduleCron {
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
#[doc = "Optional 5-field cron used INSTEAD of `cron` only in a test environment (AGENTOS_TICKET_POLL_SUMMARY_PREFIXES set), e.g. `*/5 * * * *`; prod/dev ignore it (triggers.arming.effective_cron)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTriggerScheduleTestCron(::std::string::String);
impl ::std::ops::Deref for WorkerPackTriggerScheduleTestCron {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTriggerScheduleTestCron> for ::std::string::String {
    fn from(value: WorkerPackTriggerScheduleTestCron) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTriggerScheduleTestCron {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| ::regress::Regex::new("^\\S+( \\S+){4}$").unwrap());
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^\\S+( \\S+){4}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTriggerScheduleTestCron {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTriggerScheduleTestCron {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTriggerScheduleTestCron {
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
#[doc = "IANA zone, e.g. Asia/Ho_Chi_Minh."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTriggerScheduleTimeZone(::std::string::String);
impl ::std::ops::Deref for WorkerPackTriggerScheduleTimeZone {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTriggerScheduleTimeZone> for ::std::string::String {
    fn from(value: WorkerPackTriggerScheduleTimeZone) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTriggerScheduleTimeZone {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTriggerScheduleTimeZone {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTriggerScheduleTimeZone {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTriggerScheduleTimeZone {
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
#[doc = "Run once per new or updated ticket (R-6c, T-5 ticket_poll). The poller calls `server`.`tool` with `query` and updated_since = watermark every `interval_s`; dedup on (tenant, source, issue_key, updated). The watermark/cursor lives in the trigger_cursor table, never in the pack. Closed: no credential field — the poll call uses the skill usage's owner binding."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackTriggerTicket {
    #[doc = "Poll interval, 2–5 minutes (Design §Trigger). Default chosen by the poller."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub interval_s: ::std::option::Option<i64>,
    pub kind: ::std::string::String,
    #[doc = "JQL or the server's filter expression."]
    pub query: WorkerPackTriggerTicketQuery,
    pub server: WorkerPackSlug,
    #[doc = "Search tool, e.g. jira_search / search_tickets."]
    pub tool: WorkerPackTriggerTicketTool,
}
#[doc = "JQL or the server's filter expression."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTriggerTicketQuery(::std::string::String);
impl ::std::ops::Deref for WorkerPackTriggerTicketQuery {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTriggerTicketQuery> for ::std::string::String {
    fn from(value: WorkerPackTriggerTicketQuery) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTriggerTicketQuery {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTriggerTicketQuery {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTriggerTicketQuery {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTriggerTicketQuery {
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
#[doc = "Search tool, e.g. jira_search / search_tickets."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackTriggerTicketTool(::std::string::String);
impl ::std::ops::Deref for WorkerPackTriggerTicketTool {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackTriggerTicketTool> for ::std::string::String {
    fn from(value: WorkerPackTriggerTicketTool) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackTriggerTicketTool {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackTriggerTicketTool {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackTriggerTicketTool {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackTriggerTicketTool {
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
#[doc = "Original pack: one worker, one workflow with embedded skill specs. Unchanged; still loads."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackV1 {
    #[serde(
        rename = "_comment",
        skip_serializing_if = "::std::option::Option::is_none"
    )]
    pub comment: ::std::option::Option<WorkerPackComment>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub intent_labels: ::std::vec::Vec<WorkerPackV1IntentLabelsItem>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub manager_overrides: ::std::vec::Vec<WorkerPackManagerOverride>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub mcp_servers: ::std::vec::Vec<WorkerPackMcpServer>,
    pub pack_id: WorkerPackSlug,
    pub pack_version: WorkerPackSemver,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub schema: ::std::option::Option<i64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub tenant_id: ::std::option::Option<WorkerPackV1TenantId>,
    pub worker: WorkerPackWorker,
    pub workflow: WorkerPackLegacyWorkflow,
}
#[doc = "`WorkerPackV1IntentLabelsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackV1IntentLabelsItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackV1IntentLabelsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackV1IntentLabelsItem> for ::std::string::String {
    fn from(value: WorkerPackV1IntentLabelsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackV1IntentLabelsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackV1IntentLabelsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackV1IntentLabelsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackV1IntentLabelsItem {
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
#[doc = "`WorkerPackV1TenantId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackV1TenantId(::std::string::String);
impl ::std::ops::Deref for WorkerPackV1TenantId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackV1TenantId> for ::std::string::String {
    fn from(value: WorkerPackV1TenantId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackV1TenantId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackV1TenantId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackV1TenantId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackV1TenantId {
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
#[doc = "One worker, many workflows; every skill step references the library."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackV2 {
    #[doc = "R-22: who built the pack."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub built_by: ::std::option::Option<WorkerPackV2BuiltBy>,
    #[serde(
        rename = "_comment",
        skip_serializing_if = "::std::option::Option::is_none"
    )]
    pub comment: ::std::option::Option<WorkerPackComment>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub deployment: ::std::option::Option<WorkerPackDeployment>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub intent_labels: ::std::vec::Vec<WorkerPackV2IntentLabelsItem>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub manager_overrides: ::std::vec::Vec<WorkerPackManagerOverride>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub mcp_servers: ::std::vec::Vec<WorkerPackV2McpServer>,
    pub pack_id: WorkerPackSlug,
    pub pack_version: WorkerPackSemver,
    #[doc = "spec hr-07b-econtract-signing-reminder R-21: the web portals the workflows sign in to; the installer writes each into the tenant's portal_catalog (pack_portals)."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub portals: ::std::vec::Vec<WorkerPackPortal>,
    #[doc = "R-22: who asked for the worker."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub requested_by: ::std::option::Option<WorkerPackV2RequestedBy>,
    pub schema: i64,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub tables: ::std::vec::Vec<WorkerPackTable>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub tenant_id: ::std::option::Option<WorkerPackV2TenantId>,
    pub worker: WorkerPackWorker,
    pub workflows: ::std::vec::Vec<WorkerPackWorkflow>,
}
#[doc = "R-22: who built the pack."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackV2BuiltBy(::std::string::String);
impl ::std::ops::Deref for WorkerPackV2BuiltBy {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackV2BuiltBy> for ::std::string::String {
    fn from(value: WorkerPackV2BuiltBy) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackV2BuiltBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackV2BuiltBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackV2BuiltBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackV2BuiltBy {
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
#[doc = "`WorkerPackV2IntentLabelsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackV2IntentLabelsItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackV2IntentLabelsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackV2IntentLabelsItem> for ::std::string::String {
    fn from(value: WorkerPackV2IntentLabelsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackV2IntentLabelsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackV2IntentLabelsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackV2IntentLabelsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackV2IntentLabelsItem {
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
#[doc = "An MCP server used by a v2 (worker or library) pack. Closed: no field can hold a token, key or password, and no `base_url` — the endpoint comes from the mcp-enabler catalog, so swapping mock → real never edits a pack (R-4) — except a `transport: aegis` server (mcp-aegis-jira-confluence R-1), dialled at its own URL: the deployment's AGENTOS_MCP_AEGIS_BASE_URL/mcp/<server_key> when set, else the pack's `base_url` (the kind mock), exactly as a v1 aegis server (mcp-aegis-inside R-6). `credential_headers` names where the hub may put the owner's secret (`skill_owner_secret`); names only, never values."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackV2McpServer {
    #[doc = "Only with transport 'aegis' (dependentRequired): the aegis server key this server is served at, when it differs from server_key (access-request-chat-self-service R-21) — the seed writes AGENTOS_MCP_AEGIS_BASE_URL/mcp/<aegis_server>. Absent = server_key. Mirror of mcp_aegis_result.py::AEGIS_KEY_RE."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub aegis_server: ::std::option::Option<WorkerPackSlug>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub allow_tools: ::std::option::Option<::std::vec::Vec<WorkerPackV2McpServerAllowToolsItem>>,
    #[doc = "Only with transport 'aegis' (dependentRequired): the kind mock URL; AGENTOS_MCP_AEGIS_BASE_URL overrides it at seed."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub base_url: ::std::option::Option<::std::string::String>,
    #[doc = "Header names that receive the owner's secret. Mirrors services/runtime/tools/mcp_credentials_resolve.py::credential_header_rules (pattern + max); the reserved-name check stays in check_credential_headers, which the seed writer calls."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub credential_headers: ::std::option::Option<::std::vec::Vec<WorkerPackCredentialHeader>>,
    #[doc = "Servers naming the same system share ONE personal connection (mcp-aegis-jira-confluence R-12), e.g. 'jira'. Mirror of mcp_schema_ddl.py::CREDENTIAL_SYSTEM_PATTERN."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub credential_system: ::std::option::Option<WorkerPackV2McpServerCredentialSystem>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub delegation_level: ::std::option::Option<WorkerPackDelegationLevel>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub display_name: ::std::option::Option<::std::string::String>,
    pub server_key: WorkerPackSlug,
    #[doc = "Per mail-worker AD-8, only AgentOS servers built with agentos_mcp_sdk and using transport 'aegis' may declare this. When true, the hub sends the tenant in the reserved _agentos_tenant argument. Absent defaults to false."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub tenant_via_args: ::std::option::Option<bool>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub timeout_s: ::std::option::Option<::std::num::NonZeroU64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub token_strategy: ::std::option::Option<WorkerPackTokenStrategy>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub tools: ::std::vec::Vec<WorkerPackMcpTool>,
    #[doc = "Per-server wire path (spec mcp-aegis-inside R-1): 'aegis' = dialled at its own base_url with unprefixed tool names; absent = the global AGENTOS_MCP_TRANSPORT switch."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub transport: ::std::option::Option<WorkerPackV2McpServerTransport>,
}
#[doc = "`WorkerPackV2McpServerAllowToolsItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackV2McpServerAllowToolsItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackV2McpServerAllowToolsItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackV2McpServerAllowToolsItem> for ::std::string::String {
    fn from(value: WorkerPackV2McpServerAllowToolsItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackV2McpServerAllowToolsItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackV2McpServerAllowToolsItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackV2McpServerAllowToolsItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackV2McpServerAllowToolsItem {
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
#[doc = "Servers naming the same system share ONE personal connection (mcp-aegis-jira-confluence R-12), e.g. 'jira'. Mirror of mcp_schema_ddl.py::CREDENTIAL_SYSTEM_PATTERN."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackV2McpServerCredentialSystem(::std::string::String);
impl ::std::ops::Deref for WorkerPackV2McpServerCredentialSystem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackV2McpServerCredentialSystem> for ::std::string::String {
    fn from(value: WorkerPackV2McpServerCredentialSystem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackV2McpServerCredentialSystem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z0-9][a-z0-9-]{0,62}$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z0-9][a-z0-9-]{0,62}$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackV2McpServerCredentialSystem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackV2McpServerCredentialSystem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackV2McpServerCredentialSystem {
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
#[doc = "Per-server wire path (spec mcp-aegis-inside R-1): 'aegis' = dialled at its own base_url with unprefixed tool names; absent = the global AGENTOS_MCP_TRANSPORT switch."]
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
pub enum WorkerPackV2McpServerTransport {
    #[serde(rename = "aegis")]
    Aegis,
}
impl ::std::fmt::Display for WorkerPackV2McpServerTransport {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Aegis => f.write_str("aegis"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackV2McpServerTransport {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "aegis" => Ok(Self::Aegis),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackV2McpServerTransport {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackV2McpServerTransport {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "R-22: who asked for the worker."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackV2RequestedBy(::std::string::String);
impl ::std::ops::Deref for WorkerPackV2RequestedBy {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackV2RequestedBy> for ::std::string::String {
    fn from(value: WorkerPackV2RequestedBy) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackV2RequestedBy {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackV2RequestedBy {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackV2RequestedBy {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackV2RequestedBy {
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
#[doc = "`WorkerPackV2TenantId`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackV2TenantId(::std::string::String);
impl ::std::ops::Deref for WorkerPackV2TenantId {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackV2TenantId> for ::std::string::String {
    fn from(value: WorkerPackV2TenantId) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackV2TenantId {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackV2TenantId {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackV2TenantId {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackV2TenantId {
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
#[doc = "`WorkerPackWorker`"]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackWorker {
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub delegation_level: ::std::option::Option<i64>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub description: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub display_name: ::std::option::Option<::std::string::String>,
    #[doc = "Slug of the worker's org unit (org_units.slug, ASCII kebab-case). The loader resolves it per tenant to workers.org_unit_id; a slug the tenant lacks refuses the pack; a unit already set on the row (Portal) is kept."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub org_unit: ::std::option::Option<WorkerPackWorkerOrgUnit>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub owner_role: ::std::option::Option<::std::string::String>,
    #[doc = "Keycloak `sub` of the worker owner (R-18). Only this owner (or a tenant admin) binds credentials to the worker's skill usages."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub owner_sub: ::std::option::Option<WorkerPackWorkerOwnerSub>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub risk_level: ::std::option::Option<WorkerPackWorkerRiskLevel>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub status: ::std::option::Option<WorkerPackWorkerStatus>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub version: ::std::option::Option<WorkerPackSemver>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub visibility: ::std::option::Option<WorkerPackWorkerVisibility>,
    pub worker_id: WorkerPackId,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub workplace: ::std::option::Option<WorkerPackWorkerWorkplace>,
}
#[doc = "Slug of the worker's org unit (org_units.slug, ASCII kebab-case). The loader resolves it per tenant to workers.org_unit_id; a slug the tenant lacks refuses the pack; a unit already set on the row (Portal) is kept."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkerOrgUnit(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkerOrgUnit {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkerOrgUnit> for ::std::string::String {
    fn from(value: WorkerPackWorkerOrgUnit) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkerOrgUnit {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z0-9]+(-[a-z0-9]+)*$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z0-9]+(-[a-z0-9]+)*$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkerOrgUnit {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkerOrgUnit {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkerOrgUnit {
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
#[doc = "Keycloak `sub` of the worker owner (R-18). Only this owner (or a tenant admin) binds credentials to the worker's skill usages."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkerOwnerSub(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkerOwnerSub {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkerOwnerSub> for ::std::string::String {
    fn from(value: WorkerPackWorkerOwnerSub) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkerOwnerSub {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkerOwnerSub {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkerOwnerSub {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkerOwnerSub {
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
#[doc = "`WorkerPackWorkerRiskLevel`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkerRiskLevel(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkerRiskLevel {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkerRiskLevel> for ::std::string::String {
    fn from(value: WorkerPackWorkerRiskLevel) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkerRiskLevel {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkerRiskLevel {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkerRiskLevel {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkerRiskLevel {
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
#[doc = "`WorkerPackWorkerStatus`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkerStatus(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkerStatus {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkerStatus> for ::std::string::String {
    fn from(value: WorkerPackWorkerStatus) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkerStatus {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkerStatus {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkerStatus {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkerStatus {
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
#[doc = "`WorkerPackWorkerVisibility`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkerVisibility(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkerVisibility {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkerVisibility> for ::std::string::String {
    fn from(value: WorkerPackWorkerVisibility) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkerVisibility {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkerVisibility {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkerVisibility {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkerVisibility {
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
#[doc = "`WorkerPackWorkerWorkplace`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkerWorkplace(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkerWorkplace {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkerWorkplace> for ::std::string::String {
    fn from(value: WorkerPackWorkerWorkplace) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkerWorkplace {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkerWorkplace {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkerWorkplace {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkerWorkplace {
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
#[doc = "One workflow of a v2 worker pack. Seeded idempotently by its definition hash, all workflows of the pack in one transaction."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct WorkerPackWorkflow {
    #[doc = "Data classes the workflow touches (R-15). Empty array = none."]
    pub data_classes: ::std::vec::Vec<WorkerPackWorkflowDataClassesItem>,
    #[doc = "Processing purpose (R-15, Decree 13/2023)."]
    pub data_purpose: WorkerPackWorkflowDataPurpose,
    #[doc = "The ONE channel for a gap the pack cannot infer from its shape (spec wf-readiness R-5). Authored in the overlay; absent = none declared."]
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub declared_gaps: ::std::vec::Vec<WorkerPackDeclaredGap>,
    pub definition: WorkerPackDefinition,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub description: ::std::option::Option<::std::string::String>,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub domain: ::std::option::Option<::std::string::String>,
    #[doc = "Repo-relative path of the workflow's golden cases (R-8)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub golden: ::std::option::Option<WorkerPackWorkflowGolden>,
    pub id: WorkerPackId,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub intent: ::std::option::Option<WorkerPackIntent>,
    pub name: WorkerPackWorkflowName,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub owner_role: ::std::option::Option<::std::string::String>,
    #[doc = "Trace back to the template row."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub source_ref: ::std::option::Option<::std::string::String>,
    #[doc = "Requested status. Seed lands on `tested` while any MCP skill usage lacks a credential binding; `published` only via the publish gate (R-13)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub status: ::std::option::Option<WorkerPackWorkflowStatus>,
    #[serde(default, skip_serializing_if = "::std::vec::Vec::is_empty")]
    pub triggers: ::std::vec::Vec<WorkerPackTrigger>,
    pub version: WorkerPackSemver,
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub visibility: ::std::option::Option<WorkerPackWorkflowVisibility>,
}
#[doc = "`WorkerPackWorkflowDataClassesItem`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkflowDataClassesItem(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkflowDataClassesItem {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkflowDataClassesItem> for ::std::string::String {
    fn from(value: WorkerPackWorkflowDataClassesItem) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkflowDataClassesItem {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkflowDataClassesItem {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkflowDataClassesItem {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkflowDataClassesItem {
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
#[doc = "Processing purpose (R-15, Decree 13/2023)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkflowDataPurpose(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkflowDataPurpose {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkflowDataPurpose> for ::std::string::String {
    fn from(value: WorkerPackWorkflowDataPurpose) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkflowDataPurpose {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkflowDataPurpose {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkflowDataPurpose {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkflowDataPurpose {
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
#[doc = "Repo-relative path of the workflow's golden cases (R-8)."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkflowGolden(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkflowGolden {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkflowGolden> for ::std::string::String {
    fn from(value: WorkerPackWorkflowGolden) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkflowGolden {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        static PATTERN: ::std::sync::LazyLock<::regress::Regex> =
            ::std::sync::LazyLock::new(|| {
                ::regress::Regex::new("^[a-z0-9][a-z0-9_./-]*\\.jsonl$").unwrap()
            });
        if PATTERN.find(value).is_none() {
            return Err("doesn't match pattern \"^[a-z0-9][a-z0-9_./-]*\\.jsonl$\"".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkflowGolden {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkflowGolden {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkflowGolden {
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
#[doc = "One run input of a workflow (`definition.inputs[]`). Open: name, type, label, required, advanced, note… are owned by the definition compiler (spec_workflow / interpreter). Pinned here only: where a FILE input's sample comes from (spec wf-readiness R-5) — absent = unknown, which the readiness tool reports instead of guessing."]
#[derive(:: serde :: Deserialize, :: serde :: Serialize, Clone, Debug, Default)]
pub struct WorkerPackWorkflowInput {
    #[doc = "Only meaningful for file inputs: the team or role that supplies the real file (e.g. `hr.c-and-b`) — never a person."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub owner: ::std::option::Option<WorkerPackWorkflowInputOwner>,
    #[doc = "Only meaningful for file inputs (`type: file` / `file[]`): `synthetic` = the sample file was made up for the mock / golden lane; `real` = an anonymised file from the owning system."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub provenance: ::std::option::Option<WorkerPackWorkflowInputProvenance>,
    #[doc = "A single-file input (`type: file`) the runner uploads every run offers a sample file to download (spec run-input-sample-file R-1): the workflow owner saves it on the workflow settings page (`?role=sample` of the stored-templates routes); a run never uses it as its data. Never together with `stored: true` (the pack lint / seed refuses it)."]
    #[serde(skip_serializing_if = "::std::option::Option::is_none")]
    pub sample: ::std::option::Option<bool>,
}
#[doc = "Only meaningful for file inputs: the team or role that supplies the real file (e.g. `hr.c-and-b`) — never a person."]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkflowInputOwner(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkflowInputOwner {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkflowInputOwner> for ::std::string::String {
    fn from(value: WorkerPackWorkflowInputOwner) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkflowInputOwner {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkflowInputOwner {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkflowInputOwner {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkflowInputOwner {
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
#[doc = "Only meaningful for file inputs (`type: file` / `file[]`): `synthetic` = the sample file was made up for the mock / golden lane; `real` = an anonymised file from the owning system."]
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
pub enum WorkerPackWorkflowInputProvenance {
    #[serde(rename = "synthetic")]
    Synthetic,
    #[serde(rename = "real")]
    Real,
}
impl ::std::fmt::Display for WorkerPackWorkflowInputProvenance {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Synthetic => f.write_str("synthetic"),
            Self::Real => f.write_str("real"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackWorkflowInputProvenance {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "synthetic" => Ok(Self::Synthetic),
            "real" => Ok(Self::Real),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkflowInputProvenance {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkflowInputProvenance {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`WorkerPackWorkflowName`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkflowName(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkflowName {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkflowName> for ::std::string::String {
    fn from(value: WorkerPackWorkflowName) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkflowName {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkflowName {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkflowName {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkflowName {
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
#[doc = "Requested status. Seed lands on `tested` while any MCP skill usage lacks a credential binding; `published` only via the publish gate (R-13)."]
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
pub enum WorkerPackWorkflowStatus {
    #[serde(rename = "tested")]
    Tested,
    #[serde(rename = "published")]
    Published,
}
impl ::std::fmt::Display for WorkerPackWorkflowStatus {
    fn fmt(&self, f: &mut ::std::fmt::Formatter<'_>) -> ::std::fmt::Result {
        match *self {
            Self::Tested => f.write_str("tested"),
            Self::Published => f.write_str("published"),
        }
    }
}
impl ::std::str::FromStr for WorkerPackWorkflowStatus {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        match value {
            "tested" => Ok(Self::Tested),
            "published" => Ok(Self::Published),
            _ => Err("invalid value".into()),
        }
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkflowStatus {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkflowStatus {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
#[doc = "`WorkerPackWorkflowVisibility`"]
#[derive(:: serde :: Serialize, Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
#[serde(transparent)]
pub struct WorkerPackWorkflowVisibility(::std::string::String);
impl ::std::ops::Deref for WorkerPackWorkflowVisibility {
    type Target = ::std::string::String;
    fn deref(&self) -> &::std::string::String {
        &self.0
    }
}
impl ::std::convert::From<WorkerPackWorkflowVisibility> for ::std::string::String {
    fn from(value: WorkerPackWorkflowVisibility) -> Self {
        value.0
    }
}
impl ::std::str::FromStr for WorkerPackWorkflowVisibility {
    type Err = self::error::ConversionError;
    fn from_str(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        if value.chars().count() < 1usize {
            return Err("shorter than 1 characters".into());
        }
        Ok(Self(value.to_string()))
    }
}
impl ::std::convert::TryFrom<&str> for WorkerPackWorkflowVisibility {
    type Error = self::error::ConversionError;
    fn try_from(value: &str) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl ::std::convert::TryFrom<::std::string::String> for WorkerPackWorkflowVisibility {
    type Error = self::error::ConversionError;
    fn try_from(
        value: ::std::string::String,
    ) -> ::std::result::Result<Self, self::error::ConversionError> {
        value.parse()
    }
}
impl<'de> ::serde::Deserialize<'de> for WorkerPackWorkflowVisibility {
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
#[doc = " Generation of default values for serde."]
pub mod defaults {
    pub(super) fn default_bool<const V: bool>() -> bool {
        V
    }
    pub(super) fn default_nzu64<T, const V: u64>() -> T
    where
        T: ::std::convert::TryFrom<::std::num::NonZeroU64>,
        <T as ::std::convert::TryFrom<::std::num::NonZeroU64>>::Error: ::std::fmt::Debug,
    {
        T::try_from(::std::num::NonZeroU64::try_from(V).unwrap()).unwrap()
    }
    pub(super) fn vendor_profile_oauth_scope_separator() -> super::VendorProfileOauthScopeSeparator
    {
        super::VendorProfileOauthScopeSeparator::Space
    }
    pub(super) fn vendor_profile_oauth_request_url_from() -> super::VendorProfileOauthRequestUrlFrom
    {
        super::VendorProfileOauthRequestUrlFrom::TokenUrl
    }
    pub(super) fn worker_pack_for_each_as() -> super::WorkerPackForEachAs {
        super::WorkerPackForEachAs("item".to_string())
    }
    pub(super) fn worker_pack_for_each_on_item_error() -> super::WorkerPackForEachOnItemError {
        super::WorkerPackForEachOnItemError::Fail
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
