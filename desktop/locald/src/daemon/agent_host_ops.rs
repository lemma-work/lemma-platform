use super::*;
use crate::lifecycle::Refused;
use std::time::Duration;

/// Whether this Mac must run its own Lemma's agents' commands: the VM, the
/// only other place they could run, is off, and macOS's sandbox exists to
/// confine them. `vm_active` is `None` with no managed runtime, where nothing
/// says the VM is off.
pub(crate) fn agents_must_run_here(vm_active: Option<bool>, confinable: bool) -> bool {
    vm_active == Some(false) && confinable
}

/// Why host execution cannot be turned off while the Linux sandbox is.
pub(crate) const HOST_EXECUTION_REQUIRED: &str =
    "Agents' commands run on this Mac while the Linux sandbox is off; there is nowhere \
     else for them to run. Turn on the Linux sandbox in Settings \u{203a} This Mac first.";

impl Daemon {
    fn agents_must_run_here(&self) -> bool {
        agents_must_run_here(
            self.managed_runtime
                .as_ref()
                .map(|runtime| runtime.vm_active()),
            crate::agent_host::host_execution_available(),
        )
    }

    /// Keep host execution on for this Mac's own Lemma while the VM is off.
    ///
    /// With PostgreSQL and Valkey on the Mac the VM boots only for the Linux
    /// sandbox. Without it, a pairing with host execution off -- the host's
    /// own default, from when the VM was where commands went -- gave agents
    /// nowhere to run a command: Lemma's tools reached for a VM that was not
    /// there and the coding agent was told "the machine isn't responding".
    /// Called at pairing and at every start, so turning the sandbox off, or a
    /// host config written before this rule, cannot leave it off.
    pub(super) fn keep_agents_running_here(&self) -> io::Result<()> {
        let config = self.agent_host.config_path();
        if self.agents_must_run_here()
            && crate::agent_host::has_local_pairing(&config)
            && !crate::agent_host::host_execution_enabled(&config)
        {
            self.agent_host.set_host_execution(true)?;
        }
        Ok(())
    }

    /// The host-execution switch, refusing "off" when it is the only place
    /// commands can run.
    fn set_host_execution(&self, enabled: bool) -> io::Result<()> {
        if !enabled && self.agents_must_run_here() {
            return Err(io::Error::new(
                io::ErrorKind::PermissionDenied,
                HOST_EXECUTION_REQUIRED,
            ));
        }
        self.agent_host.set_host_execution(enabled)
    }

    // Desktop calls this on full quit. The daemon deliberately outlives the
    // app, so anything that must not survive the app - an open LAN or public
    // exposure, and the Agent Host - is torn down here rather than at daemon
    // shutdown.
    pub(super) fn release_for_desktop_exit(
        &self,
        id: Option<&Value>,
        client: &mpsc::SyncSender<String>,
    ) {
        self.send_direct(
            client,
            json!({
                "v": PROTOCOL_VERSION,
                "event": "ack",
                "cmd": "desktop.release",
                "id": id,
            }),
        );
        // Both teardowns run regardless of the other's outcome, and both
        // reasons are reported: a failure to close a public tunnel must never
        // be hidden by a failure to stop the Agent Host, or the reverse.
        let mut failures: Vec<String> = Vec::new();
        // The Agent Host runs while the app is open. Quitting is not the user
        // turning it off, so stop the process but leave the preference alone.
        if let Err(error) = self.agent_host.suspend() {
            failures.push(format!("could not stop the Agent Host: {error}"));
        }
        if let Some(sharing) = self.sharing.as_ref() {
            // Under the lifecycle, because closing the exposure restarts the
            // backend and frontend to put their origins back -- and `stop_all`
            // runs whether or not a start is in progress. Quitting during
            // startup therefore killed the very processes that start was
            // health-gating, and the user who had just asked to quit was shown
            // "process exited" for their trouble.
            if let Some(result) = crate::lifecycle::guarded(&self.lifecycle, || {
                self.disable_sharing_transaction(sharing)
            }) {
                if let Err(error) = result {
                    // Full Desktop exit must close the exposure even if
                    // restoring the app origin failed. It is safer to leave
                    // the local stack stopped or misconfigured than to leave a
                    // public tunnel alive.
                    sharing.force_disable();
                    failures.push(format!("could not stop sharing: {error}"));
                }
            } else {
                // Something else owns the lifecycle. Waiting for it would hold
                // the exposure open for as long as that takes, so close the
                // tunnel on its own and say the origins were not restored --
                // the app is exiting, and this is the half that must not
                // outlive it.
                sharing.force_disable();
                failures.push(
                    "closed sharing without restoring local origins, because another \
                     local operation was running"
                        .to_owned(),
                );
            }
        }
        let failure = (!failures.is_empty()).then(|| failures.join("; "));
        match failure {
            None => self.send_direct(
                client,
                json!({
                    "v": PROTOCOL_VERSION,
                    "event": "done",
                    "cmd": "desktop.release",
                    "id": id,
                    "ok": true,
                }),
            ),
            Some(error) => self.send_direct(
                client,
                error_event(
                    "desktop-release-failed",
                    format!("could not release local services before desktop exit: {error}"),
                    id,
                ),
            ),
        }
    }

