//! Starting and stopping the agent's Chrome on this Mac.
//!
//! **Outside the exec-server's Seatbelt.** Chrome confines its own renderers
//! with the same kernel sandbox, and macOS does not let a process that is
//! already inside a `sandbox-exec` profile apply another one, so Chrome would
//! have to run with `--no-sandbox` there -- every web page's renderer then as
//! unconfined as the profile around it. A browser that keeps its own sandbox
//! against the pages it visits is the better trade; the commands that drive it
//! (`agent-browser`, inside the exec-server) stay confined and reach it over
//! loopback CDP through the gate (`gate.rs`).
//!
//! **Headless.** There is no display to put a window on that is not the
//! person's own desktop. What they see of it is the CDP screencast the
//! backend relays into the app's live view.
//!
//! **Its own profile.** `<data>/browser/profile`, never the person's Chrome:
//! a sign-in made for the agent stays the agent's, and the person's own
//! sessions are never handed to it. The data folder is one the exec-server's
//! profile denies reads of (`~/Library/Application Support/Lemma`), so a
//! command can drive the browser but cannot copy its cookie store.

use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::time::Duration;

use anyhow::{Context as _, bail};

/// What the browser's window is, in CSS pixels: the size the live view shows
/// and the size the VM's display has, so a page lays out the same either way.
pub const WINDOW_SIZE: (u32, u32) = (1440, 960);

/// The file Chrome writes its debugging port into, inside the profile.
pub const ACTIVE_PORT_FILE: &str = "DevToolsActivePort";

const START_TIMEOUT: Duration = Duration::from_secs(30);
const STOP_GRACE: Duration = Duration::from_secs(10);

/// Chrome's command line for `profile`.
///
/// - `--remote-debugging-port=0`: Chrome picks a free port and writes it to
///   `DevToolsActivePort`; nothing else could take a fixed one first. It
///   listens on 127.0.0.1 only.
/// - `--user-agent`: headless Chrome names itself `HeadlessChrome`, which many
///   sign-in pages refuse outright. This is the same Chrome; it says so.
/// - `--use-mock-keychain`: Chrome would otherwise ask the login keychain for
///   a "Safe Storage" key, which puts a system dialog in front of the person
///   the first time and on every new version. Cookies are then encrypted
///   with a fixed key, as the VM's Linux Chrome's are; the profile is in a
///   folder no confined command can read.
#[must_use]
pub fn arguments(profile: &Path, major: &str) -> Vec<OsString> {
    let mut user_data_dir = OsString::from("--user-data-dir=");
    user_data_dir.push(profile.as_os_str());
    let (width, height) = WINDOW_SIZE;
    vec![
        "--headless".into(),
        "--remote-debugging-port=0".into(),
        "--remote-debugging-address=127.0.0.1".into(),
        user_data_dir,
        "--no-first-run".into(),
        "--no-default-browser-check".into(),
        "--use-mock-keychain".into(),
        "--password-store=basic".into(),
        "--disable-blink-features=AutomationControlled".into(),
        "--hide-crash-restore-bubble".into(),
        "--disable-features=Translate,MediaRouter,OptimizationHints".into(),
        "--force-device-scale-factor=1".into(),
        format!("--window-size={width},{height}").into(),
        format!(
            "--user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
        )
        .into(),
        "about:blank".into(),
    ]
}

/// The port in a `DevToolsActivePort` file: its first line.
#[must_use]
pub fn parse_active_port(contents: &str) -> Option<u16> {
    contents
        .lines()
        .next()
        .and_then(|line| line.trim().parse::<u16>().ok())
        .filter(|port| *port != 0)
}

/// A running Chrome on `port`: one this host started (`child`), or one a
/// previous run of the host left behind and this one adopted.
pub struct Running {
    pub port: u16,
    child: Option<tokio::process::Child>,
}

impl Running {
    /// Whether the browser is still there: a child that has not exited, or
    /// an adopted one whose port still answers.
    pub async fn is_alive(&mut self) -> bool {
        if let Some(child) = &mut self.child
            && !matches!(child.try_wait(), Ok(None))
        {
            return false;
        }
        answers(self.port).await
    }

    /// Stops it gracefully, so the cookie store is flushed: `SIGTERM` to a
    /// child (Chrome's own orderly shutdown), `Browser.close` over CDP to an
    /// adopted one; then, after a grace, `SIGKILL` to a child that is still up.
    pub async fn stop(mut self) {
        match self.child.take() {
            Some(mut child) => {
                #[cfg(unix)]
                if let Some(pid) = child
                    .id()
                    .and_then(|pid| i32::try_from(pid).ok())
                    .and_then(rustix::process::Pid::from_raw)
                {
                    let _ = rustix::process::kill_process(pid, rustix::process::Signal::TERM);
                }
                if tokio::time::timeout(STOP_GRACE, child.wait())
                    .await
                    .is_err()
                {
                    tracing::warn!("the agent's browser did not stop in time; killing it");
                    let _ = child.kill().await;
                }
            }
            None => {
                if let Err(error) = close_over_cdp(self.port).await {
                    tracing::warn!(%error, "could not close the adopted browser");
                }
            }
        }
    }
}

