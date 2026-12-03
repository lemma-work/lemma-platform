//! Which harnesses this computer has, and publishing them.

use super::{
    Arc, ConfigOption, Duration, FIRST_HARNESS_WAIT, HARNESS_REFRESH_INTERVAL,
    HARNESS_RETRY_INTERVAL, HarnessCapabilities, HarnessHealth, HarnessSnapshot, HashMap, Ordering,
    OwnedTask, ProbedHarness, ProbedHarnesses, TargetWorker, Value, redact_error,
};

/// How long a finished probe waits for a link to publish on.
const PUBLISH_LINK_WAIT: Duration = Duration::from_secs(60);

/// Enough of a revision to correlate two log lines, without the other 56 chars.
///
/// Revisions are only ever compared for equality, and a reader tracing a run
/// that was rejected for naming the wrong one needs to see *that* they differ,
/// not which bytes.
pub(crate) fn short_revision(revision: &str) -> &str {
    // Cut on a character boundary, not at byte eight. The revision arrives in
    // a start command's payload, so it is not ours to assume is hex: a
    // multi-byte character crossing the boundary panicked here, and a panic
    // here ends the target worker -- taking every other run on that target
    // with it, to shorten a log line.
    let end = revision
        .char_indices()
        .map(|(index, _)| index)
        .chain(std::iter::once(revision.len()))
        .take_while(|index| *index <= 8)
        .last()
        .unwrap_or(0);
    &revision[..end]
}

/// How many models a probe came back with, for the probe log line.
///
/// The interesting failure is a harness that probes fine and offers nothing:
/// that is what leaves a saved model unselectable and a run rejected for a
/// model "the harness does not offer".
pub(crate) fn model_option_count(options: &[ConfigOption]) -> usize {
    options
        .iter()
        .filter(|option| option.category == "model")
        .map(|option| option.options.len())
        .sum()
}

pub(crate) fn capabilities_from_acp(value: &Value) -> HarnessCapabilities {
    HarnessCapabilities {
        load_session: value.get("loadSession") == Some(&Value::Bool(true)),
        resume_session: value.pointer("/sessionCapabilities/resume").is_some(),
        close_session: value.pointer("/sessionCapabilities/close").is_some(),
        images: value.pointer("/promptCapabilities/image") == Some(&Value::Bool(true)),
        plans: true,
        usage: true,
        // Session loading/resume can support cross-turn continuity, but ACP
        // does not provide a durable fence proving an in-flight prompt is safe
        // to replay after a crash.
        durable_session_recovery: false,
        // Not an ACP capability: adapters advertise it beside
        // `agentCapabilities`, in `initialize`'s `_meta`, so the probe reports
        // it separately and the caller sets it.
        steering: false,
        pre_approval: true,
    }
}

/// Turn an adapter's failure into something the person reading it can act on.
///
/// A coding agent that is installed but not signed in is the single most common
/// way a local run fails, and what it produces is the agent's own internal
/// error — for Claude Code, `Internal error: Failed to authenticate: OAuth
/// session expired and could not be refreshed: {"errorKind":
/// "authentication_failed"}`. That is accurate and useless: it names no agent,
/// suggests nothing to do, and reads like a defect in Lemma rather than a
/// session that needs renewing.
///
/// Returns `None` when the failure is not recognisably an authentication one,
/// so anything unfamiliar still travels verbatim rather than being flattened
/// into a guess.
pub(crate) fn authentication_hint(harness: &str, error: &str) -> Option<String> {
    // A proxy's `407 Proxy Authentication Required`, which an agent's stderr
    // can carry into this text, is not the agent signed out: signing in to it
    // fixes nothing, and saying so would hide the proxy. Taken out before the
    // phrase below is looked for.
    let normalized = error
        .to_ascii_lowercase()
        .replace("proxy authentication required", "");
    // "Authentication required" is ACP's own error for this (`auth_required`,
    // -32000), and the one Cursor sends when nobody ran `agent login`. Without
    // it, a signed-out Cursor was published as PROBE_FAILED -- "Could not
    // start, check the log" -- when the fix was one command.
    //
    // Only as the protocol's own error, though, never from the stderr an
    // exited agent leaves behind (`AgentProcess::explain`): that is every line
    // the agent printed, and "MCP server linear: Authentication required" is
    // one of its MCP servers wanting a sign-in, not the agent.
    let protocol_error = normalized
        .split("process exited with")
        .next()
        .unwrap_or_default();
    let looks_like_auth = normalized.contains("authentication_failed")
        || protocol_error.contains("authentication required")
        || protocol_error.contains("auth_required")
        || normalized.contains("failed to authenticate")
        || normalized.contains("oauth session expired")
        || normalized.contains("not logged in")
        || normalized.contains("not authenticated")
        || (normalized.contains("unauthorized") && normalized.contains("session"));
    if !looks_like_auth {
        return None;
    }
    // "…and send the message again" was wrong, and wrong in a way that cost
    // people a restart: a signed-out harness is published AUTH_REQUIRED, and
    // admission refuses every run against it until the next probe — up to
    // fifteen minutes away. Sending again does nothing for that whole window.
    // What does work is asking the host to look again, which is what the
    // "Re-check" action on the failure does.
    Some(format!(
        "{harness} is installed on this computer but not signed in. \
         Sign in to it in a terminal, then press Re-check. \
         Lemma runs it with your credentials and never sees them."
    ))
}

