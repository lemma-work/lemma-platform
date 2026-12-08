//! The managed guest, from locald's side: starting it, reaching the
//! services inside it, and keeping its clock and images current.
//!
//! Was one 2,239-line file. Split by what the controller is doing.

use std::collections::HashMap;
use std::env;
use std::fs::{self};
use std::io::{self};
#[cfg(any(not(target_os = "macos"), test))]
use std::net::TcpStream;
use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant, SystemTime};

use lemma_runtime_manager::{
    ManagedRuntime, ManagedRuntimeConfig, ManagedRuntimeStatus, DEFAULT_WSL_DISTRIBUTION,
};
use serde::{Deserialize, Serialize};
use serde_json::json;

use crate::host_process::ManagedRuntimeSpec;
use crate::native_host_pack::ManagedManifestMaterial;
use crate::paths::LocalPaths;
use crate::tcp_forwarder::TcpForwarder;

mod bootstrap;
mod clock;
// Pruning images and trimming the data disk, on locald's request.
mod disk;
// The loopback relay runs on macOS only, so off it nothing starts one and the
// policy it would be handed goes unread. See `crate::loopback_relay`.
#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
mod host_loopback;
mod images;
mod lifecycle;
// PostgreSQL and Valkey on the Mac itself. Unix sockets and `pg_ctl`, so not
// on Windows, whose guest keeps running them.
#[cfg(unix)]
mod native;
#[cfg(not(unix))]
mod native {
    use super::*;

    /// Windows keeps the guest's services; nothing here ever runs.
    pub(crate) struct NativeInfra;

    impl NativeInfra {
        pub(crate) fn locate(_pack_root: Option<&Path>) -> Option<PathBuf> {
            None
        }
        pub(crate) fn new(_binaries: PathBuf, _root: &Path, _secrets: &InfraSecrets) -> Self {
            Self
        }
        pub(crate) fn start_postgres(&self) -> io::Result<()> {
            Err(io::ErrorKind::Unsupported.into())
        }
        pub(crate) fn start_valkey(&self) -> io::Result<()> {
            Err(io::ErrorKind::Unsupported.into())
        }
        pub(crate) fn healthy(&self) -> io::Result<()> {
            Err(io::ErrorKind::Unsupported.into())
        }
        pub(crate) fn stop(&self) -> io::Result<()> {
            Ok(())
        }
        pub(crate) fn discard_data(&self) -> io::Result<u64> {
            Ok(0)
        }
        pub(crate) fn backend_environment(&self) -> io::Result<HashMap<String, String>> {
            Ok(HashMap::new())
        }
    }
}
mod probe;
mod services;
mod spec;

pub(crate) use bootstrap::*;
pub(crate) use clock::*;
pub(crate) use host_loopback::*;
pub(crate) use images::*;
pub(crate) use native::NativeInfra;
pub(crate) use probe::*;
pub(crate) use services::*;
pub(crate) use spec::*;

#[cfg(test)]
mod tests;

pub struct ManagedRuntimeController {
    runtime: ManagedRuntime,
    spec: ManagedRuntimeSpec,
    forwarders: Mutex<Vec<TcpForwarder>>,
    status: Mutex<Option<ManagedRuntimeStatus>>,
    /// Failed probes since the last healthy one. See [`Self::probe`].
    probes: Mutex<ProbeTracker>,
    clock_keeper: Mutex<Option<ClockKeeper>>,
    /// The last clock-sync failure written to the log, so a standing one is
    /// said once rather than twice a minute for as long as the stack runs.
    last_clock_error: Mutex<Option<String>>,
    sandbox_images: Mutex<SandboxImageStatus>,
    /// `sandbox-images.json`: see [`PreparedSandboxImages`].
    prepared_images: PathBuf,
    pending_images: Mutex<Option<thread::JoinHandle<()>>>,
    cancellation: lemma_desktop_process::Cancellation,
    /// The paired user's loopback relay and the ports it refuses. See
    /// `host_loopback`.
    host_loopback: HostLoopbackState,
    /// PostgreSQL and Valkey on this Mac, when the pack carries them. With
    /// them the VM is needed only for the Linux sandbox, and boots only when
    /// that is turned on.
    native: Option<NativeInfra>,
    /// Whether this start booted the VM. Without native services it always
    /// does; with them, only for the Linux sandbox.
    vm_active: AtomicBool,
    /// `linux-sandbox.json`: see [`LINUX_SANDBOX_FILE`].
    linux_sandbox: PathBuf,
}

/// The one setting that brings the VM back: `{"enabled": true}` runs agent
/// commands and functions that are not on this Mac in a Linux VM again.
/// Absent means off. Read at each start, so turning it on takes a restart.
pub(crate) const LINUX_SANDBOX_FILE: &str = "linux-sandbox.json";
/// Forces the Linux sandbox on for one run, whatever the file says.
pub(crate) const LINUX_SANDBOX_ENV: &str = "LEMMA_LOCALD_LINUX_SANDBOX";

pub(crate) fn linux_sandbox_enabled(path: &Path) -> bool {
    if env::var_os(LINUX_SANDBOX_ENV).is_some_and(|value| value == "1") {
        return true;
    }
    fs::read(path)
        .ok()
        .and_then(|raw| serde_json::from_slice::<serde_json::Value>(&raw).ok())
        .and_then(|value| value.get("enabled").and_then(serde_json::Value::as_bool))
        .unwrap_or(false)
}
