//! The one place this service reads the environment.
//!
//! Nothing else in the crate calls [`std::env`]. A value is read here, parsed
//! here, and from then on travels as a typed field of [`Config`] — so there is
//! exactly one list of the knobs this service has, and `grep AGENTOS_EDGE_`
//! over this file is the complete answer to "what can be configured?".
//!
//! Reading is **fail-loud**: a variable that is present but unusable aborts
//! startup with the variable name, the offending value and the expected shape.
//! It is never replaced by a default, because a mis-deploy that silently falls
//! back to `0.0.0.0:8080` looks healthy in the dashboard and wrong in
//! production. A variable that is *absent* does take its documented default;
//! a variable that is present and **empty** does not, because an empty value
//! in a Kubernetes manifest is a mistake someone made, not a choice.
//!
//! Compile-time package metadata (`CARGO_PKG_VERSION`, see [`crate::VERSION`])
//! is not runtime configuration and is deliberately not part of this struct.

use std::env::{self, VarError};
use std::net::SocketAddr;
use std::str::FromStr;
use std::time::Duration;

use thiserror::Error;
use tracing::level_filters::LevelFilter;

/// Address the HTTP surface binds to.
pub const ENV_BIND_ADDR: &str = "AGENTOS_EDGE_BIND_ADDR";
/// How long a drain may take after SIGTERM before connections are dropped.
pub const ENV_SHUTDOWN_GRACE_SECS: &str = "AGENTOS_EDGE_SHUTDOWN_GRACE_SECS";
/// Maximum log level: `off`, `error`, `warn`, `info`, `debug`, `trace`.
pub const ENV_LOG_LEVEL: &str = "AGENTOS_EDGE_LOG_LEVEL";

// ── The device channel (ADR-0066 §3-§4) ─────────────────────────────────────
/// Base URL of the core API — this service's only data access.
pub const ENV_CORE_API_URL: &str = "AGENTOS_EDGE_CORE_API_URL";
/// Shared secret for `/internal/edge/*`. **Required**: no token, no channel.
pub const ENV_INTERNAL_TOKEN: &str = "AGENTOS_EDGE_INTERNAL_TOKEN";
/// **Public** half of the Edge signing key, base64url raw Ed25519 — the key
/// that verifies a device credential. **Required**, and deliberately only the
/// public half: this process must be able to verify a credential and never to
/// mint one (ADR-0066 §3, alternative A7). The private seed lives in the core's
/// `AGENTOS_EDGE_SIGNING_KEY` Secret and must not be mounted here.
pub const ENV_SIGNING_PUBKEY: &str = "AGENTOS_EDGE_SIGNING_PUBKEY";
/// Expected `iss` of a device credential.
pub const ENV_CREDENTIAL_ISSUER: &str = "AGENTOS_EDGE_CREDENTIAL_ISSUER";
/// Expected `aud` of a device credential.
pub const ENV_CREDENTIAL_AUDIENCE: &str = "AGENTOS_EDGE_CREDENTIAL_AUDIENCE";
/// Keycloak JWKS endpoint. Used by the surfaces that authenticate a *person*
/// rather than a machine; the device channel takes a device credential, so this
/// is **optional** and empty means "no person-authenticating surface here".
pub const ENV_JWKS_URL: &str = "AGENTOS_EDGE_KEYCLOAK_JWKS_URL";
/// Expected `iss` for a Keycloak token, when one is accepted at all.
pub const ENV_ISSUER: &str = "AGENTOS_EDGE_KEYCLOAK_ISSUER";
/// Expected `aud` for a Keycloak token.
pub const ENV_AUDIENCE: &str = "AGENTOS_EDGE_KEYCLOAK_AUDIENCE";
/// This replica's name, recorded on a lease so a job traces to the pod that
/// delivered it. Normally the pod name via `fieldRef`.
pub const ENV_POD_NAME: &str = "AGENTOS_EDGE_POD_NAME";
/// How often an attached machine's outbox is polled, in milliseconds.
pub const ENV_OUTBOX_POLL_MS: &str = "AGENTOS_EDGE_OUTBOX_POLL_MS";
/// How often presence is refreshed — and therefore how quickly a revocation
/// closes the socket.
pub const ENV_PRESENCE_INTERVAL_SECS: &str = "AGENTOS_EDGE_PRESENCE_INTERVAL_SECS";

