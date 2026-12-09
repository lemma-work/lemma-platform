//! The agent's browser on this Mac: Chrome for Testing, headless, on its own
//! Lemma profile, reached over loopback CDP.
//!
//! Three parts:
//!
//! - **`install`** downloads the pinned Chrome, and the pinned `agent-browser`
//!   the agent's commands drive it with, once, on first use.
//! - **`chrome`** starts it outside the exec-server's Seatbelt (Chrome keeps
//!   its own sandbox, which cannot nest inside `sandbox-exec`), on
//!   `<data>/browser/profile`, and stops it gracefully so sign-ins persist.
//! - **The gate** (here and `gate`) is a loopback port that stands in front
//!   of Chrome's own debugging port. Everything that drives or watches the
//!   browser -- `agent-browser` inside the exec-server, the backend's live
//!   view and sign-in checks -- connects to the gate, so:
//!   - the address never changes for the life of this host process, and can
//!     be put in an exec-server's environment and told to Lemma once;
//!   - Chrome is started by the first connection, not kept running for
//!     nobody (it costs a few hundred megabytes);
//!   - Chrome is stopped after `IDLE_STOP` with no connection at all, which
//!     is also what keeps it up while somebody is only watching.
//!
//! **The gate is the only way in, and it reads CDP.** Chrome is outside the
//! Seatbelt, so what a confined command can make it do to the Mac's files it
//! does unconfined: open `file://` pages, save downloads anywhere, hand local
//! files to a page. The gate judges every message a client sends Chrome
//! (`cdp_filter`) and answers the ones that would reach local files with a
//! CDP error, never forwarding them; it serves only the `/json` endpoints a
//! driver uses. And it cannot be stepped around: Chrome debugs on a port
//! reserved once per host process (`Ports::chrome`), which every
//! exec-server's profile denies connections to (`Wiring::chrome_port`,
//! `BROWSER_CHROME_PORT`). Chrome's own checks on the `Host` header still
//! apply, and the debugger URLs Chrome hands out name the gate's port,
//! because Chrome builds them from the request's `Host`.

pub mod cdp_filter;
pub mod chrome;
pub mod gate;
pub mod install;

#[cfg(all(test, unix))]
mod gate_tests;
#[cfg(all(test, unix))]
mod tests;

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex as StdMutex, OnceLock};
use std::time::{Duration, Instant};

use anyhow::Context as _;
use serde::{Deserialize, Serialize};

/// How long Chrome may sit with no connection before it is stopped.
/// Comfortably longer than `agent-browser`'s own idle timeout, whose daemon
/// holds a connection for as long as it lives.
pub const IDLE_STOP: Duration = Duration::from_secs(10 * 60);

/// How long `agent-browser`'s daemon may sit without a command before it
/// exits and lets go of the browser. Matches the VM image's.
pub const AGENT_BROWSER_IDLE_TIMEOUT_MS: u32 = 300_000;

/// The name each exec-server's `agent-browser` session goes by. Every
/// workspace has its own socket folder, so this one name is per workspace.
pub const AGENT_BROWSER_SESSION: &str = "lemma";

const REAP_EVERY: Duration = Duration::from_secs(30);

/// How long a gate on ports other than the recorded ones waits before it
/// serves. A function runtime the backend started before refuses only the
/// ports it was launched with; the backend notices a new record within a
/// second (`PORTS_POLL_SECONDS` in `providers/host_function.py`) and stops
/// such a runtime within its stop and kill graces (5 s and 2 s there). Nothing
/// on the new ports -- the gate, then Chrome, which starts only through it --
/// answers before that is done.
pub const PORTS_HANDOVER: Duration = Duration::from_secs(10);

/// What Lemma is told about this host's browser, beside host execution.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct BrowserStatus {
    /// The gate's loopback port: the CDP address of the agent's browser on
    /// this Mac, for the backend on the same Mac to watch and steer it.
    pub cdp_port: u16,
    /// The pinned Chrome version, and whether it is downloaded yet.
    pub version: String,
    pub installed: bool,
    /// The profile folder. Lemma, on the same Mac, keeps the list of sites
    /// somebody said they signed in to beside it, so the list lives and dies
    /// with the profile it describes.
    pub profile: String,
}

