//! Starting the guest, stopping it, and taking its data away.

use super::*;

/// The guest's own Postgres and Redis, for a pack without native ones.
const GUEST_CORE_STAGES: [(&str, &str, &str, u64, &str); 3] = [
    (
        "core.images",
        "infrastructure-images",
        "Preparing infrastructure images",
        40,
        "downloading missing PostgreSQL and Redis layers",
    ),
    (
        "core.postgres",
        "postgres",
        "Starting PostgreSQL",
        50,
        "preparing Lemma, datastore, and the sandbox runtime databases",
    ),
    (
        "core.redis",
        "redis",
        "Starting Redis",
        58,
        "preparing local streams, cache, and pub/sub",
    ),
];

impl ManagedRuntimeController {
    pub fn prepare_host(&self) -> io::Result<serde_json::Value> {
        self.runtime.prepare_host()
    }

    pub fn start(self: &Arc<Self>) -> io::Result<()> {
        self.start_with_progress(|_, _, _, _| {})
    }

    pub fn start_with_progress(
        self: &Arc<Self>,
        progress: impl FnMut(&str, &str, u64, &str),
    ) -> io::Result<()> {
        self.start_cancellable(progress, || Ok(()))
    }

    pub fn start_cancellable(
        self: &Arc<Self>,
        mut progress: impl FnMut(&str, &str, u64, &str),
        checkpoint: impl Fn() -> io::Result<()>,
    ) -> io::Result<()> {
        checkpoint()?;
        validate_spec(&self.spec)?;
        if let Some(native) = self.native.as_ref() {
            progress(
                "postgres",
                "Starting PostgreSQL",
                40,
                "starting the Lemma and datastore databases on this Mac",
            );
            native.start_postgres()?;
            checkpoint()?;
            progress(
                "redis",
                "Starting Valkey",
                55,
                "starting local streams, cache, and pub/sub",
            );
            native.start_valkey()?;
            checkpoint()?;
            if !self.linux_sandbox_wanted() {
                // A VM a previous start booted, before the sandbox was turned
                // off, would otherwise keep running with nothing using it.
                if self.vm_active.swap(false, Ordering::SeqCst) {
                    self.stop_clock_keeper();
                    self.clear_forwarders();
                }
                // Always, not only when this daemon booted it: a VM left by a
                // daemon that crashed is known only by its process marker,
                // which `stop` reclaims, and is a no-op without one.
                let _ = self.runtime.stop();
                return Ok(());
            }
        }
        progress(
            "vm",
            if self.native.is_some() {
                "Starting the Linux sandbox"
            } else {
                "Starting private runtime"
            },
            32,
            "booting the app-owned Linux VM",
        );
        self.runtime.start().inspect_err(|_error| {
            let _ = self.runtime.capture_diagnostics();
        })?;
        checkpoint()?;
        // Before PostgreSQL, Redis or the auth service exist in there. `start`
        // only boots a guest that is not already running, and a reused guest
        // keeps whatever clock it drifted to while the Mac was asleep -- so the
        // one place the clock is guaranteed correct cannot be boot alone.
        self.sync_guest_clock(None);
        let parameters = json!({
            "images": self.spec.images,
            "credentials": self.spec.credentials,
            // Where the sandbox callback forwarders listen on the host
            // gateway: the only ports on this Mac a sandbox may reach.
            "callback_ports": [self.spec.ports.backend, self.spec.ports.frontend],
        });
        // Postgres and Redis first, and waited for: migrations run against the
        // database before the backend starts, and the backend reaches for both
        // as it boots. Not at all when they run on the Mac.
        let guest_services: &[_] = if self.native.is_some() {
            &[]
        } else {
            &GUEST_CORE_STAGES
        };
        for &(operation, component, label, percentage, detail) in guest_services {
            checkpoint()?;
            progress(component, label, percentage, detail);
            if let Err(error) = self.runtime.request_cancellable(
                operation,
                parameters.clone(),
                self.cancellation.clone(),
            ) {
                let _ = self.runtime.capture_diagnostics();
                let _ = self.runtime.stop();
                return Err(error);
            }
        }

        checkpoint()?;
        let status = self.runtime.health()?;
        progress(
            "private-connectivity",
            "Connecting to local services",
            61,
            "checking this computer can reach the private database and cache",
        );
        // Guest health proves the services are running inside the VM. Host
        // reachability is a separate gate, including when migrations are cached.
        let private_services: &[(&str, u16)] = if self.native.is_some() {
            &[]
        } else {
            &PRIVATE_SERVICE_PORTS
        };
        if let Err(error) = self.ensure_forwarders(&status).and_then(|()| {
            self.wait_for_service_connections(
                &status,
                private_services,
                Duration::from_secs(30),
                &checkpoint,
            )
        }) {
            let _ = self.runtime.capture_diagnostics();
            self.clear_forwarders();
            let _ = self.runtime.stop();
            return Err(error);
        }

        *self.status.lock().expect("managed runtime status poisoned") = Some(status);
        self.vm_active.store(true, Ordering::SeqCst);
        self.start_clock_keeper();
        Ok(())
    }

    /// Whether this start should boot the VM at all.
    pub(crate) fn linux_sandbox_wanted(&self) -> bool {
        self.native.is_none() || linux_sandbox_enabled(&self.linux_sandbox)
    }

    /// Whether the VM is running for this stack.
    pub fn vm_active(&self) -> bool {
        self.vm_active.load(Ordering::SeqCst)
    }