/// All interfaces: the process runs in a pod and is reached through the ingress.
pub const DEFAULT_BIND_ADDR: &str = "0.0.0.0:8080";
/// Comfortably inside a default 30 s `terminationGracePeriodSeconds`.
pub const DEFAULT_SHUTDOWN_GRACE_SECS: u64 = 25;
pub const DEFAULT_LOG_LEVEL: &str = "info";
/// In-cluster Service of the core API (namespace `agentos`, ADR-0069). The port
/// is the one `infra/helm/agentos-api/values.yaml` publishes (`service.port:
/// 8000`) — not 8080, which is the *container* port and is not what the Service
/// answers on.
pub const DEFAULT_CORE_API_URL: &str = "http://agentos-api:8000";
pub const DEFAULT_AUDIENCE: &str = "agentos-api";
/// Issuer and audience a device credential must carry. These mirror
/// `services/runtime/devices/credentials.py::{ISSUER, AUDIENCE}`; they are
/// constants on both sides, so a default here is correct rather than lax — and
/// an override exists only so a rename does not need a code change on two sides
/// at once.
pub const DEFAULT_CREDENTIAL_ISSUER: &str = "agentos-edge";
pub const DEFAULT_CREDENTIAL_AUDIENCE: &str = "agentos-edge-gateway";
pub const DEFAULT_OUTBOX_POLL_MS: u64 = 1_000;
pub const DEFAULT_PRESENCE_INTERVAL_SECS: u64 = 3;

/// Accepted drain window. `0` is not graceful and a huge value outlives any
/// pod grace period while looking like a hang, so both ends are refused.
const SHUTDOWN_GRACE_RANGE: std::ops::RangeInclusive<u64> = 1..=300;
/// Accepted outbox poll period. Below 50 ms the gateway hammers the core API for
/// no benefit; above 10 s a job sits visibly idle on an attached machine.
const OUTBOX_POLL_RANGE: std::ops::RangeInclusive<u64> = 50..=10_000;
/// Accepted presence period. The ceiling is **5 s and is a requirement, not a
/// preference**: revocation reaches a machine through the reply to this
/// heartbeat, and O-1 says a revoked machine disconnects within 5 s. A larger
/// value would quietly break that promise while every dashboard stayed green.
const PRESENCE_INTERVAL_RANGE: std::ops::RangeInclusive<u64> = 1..=5;

/// Why startup refused to continue. Each variant names the variable, so the
/// operator does not have to guess which one of them is wrong.
#[derive(Debug, Error, PartialEq, Eq)]
pub enum ConfigError {
    #[error(
        "{var} is set but empty — remove it to take the default `{default}`, or give it a value"
    )]
    Empty { var: &'static str, default: String },
    #[error("{var}=`{value}` is not {expected}")]
    Invalid {
        var: &'static str,
        value: String,
        expected: &'static str,
    },
    #[error("{var} is not valid UTF-8")]
    NotUnicode { var: &'static str },
    #[error("{var} is required ({purpose}) and has no default")]
    Missing {
        var: &'static str,
        purpose: &'static str,
    },
}

/// Everything the device channel needs, already parsed and validated.
///
/// Two of these have **no default**: the internal token and the Edge signing
/// public key. They are the things that decide whether a connection is
/// authentic, and a default for either turns a mis-deploy into a quietly weaker
/// gateway — the same reasoning that leaves the `guard` LLM tier without a
/// default base URL in the core (rules §4.5). Absent ⇒ the process refuses to
/// start and says which variable is missing.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ChannelConfig {
    pub core_api_url: String,
    pub internal_token: String,
    /// base64url raw Ed25519 **public** key that verifies device credentials.
    pub signing_pubkey: String,
    pub credential_issuer: String,
    pub credential_audience: String,
    /// Keycloak JWKS endpoint, or empty when no person-authenticating surface
    /// is configured.
    pub jwks_url: String,
    pub issuer: String,
    pub audience: String,
    pub pod_name: String,
    pub outbox_poll: Duration,
    pub presence_interval: Duration,
}