/// How an exec-server's commands reach the browser.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Wiring {
    /// The gate's port, which commands drive the browser through.
    pub cdp_port: u16,
    /// Chrome's own debugging port, which the profile denies commands
    /// (`BROWSER_CHROME_PORT`): the gate's filter cannot be stepped around.
    pub chrome_port: u16,
    /// Where `agent-browser` keeps its daemon's Unix socket for this
    /// workspace: the one folder the Seatbelt profile lets a command connect
    /// a Unix socket in (`BROWSER_SOCKETS`).
    pub sockets: PathBuf,
    /// The folder holding the downloaded `agent-browser`, which goes on
    /// `PATH` after Lemma's CLI and is readable, not writable, by commands
    /// (`BROWSER_COMMANDS`). It may not exist yet: the download fills it.
    pub commands: Option<PathBuf>,
}

impl Wiring {
    /// The environment that points `agent-browser` at the browser.
    #[must_use]
    pub fn environment(&self) -> Vec<(&'static str, std::ffi::OsString)> {
        vec![
            ("AGENT_BROWSER_CDP", self.cdp_port.to_string().into()),
            ("AGENT_BROWSER_SOCKET_DIR", self.sockets.clone().into()),
            ("AGENT_BROWSER_SESSION", AGENT_BROWSER_SESSION.into()),
            (
                "AGENT_BROWSER_IDLE_TIMEOUT_MS",
                AGENT_BROWSER_IDLE_TIMEOUT_MS.to_string().into(),
            ),
            // It otherwise asks Google whether the Chrome it drives is current.
            ("AGENT_BROWSER_NO_VERSION_CHECK", "1".into()),
            // Says, to a command or a skill that asks, the browser is this Mac's.
            ("LEMMA_BROWSER", "host".into()),
        ]
    }
}

/// The folder `agent-browser`'s socket for `workspace` goes in, under the
/// owner's temporary folder.
///
/// Short on purpose: a Unix socket's path is limited to 104 bytes on macOS,
/// and `~/Library/Caches/lemma-host-exec/tmp/<workspace id>/` alone is most
/// of that. `/private/var/folders/xx/<30 chars>/T/lemma-ab/<12 hex>/lemma.sock`
/// is about 90.
#[must_use]
pub fn socket_folder(user_tmp: &Path, workspace: &str) -> PathBuf {
    use sha2::Digest as _;
    let digest = hex::encode(sha2::Sha256::digest(workspace.as_bytes()));
    user_tmp.join("lemma-ab").join(&digest[..12])
}

/// One per Agent Host data folder, shared by every pairing's relay.
pub struct HostBrowser {
    installer: install::Installer,
    /// `agent-browser`, for the agent's commands. None in tests that only
    /// exercise the browser itself.
    commands: Option<install::Installer>,
    profile: PathBuf,
    /// A browser executable to use instead of the downloaded one: tests, and
    /// a developer pointing at a Chrome they already have.
    executable_override: Option<PathBuf>,
    running: tokio::sync::Mutex<Option<chrome::Running>>,
    connections: AtomicUsize,
    last_used: StdMutex<Instant>,
    ports: OnceLock<Ports>,
    /// Held while `serve_gate` reserves, records and publishes `ports`.
    serving: StdMutex<()>,
    /// Set once by `shut_down`: no start after it (`ensure_running`).
    shutting_down: AtomicBool,
    /// `PORTS_HANDOVER`, but for tests.
    pub(crate) handover: Duration,
    idle_stop: Duration,
}

/// The two loopback ports of one host process's browser, chosen once when
/// the gate starts and kept for the life of the process.
///
/// Recorded in `<data>/browser/ports.json` (`PORTS_FILE`) for the backend on
/// this Mac, which keeps both out of reach of what it runs here too -- a
/// pod's functions, a preview -- and reused by the next host process when
/// they are still free, so what the backend read stays true across restarts.
#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
struct Ports {
    /// Where clients connect.
    gate: u16,
    /// Where Chrome debugs, every time it starts. Reserved by binding it and
    /// letting it go; Chrome refusing to start on it later (`chrome::start`)
    /// is an error, never a move to another port the sandbox would not deny.
    chrome: u16,
}

/// Beside the profile: the gate's and Chrome's ports, as `{"gate", "chrome"}`.
pub const PORTS_FILE: &str = "ports.json";

/// Names a browser executable to use instead of downloading one.
pub const EXECUTABLE_OVERRIDE: &str = "LEMMA_AGENT_HOST_BROWSER_EXECUTABLE";

impl HostBrowser {
    #[must_use]
    pub fn new(data_root: &Path) -> Self {
        let browser = data_root.join("browser");
        let mut host = Self::with(
            install::Installer::new(browser.join("chrome-for-testing"), install::Pin::chrome()),
            browser.join("profile"),
            std::env::var_os(EXECUTABLE_OVERRIDE).map(PathBuf::from),
            IDLE_STOP,
        );
        host.commands = Some(install::Installer::new(
            browser.join("agent-browser"),
            install::Pin::agent_browser(),
        ));
        host
    }

