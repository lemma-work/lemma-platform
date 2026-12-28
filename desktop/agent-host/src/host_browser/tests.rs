//! The agent's browser without a real Chrome: a stand-in that speaks just
//! enough of Chrome's start-up contract (`--remote-debugging-port`,
//! `/json/version`) for the gate and the launcher, and a local server standing in for Google's
//! download bucket.

use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Duration;

use super::chrome::{self, arguments, parse_active_port};
use super::install::{Archive, Installer, Pin};
use super::{HostBrowser, socket_folder};

#[test]
fn the_compiled_pins_are_whole_pins() {
    let chrome = Pin::chrome();
    assert_eq!(chrome.platform, "mac-arm64");
    assert_eq!(chrome.archive, Archive::Zip);
    assert_eq!(chrome.major(), chrome.version.split('.').next().unwrap());
    let commands = Pin::agent_browser();
    assert_eq!(commands.archive, Archive::Executable);
    assert_eq!(commands.executable, "agent-browser");
    for pin in [chrome, commands] {
        assert_eq!(pin.sha256.len(), 64);
        assert!(pin.url.starts_with("https://"), "{}", pin.url);
        assert!(pin.url.contains(&pin.version), "the URL names the version");
    }
}

#[test]
fn the_agent_browser_pin_is_the_version_the_vm_image_installs() {
    let manifest: serde_json::Value = serde_json::from_str(include_str!(
        "../../../../lemma-backend/sandbox-images/templates/workspace-node/package.json"
    ))
    .unwrap();
    assert_eq!(
        manifest["dependencies"]["agent-browser"].as_str().unwrap(),
        Pin::agent_browser().version,
        "the Mac and the VM drive their browsers with one agent-browser"
    );
}

#[test]
fn chrome_is_headless_on_its_own_profile_and_says_it_is_chrome() {
    let arguments: Vec<String> = arguments(Path::new("/data/browser/profile"), "158", 9333)
        .into_iter()
        .map(|argument| argument.into_string().unwrap())
        .collect();
    assert!(arguments.contains(&"--headless".to_owned()));
    assert!(arguments.contains(&"--remote-debugging-port=9333".to_owned()));
    assert!(arguments.contains(&"--remote-debugging-address=127.0.0.1".to_owned()));
    assert!(arguments.contains(&"--user-data-dir=/data/browser/profile".to_owned()));
    assert!(arguments.contains(&"--use-mock-keychain".to_owned()));
    let agent = arguments
        .iter()
        .find(|argument| argument.starts_with("--user-agent="))
        .unwrap();
    assert!(agent.contains("Chrome/158.0.0.0"), "{agent}");
    assert!(!agent.contains("Headless"), "{agent}");
    assert!(!arguments.iter().any(|argument| argument == "--no-sandbox"));
}

/// locald kills the host's process group five seconds after asking it to
/// stop, and Chrome is not in that group: its own grace has to end first.
#[test]
fn chrome_stops_within_the_grace_locald_gives_the_host() {
    assert!(chrome::STOP_GRACE < Duration::from_secs(5));
}

#[test]
fn the_active_port_is_the_first_line() {
    assert_eq!(
        parse_active_port("53122\n/devtools/browser/abc\n"),
        Some(53122)
    );
    assert_eq!(parse_active_port("0\n"), None);
    assert_eq!(parse_active_port("garbage"), None);
    assert_eq!(parse_active_port(""), None);
}

#[test]
fn a_socket_folder_leaves_room_for_the_socket_name() {
    // The longest per-user temporary folder macOS makes.
    let user_tmp = Path::new("/private/var/folders/zz/zyxvpxvq6csfxvn_n0000000000000/T");
    let folder = socket_folder(user_tmp, &"w".repeat(64));
    let socket = folder.join(format!("{}.sock", super::AGENT_BROWSER_SESSION));
    assert!(
        socket.as_os_str().len() < 104,
        "{} is {} bytes",
        socket.display(),
        socket.as_os_str().len()
    );
    assert_eq!(folder, socket_folder(user_tmp, &"w".repeat(64)));
    assert_ne!(folder, socket_folder(user_tmp, "another"));
}

