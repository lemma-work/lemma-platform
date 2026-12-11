//! Waiting for the private services, and saying which one did not answer.

use super::*;

#[test]
fn managed_endpoints_must_stay_on_private_ipv4() {
    assert_eq!(
        private_ipv4("192.168.64.2", "guest").unwrap(),
        Ipv4Addr::new(192, 168, 64, 2)
    );
    assert!(private_ipv4("127.0.0.1", "guest").is_err());
    assert!(private_ipv4("8.8.8.8", "guest").is_err());
    assert!(private_ipv4("::1", "guest").is_err());
}

/// The browser follows the VM: off, the backend uses the Mac's headless Chrome;
/// on, it keeps the browser in the VM beside the sandbox.
#[test]
fn native_backend_keeps_the_browser_where_the_vm_is() {
    for vm in [false, true] {
        let mut environment = HashMap::new();
        insert_vm_placement(&mut environment, vm);
        assert_eq!(environment["WORKSPACE_LOCAL_VM_ENABLED"], vm.to_string());
        assert_eq!(
            environment["WORKSPACE_BROWSER_IN_LINUX_SANDBOX"],
            vm.to_string()
        );
    }
}

#[test]
fn private_service_gate_waits_for_every_endpoint() {
    let first = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
    let second = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
    let services = [
        ("first", first.local_addr().unwrap().port()),
        ("second", second.local_addr().unwrap().port()),
    ];

    wait_for_tcp_services(
        Ipv4Addr::LOCALHOST,
        &services,
        Duration::from_millis(250),
        || Ok(()),
    )
    .unwrap();
}

#[test]
fn private_service_gate_honors_cancellation_before_connecting() {
    let service = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
    service.set_nonblocking(true).unwrap();
    let error = wait_for_tcp_services(
        Ipv4Addr::LOCALHOST,
        &[("Redis", service.local_addr().unwrap().port())],
        Duration::from_secs(30),
        || Err(io::Error::new(io::ErrorKind::Interrupted, "cancelled")),
    )
    .unwrap_err();
    assert_eq!(error.kind(), io::ErrorKind::Interrupted);
    assert_eq!(
        service.accept().unwrap_err().kind(),
        io::ErrorKind::WouldBlock
    );
}

#[test]
fn private_service_gate_cancellation_interrupts_an_unfinished_wait() {
    use std::cell::Cell;
    let service = crate::port_reservation::PortReservation::ephemeral().unwrap();
    let port = service.port();
    let checks = Cell::new(0);
    let error = wait_for_tcp_services(
        Ipv4Addr::LOCALHOST,
        &[("Redis", port)],
        Duration::from_secs(30),
        || {
            checks.set(checks.get() + 1);
            if checks.get() >= 3 {
                Err(io::Error::new(io::ErrorKind::Interrupted, "cancelled"))
            } else {
                Ok(())
            }
        },
    )
    .unwrap_err();
    assert_eq!(error.kind(), io::ErrorKind::Interrupted);
}

#[test]
fn private_service_gate_reports_only_unreachable_services() {
    let ready = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
    let unavailable = crate::port_reservation::PortReservation::ephemeral().unwrap();
    let unavailable_port = unavailable.port();
    let error = wait_for_tcp_services(
        Ipv4Addr::LOCALHOST,
        &[
            ("PostgreSQL", ready.local_addr().unwrap().port()),
            ("Redis", unavailable_port),
        ],
        Duration::from_secs(1),
        || Ok(()),
    )
    .unwrap_err();
    assert_eq!(error.kind(), io::ErrorKind::TimedOut);
    // A bound, non-listening socket can refuse or time out by platform.
    assert!(error.to_string().contains("Redis:"), "{error}");
    assert!(!error.to_string().contains("PostgreSQL"));
    assert!(error.to_string().contains("stored data has not been reset"));
}

#[test]
fn private_connectivity_reasons_do_not_misdiagnose_route_failure_as_permission_denial() {
    assert_eq!(
        private_connection_reason(io::ErrorKind::ConnectionRefused),
        "service not accepting connections"
    );
    assert_eq!(
        private_connection_reason(io::ErrorKind::PermissionDenied),
        "connection denied"
    );
    assert_eq!(
        private_connection_reason(io::ErrorKind::HostUnreachable),
        "network route unavailable"
    );
    assert_eq!(
        private_connection_reason(io::ErrorKind::NetworkUnreachable),
        "network route unavailable"
    );
    assert_eq!(
        private_connection_reason(io::ErrorKind::TimedOut),
        "connection timed out"
    );
}