/// The structured kinds adapters attach to a failure for "this account is out
/// of quota for now". Matched on the kind an adapter reports, not on its prose,
/// so one harness's wording is not what decides it.
const USAGE_LIMIT_KINDS: &[&str] = &[
    "rate_limit",
    "rate_limited",
    "usage_limit",
    "quota_exceeded",
];

/// The `errorKind` an adapter attached to its failure, if it attached one.
///
/// An ACP error carries its structured `data` after the message, and that is
/// all that reaches here: `Internal error: <message>: {"errorKind": "..."}`.
/// Read from the first `{` that begins a JSON object running to the end.
fn adapter_error_kind(error: &str) -> Option<String> {
    error.match_indices('{').find_map(|(start, _)| {
        let data: Value = serde_json::from_str(error[start..].trim_end()).ok()?;
        data.get("errorKind")?.as_str().map(str::to_owned)
    })
}

/// The error's message alone, without the structured data an ACP error
/// carries after it (`<message>: {...}`).
pub(crate) fn without_error_data(error: &str) -> &str {
    error
        .match_indices('{')
        .find(|(start, _)| {
            serde_json::from_str::<Value>(error[*start..].trim_end())
                .is_ok_and(|data| data.is_object())
        })
        .map_or(error, |(start, _)| {
            error[..start].trim_end().trim_end_matches(':').trim_end()
        })
}

/// When the limit lifts, if the adapter said: the `resets ...` phrase in the
/// message, never in the structured data after it. Bounded, because it is
/// quoted back.
fn usage_limit_resets(error: &str) -> Option<String> {
    let message = without_error_data(error);
    let after = &message[message.find("resets ")? + "resets ".len()..];
    let phrase = after
        .split(['{', '\n'])
        .next()?
        .trim()
        .trim_end_matches(':')
        .trim();
    (!phrase.is_empty() && phrase.chars().count() <= 60).then(|| phrase.to_owned())
}

/// Say that the agent's own account is out of quota, rather than that it broke.
///
/// A coding agent that hits its usage or rate limit reports it as an internal
/// error, which `adapter_failure_message` framed as a fault and answered with
/// "check that it runs on its own in a terminal" -- advice that does nothing
/// for a quota. The run is safe to try again once the limit lifts, and the
/// person can also move the teammate to another runtime meanwhile.
///
/// Returns `None` unless the adapter reported one of `USAGE_LIMIT_KINDS`.
pub(crate) fn usage_limit_message(harness: &str, error: &str) -> Option<String> {
    let kind = adapter_error_kind(error)?;
    if !USAGE_LIMIT_KINDS.contains(&kind.as_str()) {
        return None;
    }
    let when = usage_limit_resets(error).map_or_else(
        || "Try again once it resets".to_owned(),
        |when| format!("It resets {when}; try again after that"),
    );
    Some(format!(
        "{harness} has reached its usage limit on this computer. \
         {when}, or switch this teammate to another runtime."
    ))
}