#[test]
fn the_wiring_points_agent_browser_at_the_gate() {
    let wiring = super::Wiring {
        cdp_port: 4242,
        chrome_port: 4243,
        sockets: PathBuf::from("/t/lemma-ab/abc"),
        commands: None,
    };
    let environment: std::collections::HashMap<_, _> = wiring.environment().into_iter().collect();
    assert_eq!(environment["AGENT_BROWSER_CDP"], "4242");
    assert_eq!(environment["AGENT_BROWSER_SOCKET_DIR"], "/t/lemma-ab/abc");
    assert_eq!(environment["AGENT_BROWSER_SESSION"], "lemma");
    assert_eq!(environment["LEMMA_BROWSER"], "host");
}

/// A stand-in Chrome: serves `/json/*` on `--remote-debugging-port`, counts
/// its starts in `starts`, logs each request in `requests`, and on `SIGTERM`
/// says so in `stops` and exits. Python, because it is on every Mac that
/// builds this crate and a shell has no HTTP server.
fn fake_chrome(folder: &Path) -> Option<PathBuf> {
    let python = ["/usr/bin/python3", "/opt/homebrew/bin/python3"]
        .into_iter()
        .map(PathBuf::from)
        .find(|path| path.is_file())?;
    let script = folder.join("fake-chrome");
    let starts = folder.join("starts");
    let requests = folder.join("requests");
    let stops = folder.join("stops");
    std::fs::write(
        &script,
        format!(
            r#"#!{python}
import http.server, json, os, signal, sys
port = int(next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--remote-debugging-port=")))
with open("{starts}", "a") as f: f.write("start\n")
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        with open("{requests}", "a") as f: f.write(self.command + " " + self.path + "\n")
        host = self.headers.get("Host")
        body = json.dumps({{"Browser": "Fake/1", "webSocketDebuggerUrl": "ws://%s/devtools/browser/x" % host, "path": self.path}}).encode()
        self.send_response(200); self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
    do_PUT = do_GET
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer.allow_reuse_address = True
server = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
signal.signal(signal.SIGTERM, lambda *a: (open("{stops}", "a").write("stop\n"), os._exit(0)))
server.serve_forever()
"#,
            python = python.display(),
            starts = starts.display(),
            requests = requests.display(),
            stops = stops.display(),
        ),
    )
    .unwrap();
    std::fs::set_permissions(
        &script,
        <std::fs::Permissions as std::os::unix::fs::PermissionsExt>::from_mode(0o755),
    )
    .unwrap();
    Some(script)
}

fn starts(folder: &Path) -> usize {
    std::fs::read_to_string(folder.join("starts")).map_or(0, |text| text.lines().count())
}

fn requests(folder: &Path) -> Vec<String> {
    std::fs::read_to_string(folder.join("requests"))
        .map(|text| text.lines().map(str::to_owned).collect())
        .unwrap_or_default()
}

fn bind_any() -> std::net::TcpListener {
    std::net::TcpListener::bind("127.0.0.1:0").unwrap()
}

fn free_port() -> u16 {
    bind_any().local_addr().unwrap().port()
}

fn browser_with(folder: &Path, executable: PathBuf, idle: Duration) -> Arc<HostBrowser> {
    let mut browser = HostBrowser::with(
        Installer::new(folder.join("chrome"), Pin::chrome()),
        folder.join("profile"),
        Some(executable),
        idle,
    );
    // Fresh ports in every test; the handover has its own test.
    browser.handover = Duration::ZERO;
    Arc::new(browser)
}

async fn get_version(port: u16) -> serde_json::Value {
    reqwest::Client::builder()
        .no_proxy()
        .build()
        .unwrap()
        .get(format!("http://127.0.0.1:{port}/json/version"))
        .send()
        .await
        .unwrap()
        .json()
        .await
        .unwrap()
}

/// The backend keeps the browser's ports out of what it runs on this Mac,
/// from the record beside the profile; a later host process takes the same
/// ports while they are free, so that record stays true.
#[tokio::test]
async fn the_ports_are_recorded_for_the_backend_and_kept_across_restarts() {
    let folder = tempfile::tempdir().unwrap();
    let executable = folder.path().join("no-chrome");
    let first = browser_with(folder.path(), executable.clone(), Duration::from_secs(600));
    let gate = first.serve_gate().unwrap();
    let chrome = first.chrome_port().unwrap();
    let recorded: serde_json::Value =
        serde_json::from_slice(&std::fs::read(folder.path().join(super::PORTS_FILE)).unwrap())
            .unwrap();
    assert_eq!(
        recorded,
        serde_json::json!({ "gate": gate, "chrome": chrome })
    );

    // A restart, with the old gate gone: the recorded ports are taken again.
    // Both are picked while held, so they differ, and let go only just
    // before the restart; another process can still take one in that gap,
    // which is the fallback below working, so it is tried again.
    let mut reused = None;
    for _ in 0..5 {
        let held = [bind_any(), bind_any()];
        let [gate, chrome] = held
            .each_ref()
            .map(|listener| listener.local_addr().unwrap().port());
        std::fs::write(
            folder.path().join(super::PORTS_FILE),
            serde_json::json!({ "gate": gate, "chrome": chrome }).to_string(),
        )
        .unwrap();
        drop(held);
        let second = browser_with(folder.path(), executable.clone(), Duration::from_secs(600));
        if second.serve_gate().unwrap() == gate && second.chrome_port() == Some(chrome) {
            reused = Some((second, gate));
            break;
        }
    }
    let (_second, gate) = reused.expect("the recorded ports are taken again while free");

    // Taken by something else: new ports, recorded in their place.
    let third = browser_with(folder.path(), executable, Duration::from_secs(600));
    let moved = third.serve_gate().unwrap();
    assert_ne!(moved, gate);
    let recorded: serde_json::Value =
        serde_json::from_slice(&std::fs::read(folder.path().join(super::PORTS_FILE)).unwrap())
            .unwrap();
    assert_eq!(recorded["gate"], moved);
}

/// The backend learns which port to refuse from the record, so a gate whose
/// ports could not be recorded does not serve at all, and lets its port go.
#[tokio::test]
async fn a_gate_whose_ports_cannot_be_recorded_does_not_serve() {
    let folder = tempfile::tempdir().unwrap();
    // A non-empty folder where the record goes: nothing can be renamed over it.
    std::fs::create_dir_all(folder.path().join(super::PORTS_FILE).join("taken")).unwrap();
    let browser = browser_with(
        folder.path(),
        folder.path().join("no-chrome"),
        Duration::from_secs(600),
    );
    assert!(browser.serve_gate().is_err());
    assert_eq!(browser.gate_port(), None);
    assert_eq!(browser.chrome_port(), None);
    assert!(browser.status().is_none());
    assert!(!folder.path().join("ports.json.partial").exists());

    // Once the record can be written, the same browser serves.
    std::fs::remove_dir_all(folder.path().join(super::PORTS_FILE)).unwrap();
    let gate = browser.serve_gate().unwrap();
    let recorded: serde_json::Value =
        serde_json::from_slice(&std::fs::read(folder.path().join(super::PORTS_FILE)).unwrap())
            .unwrap();
    assert_eq!(recorded["gate"], gate);
}

/// Shutting the host down stops the browser for good: a connection that
/// arrives while the workers wind down does not start a Chrome nothing is
/// left to stop. An idle stop, by contrast, stays restartable (see
/// `an_idle_browser_is_stopped_and_a_watched_one_is_not`).
#[tokio::test]
async fn a_browser_shut_down_with_the_host_is_not_started_again() {
    let folder = tempfile::tempdir().unwrap();
    let Some(fake) = fake_chrome(folder.path()) else {
        return;
    };
    let browser = browser_with(folder.path(), fake, Duration::from_secs(600));
    browser.serve_gate().unwrap();
    browser.ensure_running().await.unwrap();
    assert_eq!(starts(folder.path()), 1);

    browser.shut_down().await;
    assert!(!browser.is_running().await);
    let refused = browser.ensure_running().await.unwrap_err();
    assert!(refused.to_string().contains("shutting down"), "{refused:#}");
    assert!(!browser.is_running().await);
    assert_eq!(starts(folder.path()), 1, "no Chrome after shutdown");
}

#[tokio::test]
async fn the_first_connection_starts_the_browser_and_later_ones_share_it() {
    let folder = tempfile::tempdir().unwrap();
    let Some(fake) = fake_chrome(folder.path()) else {
        return;
    };
    let browser = browser_with(folder.path(), fake, Duration::from_secs(600));
    let gate = browser.serve_gate().unwrap();
    assert_eq!(
        browser.serve_gate().unwrap(),
        gate,
        "serving twice is one gate"
    );
    assert!(
        !browser.is_running().await,
        "nothing starts until it is asked for"
    );

    let version = get_version(gate).await;
    assert_eq!(version["Browser"], "Fake/1");
    // Chrome names the address it was reached at, which is the gate's.
    assert_eq!(
        version["webSocketDebuggerUrl"],
        format!("ws://127.0.0.1:{gate}/devtools/browser/x")
    );
    let _ = get_version(gate).await;
    assert_eq!(starts(folder.path()), 1);
    assert_eq!(browser.status().unwrap().cdp_port, gate);
    // Chrome debugs on the port reserved beside the gate, which is what the
    // sandbox is told to deny.
    let wiring = browser.wiring(folder.path().join("sockets")).unwrap();
    assert_eq!(Some(wiring.chrome_port), browser.chrome_port());
    assert_ne!(wiring.chrome_port, gate);
    assert_eq!(browser.ensure_running().await.unwrap(), wiring.chrome_port);
    browser.stop().await;
}

#[tokio::test]
async fn the_gate_will_not_open_a_local_file_in_a_new_tab() {
    let folder = tempfile::tempdir().unwrap();
    let Some(fake) = fake_chrome(folder.path()) else {
        return;
    };
    let browser = browser_with(folder.path(), fake, Duration::from_secs(600));
    let gate = browser.serve_gate().unwrap();
    let client = reqwest::Client::builder().no_proxy().build().unwrap();
    for query in ["file:///etc/passwd", "file%3A%2F%2F%2Fetc%2Fpasswd"] {
        let response = client
            .put(format!("http://127.0.0.1:{gate}/json/new?{query}"))
            .send()
            .await
            .unwrap();
        assert_eq!(response.status(), 403, "{query}");
        assert!(
            response
                .text()
                .await
                .unwrap()
                .starts_with("Refused by Lemma")
        );
    }
    let opened = client
        .put(format!(
            "http://127.0.0.1:{gate}/json/new?https://example.com/"
        ))
        .send()
        .await
        .unwrap();
    assert_eq!(opened.status(), 200);
    // Less the launcher's own `/json/version`, asking whether it is up.
    let reached: Vec<String> = requests(folder.path())
        .into_iter()
        .filter(|request| request != "GET /json/version")
        .collect();
    assert_eq!(
        reached,
        ["PUT /json/new?https://example.com/"],
        "a refused request never reaches Chrome"
    );
    browser.stop().await;
}

#[tokio::test]
async fn a_debugging_port_somebody_else_holds_fails_the_start() {
    let folder = tempfile::tempdir().unwrap();
    let Some(fake) = fake_chrome(folder.path()) else {
        return;
    };
    let squatter = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let port = squatter.local_addr().unwrap().port();
    let error = chrome::start(
        &fake,
        &folder.path().join("profile"),
        "1",
        port,
        &std::sync::atomic::AtomicBool::new(false),
    )
    .await
    .err()
    .expect("a taken port is refused");
    assert!(
        format!("{error:#}").contains(&format!("debugging port {port}")),
        "{error:#}"
    );
    assert_eq!(
        starts(folder.path()),
        0,
        "Chrome is not started on another port"
    );
}

#[tokio::test]
async fn an_idle_browser_is_stopped_and_a_watched_one_is_not() {
    let folder = tempfile::tempdir().unwrap();
    let Some(fake) = fake_chrome(folder.path()) else {
        return;
    };
    let browser = browser_with(folder.path(), fake, Duration::ZERO);
    let gate = browser.serve_gate().unwrap();

    // A held connection -- somebody watching -- keeps it up.
    let held = tokio::net::TcpStream::connect(("127.0.0.1", gate))
        .await
        .unwrap();
    let _ = get_version(gate).await;
    tokio::time::timeout(Duration::from_secs(5), async {
        while browser.connections() < 1 {
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .unwrap();
    browser.reap().await;
    assert!(browser.is_running().await, "watched, so not stopped");

    drop(held);
    tokio::time::timeout(Duration::from_secs(5), async {
        while browser.connections() > 0 {
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .unwrap();
    browser.reap().await;
    assert!(!browser.is_running().await, "idle, so stopped");
    assert!(
        folder.path().join("stops").exists(),
        "stopped with SIGTERM, which the browser shuts down on"
    );

    // And the next connection starts it again.
    let _ = get_version(gate).await;
    assert_eq!(starts(folder.path()), 2);
    browser.stop().await;
}

#[tokio::test]
async fn a_browser_left_running_on_the_profile_is_adopted() {
    let folder = tempfile::tempdir().unwrap();
    let Some(fake) = fake_chrome(folder.path()) else {
        return;
    };
    let profile = folder.path().join("profile");
    let port = free_port();
    let left = chrome::start(
        &fake,
        &profile,
        "1",
        port,
        &std::sync::atomic::AtomicBool::new(false),
    )
    .await
    .unwrap();
    assert_eq!(left.port, port);

    // As if the host that started it were gone: its handle is not consulted,
    // only the profile and the port it left behind.
    let adopted = chrome::start(
        &fake,
        &profile,
        "1",
        port,
        &std::sync::atomic::AtomicBool::new(false),
    )
    .await
    .unwrap();
    assert_eq!(adopted.port, port);
    assert_eq!(starts(folder.path()), 1, "no second browser on the profile");
    drop(adopted);
    // Stopped through the handle that owns the process, so the stand-in gets
    // its SIGTERM and no server outlives the test.
    left.stop().await;
}

#[tokio::test]
async fn a_browser_that_cannot_start_is_refused_with_a_reason() {
    let folder = tempfile::tempdir().unwrap();
    let browser = browser_with(
        folder.path(),
        folder.path().join("no-such-chrome"),
        Duration::from_secs(600),
    );
    let gate = browser.serve_gate().unwrap();
    let response = reqwest::Client::builder()
        .no_proxy()
        .build()
        .unwrap()
        .get(format!("http://127.0.0.1:{gate}/json/version"))
        .send()
        .await
        .unwrap();
    assert_eq!(response.status(), 503);
    assert!(response.text().await.unwrap().contains("could not start"));
}

/// A zip with `executable` inside, made by `ditto` as Google's are.
#[cfg(target_os = "macos")]
fn zip_with(folder: &Path, executable: &str) -> Vec<u8> {
    let tree = folder.join("zip-tree");
    let path = tree.join(executable);
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    std::fs::write(&path, "#!/bin/sh\n").unwrap();
    let zip = folder.join("chrome.zip");
    let status = std::process::Command::new("/usr/bin/ditto")
        .args(["-c", "-k"])
        .arg(&tree)
        .arg(&zip)
        .status()
        .unwrap();
    assert!(status.success());
    std::fs::read(zip).unwrap()
}

#[cfg(target_os = "macos")]
async fn serve(bytes: Vec<u8>) -> String {
    use axum::routing::get;
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let app = axum::Router::new().route("/chrome.zip", get(move || async move { bytes.clone() }));
    tokio::spawn(async move { axum::serve(listener, app).await.unwrap() });
    format!("http://{address}/chrome.zip")
}

#[cfg(target_os = "macos")]
fn pin_for(url: String, bytes: &[u8]) -> Pin {
    use sha2::Digest as _;
    Pin {
        name: "Chrome".into(),
        version: "1.2.3".into(),
        platform: "mac-arm64".into(),
        url,
        size: bytes.len() as u64,
        sha256: hex::encode(sha2::Sha256::digest(bytes)),
        archive: Archive::Zip,
        executable: "chrome-mac-arm64/Chrome.app/Contents/MacOS/Chrome".into(),
    }
}

#[cfg(target_os = "macos")]
#[tokio::test]
async fn a_pinned_executable_is_installed_as_itself_and_can_be_run() {
    use std::os::unix::fs::PermissionsExt as _;
    let folder = tempfile::tempdir().unwrap();
    let bytes = b"#!/bin/sh\necho agent-browser 0.0.0\n".to_vec();
    let url = serve(bytes.clone()).await;
    let mut pin = pin_for(url, &bytes);
    pin.archive = Archive::Executable;
    pin.executable = "agent-browser".into();
    let installer = Installer::new(folder.path().join("installs"), pin);

    let executable = installer.ensure().await.unwrap();
    assert_eq!(
        executable,
        folder.path().join("installs/1.2.3/agent-browser")
    );
    assert_eq!(std::fs::read(&executable).unwrap(), bytes);
    let mode = std::fs::metadata(&executable).unwrap().permissions().mode();
    assert_eq!(mode & 0o777, 0o755);
    let ran = std::process::Command::new(&executable).output().unwrap();
    assert_eq!(
        String::from_utf8_lossy(&ran.stdout).trim(),
        "agent-browser 0.0.0"
    );
}

#[cfg(target_os = "macos")]
#[tokio::test]
async fn the_pinned_browser_is_downloaded_checked_and_unpacked_once() {
    let folder = tempfile::tempdir().unwrap();
    let pin_executable = "chrome-mac-arm64/Chrome.app/Contents/MacOS/Chrome";
    let bytes = zip_with(folder.path(), pin_executable);
    let url = serve(bytes.clone()).await;
    let installs = folder.path().join("installs");
    std::fs::create_dir_all(installs.join("0.0.1")).unwrap();
    let installer = Installer::new(installs.clone(), pin_for(url, &bytes));

    let executable = installer.ensure().await.unwrap();
    assert_eq!(executable, installs.join("1.2.3").join(pin_executable));
    assert!(executable.is_file());
    assert!(
        !installs.join("0.0.1").exists(),
        "older versions are removed"
    );
    let leftovers: Vec<_> = std::fs::read_dir(&installs)
        .unwrap()
        .flatten()
        .map(|entry| entry.file_name())
        .collect();
    assert_eq!(leftovers, vec![std::ffi::OsString::from("1.2.3")]);
    assert_eq!(installer.ensure().await.unwrap(), executable);
}

#[cfg(target_os = "macos")]
#[tokio::test]
async fn an_archive_that_does_not_match_the_pin_is_refused_and_not_retried_at_once() {
    let folder = tempfile::tempdir().unwrap();
    let bytes = zip_with(
        folder.path(),
        "chrome-mac-arm64/Chrome.app/Contents/MacOS/Chrome",
    );
    let url = serve(bytes.clone()).await;
    let mut pin = pin_for(url, &bytes);
    pin.sha256 = "0".repeat(64);
    let installs = folder.path().join("installs");
    let installer = Installer::new(installs.clone(), pin);

    let error = installer.ensure().await.unwrap_err();
    assert!(format!("{error:#}").contains("SHA-256"), "{error:#}");
    assert!(!installer.is_installed());
    assert!(
        std::fs::read_dir(&installs).unwrap().next().is_none(),
        "nothing half-written is left"
    );
    let again = installer.ensure().await.unwrap_err();
    assert!(format!("{again:#}").contains("tried again"), "{again:#}");
}

#[cfg(target_os = "macos")]
fn browser_commanding(folder: &Path, installs: &str, pin: Pin) -> Arc<HostBrowser> {
    let mut browser = HostBrowser::with(
        Installer::new(folder.join("chrome"), Pin::chrome()),
        folder.join("profile"),
        Some(folder.join("chrome-stand-in")),
        Duration::from_secs(60),
    );
    browser.commands = Some(Installer::new(folder.join(installs), pin));
    browser.handover = Duration::ZERO;
    Arc::new(browser)
}

/// A workspace opened on a Mac without `agent-browser` waits for it, so the
/// agent's first browser command finds it; a download that fails says why.
#[cfg(target_os = "macos")]
#[tokio::test]
async fn opening_a_workspace_waits_for_agent_browser_and_says_why_it_cannot() {
    let folder = tempfile::tempdir().unwrap();
    let bytes = b"#!/bin/sh\necho agent-browser 0.0.0\n".to_vec();
    let url = serve(bytes.clone()).await;
    let mut pin = pin_for(url, &bytes);
    pin.archive = Archive::Executable;
    pin.executable = "agent-browser".into();

    let browser = browser_commanding(folder.path(), "good", pin.clone());
    browser
        .prepare_commands(Duration::from_secs(10))
        .await
        .unwrap();
    assert!(browser.commands.as_ref().unwrap().is_installed());

    pin.sha256 = "0".repeat(64);
    let broken = browser_commanding(folder.path(), "bad", pin);
    let error = broken
        .prepare_commands(Duration::from_secs(10))
        .await
        .unwrap_err();
    let reason = format!("{error:#}");
    assert!(
        reason.contains("SHA-256") || reason.contains("tried again"),
        "{reason}"
    );
    assert!(!broken.commands.as_ref().unwrap().is_installed());
}

#[cfg(unix)]
#[tokio::test]
async fn a_start_still_waiting_for_chrome_gives_up_when_the_host_shuts_down() {
    use std::os::unix::fs::PermissionsExt as _;
    use std::sync::atomic::{AtomicBool, Ordering};
    let Some(python) = ["/usr/bin/python3", "/opt/homebrew/bin/python3"]
        .into_iter()
        .map(PathBuf::from)
        .find(|path| path.is_file())
    else {
        return;
    };
    let folder = tempfile::tempdir().unwrap();
    // A Chrome that takes the connection and never answers it, and ignores
    // `SIGTERM`: the probe stalls, and only a kill stops it.
    let pid_file = folder.path().join("pid");
    let stalled = folder.path().join("stalled-chrome");
    std::fs::write(
        &stalled,
        format!(
            r#"#!{python}
import os, signal, socket, sys
signal.signal(signal.SIGTERM, signal.SIG_IGN)
port = int(next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--remote-debugging-port=")))
server = socket.socket()
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(("127.0.0.1", port))
server.listen(8)
open("{pid}", "w").write(str(os.getpid()))
held = []
while True:
    held.append(server.accept()[0])
"#,
            python = python.display(),
            pid = pid_file.display(),
        ),
    )
    .unwrap();
    std::fs::set_permissions(&stalled, std::fs::Permissions::from_mode(0o755)).unwrap();
    let abandon = Arc::new(AtomicBool::new(false));
    let flag = Arc::clone(&abandon);
    let watched = pid_file.clone();
    let flagged = Arc::new(std::sync::Mutex::new(None::<std::time::Instant>));
    let flagged_at = Arc::clone(&flagged);
    tokio::spawn(async move {
        // Once it is listening, so the probe is the thing waiting.
        while !watched.is_file() {
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
        tokio::time::sleep(Duration::from_millis(200)).await;
        *flagged_at.lock().unwrap() = Some(std::time::Instant::now());
        flag.store(true, Ordering::SeqCst);
    });
    let error = chrome::start(
        &stalled,
        &folder.path().join("profile"),
        "1",
        free_port(),
        &abandon,
    )
    .await
    .err()
    .expect("a start the host abandons fails");
    let flagged_after = flagged.lock().unwrap().expect("the flag was set").elapsed();
    assert!(
        format!("{error:#}").contains("stopping before it finished starting"),
        "{error:#}"
    );
    assert!(
        flagged_after < Duration::from_secs(1),
        "gave up {flagged_after:?} after the flag: a stalled probe or a SIGTERM grace held it"
    );
    let pid: i32 = std::fs::read_to_string(&pid_file)
        .unwrap()
        .trim()
        .parse()
        .unwrap();
    let gone = rustix::process::test_kill_process(rustix::process::Pid::from_raw(pid).unwrap());
    assert!(gone.is_err(), "the stalled Chrome was left running");
}

/// On ports the backend's runtimes do not refuse yet, the gate answers
/// nothing until the handover has passed: a connection made meanwhile waits.
#[tokio::test]
async fn a_gate_on_new_ports_answers_nothing_until_the_handover_has_passed() {
    use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};
    let folder = tempfile::tempdir().unwrap();
    let mut browser = HostBrowser::with(
        Installer::new(folder.path().join("chrome"), Pin::chrome()),
        folder.path().join("profile"),
        Some(folder.path().join("no-chrome")),
        Duration::from_secs(600),
    );
    browser.handover = Duration::from_millis(800);
    let browser = Arc::new(browser);
    let began = std::time::Instant::now();
    let gate = browser.serve_gate().unwrap();
    let mut stream = tokio::net::TcpStream::connect(("127.0.0.1", gate))
        .await
        .unwrap();
    stream
        .write_all(b"GET /json/version HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        .await
        .unwrap();
    let mut first = [0u8; 1];
    let read = tokio::time::timeout(Duration::from_secs(5), stream.read(&mut first))
        .await
        .expect("the gate answers once the handover has passed");
    assert!(read.is_ok());
    assert!(
        began.elapsed() >= Duration::from_millis(750),
        "answered after {:?}, inside the handover",
        began.elapsed()
    );
}
