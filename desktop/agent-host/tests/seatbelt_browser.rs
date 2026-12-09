//! The agent's browser's one network rule in the host-execution Seatbelt
//! profile, proven with real processes: a confined command cannot reach
//! Chrome's own debugging port, so the gate -- which filters what reaches
//! Chrome -- is the only way to drive it. See
//! docs/architecture/desktop-host-execution.md §10. Beside `seatbelt.rs`,
//! which holds the rest of the profile's rules.

#![cfg(target_os = "macos")]

use std::io::{Read, Write};
use std::net::TcpListener;
use std::process::{Command, Output};

use lemma_agent_host::host_browser::Wiring;
use lemma_agent_host::host_exec::seatbelt::{Confinement, SANDBOX_EXEC};

struct Sandbox {
    _directory: tempfile::TempDir,
    confinement: Confinement,
}

/// A confinement whose browser's Chrome debugs on `chrome_port`.
fn sandbox(chrome_port: u16) -> Sandbox {
    let directory = tempfile::Builder::new()
        .prefix("seatbelt-browser-")
        .tempdir_in(env!("CARGO_TARGET_TMPDIR"))
        .unwrap();
    let base = std::fs::canonicalize(directory.path()).unwrap();
    let home = base.join("home");
    let root = home.join("root");
    let cache = base.join("cache");
    let tmp = cache.join("tmp");
    std::fs::create_dir_all(&root).unwrap();
    std::fs::create_dir_all(&tmp).unwrap();
    let user_tmp = std::fs::canonicalize(std::env::temp_dir()).unwrap();
    Sandbox {
        confinement: Confinement {
            root,
            home,
            tmp,
            user_tmp: user_tmp.clone(),
            cache,
            grants: Vec::new(),
            lemma_cli: None,
            browser: Some(Wiring {
                cdp_port: 1,
                chrome_port,
                sockets: user_tmp.join("lemma-ab/seatbelt-browser"),
                commands: None,
            }),
        },
        _directory: directory,
    }
}

impl Sandbox {
    fn run(&self, script: &str) -> Output {
        Command::new(SANDBOX_EXEC)
            .args(self.confinement.sandbox_arguments().unwrap())
            .args(["/bin/bash", "-c", script])
            .current_dir(&self.confinement.root)
            .env("HOME", &self.confinement.home)
            .env("TMPDIR", &self.confinement.tmp)
            .output()
            .expect("sandbox-exec runs")
    }
}

/// Serves one HTTP response on `listener`, in the background.
fn serve_once(listener: TcpListener) -> std::thread::JoinHandle<()> {
    listener.set_nonblocking(false).unwrap();
    std::thread::spawn(move || {
        if let Ok((mut stream, _)) = listener.accept() {
            let mut request = [0_u8; 1024];
            let _ = stream.read(&mut request);
            let _ = stream.write_all(b"HTTP/1.0 200 OK\r\nContent-Length: 2\r\n\r\nok");
        }
    })
}

fn python_connect(port: u16, host: &str) -> String {
    format!(
        "/usr/bin/python3 -c 'import socket; socket.create_connection((\"{host}\", {port}), timeout=5).close()'"
    )
}

#[test]
fn chromes_own_debugging_port_is_out_of_reach_and_other_loopback_ports_are_not() {
    let chrome = TcpListener::bind("127.0.0.1:0").unwrap();
    let chrome_port = chrome.local_addr().unwrap().port();
    let dev_server = TcpListener::bind("127.0.0.1:0").unwrap();
    let dev_port = dev_server.local_addr().unwrap().port();
    let sandbox = sandbox(chrome_port);

    // Every spelling of loopback, `::ffff:0.0.0.0` among them: the kernel
    // delivers it to a listener on 127.0.0.1, and Seatbelt's `localhost`
    // does not cover it.
    for host in [
        "127.0.0.1",
        "localhost",
        "0.0.0.0",
        "::1",
        "::ffff:127.0.0.1",
        "::ffff:0.0.0.0",
    ] {
        let output = sandbox.run(&python_connect(chrome_port, host));
        let stderr = String::from_utf8_lossy(&output.stderr);
        assert!(!output.status.success(), "{host}:{chrome_port} was reached");
        assert!(
            stderr.contains("Operation not permitted"),
            "{host}:{chrome_port} failed, but not by a Seatbelt denial: {stderr}"
        );
    }
    let output = sandbox.run(&format!(
        "curl -s -m 5 http://127.0.0.1:{chrome_port}/json/version"
    ));
    assert!(!output.status.success(), "curl reached Chrome's port");
    chrome.set_nonblocking(true).unwrap();
    assert!(chrome.accept().is_err(), "Chrome's port took a connection");

    // An agent's own dev server, on any other loopback port, is still reachable.
    let server = serve_once(dev_server);
    let output = sandbox.run(&format!("curl -s -m 5 http://127.0.0.1:{dev_port}/"));
    assert_eq!(String::from_utf8_lossy(&output.stdout), "ok");
    server.join().unwrap();
}

#[test]
fn a_command_cannot_take_chromes_port_before_chrome_does() {
    let free = TcpListener::bind("127.0.0.1:0").unwrap();
    let chrome_port = free.local_addr().unwrap().port();
    drop(free);
    let sandbox = sandbox(chrome_port);
    for host in ["127.0.0.1", "0.0.0.0"] {
        let output = sandbox.run(&format!(
            "/usr/bin/python3 -c 'import socket; socket.socket().bind((\"{host}\", {chrome_port}))'"
        ));
        let stderr = String::from_utf8_lossy(&output.stderr);
        assert!(!output.status.success(), "{host}:{chrome_port} was bound");
        assert!(stderr.contains("Operation not permitted"), "{stderr}");
    }
    // Any other port a dev server wants is still its to listen on.
    let output = sandbox.run(
        "/usr/bin/python3 -c 'import socket; s = socket.socket(); s.bind((\"127.0.0.1\", 0)); s.listen(1)'",
    );
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
}

#[test]
fn without_a_browser_no_port_is_denied() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let port = listener.local_addr().unwrap().port();
    let mut sandbox = sandbox(port);
    sandbox.confinement.browser = None;
    let server = serve_once(listener);
    let output = sandbox.run(&format!("curl -s -m 5 http://127.0.0.1:{port}/"));
    assert_eq!(String::from_utf8_lossy(&output.stdout), "ok");
    server.join().unwrap();
}
