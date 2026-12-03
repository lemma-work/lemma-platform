//! What a new local install is asked while it downloads.
//!
//! The way in -- the name, the Lemma saying hello, what you do and its apps --
//! runs in the workspace, and the workspace needs the server, which needs the
//! runtime the first launch spends minutes downloading. So the person used to
//! watch a progress bar and then answer everything after it.
//!
//! Now the download screen asks the two questions that need no server: what
//! to call you, and what you do. This keeps the answers until the workspace
//! has used them:
//!
//! - `remember_first_run`: the bundled download page saves them. Only that
//!   page may (`require_local_native_window`), and only in the shape below.
//! - `hold_first_run_open`: the same page asks the shell not to open the
//!   workspace over a question still being answered. Only the splash in the
//!   main window may, and the hold lapses on its own (`HOLD_LIMIT`).
//! - `first_run_answers`: the local workspace reads them, as often as it
//!   loads, until it says (`forget: true`) it has applied them, and the file
//!   goes. Only this installation's own workspace on its loopback origin may
//!   (`require_local_settings_caller`), like every This Mac command.
//!
//! Read and forgotten separately because the read happens as the way in
//! loads, and a reload or a crash between the read and the name being saved
//! would otherwise have lost the answers with nobody having used them. The
//! file also goes when the setup it belongs to does: choosing Lemma Cloud or
//! another server, and a full reinstall.
//!
//! Nothing here is a secret, but it is about the person, so it is written
//! readable by its owner alone and removed as soon as it has been used.

use super::*;

/// The jobs the way in offers, as the server names them (`Job` on
/// `PUT /users/me/work`, and `JOBS` in `lemma-frontend/src/arrival/work.ts`).
pub(crate) const JOB_IDS: [&str; 9] = [
    "SALES",
    "MARKETING",
    "PRODUCT",
    "FOUNDER",
    "OPERATIONS",
    "HR",
    "PROJECT_MANAGEMENT",
    "ENGINEERING",
    "SUPPORT",
];

/// The longest first name the server keeps.
const NAME_LIMIT: usize = 100;
/// The longest "something else" the server keeps (`OTHER_LIMIT`).
const OTHER_LIMIT: usize = 120;

const FILE_NAME: &str = "first-run.json";

pub(crate) fn first_run_file(support: &Path) -> PathBuf {
    support.join(FILE_NAME)
}

fn clean_text(value: Option<&Value>, limit: usize) -> String {
    let text = value.and_then(Value::as_str).unwrap_or_default();
    let cleaned: String = text
        .chars()
        .filter(|character| !character.is_control())
        .collect::<String>()
        .trim()
        .chars()
        .take(limit)
        .collect();
    cleaned.trim().to_owned()
}

/// The answers in the one shape the workspace reads, or why not.
///
/// A job the server would not know is dropped rather than refused: the page
/// and this list are released together, and a stale one should cost a chip,
/// not the person's name.
pub(crate) fn first_run_answers_from(payload: &Value) -> Result<Value, String> {
    let Some(object) = payload.as_object() else {
        return Err("first-run answers must be an object".into());
    };
    let first_name = clean_text(object.get("first_name"), NAME_LIMIT);
    let other = clean_text(object.get("other"), OTHER_LIMIT);
    let mut jobs: Vec<&str> = Vec::new();
    if let Some(list) = object.get("jobs").and_then(Value::as_array) {
        for job in list.iter().filter_map(Value::as_str) {
            if let Some(known) = JOB_IDS.iter().find(|known| **known == job) {
                if !jobs.contains(known) {
                    jobs.push(known);
                }
            }
        }
    }
    if first_name.is_empty() && jobs.is_empty() && other.is_empty() {
        return Err("nothing was answered".into());
    }
    Ok(json!({ "first_name": first_name, "jobs": jobs, "other": other }))
}

/// One reader or writer at a time. The page saves after each answer without
/// waiting, so two saves can overlap -- and they share one staging file, where
/// the later answer could be overwritten by the earlier.
static ANSWERS: Mutex<()> = Mutex::new(());

pub(crate) fn write_first_run(support: &Path, answers: &Value) -> Result<(), String> {
    use std::io::Write;
    let _one_at_a_time = ANSWERS
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    std::fs::create_dir_all(support).map_err(|error| error.to_string())?;
    let path = first_run_file(support);
    let staged = support.join(format!("{FILE_NAME}.tmp"));
    // Owner-only from the moment it exists, not after it is written: a name
    // is personal, and a default umask makes a new file readable by everyone
    // until a later chmod. A leftover from a crash is removed first, because
    // opening an existing file keeps the mode it already has.
    let _ = std::fs::remove_file(&staged);
    let mut options = std::fs::OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    let mut file = options.open(&staged).map_err(|error| error.to_string())?;
    file.write_all(answers.to_string().as_bytes())
        .map_err(|error| error.to_string())?;
    drop(file);
    std::fs::rename(&staged, &path).map_err(|error| error.to_string())
}