    /// Run an Agent Host lifecycle or pairing command off the client thread.
    ///
    /// `pair` and `unpair` reach the backend, so they can take seconds. The
    /// caller gets an immediate ack and the outcome as a later `done`/`error`,
    /// the same shape every other slow locald operation uses.
    ///
    /// One command runs at a time, and one that arrives while another runs
    /// waits for its turn (see `AGENT_HOST_QUEUE_WAIT`) rather than being
    /// refused: the page sends "who is signed in" and "pair" together, and
    /// the supervisor's own once-a-second check takes the same turn.
    pub(super) fn start_agent_host_operation(
        self: &Arc<Self>,
        command: String,
        request: Value,
        client: mpsc::SyncSender<String>,
    ) {
        let id = request.get("id").cloned();
        self.send_direct(
            &client,
            json!({
                "v": PROTOCOL_VERSION,
                "event": "ack",
                "cmd": command,
                "id": id,
            }),
        );
        let daemon = Arc::clone(self);
        thread::spawn(move || {
            // Released however this thread ends -- see `lifecycle::Finish`.
            let _finish = match daemon.agent_lifecycle.enter_within(AGENT_HOST_QUEUE_WAIT) {
                Ok(finish) => finish,
                Err(refused) => {
                    let (code, message) = agent_host_refusal(&command, &refused);
                    let _ = daemon.write_daemon_log(&format!("Agent Host {message}"));
                    daemon.send_direct(&client, error_event(code, message, id.as_ref()));
                    return;
                }
            };
            let text = |key: &str| {
                request
                    .get(key)
                    .and_then(Value::as_str)
                    .unwrap_or_default()
                    .to_string()
            };
            let result = match command.as_str() {
                "agent-host.start" => daemon.agent_host.start(),
                "agent-host.stop" => daemon.agent_host.stop(),
                "agent-host.restart" => daemon.agent_host.restart(),
                "agent-host.pair" => daemon
                    .agent_host
                    .pair(
                        &text("url"),
                        &text("pairing_code"),
                        &text("name"),
                        request.get("reenable").and_then(Value::as_bool) == Some(true),
                    )
                    .and_then(|()| daemon.keep_agents_running_here()),
                "agent-host.session" => {
                    let user = text("user_id");
                    daemon
                        .agent_host
                        .session(&text("url"), (!user.is_empty()).then_some(user.as_str()))
                }
                "agent-host.unpair" => {
                    let target = text("target_id");
                    daemon
                        .agent_host
                        .unpair((!target.is_empty()).then_some(target.as_str()))
                }
                "agent-host.host-execution" => daemon.set_host_execution(
                    request
                        .get("enabled")
                        .and_then(Value::as_bool)
                        .unwrap_or(false),
                ),
                "agent-host.own-settings" => daemon.agent_host.set_own_settings(
                    &text("harness"),
                    request.get("enabled").and_then(Value::as_bool) == Some(true),
                ),
                _ => daemon.agent_host.refresh(),
            };
            let outcome = result.map(|()| daemon.agent_host.detailed_status());
            match outcome {
                Ok(status) => {
                    daemon.send_direct(
                        &client,
                        json!({
                            "v": PROTOCOL_VERSION,
                            "event": "done",
                            "cmd": command,
                            "id": id,
                            "ok": true,
                            "agent_host": status.clone(),
                        }),
                    );
                    // Every open surface - Local settings, the tray, the
                    // workspace page - shows this state, and only one of them
                    // asked for the change.
                    daemon.broadcast(json!({
                        "v": PROTOCOL_VERSION,
                        "event": "agent-host.status",
                        "agent_host": status,
                    }));
                }
                Err(error) => {
                    // The page shows a plain "couldn't connect" and points at
                    // the log; without this line the reason went nowhere.
                    let _ =
                        daemon.write_daemon_log(&format!("Agent Host {command} failed: {error}"));
                    daemon.send_direct(
                        &client,
                        error_event(
                            "agent-host-operation-failed",
                            error.to_string(),
                            id.as_ref(),
                        ),
                    )
                }
            }
        });
    }
}

/// How long an Agent Host command waits for the one in flight to finish.
///
/// Long enough for a pairing (one backend round trip, `CLI_TIMEOUT` at most)
/// or the supervisor's own check; short enough that the command still runs
/// well inside the 190 seconds the shell gives the whole request.
pub(crate) const AGENT_HOST_QUEUE_WAIT: Duration = Duration::from_secs(60);

/// The error code and message for a command that never got its turn.
pub(crate) fn agent_host_refusal(command: &str, refused: &Refused) -> (&'static str, String) {
    let verb = command.strip_prefix("agent-host.").unwrap_or(command);
    match refused {
        Refused::Stopping => (
            "stopping",
            format!("{verb} was not run because Lemma is stopping"),
        ),
        Refused::StillBusy => (
            "busy",
            format!(
                "{verb} was not run: another Agent Host change was still running after {} seconds",
                AGENT_HOST_QUEUE_WAIT.as_secs()
            ),
        ),
    }
}

#[cfg(test)]
mod placement_tests {
    use super::agents_must_run_here;

    #[test]
    fn without_the_vm_agents_run_here() {
        assert!(agents_must_run_here(Some(false), true));
    }

    #[test]
    fn anything_else_leaves_the_persons_choice() {
        // The VM is up: commands have somewhere else to run.
        assert!(!agents_must_run_here(Some(true), true));
        // No managed runtime: nothing says the VM is off.
        assert!(!agents_must_run_here(None, true));
        // Nothing to confine commands with.
        assert!(!agents_must_run_here(Some(false), false));
    }
}