    /// Whether PostgreSQL and Valkey run on this Mac.
    pub fn runs_services_natively(&self) -> bool {
        self.native.is_some()
    }

    /// What a person should read this runtime as, in status and errors: on a
    /// native stack its services are the Mac's own databases, and calling
    /// them a "private runtime" sent people looking for a VM that was off.
    pub fn display_name(&self) -> &'static str {
        if self.runs_services_natively() {
            "local databases"
        } else {
            "private runtime"
        }
    }

    /// Stop the Mac's PostgreSQL and Valkey and delete their data.
    pub fn discard_native_data(&self) -> io::Result<u64> {
        self.native
            .as_ref()
            .map_or(Ok(0), NativeInfra::discard_data)
    }

    /// Ask the guest to destroy every database, volume and workspace it holds.
    ///
    /// The surgical half of a local-data reset: the guest tidies itself, so the
    /// pulled container images survive and coming back up is seconds rather
    /// than a re-download. Only reached when `probe` has already answered, so a
    /// guest that cannot be asked falls to `discard_data_disk` instead of
    /// retrying this.
    pub fn reset_guest_data(&self) -> io::Result<serde_json::Value> {
        self.runtime
            .request("core.reset_data", json!({"confirm": "reset-local-data"}))
    }

    /// Throw the whole data disk away, returning the bytes reclaimed.
    ///
    /// The blunt half, for a guest that will not answer -- a torn filesystem, a
    /// VM that will not boot. Takes the container images with it.
    #[cfg(target_os = "macos")]
    pub fn discard_data_disk(&self) -> io::Result<u64> {
        self.stop_clock_keeper();
        self.clear_forwarders();
        self.runtime.discard_data_disk()
    }

    pub fn stop_infrastructure(&self) -> io::Result<()> {
        let guest = self.stop_guest();
        let native = self.native.as_ref().map_or(Ok(()), NativeInfra::stop);
        guest.and(native)
    }

    fn stop_guest(&self) -> io::Result<()> {
        self.stop_clock_keeper();
        self.vm_active.store(false, Ordering::SeqCst);
        if self.status().is_none() {
            self.clear_forwarders();
            return self.runtime.stop();
        }
        let core_result = self.runtime.request("core.stop", json!({})).map(|_| ());
        self.clear_forwarders();
        let runtime_result = self.runtime.stop();
        core_result.and(runtime_result)
    }

    pub fn shutdown(&self) -> io::Result<()> {
        self.shutdown_reporting(&|_| {})
    }

    /// `shutdown`, reporting its three waits as steps of their own: the
    /// background workers, the guest stopping its services, and the VM
    /// powering off. Only the whole was ever visible, and the whole was most
    /// of every quit.
    pub(crate) fn shutdown_reporting(
        &self,
        report: crate::stop_plan::Report<'_>,
    ) -> io::Result<()> {
        use crate::stop_plan::{run_tier, Step, StepOutcome};
        run_tier(
            vec![Step::new("runtime.workers", || {
                self.release_workers();
                Ok(())
            })],
            report,
        );
        self.vm_active.store(false, Ordering::SeqCst);
        let started = Instant::now();
        let stopped = self.runtime.stop_timed();
        match &stopped {
            Ok(timings) => {
                if let Some(duration) = timings.guest_services {
                    let (error, detail) = match &timings.guest_report {
                        Some(Ok(answer)) => (None, Some(answer.to_string())),
                        Some(Err(error)) => (Some(error.clone()), None),
                        None => (None, None),
                    };
                    let mut outcome =
                        StepOutcome::measured("runtime.guest-services", duration, error);
                    outcome.detail = detail;
                    report(&outcome);
                }
                if let Some(duration) = timings.power_off {
                    report(&StepOutcome::measured("runtime.power-off", duration, None));
                }
            }
            Err(error) => report(&StepOutcome::measured(
                "runtime.power-off",
                started.elapsed(),
                Some(error.to_string()),
            )),
        }
        // After the backend and the VM, which were its last clients.
        if let Some(native) = self.native.as_ref() {
            let started = Instant::now();
            let result = native.stop();
            report(&StepOutcome::measured(
                "runtime.native-services",
                started.elapsed(),
                result.as_ref().err().map(ToString::to_string),
            ));
            return stopped.map(|_| ()).and(result);
        }
        stopped.map(|_| ())
    }

    fn release_workers(&self) {
        // Before the VM goes, like `stop_infrastructure`. The keeper holds an
        // `Arc` to this controller, so leaving it running outlives the guest it
        // is correcting and ticks once a second at a control socket with
        // nothing behind it. Today the process exits immediately afterwards and
        // nobody notices; the first caller to use this for a soft stop would
        // inherit a thread that never ends.
        self.cancel_pending_requests();
        self.stop_clock_keeper();
        // Taken out under each lock; joined outside them. Joining a thread
        // while holding the mutex that thread may itself want is how a
        // shutdown turns into a deadlock, and at best it makes every reader of
        // these two wait for work that is finishing anyway.
        let images = self
            .pending_images
            .lock()
            .expect("pending images lock poisoned")
            .take();
        if let Some(images) = images {
            let _ = images.join();
        }
        self.clear_forwarders();
    }

    pub fn cancel_pending_requests(&self) {
        self.cancellation.cancel();
    }

    pub fn status(&self) -> Option<ManagedRuntimeStatus> {
        self.status
            .lock()
            .expect("managed runtime status poisoned")
            .clone()
    }

    pub fn check_guest_kernel(&self) -> io::Result<()> {
        self.runtime.check_guest_kernel()
    }
}