#[test]
fn host_processes_use_private_guest_services_without_published_infra_ports() {
    let root = tempdir().unwrap();
    let controller = ManagedRuntimeController {
        runtime: ManagedRuntime::new(ManagedRuntimeConfig {
            wsl_distribution: "LemmaRuntime-separate-installation".to_string(),
            local_root: root.path().join("local"),
            artifact_root: root.path().join("artifacts"),
            bridge_executable: root.path().join("lemma-runtime"),
            #[cfg(target_os = "macos")]
            vz_executable: root.path().join("lemma-vz"),
            #[cfg(windows)]
            wsl_executable: PathBuf::from("wsl.exe"),
        })
        .unwrap(),
        spec: ManagedRuntimeSpec {
            images: crate::host_process::ManagedRuntimeImages {
                postgres: "postgres@sha256:test".into(),
                redis: "redis@sha256:test".into(),
                supertokens: "supertokens@sha256:test".into(),
                workspace: Some("workspace@sha256:test".into()),
                function: Some("function@sha256:test".into()),
            },
            credentials: crate::host_process::ManagedRuntimeCredentials {
                postgres_password: "a".repeat(64),
                redis_password: "b".repeat(64),
            },
            ports: crate::host_process::ManagedRuntimePorts {
                postgres: 55432,
                redis: 56379,
                supertokens: 53567,
                backend: 8711,
                frontend: 3711,
            },
        },
        forwarders: Mutex::new(Vec::new()),
        probes: Mutex::new(ProbeTracker::default()),
        clock_keeper: Mutex::new(None),
        last_clock_error: Mutex::new(None),
        sandbox_images: Mutex::new(SandboxImageStatus::default()),
        prepared_images: root.path().join("sandbox-images.json"),
        pending_images: Mutex::new(None),
        cancellation: lemma_desktop_process::Cancellation::default(),
        host_loopback: HostLoopbackState::default(),
        native: None,
        vm_active: AtomicBool::new(false),
        linux_sandbox: root.path().join("linux-sandbox.json"),
        status: Mutex::new(Some(ManagedRuntimeStatus {
            endpoint_host: Some("192.168.64.10".into()),
            host_gateway: "192.168.64.1".into(),
            engine: "containerd".into(),
            active_sandboxes: 0,
            balloon_state: None,
            balloon_target_bytes: None,
            data_disk: None,
        })),
    };

    let environment = controller.backend_environment().unwrap();
    let database = if cfg!(target_os = "macos") {
        "@127.0.0.1:55432/lemma"
    } else {
        "@192.168.64.10:5432/lemma"
    };
    assert!(environment["DATABASE_URL"].contains(database));
    // The backend answers the auth core API itself; the guest runs none.
    assert!(!environment.contains_key("SUPERTOKENS_CORE_URL"));
    assert!(Path::new(&environment["LEMMA_GUEST_CAPABILITY_FILE"])
        .ends_with("local/run/guest-control/guest.capability"));
    assert!(Path::new(&environment["LEMMA_GUEST_CONTROL_SOCKET"]).ends_with("local/run/guest.sock"));
    assert_eq!(
        environment["LEMMA_WSL_DISTRIBUTION"],
        "LemmaRuntime-separate-installation"
    );
    // Sandbox ports go over vsock on macOS, never over the guest's address,
    // which needs a Local Network permission the backend is never prompted for.
    match environment.get("WORKSPACE_LOCAL_TUNNEL_SOCKET") {
        Some(socket) if cfg!(target_os = "macos") => {
            assert!(
                Path::new(socket).ends_with("local/run/service-42412.sock"),
                "{socket}"
            );
        }
        None if !cfg!(target_os = "macos") => {}
        other => panic!("tunnel socket on the wrong platform: {other:?}"),
    }
    assert_eq!(
        environment.values().any(|value| value.contains(":55432")),
        cfg!(target_os = "macos")
    );
}

/// The loopback relay refuses the runtime's own ports without being told, and
/// whatever else the daemon names -- read afresh, so a port that became
/// Lemma's after the relay started (a sharing gateway) is refused too.
#[test]
fn the_loopback_relay_refuses_runtime_ports_and_what_the_daemon_adds_later() {
    let (_root, controller) = super::test_controller();
    let ports = controller.lemma_ports();
    let expected: std::collections::BTreeSet<u16> =
        [8711, 3711, 55432, 56379, 53567].into_iter().collect();
    assert_eq!(ports(), expected);

    controller.set_lemma_ports(std::sync::Arc::new(|| [61000].into_iter().collect()));
    let now = ports();
    assert!(now.contains(&61000), "{now:?}");
    assert!(expected.is_subset(&now));
}

/// The relay admits nothing until the daemon supplies the host-execution
/// switch, and then follows it.
#[test]
fn the_loopback_relay_follows_the_host_execution_switch_and_defaults_off() {
    let (_root, controller) = super::test_controller();
    let enabled = controller.host_execution();
    assert!(!enabled(), "unset must read as off");

    let switch = std::sync::Arc::new(std::sync::atomic::AtomicBool::new(true));
    let read = std::sync::Arc::clone(&switch);
    controller.set_host_execution(std::sync::Arc::new(move || {
        read.load(std::sync::atomic::Ordering::SeqCst)
    }));
    assert!(
        enabled(),
        "a gate set after the relay was built is still read"
    );
    switch.store(false, std::sync::atomic::Ordering::SeqCst);
    assert!(!enabled());
}
