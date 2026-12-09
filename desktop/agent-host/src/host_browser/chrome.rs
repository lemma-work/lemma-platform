//! Starting and stopping the agent's Chrome on this Mac.
//!
//! **Outside the exec-server's Seatbelt.** Chrome confines its own renderers
//! with the same kernel sandbox, and macOS does not let a process that is
//! already inside a `sandbox-exec` profile apply another one, so Chrome would
//! have to run with `--no-sandbox` there -- every web page's renderer then as
//! unconfined as the profile around it. A browser that keeps its own sandbox
//! against the pages it visits is the better trade; the commands that drive it
//! (`agent-browser`, inside the exec-server) stay confined and reach it over
//! loopback CDP through the gate (`gate.rs`), which filters what they send
//! (`cdp_filter.rs`). Chrome's own debugging port is a fixed one the
//! exec-server's profile denies connections to, so the gate is the only way
//! in (`mod.rs`).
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
use std::path::Path;
use std::time::Duration;

use anyhow::{Context as _, bail};

/// What the browser's window is, in CSS pixels: the size the live view shows
/// and the size the VM's display has, so a page lays out the same either way.
pub const WINDOW_SIZE: (u32, u32) = (1440, 960);

/// The file the host writes the port it starts Chrome debugging on into,
/// inside the profile, for the next host process to find a Chrome left
/// running. Chrome's own `DevToolsActivePort` is written only for
/// `--remote-debugging-port=0`.
pub const PORT_FILE: &str = "LemmaDebuggingPort";

/// Chrome's own record of its port, left by an Agent Host that started it on
/// `--remote-debugging-port=0` -- before the port was fixed.
pub const ACTIVE_PORT_FILE: &str = "DevToolsActivePort";

const START_TIMEOUT: Duration = Duration::from_secs(30);
/// How long Chrome gets to write its profile out when asked to stop. Inside
/// the five seconds locald gives the whole host to exit
/// (`agent_host::process::terminate_process_tree`), with room for the rest of
/// the host's shutdown: Chrome is in a process group of its own, so locald's
/// kill of the host's group would not reach a Chrome still stopping.
pub(crate) const STOP_GRACE: Duration = Duration::from_secs(3);

/// Chrome's command line for `profile`.
///
/// - `--remote-debugging-port=<port>`: the one the host reserved for this
///   process's Chrome and told every exec-server's Seatbelt profile to deny
///   (`BROWSER_CHROME_PORT`), so a confined command cannot reach Chrome
///   except through the gate. On 127.0.0.1 only.
/// - `--user-agent`: headless Chrome names itself `HeadlessChrome`, which many
///   sign-in pages refuse outright. This is the same Chrome; it says so.
/// - `--use-mock-keychain`: Chrome would otherwise ask the login keychain for
///   a "Safe Storage" key, which puts a system dialog in front of the person
///   the first time and on every new version. Cookies are then encrypted
///   with a fixed key, as the VM's Linux Chrome's are; the profile is in a
///   folder no confined command can read.
#[must_use]
pub fn arguments(profile: &Path, major: &str, port: u16) -> Vec<OsString> {
    let mut user_data_dir = OsString::from("--user-data-dir=");
    user_data_dir.push(profile.as_os_str());
    let (width, height) = WINDOW_SIZE;
    vec![
        "--headless".into(),
        format!("--remote-debugging-port={port}").into(),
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

/// The port in a `PORT_FILE` or `DevToolsActivePort` file: its first line.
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

/// Starts Chrome on `profile`, debugging on `port`, or adopts the one already
/// running on it there.
///
/// Adopting matters after the host itself crashed or was killed: the old
/// Chrome holds the profile's lock, and a new one started on the same profile
/// hands its command line to the old one and exits. One left on another port
/// -- every host process reserves its own -- is closed first, gracefully, so
/// its sign-ins are on disk: the port the sandbox denies has to be the one
/// Chrome is on.
///
/// # Errors
/// When `port` is taken by anything else: Chrome would start without its
/// debugging endpoint, or a squatter would stand in for it. Never moved to
/// another port, which the sandbox would not deny.
///
/// `abandon` set while it waits for Chrome to answer -- the host shutting
/// down -- stops and reaps the starting Chrome rather than waiting out
/// `START_TIMEOUT` with it running in a process group of its own.
pub async fn start(
    executable: &Path,
    profile: &Path,
    major: &str,
    port: u16,
    abandon: &std::sync::atomic::AtomicBool,
) -> anyhow::Result<Running> {
    create_private_dir(profile)
        .with_context(|| format!("could not create {}", profile.display()))?;
    let port_file = profile.join(PORT_FILE);
    let left = read_port(&port_file).or_else(|| read_port(&profile.join(ACTIVE_PORT_FILE)));
    if let Some(left) = left
        && answers(left).await
    {
        if left == port {
            tracing::info!(
                port,
                "adopted the agent's browser left running on its profile"
            );
            return Ok(Running { port, child: None });
        }
        tracing::info!(
            left,
            port,
            "closing the agent's browser left running on another port"
        );
        close_over_cdp(left).await?;
    }
    let _ = std::fs::remove_file(profile.join(ACTIVE_PORT_FILE));
    if let Err(error) = std::net::TcpListener::bind((std::net::Ipv4Addr::LOCALHOST, port)) {
        bail!(
            "the agent's browser cannot take its debugging port {port}, which something else holds ({error}); restarting Lemma picks another"
        );
    }
    std::fs::write(&port_file, format!("{port}\n"))
        .with_context(|| format!("could not write {}", port_file.display()))?;
    let mut command = tokio::process::Command::new(executable);
    command
        .args(arguments(profile, major, port))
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
            if answers(port).await {
                return Ok(Running { port, child: None });
            }
            bail!("the agent's browser exited as it started ({status})");
        }
        // Nothing else can be answering: the port was free a moment ago, and
        // no confined command may bind it. A probe that stalls does not hold
        // the host's shutdown: `abandon` cuts it short.
        let answered = tokio::select! {
            answered = answers(port) => answered,
            () = set(abandon) => false,
        };
        if answered {
            return Ok(Running {
                port,
                child: Some(child),
            });
        }
        if abandon.load(std::sync::atomic::Ordering::SeqCst) {
            // Killed, not asked: a Chrome that has not answered yet has no
            // sign-ins to flush, and one ignoring `SIGTERM` must not outlive
            // the host -- locald's kill does not reach its process group.
            kill_now(&mut child).await;
            bail!("the agent's browser was stopping before it finished starting");
        }
        if tokio::time::Instant::now() >= deadline {
            let _ = child.kill().await;
            bail!(
                "the agent's browser did not start debugging on port {port} within {}s",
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

fn read_port(file: &Path) -> Option<u16> {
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
/// Once `flag` is set.
async fn set(flag: &std::sync::atomic::AtomicBool) {
    while !flag.load(std::sync::atomic::Ordering::SeqCst) {
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
}

/// `SIGKILL` to the child's whole process group -- Chrome's helpers are in
/// it -- and reaped.
async fn kill_now(child: &mut tokio::process::Child) {
    #[cfg(unix)]
    if let Some(group) = child
        .id()
        .and_then(|pid| i32::try_from(pid).ok())
        .and_then(rustix::process::Pid::from_raw)
    {
        let _ = rustix::process::kill_process_group(group, rustix::process::Signal::KILL);
    }
    let _ = child.kill().await;
}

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
