//! What the download page asks, kept until the way in takes it.

use super::*;
use crate::first_run::{first_run_answers_from, take_first_run, write_first_run, JOB_IDS};

#[test]
fn answers_keep_only_what_the_server_takes() {
    let answers = first_run_answers_from(&json!({
        "first_name": "  Deepak\u{0007} ",
        "jobs": ["SALES", "ASTRONAUT", "SALES", "FOUNDER", 7],
        "other": "",
        "extra": "ignored",
    }))
    .unwrap();
    assert_eq!(
        answers,
        json!({ "first_name": "Deepak", "jobs": ["SALES", "FOUNDER"], "other": "" })
    );
    let long = first_run_answers_from(&json!({ "first_name": "a".repeat(300) })).unwrap();
    assert_eq!(long["first_name"].as_str().unwrap().len(), 100);
}

#[test]
fn nothing_answered_is_refused() {
    assert!(first_run_answers_from(&json!({})).is_err());
    assert!(first_run_answers_from(&json!({ "first_name": "   ", "jobs": [] })).is_err());
    assert!(first_run_answers_from(&json!("Deepak")).is_err());
}

#[test]
fn the_jobs_are_the_servers() {
    let frontend =
        include_str!("../../../lemma-frontend/src/arrival/work.ts").replace("\r\n", "\n");
    for job in JOB_IDS {
        assert!(
            frontend.contains(&format!("{{ id: \"{job}\"")),
            "{job} is not a job the way in offers"
        );
    }
}

#[test]
fn the_answers_are_taken_once() {
    let support = tempfile::tempdir().unwrap();
    let answers = json!({ "first_name": "Deepak", "jobs": ["SALES"], "other": "" });
    write_first_run(support.path(), &answers).unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let mode = std::fs::metadata(support.path().join("first-run.json"))
            .unwrap()
            .permissions()
            .mode();
        assert_eq!(mode & 0o777, 0o600, "readable by its owner alone");
    }
    assert_eq!(take_first_run(support.path()), answers);
    assert_eq!(take_first_run(support.path()), Value::Null);
}

#[test]
fn a_damaged_file_is_none_and_is_removed() {
    let support = tempfile::tempdir().unwrap();
    std::fs::write(support.path().join("first-run.json"), "{not json").unwrap();
    assert_eq!(take_first_run(support.path()), Value::Null);
    assert!(!support.path().join("first-run.json").exists());
}

#[test]
fn each_side_may_only_be_reached_by_its_own_page() {
    let source = include_str!("../first_run.rs").replace("\r\n", "\n");
    assert!(
        function_body(&source, "pub(crate) async fn remember_first_run(")
            .contains("require_local_native_window(&window)?;")
    );
    assert!(
        function_body(&source, "pub(crate) async fn first_run_answers(")
            .contains("require_local_settings_caller(&window, &app)?;")
    );
    let main = include_str!("../../capabilities/main.json").replace("\r\n", "\n");
    assert!(main.contains("\"allow-remember-first-run\""));
    assert!(!main.contains("\"allow-first-run-answers\""));
    let workspace = include_str!("../../capabilities/workspace.json").replace("\r\n", "\n");
    assert!(workspace.contains("\"allow-first-run-answers\""));
    assert!(!workspace.contains("\"allow-remember-first-run\""));
    let app = include_str!("../app.rs").replace("\r\n", "\n");
    assert!(app.contains("first_run::remember_first_run"));
    assert!(app.contains("first_run::first_run_answers"));
}