/// Frame an adapter failure so it says which agent, and where to look.
///
/// Adapters report their own internals and the Agent Host forwarded them
/// untouched: `Internal error: OpenCode service failure: {"service":
/// "session"}` names no agent, points nowhere, and reads like a defect in
/// Lemma. This does not try to interpret the failure — guessing would bury the
/// one line that explains it — it just says whose failure it is and where the
/// detail lives.
///
/// Returns `None` for anything that is not an adapter's internal error, so
/// ordinary messages ("run deadline elapsed") stay exactly as they are.
///
/// An agent that simply dies is the same thing to a person: it went wrong on
/// their computer and the place to find out why is a terminal. It did not read
/// as one here, because it does not report itself -- there is no JSON-RPC
/// error to forward, only an exit status. Since this host took ownership of the
/// child process, that arrives as "Process exited with ...", and a crash
/// mid-answer was framed as a bare failure with nothing to act on. The browser
/// journey that drives a crashing adapter is what noticed.
pub(crate) fn adapter_failure_message(harness: &str, error: &str) -> Option<String> {
    let normalized = error.to_ascii_lowercase();
    let is_adapter_internal = normalized.contains("internal error")
        || normalized.contains("service failure")
        || normalized.contains("\"service\"")
        || normalized.starts_with("process exited with");
    if !is_adapter_internal {
        return None;
    }
    Some(format!(
        "{harness} encountered an error on this computer. \
         Check that it runs on its own in a terminal, then try again. \
         Its own error was: {}",
        error.trim()
    ))
}

/// Say that an agent did not start in time, rather than that it is broken.
///
/// A start-up that ran out of time -- the host's own setup deadline, or a
/// timeout the agent reported while opening its session -- is what a busy
/// computer, or several conversations started at once, produce. The driver has
/// already tried it a second time. Framing it as "encountered an error, check
/// that it runs in a terminal" sent people to debug an agent that works,
/// when sending the message again is what fixes it.
///
/// Only for a run that failed before its prompt went out; nothing was asked of
/// the agent, so trying again cannot duplicate anything.
pub(crate) fn start_timeout_message(harness: &str, error: &str) -> Option<String> {
    if !crate::acp::is_transient_start_failure(error) {
        return None;
    }
    Some(format!(
        "{harness} did not start in time on this computer, even on a second try. \
         This is usually because the computer is busy or several conversations \
         started at once; send the message again in a moment. \
         Its own error was: {}",
        error.trim()
    ))
}

impl TargetWorker {
    /// Bring the published harnesses up to date, then wait if there are none.
    ///
    /// Two jobs, and the first is the one that is easy to miss. A publish
    /// lands in a channel, and a command can arrive before the loop drains
    /// it; judged then, `handle_start` would compare the command against the
    /// harnesses this host held before that publish. Lemma mints commands
    /// against the revision it was just told, which is precisely the one still
    /// in the channel, so a run naming the newest revision would be rejected
    /// as superseded by an older one.
    ///
    /// The second job is the original one: the first commands can arrive
    /// before the first publish, and rejecting those as `HARNESS_NOT_FOUND` is
    /// permanent and wrong — the machine has the agent, it just has not said
    /// so yet.
    ///
    /// Only ever called when a command is in hand: the heartbeat must never
    /// wait on discovery, which is why publishing runs off the worker loop.
    pub(crate) async fn sync_harnesses_for_commands(&mut self) {
        self.drain_published();
        if !self.harnesses.is_empty() {
            return;
        }
        // Ask, rather than only wait. Arriving here means a command needs a
        // harness we have not published, which is exactly the moment to try
        // again — waiting alone would sit out whatever remains of the retry or
        // refresh interval and then reject the command for nothing.
        self.refresh_harnesses();
        self.refresh_due = std::time::Instant::now() + HARNESS_REFRESH_INTERVAL;

        let deadline = tokio::time::Instant::now() + FIRST_HARNESS_WAIT;
        while self.harnesses.is_empty() {
            match tokio::time::timeout_at(deadline, self.probed.1.recv()).await {
                Ok(Some(Some(published))) => self.store_published(published),
                // A publish failed while we were waiting. Retry within the
                // deadline we are already holding rather than giving up on it.
                Ok(Some(None)) => {
                    self.refresh_due = std::time::Instant::now() + HARNESS_RETRY_INTERVAL;
                    tokio::time::sleep(HARNESS_RETRY_INTERVAL).await;
                    self.refresh_harnesses();
                }
                Ok(None) => return,
                Err(_) => {
                    tracing::warn!("no harnesses published yet; the command will be rejected");
                    return;
                }
            }
        }
    }

