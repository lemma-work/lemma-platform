//! What the download page asks, kept until the way in has used it.

use super::*;
use crate::first_run::{
    first_run_answers_from, forget_first_run, read_first_run, ready_open_waits, write_first_run,
    HOLD_LIMIT, JOB_IDS,
};

#[test]
fn answers_keep_only_what_the_server_takes() {
    let answers = first_run_answers_from(&json!({
        "first_name": "  Ada\u{0007} ",
        "jobs": ["SALES", "ASTRONAUT", "SALES", "FOUNDER", 7],
        "other": "",
        "extra": "ignored",
    }))
    .unwrap();
    assert_eq!(
        answers,
        json!({ "first_name": "Ada", "jobs": ["SALES", "FOUNDER"], "other": "" })
    );
    let long = first_run_answers_from(&json!({ "first_name": "a".repeat(300) })).unwrap();
    assert_eq!(long["first_name"].as_str().unwrap().len(), 100);
}

#[test]
fn nothing_answered_is_refused() {
    assert!(first_run_answers_from(&json!({})).is_err());
    assert!(first_run_answers_from(&json!({ "first_name": "   ", "jobs": [] })).is_err());
    assert!(first_run_answers_from(&json!("Ada")).is_err());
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

/// Read as often as the way in loads, and gone only once it has used them:
/// a reload between the read and the name being saved used to find nothing.
#[test]
fn the_answers_last_until_they_are_forgotten() {
    let support = tempfile::tempdir().unwrap();
    let answers = json!({ "first_name": "Ada", "jobs": ["SALES"], "other": "" });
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
    assert_eq!(read_first_run(support.path()), answers);
    assert_eq!(
        read_first_run(support.path()),
        answers,
        "a second load still finds them"
    );
    forget_first_run(support.path());
    assert_eq!(read_first_run(support.path()), Value::Null);
    assert!(!support.path().join("first-run.json").exists());
    // Forgetting nothing is not an error: the workspace may ask twice.
    forget_first_run(support.path());
}

#[test]
fn a_damaged_file_is_none_and_is_removed() {
    let support = tempfile::tempdir().unwrap();
    std::fs::write(support.path().join("first-run.json"), "{not json").unwrap();
    assert_eq!(read_first_run(support.path()), Value::Null);
    assert!(!support.path().join("first-run.json").exists());
}

/// The shell's own move to the workspace waits while the download page is
/// asking -- and only then, and never for good.
#[test]
fn a_ready_workspace_waits_for_a_question_on_the_splash_and_no_longer() {
    let now = Instant::now();
    let held = Some(now + HOLD_LIMIT);
    assert!(
        ready_open_waits(true, held, now),
        "mid-answer on the splash"
    );
    assert!(!ready_open_waits(true, None, now), "nothing is being asked");
    assert!(
        !ready_open_waits(false, held, now),
        "a hold is about the splash; a workspace on old ports still moves"
    );
    assert!(
        !ready_open_waits(true, Some(now), now),
        "a hold that was never renewed lapses"
    );
    assert!(!ready_open_waits(true, held, now + HOLD_LIMIT));
}

#[test]
fn the_shell_asks_the_hold_before_it_opens_a_ready_workspace() {
    let events = include_str!("../locald_events.rs").replace("\r\n", "\n");
    let opener = function_body(&events, "fn open_workspace_when_needed(");
    let held = opener
        .find("holds_main_window(app)")
        .expect("the ready open consults the first-run hold");
    let opened = opener
        .find("open_app_window(")
        .expect("it opens the workspace");
    assert!(held < opened);
    // The ready event is the only other way in, and it goes through the same
    // function rather than navigating on its own.
    let handler = function_body(&events, "pub(crate) fn handle_locald_event(");
    assert!(handler.contains("open_workspace_when_needed(app, &url)"));
    assert!(!handler.contains("local_auth_url_returning_to("));
    // A lapsed hold opens what the event it held back would have.
    let source = include_str!("../first_run.rs").replace("\r\n", "\n");
    assert!(function_body(&source, "fn watch_hold(").contains("open_ready_workspace(app)"));
    // A rebuilt window starts with no hold; its page holds again if it asks.
    let windowing = include_str!("../windowing.rs").replace("\r\n", "\n");
    assert!(
        function_body(&windowing, "pub(crate) fn rebuild_main_window_for_mode(")
            .contains("set_hold(app, false)")
    );
}

/// Choosing a server is leaving the local setup the answers were for.
#[test]
fn the_answers_go_with_the_local_setup() {
    let connection = include_str!("../connection.rs").replace("\r\n", "\n");
    let set_mode = function_body(&connection, "pub(crate) fn set_mode(");
    assert!(set_mode.contains("if mode != \"local\" {"));
    assert!(set_mode.contains("forget_first_run(&app_support_dir())"));
}

#[test]
fn each_side_may_only_be_reached_by_its_own_page() {
    let source = include_str!("../first_run.rs").replace("\r\n", "\n");
    assert!(
        function_body(&source, "pub(crate) async fn remember_first_run(")
            .contains("require_local_native_window(&window)?;")
    );
    let workspace_side = function_body(&source, "pub(crate) async fn first_run_answers(");
    let guarded = workspace_side
        .find("require_local_settings_caller(&window, &app)?;")
        .expect("the workspace's side is guarded");
    let forgotten = workspace_side
        .find("forget_first_run(")
        .expect("and forgets through the same command");
    assert!(guarded < forgotten, "forgetting is guarded like reading");
    assert!(
        function_body(&source, "pub(crate) async fn hold_first_run_open(")
            .contains("require_splash(&window)?;")
    );
    let splash_only = function_body(&source, "fn require_splash(");
    assert!(splash_only.contains("window.label() != \"main\""));
    assert!(splash_only.contains("!native_splash_url(&url)"));

    let main = include_str!("../../capabilities/main.json").replace("\r\n", "\n");
    let workspace = include_str!("../../capabilities/workspace.json").replace("\r\n", "\n");
    for page_side in [
        "\"allow-remember-first-run\"",
        "\"allow-hold-first-run-open\"",
    ] {
        assert!(main.contains(page_side));
        assert!(!workspace.contains(page_side));
    }
    assert!(workspace.contains("\"allow-first-run-answers\""));
    assert!(!main.contains("\"allow-first-run-answers\""));
    let app = include_str!("../app.rs").replace("\r\n", "\n");
    for command in [
        "first_run::remember_first_run",
        "first_run::hold_first_run_open",
        "first_run::first_run_answers",
    ] {
        assert!(app.contains(command), "{command}");
    }
}

/// A staging file left by a crash does not lend the answers its mode.
///
/// Opening an existing file keeps the permissions it already has, so a
/// leftover written with a default umask would have carried the next answers
/// readable by everyone.
#[cfg(unix)]
#[test]
fn a_leftover_staging_file_does_not_loosen_the_answers() {
    use std::os::unix::fs::PermissionsExt;
    let support = tempfile::tempdir().unwrap();
    let staged = support.path().join("first-run.json.tmp");
    std::fs::write(&staged, "stale").unwrap();
    std::fs::set_permissions(&staged, std::fs::Permissions::from_mode(0o644)).unwrap();

    let answers = json!({ "first_name": "Ada", "jobs": [], "other": "" });
    write_first_run(support.path(), &answers).unwrap();

    let mode = std::fs::metadata(support.path().join("first-run.json"))
        .unwrap()
        .permissions()
        .mode();
    assert_eq!(mode & 0o777, 0o600);
    assert!(!staged.exists());
    assert_eq!(read_first_run(support.path()), answers);
}

/// Saves that overlap leave one whole set of answers, never a torn file.
#[test]
fn overlapping_saves_leave_whole_answers() {
    let support = tempfile::tempdir().unwrap();
    let path = support.path().to_path_buf();
    std::thread::scope(|scope| {
        for round in 0..8 {
            let path = &path;
            scope.spawn(move || {
                let jobs = if round % 2 == 0 {
                    json!(["SALES"])
                } else {
                    json!([])
                };
                write_first_run(
                    path,
                    &json!({ "first_name": "Ada", "jobs": jobs, "other": "" }),
                )
                .unwrap();
            });
        }
    });
    let taken = read_first_run(support.path());
    assert_eq!(taken["first_name"], "Ada", "{taken}");
}