    #[must_use]
    pub fn with(
        installer: install::Installer,
        profile: PathBuf,
        executable_override: Option<PathBuf>,
        idle_stop: Duration,
    ) -> Self {
        Self {
            installer,
            commands: None,
            profile,
            executable_override,
            running: tokio::sync::Mutex::new(None),
            connections: AtomicUsize::new(0),
            last_used: StdMutex::new(Instant::now()),
            ports: OnceLock::new(),
            serving: StdMutex::new(()),
            shutting_down: AtomicBool::new(false),
            idle_stop,
            handover: PORTS_HANDOVER,
        }
    }

    /// The one browser for `data_root`, with its gate listening. `None` where
    /// there is no browser to offer (not macOS, or no runtime to serve the
    /// gate from).
    #[must_use]
    pub fn shared(data_root: &Path) -> Option<Arc<Self>> {
        if !cfg!(target_os = "macos") {
            return None;
        }
        let mut shared = registry()
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        if let Some(browser) = shared.get(data_root) {
            return Some(Arc::clone(browser));
        }
        let browser = Arc::new(Self::new(data_root));
        if let Err(error) = browser.serve_gate() {
            tracing::warn!(%error, "the agent's browser is unavailable on this computer");
            return None;
        }
        shared.insert(data_root.to_path_buf(), Arc::clone(&browser));
        Some(browser)
    }

    /// Stops the browser of `data_root`, if this process started one: the
    /// host is shutting down, and a Chrome left running would outlive Lemma.
    /// Gracefully, so the sign-ins in its profile are on disk.
    pub async fn stop_shared(data_root: &Path) {
        let browser = registry()
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .get(data_root)
            .cloned();
        if let Some(browser) = browser {
            browser.shut_down().await;
        }
    }

    /// Stops the browser for good: the host is exiting. Unlike `stop`, no
    /// later connection starts it again -- one arriving while the workers
    /// wind down would otherwise start a Chrome nothing is left to stop.
    pub async fn shut_down(&self) {
        // Set before `stop` takes the lock: a start already holding it gives
        // up on the Chrome it is waiting for, stopping and reaping it, so
        // the lock comes free well inside locald's grace; one after it sees
        // the flag.
        self.shutting_down.store(true, Ordering::SeqCst);
        self.stop().await;
    }

    /// The gate's port, once it listens.
    #[must_use]
    pub fn gate_port(&self) -> Option<u16> {
        self.ports.get().map(|ports| ports.gate)
    }

    /// Chrome's own debugging port, once the gate listens.
    #[must_use]
    pub fn chrome_port(&self) -> Option<u16> {
        self.ports.get().map(|ports| ports.chrome)
    }

    #[must_use]
    pub fn profile(&self) -> &Path {
        &self.profile
    }

    #[must_use]
    pub fn status(&self) -> Option<BrowserStatus> {
        Some(BrowserStatus {
            cdp_port: self.gate_port()?,
            version: self.installer.pin().version.clone(),
            installed: self.executable_override.is_some() || self.installer.is_installed(),
            profile: self.profile.to_string_lossy().into_owned(),
        })
    }

    /// How a workspace's commands reach the browser.
    #[must_use]
    pub fn wiring(&self, sockets: PathBuf) -> Option<Wiring> {
        Some(Wiring {
            cdp_port: self.gate_port()?,
            chrome_port: self.chrome_port()?,
            sockets,
            commands: self
                .commands
                .as_ref()
                .map(install::Installer::installed_dir),
        })
    }

    /// Starts the downloads in the background if any is needed, so the
    /// browser and `agent-browser` are usually there before the first page
    /// asks for them. A failure is logged and retried on the next ask.
    pub fn prefetch(self: &Arc<Self>) {
        let chrome = self.executable_override.is_none() && !self.installer.is_installed();
        let commands = self
            .commands
            .as_ref()
            .is_some_and(|commands| !commands.is_installed());
        if !chrome && !commands {
            return;
        }
        let Ok(runtime) = tokio::runtime::Handle::try_current() else {
            return;
        };
        let browser = Arc::clone(self);
        runtime.spawn(async move {
            if let Some(commands) = &browser.commands {
                let _ = commands.ensure().await;
            }
            if chrome {
                let _ = browser.installer.ensure().await;
            }
        });
    }