/// The answers, if any: `null` when there are none, or when what is there no
/// longer reads as answers -- and then it is removed, since nothing will ever
/// read it.
pub(crate) fn read_first_run(support: &Path) -> Value {
    let _one_at_a_time = ANSWERS
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    let path = first_run_file(support);
    let Ok(raw) = std::fs::read_to_string(&path) else {
        return Value::Null;
    };
    let answers = serde_json::from_str::<Value>(&raw)
        .ok()
        .and_then(|value| first_run_answers_from(&value).ok());
    if answers.is_none() {
        let _ = std::fs::remove_file(&path);
    }
    answers.unwrap_or(Value::Null)
}

/// The answers have been used, or the setup they belong to is gone.
pub(crate) fn forget_first_run(support: &Path) {
    let _one_at_a_time = ANSWERS
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    let _ = std::fs::remove_file(first_run_file(support));
}

/// How long a hold keeps the workspace from opening without being renewed.
///
/// The page renews it with each question it shows and releases it when the
/// questions end, go, or the page does. This is for a page that can do none of
/// those -- one that hung or crashed mid-question -- so that a broken page
/// costs a long wait rather than a window that never leaves the splash. Long,
/// because cutting somebody off mid-answer is the thing the hold is for.
pub(crate) const HOLD_LIMIT: Duration = Duration::from_secs(10 * 60);

/// Should the shell leave the main window where it is, rather than opening
/// the workspace that just became ready?
///
/// Only over the splash, where the questions are, and only while a hold is in
/// force. The splash opens the workspace itself when the person is done, once
/// the last answer has landed; the shell opening it first is what took the
/// window away mid-answer and let a save land after the workspace had read.
pub(crate) fn ready_open_waits(on_splash: bool, held_until: Option<Instant>, now: Instant) -> bool {
    on_splash && held_until.is_some_and(|until| now < until)
}

/// Is a hold keeping the main window on the splash right now?
pub(crate) fn holds_main_window(app: &AppHandle) -> bool {
    let on_splash = app
        .get_webview("main")
        .and_then(|window| window.url().ok())
        .is_some_and(|url| native_splash_url(&url));
    let held_until = *app.state::<Shell>().first_run_hold.lock_or_recover();
    ready_open_waits(on_splash, held_until, Instant::now())
}

/// Hold, renew or release. A new hold starts the watch that ends it if the
/// page never does.
pub(crate) fn set_hold(app: &AppHandle, holding: bool) {
    let newly_held = {
        let shell: State<Shell> = app.state();
        let mut hold = shell.first_run_hold.lock_or_recover();
        let was_held = hold.is_some();
        *hold = holding.then(|| Instant::now() + HOLD_LIMIT);
        holding && !was_held
    };
    if newly_held {
        let app = app.clone();
        std::thread::spawn(move || watch_hold(&app));
    }
}

/// Sleep until the hold's deadline, following each renewal, and when one is
/// reached unrenewed, release it and open the workspace if it is ready.
fn watch_hold(app: &AppHandle) {
    loop {
        let held_until = *app.state::<Shell>().first_run_hold.lock_or_recover();
        let Some(until) = held_until else {
            return;
        };
        let now = Instant::now();
        if now < until {
            std::thread::sleep(until - now);
            continue;
        }
        {
            let shell: State<Shell> = app.state();
            let mut hold = shell.first_run_hold.lock_or_recover();
            // Renewed between the read above and this lock: keep watching.
            if hold.is_some_and(|current| current != until) {
                continue;
            }
            *hold = None;
        }
        append_install_log("[first-run] the download page held the workspace too long; opening it");
        open_ready_workspace(app);
        return;
    }
}

/// The splash, in the main window, and nothing else.
fn require_splash(window: &Webview) -> Result<(), String> {
    let url = window
        .url()
        .map_err(|error| format!("could not inspect the window: {error}"))?;
    if window.label() != "main" || !native_splash_url(&url) {
        return Err("only Lemma's download page can hold the workspace".into());
    }
    Ok(())
}

#[tauri::command]
/// The download page keeps what it asked while the runtime downloads.
pub(crate) async fn remember_first_run(window: Webview, answers: Value) -> Result<(), String> {
    require_local_native_window(&window)?;
    let answers = first_run_answers_from(&answers)?;
    tauri::async_runtime::spawn_blocking(move || write_first_run(&app_support_dir(), &answers))
        .await
        .map_err(|error| error.to_string())?
}

#[tauri::command]
/// The download page is asking something: do not open the workspace over it.
pub(crate) async fn hold_first_run_open(
    window: Webview,
    app: AppHandle,
    holding: bool,
) -> Result<(), String> {
    require_splash(&window)?;
    set_hold(&app, holding);
    Ok(())
}

#[tauri::command]
/// The way in reads what the download page asked -- or, with `forget`, says
/// it has used them, and they go.
///
/// One command rather than two so that the workspace's grant, and what may
/// call it, stay exactly what they were: the same page, the same guard.
pub(crate) async fn first_run_answers(
    window: Webview,
    app: AppHandle,
    forget: Option<bool>,
) -> Result<Value, String> {
    require_local_settings_caller(&window, &app)?;
    tauri::async_runtime::spawn_blocking(move || {
        let support = app_support_dir();
        if forget == Some(true) {
            forget_first_run(&support);
            Value::Null
        } else {
            read_first_run(&support)
        }
    })
    .await
    .map_err(|error| error.to_string())
}