/// Everything this service needs to start, already parsed and validated.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Config {
    pub bind_addr: SocketAddr,
    pub shutdown_grace: Duration,
    pub log_level: LevelFilter,
    pub channel: ChannelConfig,
}

impl Config {
    /// Reads the process environment. The only caller is the binary.
    pub fn from_env() -> Result<Self, ConfigError> {
        Self::from_lookup(|name| env::var(name))
    }

    /// Same parsing, against an injected lookup. Tests use this instead of
    /// mutating the process environment, which is both `unsafe` in edition
    /// 2024 and shared state between parallel tests.
    pub(crate) fn from_lookup<F>(lookup: F) -> Result<Self, ConfigError>
    where
        F: Fn(&str) -> Result<String, VarError>,
    {
        let bind_addr = parse(
            &lookup,
            ENV_BIND_ADDR,
            DEFAULT_BIND_ADDR,
            "a host:port pair such as `0.0.0.0:8080`",
            |raw| SocketAddr::from_str(raw).ok(),
        )?;

        let default_grace = DEFAULT_SHUTDOWN_GRACE_SECS.to_string();
        let shutdown_grace = parse(
            &lookup,
            ENV_SHUTDOWN_GRACE_SECS,
            &default_grace,
            "a whole number of seconds between 1 and 300",
            |raw| {
                raw.parse::<u64>()
                    .ok()
                    .filter(|secs| SHUTDOWN_GRACE_RANGE.contains(secs))
                    .map(Duration::from_secs)
            },
        )?;

        let log_level = parse(
            &lookup,
            ENV_LOG_LEVEL,
            DEFAULT_LOG_LEVEL,
            "one of off, error, warn, info, debug, trace",
            |raw| LevelFilter::from_str(raw).ok(),
        )?;

        Ok(Self {
            bind_addr,
            shutdown_grace,
            log_level,
            channel: ChannelConfig::from_lookup(&lookup)?,
        })
    }
}

impl ChannelConfig {
    pub(crate) fn from_lookup<F>(lookup: &F) -> Result<Self, ConfigError>
    where
        F: Fn(&str) -> Result<String, VarError>,
    {
        let default_poll = DEFAULT_OUTBOX_POLL_MS.to_string();
        let default_presence = DEFAULT_PRESENCE_INTERVAL_SECS.to_string();
        Ok(Self {
            core_api_url: parse(
                lookup,
                ENV_CORE_API_URL,
                DEFAULT_CORE_API_URL,
                "an http(s) URL",
                |raw| {
                    (raw.starts_with("http://") || raw.starts_with("https://"))
                        .then(|| raw.trim_end_matches('/').to_owned())
                },
            )?,
            internal_token: require(
                lookup,
                ENV_INTERNAL_TOKEN,
                "the shared secret for the core API's /internal/edge/* surface",
            )?,
            signing_pubkey: require(
                lookup,
                ENV_SIGNING_PUBKEY,
                "the base64url Ed25519 PUBLIC key that verifies a device credential; \
                 the private seed belongs to the core, not here",
            )?,
            credential_issuer: parse(
                lookup,
                ENV_CREDENTIAL_ISSUER,
                DEFAULT_CREDENTIAL_ISSUER,
                "a non-empty issuer claim",
                |raw| (!raw.is_empty()).then(|| raw.to_owned()),
            )?,
            credential_audience: parse(
                lookup,
                ENV_CREDENTIAL_AUDIENCE,
                DEFAULT_CREDENTIAL_AUDIENCE,
                "a non-empty audience claim",
                |raw| (!raw.is_empty()).then(|| raw.to_owned()),
            )?,
            jwks_url: parse(
                lookup,
                ENV_JWKS_URL,
                "",
                "an http(s) URL or nothing",
                |raw| Some(raw.to_owned()),
            )?,
            issuer: parse(lookup, ENV_ISSUER, "", "any string", |raw| {
                Some(raw.to_owned())
            })?,
            audience: parse(
                lookup,
                ENV_AUDIENCE,
                DEFAULT_AUDIENCE,
                "a non-empty audience claim",
                |raw| (!raw.is_empty()).then(|| raw.to_owned()),
            )?,
            pod_name: parse(lookup, ENV_POD_NAME, "", "any string", |raw| {
                Some(raw.to_owned())
            })?,
            outbox_poll: parse(
                lookup,
                ENV_OUTBOX_POLL_MS,
                &default_poll,
                "a whole number of milliseconds between 50 and 10000",
                |raw| {
                    raw.parse::<u64>()
                        .ok()
                        .filter(|ms| OUTBOX_POLL_RANGE.contains(ms))
                        .map(Duration::from_millis)
                },
            )?,
            presence_interval: parse(
                lookup,
                ENV_PRESENCE_INTERVAL_SECS,
                &default_presence,
                "a whole number of seconds between 1 and 5 (revocation must reach a \
                 machine within 5 s)",
                |raw| {
                    raw.parse::<u64>()
                        .ok()
                        .filter(|secs| PRESENCE_INTERVAL_RANGE.contains(secs))
                        .map(Duration::from_secs)
                },
            )?,
        })
    }
}

