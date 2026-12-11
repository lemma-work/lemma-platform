//! The permission mode a Claude Code session runs its turn in, against a
//! scripted agent that moves its mode the way `claude-agent-acp` does.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::time::Duration;

use lemma_agent_host::acp::{AcpCallbacks, AcpDriver, AcpRunRequest, AgentDriver};
use lemma_agent_host::adapters::{AdapterSpec, ResolvedAdapter};
use lemma_agent_host::permissions::PermissionGate;
use lemma_agent_host::protocol::{EventType, JsonMap, RunSpec};
use serde_json::Value;
use tempfile::TempDir;
use uuid::Uuid;

struct Quiet;

impl AcpCallbacks for Quiet {
    fn before_prompt(&self, _provider_session_id: &str) -> anyhow::Result<()> {
        Ok(())
    }

    fn event(
        &self,
        _event_type: EventType,
        _object_id: Option<String>,
        _payload: JsonMap,
    ) -> anyhow::Result<()> {
        Ok(())
    }
}

fn python() -> PathBuf {
    let names = if cfg!(windows) {
        &["python.exe", "python3.exe"][..]
    } else {
        &["python3", "python"][..]
    };
    std::env::split_paths(&std::env::var_os("PATH").unwrap_or_default())
        .find_map(|path| {
            names
                .iter()
                .map(|name| path.join(name))
                .find(|candidate| candidate.is_file())
        })
        .expect("Python is required for the ACP process integration test")
}

/// The scripted agent, under Claude Code's adapter key so the host applies
/// Claude Code's mode preferences to it.
fn claude_code_shaped(log: &Path) -> ResolvedAdapter {
    scripted(log, "auto-mode-fallback")
}

fn scripted(log: &Path, mode: &str) -> ResolvedAdapter {
    let fixture = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("fixtures")
        .join("fake_acp_agent.py");
    ResolvedAdapter {
        spec: AdapterSpec {
            key: "claude-code".into(),
            display_name: "Claude Code".into(),
            adapter_version: "1.0.0".into(),
            command: "python3".into(),
            args: vec![
                fixture.to_string_lossy().into_owned(),
                log.to_string_lossy().into_owned(),
                mode.into(),
            ],
            upstream_command: "python3".into(),
            upstream_version_args: vec!["--version".into()],
            upstream_path_env: None,
            environment: BTreeMap::default(),
            omit_optional_dependencies: false,
            minimum_upstream_version: None,
            distribution: "native".into(),
            artifact_integrity: None,
            license: "test".into(),
        },
        command: python(),
        upstream_command: python(),
        upstream_version: Some("test".into()),
    }
}

fn run(adapter: ResolvedAdapter, cwd: PathBuf, model: &str, selections: JsonMap) -> AcpRunRequest {
    AcpRunRequest {
        adapter,
        agent_environment: BTreeMap::default(),
        own_settings: false,
        lemma_cli_bin: None,
        run_spec: RunSpec {
            agent_run_id: Uuid::new_v4(),
            conversation_id: Uuid::new_v4(),
            harness_id: Uuid::new_v4(),
            profile_revision: "r".into(),
            model_name: Some(model.into()),
            config_selections: selections,
            system_prompt: String::new(),
            prompt: vec![serde_json::json!({"type": "text", "text": "Reply with exactly: OK"})],
            resume_session_id: None,
            workspace_cwd: None,
            repository: None,
            context: JsonMap::new(),
            mcp: Value::Null,
            run_deadline: chrono::Utc::now() + chrono::Duration::minutes(2),
            system_prompt_delivery: None,
            pre_approvals: Vec::new(),
        },
        scratch_directory: cwd,
        mcp_server: None,
        can_load_session: false,
        published_config_options: Vec::new(),
        permissions: PermissionGate::new(),
        permission_timeout: Duration::ZERO,
        cancel: lemma_agent_host::acp::never_cancelled(),
        cancel_grace: Duration::from_secs(5),
        steer: lemma_agent_host::acp::SteerInbox::default(),
    }
}

/// Every `session/set_config_option` the host sent, as `(configId, value)`.
fn writes(log: &Path) -> Vec<(String, String)> {
    std::fs::read_to_string(log)
        .unwrap()
        .lines()
        .map(|line| serde_json::from_str::<Value>(line).unwrap())
        .filter(|message| message["method"] == "session/set_config_option")
        .map(|message| {
            (
                message["params"]["configId"].as_str().unwrap().to_owned(),
                message["params"]["value"].as_str().unwrap().to_owned(),
            )
        })
        .collect()
}

async fn writes_for(model: &str, selections: JsonMap) -> Vec<(String, String)> {
    let directory = TempDir::new().unwrap();
    let log = directory.path().join("messages.jsonl");
    AcpDriver::default()
        .run(
            run(
                claude_code_shaped(&log),
                directory.path().join("run"),
                model,
                selections,
            ),
            std::sync::Arc::new(Quiet),
        )
        .await
        .unwrap();
    writes(&log)
}