/// Starts Chrome on `profile`, or adopts the one already running on it.
///
/// Adopting matters after the host itself crashed or was killed: the old
/// Chrome holds the profile's lock, and a new one started on the same profile
/// hands its command line to the old one and exits.
pub async fn start(executable: &Path, profile: &Path, major: &str) -> anyhow::Result<Running> {
    create_private_dir(profile)
        .with_context(|| format!("could not create {}", profile.display()))?;
    let port_file = profile.join(ACTIVE_PORT_FILE);
    if let Some(port) = read_port(&port_file)
        && answers(port).await
    {
        tracing::info!(
            port,
            "adopted the agent's browser left running on its profile"
        );
        return Ok(Running { port, child: None });
    }
    let _ = std::fs::remove_file(&port_file);
    let mut command = tokio::process::Command::new(executable);
    command
        .args(arguments(profile, major))
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::piped());
    // Its own process group: a terminal's ^C to the host is not Chrome's.
    #[cfg(unix)]
    command.process_group(0);
    let mut child = command
        .spawn()
        .with_context(|| format!("could not start {}", executable.display()))?;
    if let Some(stderr) = child.stderr.take() {
        tokio::spawn(async move {
            use tokio::io::AsyncBufReadExt as _;
            let mut lines = tokio::io::BufReader::new(stderr).lines();
            while let Ok(Some(line)) = lines.next_line().await {
                tracing::debug!(target: "lemma_agent_host::browser", "{line}");
            }
        });
    }
    let deadline = tokio::time::Instant::now() + START_TIMEOUT;
    loop {
        if let Ok(Some(status)) = child.try_wait() {
            // Handed off to a Chrome that holds the profile but did not
            // answer a moment ago (still starting): one more look.
            if let Some(port) = read_port(&port_file)
                && answers(port).await
            {
                return Ok(Running { port, child: None });
            }
            bail!("the agent's browser exited as it started ({status})");
        }
        if let Some(port) = read_port(&port_file)
            && answers(port).await
        {
            return Ok(Running {
                port,
                child: Some(child),
            });
        }
        if tokio::time::Instant::now() >= deadline {
            let _ = child.kill().await;
            bail!(
                "the agent's browser did not start within {}s",
                START_TIMEOUT.as_secs()
            );
        }
        tokio::time::sleep(Duration::from_millis(100)).await;
    }
}

fn create_private_dir(path: &Path) -> std::io::Result<()> {
    let mut builder = std::fs::DirBuilder::new();
    builder.recursive(true);
    #[cfg(unix)]
    std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
    builder.create(path)
}

fn read_port(file: &PathBuf) -> Option<u16> {
    std::fs::read_to_string(file)
        .ok()
        .as_deref()
        .and_then(parse_active_port)
}

fn http_client() -> reqwest::Client {
    reqwest::Client::builder()
        .no_proxy()
        .timeout(Duration::from_secs(2))
        .build()
        .unwrap_or_default()
}

/// The browser-level debugger URL, if Chrome answers on `port`.
async fn browser_socket(port: u16) -> Option<String> {
    let response = http_client()
        .get(format!("http://127.0.0.1:{port}/json/version"))
        .send()
        .await
        .ok()?;
    if !response.status().is_success() {
        return None;
    }
    let version: serde_json::Value = response.json().await.ok()?;
    version
        .get("webSocketDebuggerUrl")
        .and_then(serde_json::Value::as_str)
        .map(str::to_owned)
}

/// Whether Chrome's debugging endpoint answers on `port`.
pub async fn answers(port: u16) -> bool {
    browser_socket(port).await.is_some()
}

async fn close_over_cdp(port: u16) -> anyhow::Result<()> {
    use futures_util::SinkExt as _;
    let url = browser_socket(port)
        .await
        .context("the browser does not answer")?;
    let (mut socket, _) = tokio_tungstenite::connect_async(url.as_str()).await?;
    socket
        .send(tokio_tungstenite::tungstenite::Message::text(
            r#"{"id":1,"method":"Browser.close"}"#,
        ))
        .await?;
    let deadline = tokio::time::Instant::now() + STOP_GRACE;
    while tokio::time::Instant::now() < deadline && answers(port).await {
        tokio::time::sleep(Duration::from_millis(200)).await;
    }
    Ok(())
}
