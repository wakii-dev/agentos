//! Process entrypoint: read configuration, start logging, serve, report.
//!
//! The runtime is built by hand rather than with `#[tokio::main]` so that a
//! configuration error is reported — and the process exits non-zero — before a
//! runtime and a logging subscriber are spun up. A pod that cannot be
//! configured should die immediately with one readable line, not start,
//! half-serve and look healthy.

use std::process::ExitCode;

use edge_gateway::config::Config;
use edge_gateway::server;
use tracing::level_filters::LevelFilter;
use tracing::{error, info};

fn main() -> ExitCode {
    let config = match Config::from_env() {
        Ok(config) => config,
        Err(error) => {
            // No subscriber yet: write the reason where a container runtime
            // will keep it.
            eprintln!("{}: {error}", edge_gateway::SERVICE_NAME);
            return ExitCode::FAILURE;
        }
    };

    init_logging(config.log_level);

    let runtime = match tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()
    {
        Ok(runtime) => runtime,
        Err(error) => {
            error!(%error, "could not start the async runtime");
            return ExitCode::FAILURE;
        }
    };

    match runtime.block_on(server::run(&config)) {
        Ok(()) => {
            info!("edge-gateway exited cleanly");
            ExitCode::SUCCESS
        }
        Err(error) => {
            error!(%error, "edge-gateway exited with an error");
            ExitCode::FAILURE
        }
    }
}

/// One subscriber, level taken from `AGENTOS_EDGE_LOG_LEVEL` via [`Config`] —
/// this service does not read `RUST_LOG`, so there is only one place a level
/// comes from.
fn init_logging(level: LevelFilter) {
    tracing_subscriber::fmt()
        .with_max_level(level)
        .with_target(false)
        .init();
}
