//! What a new local install is asked while it downloads.
//!
//! The way in -- the name, the Lemma saying hello, what you do and its apps --
//! runs in the workspace, and the workspace needs the server, which needs the
//! runtime the first launch spends minutes downloading. So the person used to
//! watch a progress bar and then answer everything after it.
//!
//! Now the download screen asks the two questions that need no server: what
//! to call you, and what you do. This keeps the answers until the workspace
//! can use them:
//!
//! - `remember_first_run`: the bundled download page saves them. Only that
//!   page may (`require_local_native_window`), and only in the shape below.
//! - `first_run_answers`: the local workspace takes them once, and the file
//!   goes. Only this installation's own workspace on its loopback origin may
//!   (`require_local_settings_caller`), like every This Mac command.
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

/// The answers, once: read and removed. `null` when there are none, or when
/// what is there no longer reads as answers.
pub(crate) fn take_first_run(support: &Path) -> Value {
    let _one_at_a_time = ANSWERS
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    let path = first_run_file(support);
    let Ok(raw) = std::fs::read_to_string(&path) else {
        return Value::Null;
    };
    let _ = std::fs::remove_file(&path);
    serde_json::from_str::<Value>(&raw)
        .ok()
        .and_then(|value| first_run_answers_from(&value).ok())
        .unwrap_or(Value::Null)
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
/// The way in takes what the download page asked, once.
pub(crate) async fn first_run_answers(window: Webview, app: AppHandle) -> Result<Value, String> {
    require_local_settings_caller(&window, &app)?;
    tauri::async_runtime::spawn_blocking(move || take_first_run(&app_support_dir()))
        .await
        .map_err(|error| error.to_string())
}