    /// Waits up to `wait` for `agent-browser` to be installed, downloading it
    /// if it is not: a workspace's commands run it straight from `PATH`, so a
    /// workspace opened before it is there would answer the agent's first
    /// browser command with "command not found". Immediate when installed.
    ///
    /// # Errors
    /// The download failed, or it is still going after `wait`; it carries on
    /// in the background either way, and the next workspace waits again.
    pub async fn prepare_commands(self: &Arc<Self>, wait: Duration) -> anyhow::Result<()> {
        let Some(commands) = &self.commands else {
            return Ok(());
        };
        if commands.is_installed() {
            return Ok(());
        }
        self.prefetch();
        match tokio::time::timeout(wait, commands.ensure()).await {
            Ok(installed) => installed.map(|_| ()),
            Err(_) => anyhow::bail!(
                "agent-browser is still downloading after {}s",
                wait.as_secs()
            ),
        }
    }

    /// Binds the gate on loopback and serves it, and reserves Chrome's own
    /// debugging port beside it. Idempotent.
    ///
    /// # Errors
    /// When no loopback port can be bound, or there is no Tokio runtime.
    pub fn serve_gate(self: &Arc<Self>) -> std::io::Result<u16> {
        if let Some(port) = self.gate_port() {
            return Ok(port);
        }
        // One caller at a time from here, so exactly one pair is reserved,
        // recorded and published: a caller that lost a race must not write
        // its own pair over the one that serves.
        let _serving = self
            .serving
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        if let Some(port) = self.gate_port() {
            return Ok(port);
        }
        let runtime = tokio::runtime::Handle::try_current()
            .map_err(|error| std::io::Error::other(error.to_string()))?;
        let (listener, chrome, moved) = self.reserve_ports()?;
        listener.set_nonblocking(true)?;
        let port = listener.local_addr()?.port();
        let _entered = runtime.enter();
        let listener = tokio::net::TcpListener::from_std(listener)?;
        // On disk before it is published: the backend refuses what it runs
        // here Chrome's port from this record, so a gate whose ports it does
        // not know must not serve. A failure drops the listener and its port.
        self.record_ports(Ports { gate: port, chrome })?;
        if self.ports.set(Ports { gate: port, chrome }).is_err() {
            // Unreachable while `serving` is held; the published gate serves.
            return Ok(self.gate_port().unwrap_or(port));
        }
        let gate = Arc::clone(self);
        let handover = if moved { self.handover } else { Duration::ZERO };
        runtime.spawn(async move {
            // Connections made meanwhile wait in the backlog; one a stale
            // runtime made is closed by the time it is accepted.
            tokio::time::sleep(handover).await;
            gate.accept(listener).await;
        });
        let reaper = Arc::downgrade(self);
        runtime.spawn(async move {
            loop {
                tokio::time::sleep(REAP_EVERY).await;
                let Some(browser) = reaper.upgrade() else {
                    return;
                };
                browser.stop_if_idle().await;
            }
        });
        tracing::info!(
            port,
            chrome,
            "the agent's browser gate is listening on loopback"
        );
        Ok(port)
    }

    /// The gate's listener and Chrome's port: the ones the last host process
    /// recorded, when both are free, so the backend's record stays true;
    /// otherwise two new ones.
    /// The gate's listener and Chrome's port: the recorded pair while both are
    /// free, else a new one -- and whether it is new, which the backend's
    /// runtimes do not refuse yet.
    fn reserve_ports(&self) -> std::io::Result<(std::net::TcpListener, u16, bool)> {
        let listen = |port| std::net::TcpListener::bind((std::net::Ipv4Addr::LOCALHOST, port));
        let previous = std::fs::read(self.ports_file())
            .ok()
            .and_then(|bytes| serde_json::from_slice::<Ports>(&bytes).ok())
            .filter(|ports| ports.gate != 0 && ports.chrome != 0 && ports.gate != ports.chrome);
        if let Some(ports) = previous
            && let Ok(listener) = listen(ports.gate)
            && listen(ports.chrome).is_ok()
        {
            return Ok((listener, ports.chrome, false));
        }
        let listener = listen(0)?;
        let chrome = listen(0)?.local_addr()?.port();
        Ok((listener, chrome, true))
    }

    fn ports_file(&self) -> PathBuf {
        self.profile.with_file_name(PORTS_FILE)
    }

    fn record_ports(&self, ports: Ports) -> std::io::Result<()> {
        let file = self.ports_file();
        let bytes = serde_json::to_vec(&ports).map_err(std::io::Error::other)?;
        if let Some(folder) = file.parent() {
            std::fs::create_dir_all(folder)?;
        }
        let partial = file.with_extension("json.partial");
        std::fs::write(&partial, bytes)?;
        std::fs::rename(&partial, &file).map_err(|error| {
            let _ = std::fs::remove_file(&partial);
            std::io::Error::new(
                error.kind(),
                format!("could not record the browser's ports for the backend: {error}"),
            )
        })
    }

