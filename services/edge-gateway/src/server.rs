//! Binding, serving and stopping.
//!
//! Shutdown has two halves, and both matter for a service that will hold
//! long-lived device connections (T-7):
//!
//! 1. **Graceful** — on SIGTERM (what Kubernetes sends) or Ctrl-C (what a
//!    developer sends) the listener stops accepting and in-flight requests are
//!    allowed to finish, so a rolling update does not turn into 502s.
//! 2. **Bounded** — the drain is capped by `AGENTOS_EDGE_SHUTDOWN_GRACE_SECS`.
//!    Without a cap, one connection that never completes keeps the process
//!    alive until SIGKILL, which looks like a hang and loses the clean-exit
//!    log line. Past the cap the remaining connections are dropped and the
//!    reason is logged.

use std::future::{self, Future, IntoFuture};
use std::io;
use std::net::SocketAddr;
use std::time::Duration;

use axum::Router;
use thiserror::Error;
use tokio::net::TcpListener;
use tokio::sync::oneshot;
use tracing::{error, info, warn};

use crate::app::{self, AppState};
use crate::config::Config;

/// Why the server could not run. Every variant is fatal and names the cause,
/// so a crash-looping pod says why in its last log line.
#[derive(Debug, Error)]
pub enum ServerError {
    /// The metric registry or the device channel could not be built. Both are
    /// required: a gateway without the channel is not this service.
    #[error("could not build the application: {0}")]
    Startup(#[from] crate::app::StartupError),
    #[error("could not bind {addr}: {source}")]
    Bind {
        addr: SocketAddr,
        #[source]
        source: io::Error,
    },
    #[error("the HTTP server stopped with an error: {0}")]
    Serve(#[source] io::Error),
}

/// Builds the application, binds the configured address and serves until a
/// shutdown signal arrives.
pub async fn run(config: &Config) -> Result<(), ServerError> {
    // The full surface: `Config::from_env` has already proven the channel
    // credentials are present, so this cannot silently start without them.
    let state = AppState::with_channel(&config.channel)?;
    let listener = TcpListener::bind(config.bind_addr)
        .await
        .map_err(|source| ServerError::Bind {
            addr: config.bind_addr,
            source,
        })?;
    let bound = listener.local_addr().map_err(|source| ServerError::Bind {
        addr: config.bind_addr,
        source,
    })?;

    info!(
        addr = %bound,
        version = crate::VERSION,
        drain_secs = config.shutdown_grace.as_secs(),
        "edge-gateway is listening",
    );

    serve(
        listener,
        app::router(state),
        config.shutdown_grace,
        shutdown_signal(),
    )
    .await
}

/// Serves `router` on `listener` until `shutdown` resolves, then drains for at
/// most `grace`.
///
/// The shutdown future is a parameter rather than a signal read inside, which
/// is what makes the lifecycle testable without sending a real signal to the
/// test process.
pub async fn serve<F>(
    listener: TcpListener,
    router: Router,
    grace: Duration,
    shutdown: F,
) -> Result<(), ServerError>
where
    F: Future<Output = ()> + Send + 'static,
{
    // The drain clock starts when the signal fires, not when the server starts.
    let (drain_started, drain_begun) = oneshot::channel::<()>();

    let signal = async move {
        shutdown.await;
        info!("shutdown signal received; draining in-flight requests");
        let _ = drain_started.send(());
    };

    let deadline = async move {
        if drain_begun.await.is_err() {
            // The signal future was dropped without firing: never time out.
            future::pending::<()>().await;
        }
        tokio::time::sleep(grace).await;
    };

    let server = axum::serve(listener, router)
        .with_graceful_shutdown(signal)
        .into_future();

    tokio::select! {
        result = server => {
            match result {
                Ok(()) => {
                    info!("drain complete; edge-gateway stopped");
                    Ok(())
                }
                Err(source) => Err(ServerError::Serve(source)),
            }
        }
        () = deadline => {
            warn!(
                drain_secs = grace.as_secs(),
                "drain window elapsed; dropping remaining connections",
            );
            Ok(())
        }
    }
}

/// Resolves on the first SIGTERM or Ctrl-C.
///
/// If a handler cannot be installed the failure is logged and that branch is
/// parked forever instead of panicking — losing one of two shutdown triggers
/// must not take the process down while it is serving.
pub async fn shutdown_signal() {
    let interrupt = async {
        if let Err(error) = tokio::signal::ctrl_c().await {
            error!(%error, "cannot listen for Ctrl-C");
            future::pending::<()>().await;
        }
    };

    #[cfg(unix)]
    let terminate = async {
        use tokio::signal::unix::{SignalKind, signal};

        match signal(SignalKind::terminate()) {
            Ok(mut sigterm) => {
                sigterm.recv().await;
            }
            Err(error) => {
                error!(%error, "cannot listen for SIGTERM");
                future::pending::<()>().await;
            }
        }
    };

    #[cfg(not(unix))]
    let terminate = future::pending::<()>();

    tokio::select! {
        () = interrupt => {}
        () = terminate => {}
    }
}