/// A session that starts in `auto` stays there: nothing is written to the
/// mode, and the model the run asks for keeps it.
#[tokio::test]
async fn a_session_in_auto_mode_is_left_in_it() {
    assert_eq!(
        writes_for("capable", JsonMap::new()).await,
        [("model".to_owned(), "capable".to_owned())]
    );
}

/// Claude Code leaves `auto` for `acceptEdits` on a model that cannot run
/// `auto`, and keeps `auto` on its list there. The host's reset after the
/// switch writes `auto`, which lands on `acceptEdits` again with a success;
/// the host reads the mode that is in effect and moves on to Manual.
#[tokio::test]
async fn a_model_that_cannot_run_auto_lands_on_manual_not_accept_edits() {
    assert_eq!(
        writes_for("incapable", JsonMap::new()).await,
        [
            ("model".to_owned(), "incapable".to_owned()),
            ("mode".to_owned(), "auto".to_owned()),
            ("mode".to_owned(), "default".to_owned()),
        ]
    );
}

/// A profile that chose `auto` does not get `acceptEdits` on a model that
/// cannot run `auto`: the selection lands there, and the host moves on.
#[tokio::test]
async fn a_profile_that_chose_auto_on_a_model_without_it_lands_on_manual() {
    let mut selections = JsonMap::new();
    selections.insert("mode".to_owned(), Value::from("auto"));
    assert_eq!(
        writes_for("incapable", selections).await,
        [
            ("model".to_owned(), "incapable".to_owned()),
            ("mode".to_owned(), "auto".to_owned()),
            ("mode".to_owned(), "auto".to_owned()),
            ("mode".to_owned(), "default".to_owned()),
        ]
    );
}

/// A mode that stays put is not checked again: Manual chosen on a model
/// without `auto` is written once, after the reset.
#[tokio::test]
async fn a_profile_that_chose_manual_on_a_model_without_auto_gets_manual() {
    let mut selections = JsonMap::new();
    selections.insert("mode".to_owned(), Value::from("default"));
    assert_eq!(
        writes_for("incapable", selections).await,
        [
            ("model".to_owned(), "incapable".to_owned()),
            ("mode".to_owned(), "auto".to_owned()),
            ("mode".to_owned(), "default".to_owned()),
        ]
    );
}

/// A mode the profile chose is written last, so it wins over the host's
/// preference.
#[tokio::test]
async fn a_profile_that_chose_manual_gets_manual() {
    let mut selections = JsonMap::new();
    selections.insert("mode".to_owned(), Value::from("default"));
    assert_eq!(
        writes_for("capable", selections).await,
        [
            ("model".to_owned(), "capable".to_owned()),
            ("mode".to_owned(), "default".to_owned()),
        ]
    );
}

/// An agent that reports a refused mode and offers nothing this host allows
/// in its place has its turn refused, not prompted. Nothing is written, so it
/// is the mode the session opened in that is checked.
#[tokio::test]
async fn a_refused_mode_with_nothing_to_move_to_refuses_the_turn() {
    let directory = TempDir::new().unwrap();
    let log = directory.path().join("messages.jsonl");
    let mut request = run(
        scripted(&log, "refused-mode-only"),
        directory.path().join("run"),
        "unused",
        JsonMap::new(),
    );
    request.run_spec.model_name = None;
    let outcome = AcpDriver::default()
        .run(request, std::sync::Arc::new(Quiet))
        .await;
    let error = outcome.expect_err("the turn is refused");
    assert!(
        format!("{error:#}").contains("danger-full-access"),
        "{error:#}"
    );
    let prompted = std::fs::read_to_string(&log)
        .unwrap()
        .lines()
        .any(|line| line.contains("\"session/prompt\""));
    assert!(!prompted, "the agent was prompted");
}

/// An agent that answers a model switch with no options says nothing about
/// the mode the switch moved it to -- Claude Code's `acceptEdits`, here. The
/// turn is refused rather than run in a mode nobody checked.
#[tokio::test]
async fn a_model_switch_that_reports_nothing_refuses_the_turn() {
    let directory = TempDir::new().unwrap();
    let log = directory.path().join("messages.jsonl");
    let request = run(
        scripted(&log, "auto-mode-fallback-silent"),
        directory.path().join("run"),
        "incapable",
        JsonMap::new(),
    );
    let outcome = AcpDriver::default()
        .run(request, std::sync::Arc::new(Quiet))
        .await;
    let error = outcome.expect_err("the turn is refused");
    assert!(
        format!("{error:#}").contains("permission mode"),
        "{error:#}"
    );
    let prompted = std::fs::read_to_string(&log)
        .unwrap()
        .lines()
        .any(|line| line.contains("\"session/prompt\""));
    assert!(!prompted, "the agent was prompted");
}