    /// Discover and probe what this machine can run, then publish it.
    ///
    /// Spawns the work and returns at once, so the host's heartbeat -- the link
    /// loop's `control` frame -- never waits on it. Probing is slow: every
    /// probe spawns the agent, runs an ACP `initialize` and `session/new`, and
    /// waits up to 20s. The probes run concurrently rather than one after
    /// another, and the result is published once, after probing, so the
    /// machine is online before its agents appear.
    pub(crate) fn refresh_harnesses(&mut self) {
        if self
            .probe_task
            .as_ref()
            .is_some_and(|task| !task.is_finished())
        {
            // Coalesce refresh requests while a probe is still running. A
            // changed installation is checked once more after it completes.
            self.reprobe_requested.store(true, Ordering::SeqCst);
            return;
        }
        let mut link = self.link.clone();
        let sender = self.probed.0.clone();
        // Probes a scheduled refresh may reuse. None when something said the
        // agents may have changed.
        let reusable: HashMap<String, ProbedHarness> = if self.force_probe {
            HashMap::new()
        } else {
            self.probes.clone()
        };
        self.force_probe = false;
        // Everything the spawned work needs, taken before the task is built:
        // it outlives this borrow of `self`.
        let manifest = self.manifest.clone();
        let driver = Arc::clone(&self.driver);
        let probe_root = self.paths.root.join("probe");
        let discover_manifest = manifest.clone();
        // What is published right now, so a probe can say whether it actually
        // changed anything. The obvious comparison — against the revision the
        // snapshot arrived with — is not that: discovery has not run the ACP
        // probe yet, so its snapshot carries no `config_options` and hashes to
        // something the host has never published. Every probe therefore
        // reported `revision_changed=true`, including the three consecutive
        // ones that produced a byte-identical `opencode@4a03aaa4`.
        let published_revisions: HashMap<String, String> = self
            .harnesses
            .values()
            .map(|harness| (harness.harness_key.clone(), harness.config_revision.clone()))
            .collect();
        let build_probes = move |discovered: Vec<HarnessSnapshot>| {
            discovered.into_iter().map(move |mut snapshot| {
                let manifest = manifest.clone();
                let driver = Arc::clone(&driver);
                let scratch = probe_root.join(&snapshot.harness_key);
                let published_revision = published_revisions.get(&snapshot.harness_key).cloned();
                let previous = reusable.get(&snapshot.harness_key).cloned();
                async move {
                    if snapshot.health != HarnessHealth::Ready {
                        return snapshot;
                    }
                    if let Some(previous) = previous.filter(|previous| {
                        previous.ready
                            && previous.adapter_version == snapshot.adapter_version
                            && previous.upstream_version == snapshot.upstream_version
                    }) {
                        snapshot.config_options = previous.config_options;
                        snapshot.capabilities = previous.capabilities;
                        snapshot.config_revision = snapshot.revision();
                        tracing::debug!(
                            harness = %snapshot.harness_key,
                            outcome = "reused",
                            "harness probe skipped; nothing about the agent changed"
                        );
                        return snapshot;
                    }
                    let Ok(adapter) = manifest.resolve(&snapshot.harness_key) else {
                        tracing::info!(
                            harness = %snapshot.harness_key,
                            outcome = "unresolved",
                            "harness probe skipped"
                        );
                        return snapshot;
                    };
                    let started = std::time::Instant::now();
                    match tokio::time::timeout(
                        Duration::from_secs(20),
                        driver.probe(adapter, scratch),
                    )
                    .await
                    {
                        Ok(Ok(probe)) => {
                            snapshot.config_options = probe.config_options;
                            snapshot.capabilities = capabilities_from_acp(&probe.capabilities);
                            snapshot.capabilities.steering = probe.steering;
                            snapshot.config_revision = snapshot.revision();
                            tracing::info!(
                                harness = %snapshot.harness_key,
                                outcome = "ready",
                                elapsed_ms = started.elapsed().as_millis(),
                                models = model_option_count(&snapshot.config_options),
                                revision_changed = published_revision
                                    .as_deref()
                                    .is_none_or(|published| {
                                        published != snapshot.config_revision
                                    }),
                                revision = %short_revision(&snapshot.config_revision),
                                auth_methods = %probe.auth_methods,
                                "harness probe finished"
                            );
                        }
                        Ok(Err(error)) => {
                            let raw = error.to_string();
                            // An agent that is installed but not signed in is a
                            // different thing from one that could not start, and
                            // the workspace already knows how to say so —
                            // "Sign-in needed", with the fix. It just never got
                            // told, because every probe failure looked alike.
                            if let Some(hint) = authentication_hint(&snapshot.display_name, &raw) {
                                snapshot.health = HarnessHealth::AuthRequired;
                                snapshot.stale_reason = Some(hint);
                            } else {
                                snapshot.health = HarnessHealth::ProbeFailed;
                                snapshot.stale_reason = Some(redact_error(&raw));
                            }
                            tracing::info!(
                                harness = %snapshot.harness_key,
                                outcome = ?snapshot.health,
                                elapsed_ms = started.elapsed().as_millis(),
                                detail = %redact_error(&raw),
                                "harness probe finished"
                            );
                        }
                        Err(_) => {
                            snapshot.health = HarnessHealth::ProbeFailed;
                            snapshot.stale_reason = Some("ACP probe timed out".to_owned());
                            tracing::info!(
                                harness = %snapshot.harness_key,
                                outcome = "timeout",
                                elapsed_ms = started.elapsed().as_millis(),
                                "harness probe finished"
                            );
                        }
                    }
                    snapshot
                }
            })
        };
        // Spawned, never awaited. Discovery runs each adapter's binary just to
        // read its version, and probing then opens a whole ACP session per
        // adapter. Doing either before connecting left the host with no
        // heartbeat for 47 seconds, so the workspace called a working machine
        // OFFLINE and refused to bind a profile to it.
        //
        // Published exactly once, after probing. An earlier revision published
        // the unprobed snapshots first so the agents would appear sooner — but
        // an unprobed snapshot has no `config_options`, and publishing it
        // *replaced* the probed ones. Every saved `config_selections` key then
        // failed validation as "unknown configuration selection". Getting the
        // machine online is what the link does; the harnesses can wait for
        // their probe.
        self.probe_task = Some(OwnedTask(tokio::spawn(async move {
            let discovered = discover_manifest.discover();
            let enriched = futures_util::future::join_all(build_probes(discovered)).await;
            let probes = enriched
                .iter()
                .map(|snapshot| {
                    (
                        snapshot.harness_key.clone(),
                        ProbedHarness {
                            capabilities: snapshot.capabilities.clone(),
                            config_options: snapshot.config_options.clone(),
                            adapter_version: snapshot.adapter_version.clone(),
                            upstream_version: snapshot.upstream_version.clone(),
                            ready: snapshot.health == HarnessHealth::Ready,
                        },
                    )
                })
                .collect();
            // Logged before the request, and again with its outcome, because a
            // publish that never returns is indistinguishable in a log from one
            // that was never attempted -- and "was this host even trying?" is
            // the first question asked of a machine whose agents never answer.
            let attempted = enriched
                .iter()
                .map(|snapshot| {
                    format!(
                        "{}={:?}@{}",
                        snapshot.harness_key,
                        snapshot.health,
                        short_revision(&snapshot.config_revision)
                    )
                })
                .collect::<Vec<_>>()
                .join(" ");
            // Read before the marker is stripped, and before `enriched` is
            // handed to the publish that consumes it.
            let retry_soon = enriched.iter().any(|snapshot| {
                snapshot
                    .stale_reason
                    .as_deref()
                    .is_some_and(crate::adapters::reason_is_transient)
            });
            let enriched = enriched
                .into_iter()
                .map(|mut snapshot| {
                    if let Some(reason) = snapshot.stale_reason.take() {
                        snapshot.stale_reason =
                            Some(crate::adapters::reason_without_marker(&reason).to_owned());
                    }
                    snapshot
                })
                .collect::<Vec<_>>();
            tracing::info!(harnesses = %attempted, retry_soon, "publishing probed harnesses");
            // Probing does not need Lemma, so it may finish before the link is
            // up. Wait for one, but not for ever: a publish that never lands
            // is retried on the short interval rather than holding every
            // later refresh behind it.
            let Ok(Some(handle)) = tokio::time::timeout(PUBLISH_LINK_WAIT, link.wait()).await
            else {
                tracing::warn!("no link to publish probed harnesses on; will retry");
                let _ = sender.send(None);
                return;
            };
            match handle.publish_harnesses(enriched).await {
                Ok(published) => {
                    let accepted = published
                        .iter()
                        .map(|harness| {
                            format!(
                                "{}@{}",
                                harness.harness_key,
                                short_revision(&harness.config_revision)
                            )
                        })
                        .collect::<Vec<_>>()
                        .join(" ");
                    tracing::info!(harnesses = %accepted, "published probed harnesses");
                    let _ = sender.send(Some(ProbedHarnesses {
                        published,
                        probes,
                        retry_soon,
                    }));
                }
                Err(error) => {
                    tracing::warn!(%error, "publishing probed harnesses failed");
                    // Tell the loop, so it can try again soon. Without this the
                    // next attempt is a full refresh interval away and every
                    // command in between is rejected for referencing a harness
                    // this host never got to publish.
                    let _ = sender.send(None);
                }
            }
        })));
    }

    pub(crate) fn store_published(&mut self, probed: ProbedHarnesses) {
        self.harnesses = probed
            .published
            .into_iter()
            .map(|harness| (harness.id, harness))
            .collect();
        self.probes = probed.probes;
    }
}