/// Reads a variable that has **no default**. Absent or blank is a hard error
/// naming the variable and why it exists, so the pod log says what to set.
fn require<L>(lookup: &L, var: &'static str, purpose: &'static str) -> Result<String, ConfigError>
where
    L: Fn(&str) -> Result<String, VarError>,
{
    match lookup(var) {
        Ok(value) if value.trim().is_empty() => Err(ConfigError::Missing { var, purpose }),
        Ok(value) => Ok(value.trim().to_owned()),
        Err(VarError::NotPresent) => Err(ConfigError::Missing { var, purpose }),
        Err(VarError::NotUnicode(_)) => Err(ConfigError::NotUnicode { var }),
    }
}

/// Reads one variable, then parses it. `None` from `parse` is a hard error that
/// carries the value, so the log line says what was wrong rather than only that
/// something was.
fn parse<T, L, P>(
    lookup: &L,
    var: &'static str,
    default: &str,
    expected: &'static str,
    parse: P,
) -> Result<T, ConfigError>
where
    L: Fn(&str) -> Result<String, VarError>,
    P: FnOnce(&str) -> Option<T>,
{
    let raw = match lookup(var) {
        Ok(value) if value.trim().is_empty() => {
            return Err(ConfigError::Empty {
                var,
                default: default.to_owned(),
            });
        }
        Ok(value) => value.trim().to_owned(),
        Err(VarError::NotPresent) => default.to_owned(),
        Err(VarError::NotUnicode(_)) => return Err(ConfigError::NotUnicode { var }),
    };

    parse(&raw).ok_or(ConfigError::Invalid {
        var,
        value: raw,
        expected,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The two variables that have no default. Layered UNDER every test table
    /// so a test about the bind address does not have to restate the channel's
    /// credentials — and so removing one of them from `require` would make
    /// `a_missing_required_variable_stops_startup` red rather than nothing.
    const REQUIRED: [(&str, &str); 2] = [
        (ENV_INTERNAL_TOKEN, "tok_test"),
        (
            ENV_SIGNING_PUBKEY,
            "MCowBQYDK2VwAyEAq0123456789abcdefghijklmnopq",
        ),
    ];

    /// A lookup over a fixed table: anything not listed is "not present".
    fn lookup_of(pairs: &[(&str, &str)]) -> impl Fn(&str) -> Result<String, VarError> + use<> {
        let owned: Vec<(String, String)> = REQUIRED
            .iter()
            .chain(pairs.iter())
            .map(|(key, value)| ((*key).to_owned(), (*value).to_owned()))
            .collect();
        move |name| {
            owned
                .iter()
                .rev() // a test's own pair wins over the REQUIRED default
                .find(|(key, _)| key == name)
                .map(|(_, value)| value.clone())
                .ok_or(VarError::NotPresent)
        }
    }

    /// Same table, but with one variable removed entirely.
    fn lookup_without(var: &'static str) -> impl Fn(&str) -> Result<String, VarError> + use<> {
        let owned: Vec<(String, String)> = REQUIRED
            .iter()
            .filter(|(key, _)| *key != var)
            .map(|(key, value)| ((*key).to_owned(), (*value).to_owned()))
            .collect();
        move |name| {
            owned
                .iter()
                .find(|(key, _)| key == name)
                .map(|(_, value)| value.clone())
                .ok_or(VarError::NotPresent)
        }
    }

    #[test]
    fn an_empty_environment_yields_the_documented_defaults() {
        let config = Config::from_lookup(lookup_of(&[])).expect("defaults must be valid");

        assert_eq!(config.bind_addr, DEFAULT_BIND_ADDR.parse().unwrap());
        assert_eq!(
            config.shutdown_grace,
            Duration::from_secs(DEFAULT_SHUTDOWN_GRACE_SECS)
        );
        assert_eq!(config.log_level, LevelFilter::INFO);
        assert_eq!(config.channel.core_api_url, DEFAULT_CORE_API_URL);
        assert_eq!(config.channel.audience, DEFAULT_AUDIENCE);
        assert_eq!(config.channel.credential_issuer, DEFAULT_CREDENTIAL_ISSUER);
        assert_eq!(
            config.channel.credential_audience,
            DEFAULT_CREDENTIAL_AUDIENCE
        );
        assert_eq!(
            config.channel.outbox_poll,
            Duration::from_millis(DEFAULT_OUTBOX_POLL_MS)
        );
        assert_eq!(
            config.channel.presence_interval,
            Duration::from_secs(DEFAULT_PRESENCE_INTERVAL_SECS)
        );
    }

    /// The core API is reached on the **Service** port
    /// (`infra/helm/agentos-api/values.yaml` → `service.port: 8000`), not on the
    /// container port. RED if the default ever drifts back to 8080: every
    /// internal call would time out in-cluster while every unit test still
    /// passed.
    #[test]
    fn the_default_core_api_url_is_the_services_port() {
        let config = Config::from_lookup(lookup_of(&[])).expect("defaults must be valid");
        assert_eq!(config.channel.core_api_url, "http://agentos-api:8000");
    }

    /// The point of `require`: a gateway with no way to verify a credential must
    /// not start and look healthy.
    #[test]
    fn a_missing_required_variable_stops_startup() {
        for (var, purpose) in [
            (ENV_INTERNAL_TOKEN, "the shared secret"),
            (ENV_SIGNING_PUBKEY, "the Edge signing public key"),
        ] {
            let error = Config::from_lookup(lookup_without(var))
                .expect_err("a missing credential variable must stop startup");
            match error {
                ConfigError::Missing { var: named, .. } => assert_eq!(named, var),
                other => panic!("expected Missing for {var}, got {other:?}"),
            }
            let message = Config::from_lookup(lookup_without(var))
                .expect_err("still an error")
                .to_string();
            assert!(message.contains(var), "{message}");
            let _ = purpose;
        }
    }

    /// Keycloak verification is for surfaces that authenticate a *person*; the
    /// device channel does not, so its absence must not stop the process.
    #[test]
    fn the_keycloak_variables_are_optional() {
        let config = Config::from_lookup(lookup_of(&[]))
            .expect("a gateway with no person-authenticating surface must start");
        assert_eq!(config.channel.jwks_url, "");
        assert_eq!(config.channel.issuer, "");
    }

    /// Revocation reaches a machine through the presence reply, so a value that
    /// would break the 5 s promise is refused rather than accepted quietly.
    #[test]
    fn a_presence_interval_that_would_break_the_five_second_promise_is_refused() {
        for value in ["0", "6", "30", "never"] {
            let error = Config::from_lookup(lookup_of(&[(ENV_PRESENCE_INTERVAL_SECS, value)]))
                .expect_err("a presence period outside 1..=5 must stop startup");
            assert!(
                matches!(
                    error,
                    ConfigError::Invalid {
                        var: ENV_PRESENCE_INTERVAL_SECS,
                        ..
                    }
                ),
                "{error:?}"
            );
        }
        let config = Config::from_lookup(lookup_of(&[(ENV_PRESENCE_INTERVAL_SECS, "5")]))
            .expect("5 s is the documented ceiling and must be accepted");
        assert_eq!(config.channel.presence_interval, Duration::from_secs(5));
    }

    #[test]
    fn a_core_api_url_without_a_scheme_is_refused() {
        let error = Config::from_lookup(lookup_of(&[(ENV_CORE_API_URL, "agentos-api:8080")]))
            .expect_err("a URL with no scheme cannot be dialled");
        assert!(
            matches!(
                error,
                ConfigError::Invalid {
                    var: ENV_CORE_API_URL,
                    ..
                }
            ),
            "{error:?}"
        );
    }

    #[test]
    fn a_trailing_slash_on_the_core_api_url_is_normalised_away() {
        let config =
            Config::from_lookup(lookup_of(&[(ENV_CORE_API_URL, "http://agentos-api:8080/")]))
                .expect("a trailing slash is a typo, not a different endpoint");
        assert_eq!(config.channel.core_api_url, "http://agentos-api:8080");
    }

    #[test]
    fn every_variable_is_read_and_surrounding_whitespace_is_ignored() {
        let config = Config::from_lookup(lookup_of(&[
            (ENV_BIND_ADDR, " 127.0.0.1:9100 "),
            (ENV_SHUTDOWN_GRACE_SECS, "7"),
            (ENV_LOG_LEVEL, "debug"),
        ]))
        .expect("explicit values must parse");

        assert_eq!(config.bind_addr, "127.0.0.1:9100".parse().unwrap());
        assert_eq!(config.shutdown_grace, Duration::from_secs(7));
        assert_eq!(config.log_level, LevelFilter::DEBUG);
    }

    /// The point of the module: a wrong value stops the process instead of
    /// being quietly replaced by a default.
    #[test]
    fn a_malformed_value_is_an_error_naming_the_variable() {
        let error = Config::from_lookup(lookup_of(&[(ENV_BIND_ADDR, "8080")]))
            .expect_err("a port without a host must not be accepted");

        assert_eq!(
            error,
            ConfigError::Invalid {
                var: ENV_BIND_ADDR,
                value: "8080".to_owned(),
                expected: "a host:port pair such as `0.0.0.0:8080`",
            }
        );
        let message = error.to_string();
        assert!(message.contains(ENV_BIND_ADDR), "{message}");
        assert!(message.contains("8080"), "{message}");
    }

    #[test]
    fn a_present_but_empty_value_is_an_error_not_a_default() {
        let error = Config::from_lookup(lookup_of(&[(ENV_LOG_LEVEL, "   ")]))
            .expect_err("an empty value is a mis-deploy, not a choice");

        assert_eq!(
            error,
            ConfigError::Empty {
                var: ENV_LOG_LEVEL,
                default: DEFAULT_LOG_LEVEL.to_owned(),
            }
        );
    }

    #[test]
    fn a_drain_window_outside_the_accepted_range_is_rejected() {
        for value in ["0", "301", "-5", "soon"] {
            let error = Config::from_lookup(lookup_of(&[(ENV_SHUTDOWN_GRACE_SECS, value)]))
                .expect_err("a drain window outside 1..=300 must stop startup");

            assert_eq!(
                error,
                ConfigError::Invalid {
                    var: ENV_SHUTDOWN_GRACE_SECS,
                    value: value.to_owned(),
                    expected: "a whole number of seconds between 1 and 300",
                }
            );
        }
    }

    #[test]
    fn a_non_utf8_value_is_reported_against_its_variable() {
        let error = Config::from_lookup(|name| {
            if name == ENV_BIND_ADDR {
                Err(VarError::NotUnicode("".into()))
            } else {
                Err(VarError::NotPresent)
            }
        })
        .expect_err("a non-UTF-8 value cannot be parsed");

        assert_eq!(error, ConfigError::NotUnicode { var: ENV_BIND_ADDR });
    }
}
