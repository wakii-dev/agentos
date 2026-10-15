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

/// All interfaces: the process runs in a pod and is reached through the ingress.
pub const DEFAULT_BIND_ADDR: &str = "0.0.0.0:8080";
/// Comfortably inside a default 30 s `terminationGracePeriodSeconds`.
pub const DEFAULT_SHUTDOWN_GRACE_SECS: u64 = 25;
pub const DEFAULT_LOG_LEVEL: &str = "info";

/// Accepted drain window. `0` is not graceful and a huge value outlives any
/// pod grace period while looking like a hang, so both ends are refused.
const SHUTDOWN_GRACE_RANGE: std::ops::RangeInclusive<u64> = 1..=300;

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
}

/// Everything this service needs to start, already parsed and validated.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Config {
    pub bind_addr: SocketAddr,
    pub shutdown_grace: Duration,
    pub log_level: LevelFilter,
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
        })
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

    /// A lookup over a fixed table: anything not listed is "not present".
    fn lookup_of(pairs: &[(&str, &str)]) -> impl Fn(&str) -> Result<String, VarError> + use<> {
        let owned: Vec<(String, String)> = pairs
            .iter()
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