    async fn accept(self: Arc<Self>, listener: tokio::net::TcpListener) {
        loop {
            let (client, _) = match listener.accept().await {
                Ok(accepted) => accepted,
                Err(error) => {
                    tracing::warn!(%error, "the browser gate could not accept a connection");
                    tokio::time::sleep(Duration::from_millis(200)).await;
                    continue;
                }
            };
            let browser = Arc::clone(&self);
            tokio::spawn(async move { browser.splice(client).await });
        }
    }

    async fn splice(self: Arc<Self>, mut client: tokio::net::TcpStream) {
        // No Nagle delay: CDP is small messages, each waited on.
        let _ = client.set_nodelay(true);
        let _held = Held::new(&self);
        let port = match self.ensure_running().await {
            Ok(port) => port,
            Err(error) => {
                tracing::warn!(
                    error = format!("{error:#}"),
                    "the agent's browser could not start"
                );
                let _ = gate::unavailable(&mut client, &format!("{error:#}")).await;
                return;
            }
        };
        match tokio::net::TcpStream::connect((std::net::Ipv4Addr::LOCALHOST, port)).await {
            Ok(upstream) => {
                let _ = upstream.set_nodelay(true);
                if let Err(error) = gate::relay(client, upstream).await {
                    tracing::debug!(%error, "a browser gate connection ended in error");
                }
            }
            Err(error) => {
                tracing::warn!(%error, port, "the agent's browser did not take a connection");
                // Whatever is on that port is not serving; the next
                // connection starts afresh.
                *self.running.lock().await = None;
            }
        }
    }

    /// The running browser's own debugging port, starting it if it is not.
    ///
    /// # Errors
    /// When Chrome cannot be downloaded or started.
    pub async fn ensure_running(&self) -> anyhow::Result<u16> {
        let mut running = self.running.lock().await;
        anyhow::ensure!(
            !self.shutting_down.load(Ordering::SeqCst),
            "the agent's browser is shutting down with Agent Host"
        );
        if let Some(current) = running.as_mut() {
            if current.is_alive().await {
                return Ok(current.port);
            }
            tracing::info!("the agent's browser went away; starting it again");
            *running = None;
        }
        let executable = match &self.executable_override {
            Some(path) => path.clone(),
            None => self.installer.ensure().await?,
        };
        let wanted = self
            .chrome_port()
            .context("the browser gate is not serving")?;
        let started = chrome::start(
            &executable,
            &self.profile,
            self.installer.pin().major(),
            wanted,
            &self.shutting_down,
        )
        .await?;
        let port = started.port;
        *running = Some(started);
        tracing::info!(port, "the agent's browser is running");
        Ok(port)
    }

    /// Stops the browser now, flushing its profile. The next connection
    /// starts it again.
    pub async fn stop(&self) {
        let taken = self.running.lock().await.take();
        if let Some(running) = taken {
            running.stop().await;
            tracing::info!("stopped the agent's browser");
        }
    }

    async fn stop_if_idle(&self) {
        if self.connections.load(Ordering::SeqCst) > 0 {
            return;
        }
        let idle = self
            .last_used
            .lock()
            .map(|last| last.elapsed())
            .unwrap_or_default();
        if idle >= self.idle_stop && self.running.lock().await.is_some() {
            self.stop().await;
        }
    }

    #[cfg(all(test, unix))]
    pub(crate) fn connections(&self) -> usize {
        self.connections.load(Ordering::SeqCst)
    }

    #[cfg(all(test, unix))]
    pub(crate) async fn reap(&self) {
        self.stop_if_idle().await;
    }

    #[cfg(all(test, unix))]
    pub(crate) async fn is_running(&self) -> bool {
        self.running.lock().await.is_some()
    }
}

fn registry() -> &'static StdMutex<HashMap<PathBuf, Arc<HostBrowser>>> {
    static SHARED: OnceLock<StdMutex<HashMap<PathBuf, Arc<HostBrowser>>>> = OnceLock::new();
    SHARED.get_or_init(StdMutex::default)
}

/// One connection through the gate, counted for as long as it lasts.
struct Held<'a> {
    browser: &'a HostBrowser,
}

impl<'a> Held<'a> {
    fn new(browser: &'a HostBrowser) -> Self {
        browser.connections.fetch_add(1, Ordering::SeqCst);
        Self { browser }
    }
}

impl Drop for Held<'_> {
    fn drop(&mut self) {
        if let Ok(mut last) = self.browser.last_used.lock() {
            *last = Instant::now();
        }
        self.browser.connections.fetch_sub(1, Ordering::SeqCst);
    }
}
