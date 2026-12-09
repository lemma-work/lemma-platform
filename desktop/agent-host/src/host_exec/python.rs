//! Persistent Python sessions: one interpreter per session, its namespace
//! kept between `python.execute` calls, as the VM sandbox's
//! `python_session_manager` keeps one.
//!
//! The interpreter is the worker `sandbox_runtime/workspace/python_worker.py`
//! run by the host pack's own Python: Lemma names the command in
//! `interpreter` (the pack is the backend's, which knows where it put it),
//! and this server runs it like any other command -- in the workspace's
//! folder, with the exec-server's scrubbed environment, inside the same
//! Seatbelt confinement, leading its own process group. The worker reads one
//! JSON request per line on stdin and answers one JSON line on stdout.
//!
//! A session that does not exist when it is executed in -- this server
//! restarted, or the worker died -- is started again with an empty namespace,
//! as the VM's is after a restart. A call cut off mid-way (its op deadline
//! passed before the worker answered) leaves the worker owing an answer
//! nobody will read, so the next call replaces that worker rather than read a
//! stale line as its own.

use std::collections::{HashMap, VecDeque};
use std::path::PathBuf;
use std::sync::{Arc, Mutex, PoisonError};
use std::time::Duration;

use serde::Deserialize;
use serde_json::{Value, json};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};

use super::paths::{Leaf, PathPolicy};
use super::wire::{INLINE_DATA_BYTES, OpFailure, kind};
use crate::link::protocol::MAX_MESSAGE_BYTES;

/// What an answer carries besides its output -- the frame, the field names,
/// the operation id twice, `error_name` -- with room to spare.
const ANSWER_OVERHEAD_BYTES: usize = 64 * 1024;
/// The most one output byte grows to on the link: a control character is
/// written `\u0000`.
const WORST_ESCAPE: usize = 6;
/// The most output one execution answers with: at most what rides the link
/// inline, and little enough that even output escaped at its worst still fits
/// one frame, so a large print is clipped rather than turned into an error.
pub const MAX_OUTPUT_LIMIT: usize = {
    let fits = (MAX_MESSAGE_BYTES - ANSWER_OVERHEAD_BYTES) / WORST_ESCAPE;
    if fits < INLINE_DATA_BYTES {
        fits
    } else {
        INLINE_DATA_BYTES
    }
};
/// The longest exception name an answer carries. Code chooses its
/// exception's name -- `type('X' * 1_100_000, (Exception,), {})` is one line --
/// and the worker's output budget does not cover it, so it is clipped here,
/// inside `ANSWER_OVERHEAD_BYTES`, before the answer is kept or sent.
const MAX_ERROR_NAME_BYTES: usize = 1024;
/// How many answers a session keeps, so a retried `python.execute` whose
/// answer was lost gets the same answer rather than running the code twice.
const KEPT_RESULTS: usize = 16;
/// The longest one execution may run when Lemma names no timeout.
const DEFAULT_TIMEOUT: Duration = Duration::from_secs(120);

struct Worker {
    child: tokio::process::Child,
    stdin: tokio::process::ChildStdin,
    stdout: BufReader<tokio::process::ChildStdout>,
    group: Option<i32>,
}

impl Worker {
    /// Kill its whole group: code it ran may have started children.
    fn kill(&mut self) {
        if let Some(pid) = self.group.and_then(rustix::process::Pid::from_raw) {
            let _ = rustix::process::kill_process_group(pid, rustix::process::Signal::KILL);
        }
        let _ = self.child.start_kill();
    }

    fn exited(&mut self) -> bool {
        !matches!(self.child.try_wait(), Ok(None))
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        self.kill();
    }
}

/// Kills a worker's process group when dropped still armed: the exchange
/// with it was cancelled. The worker itself leads the group, so it goes too;
/// the session, still owed an answer, starts a fresh one on its next call.
struct KillOnCancel(Option<i32>);

impl KillOnCancel {
    fn disarm(&mut self) {
        self.0 = None;
    }
}

impl Drop for KillOnCancel {
    fn drop(&mut self) {
        if let Some(pid) = self.0.and_then(rustix::process::Pid::from_raw) {
            let _ = rustix::process::kill_process_group(pid, rustix::process::Signal::KILL);
        }
    }
}

struct Session {
    cwd: PathBuf,
    interpreter: Vec<String>,
    worker: Option<Worker>,
    /// The operation a worker was asked to run and has not answered yet.
    /// Still set when a call starts means the last call was cut off.
    owed: Option<String>,
    results: VecDeque<(String, Value)>,
}

impl Session {
    /// The running worker, started if there is none. `Some(group)` when this
    /// call started one, for the relay to record.
    fn ensure_worker(&mut self) -> Result<Option<i32>, OpFailure> {
        if self.owed.take().is_some() {
            self.worker = None;
        }
        if let Some(worker) = &mut self.worker
            && !worker.exited()
        {
            return Ok(None);
        }
        let worker = spawn(&self.interpreter, &self.cwd)?;
        let group = worker.group;
        self.worker = Some(worker);
        Ok(group)
    }

    fn remember(&mut self, operation: &str, answer: &Value) {
        self.results
            .push_back((operation.to_owned(), answer.clone()));
        while self.results.len() > KEPT_RESULTS {
            self.results.pop_front();
        }
    }
}

fn spawn(interpreter: &[String], cwd: &std::path::Path) -> Result<Worker, OpFailure> {
    let (program, arguments) = interpreter
        .split_first()
        .ok_or_else(|| OpFailure::invalid("interpreter must name a program"))?;
    let environment = super::env::scrub(std::env::vars().collect());
    let mut command = tokio::process::Command::new(program);
    command
        .args(arguments)
        .current_dir(cwd)
        .env_clear()
        .envs(environment)
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::null())
        .process_group(0)
        .kill_on_drop(true);
    let mut child = command
        .spawn()
        .map_err(|error| OpFailure::io(&error, std::path::Path::new(program)))?;
    let stdin = child
        .stdin
        .take()
        .ok_or_else(|| OpFailure::new(kind::IO_ERROR, "the Python worker has no stdin"))?;
    let stdout = child
        .stdout
        .take()
        .ok_or_else(|| OpFailure::new(kind::IO_ERROR, "the Python worker has no stdout"))?;
    let group = child.id().and_then(|pid| i32::try_from(pid).ok());
    Ok(Worker {
        child,
        stdin,
        stdout: BufReader::new(stdout),
        group,
    })
}

#[derive(Deserialize)]
struct SessionParams {
    session_id: String,
    cwd: String,
    interpreter: Vec<String>,
}

#[derive(Deserialize)]
struct EnvironmentEntry {
    name: String,
    value: String,
}

#[derive(Deserialize)]
struct ExecuteParams {
    session_id: String,
    cwd: String,
    interpreter: Vec<String>,
    operation_id: String,
    code: String,
    #[serde(default)]
    environment: Vec<EnvironmentEntry>,
    #[serde(default)]
    output_limit_bytes: Option<usize>,
    /// How long the code may run before the worker is killed and the answer
    /// is `timed_out`. Lemma sends a little less than the op's deadline, so
    /// the answer still arrives.
    #[serde(default)]
    timeout_ms: Option<u64>,
}

fn params<T: serde::de::DeserializeOwned>(value: Value) -> Result<T, OpFailure> {
    serde_json::from_value(value).map_err(|error| OpFailure::invalid(error.to_string()))
}

fn lock<T>(mutex: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

/// One workspace's Python sessions.
#[derive(Clone, Default)]
pub struct PythonSessions {
    sessions: Arc<Mutex<HashMap<String, Arc<tokio::sync::Mutex<Session>>>>>,
}

impl PythonSessions {
    fn session(
        &self,
        policy: &PathPolicy,
        id: &str,
        cwd: &str,
        interpreter: Vec<String>,
    ) -> Result<(Arc<tokio::sync::Mutex<Session>>, bool), OpFailure> {
        if id.is_empty() {
            return Err(OpFailure::invalid("session_id is required"));
        }
        if interpreter.is_empty() {
            return Err(OpFailure::invalid("interpreter must name a program"));
        }
        let cwd = policy.resolve(cwd, Leaf::Follow)?;
        if !cwd.is_dir() {
            return Err(OpFailure::new(
                kind::NOT_A_DIRECTORY,
                format!("{} is not a folder", cwd.display()),
            ));
        }
        let mut sessions = lock(&self.sessions);
        if let Some(existing) = sessions.get(id) {
            return Ok((Arc::clone(existing), false));
        }
        let session = Arc::new(tokio::sync::Mutex::new(Session {
            cwd,
            interpreter,
            worker: None,
            owed: None,
            results: VecDeque::new(),
        }));
        sessions.insert(id.to_owned(), Arc::clone(&session));
        Ok((session, true))
    }

    /// Make a session exist with a running interpreter.
    pub async fn ensure(&self, policy: &PathPolicy, raw: Value) -> Result<Value, OpFailure> {
        let request: SessionParams = params(raw)?;
        let (session, created) = self.session(
            policy,
            &request.session_id,
            &request.cwd,
            request.interpreter,
        )?;
        let mut session = session.lock().await;
        let group = session.ensure_worker()?;
        Ok(json!({ "created": created, "group": group }))
    }

    /// Run code in a session, starting it first if it is not there.
    pub async fn execute(&self, policy: &PathPolicy, raw: Value) -> Result<Value, OpFailure> {
        let request: ExecuteParams = params(raw)?;
        if request.code.is_empty() {
            return Err(OpFailure::invalid("code is required"));
        }
        if request.code.len() > INLINE_DATA_BYTES {
            return Err(OpFailure::new(
                kind::TOO_LARGE,
                format!("at most {INLINE_DATA_BYTES} bytes of code travel in one op"),
            ));
        }
        let (session, _) = self.session(
            policy,
            &request.session_id,
            &request.cwd,
            request.interpreter,
        )?;
        let mut session = session.lock().await;
        if let Some((_, answer)) = session
            .results
            .iter()
            .find(|(operation, _)| *operation == request.operation_id)
        {
            return Ok(answer.clone());
        }
        let group = session.ensure_worker()?;
        let limit = request
            .output_limit_bytes
            .unwrap_or(MAX_OUTPUT_LIMIT)
            .clamp(1, MAX_OUTPUT_LIMIT);
        let line = json!({
            "operation_id": request.operation_id,
            "code": request.code,
            "environment": request.environment.iter().map(|entry| json!({
                "name": entry.name,
                "value": entry.value,
            })).collect::<Vec<_>>(),
            "output_limit_bytes": limit,
        })
        .to_string()
            + "\n";
        let timeout = request
            .timeout_ms
            .map_or(DEFAULT_TIMEOUT, Duration::from_millis);
        session.owed = Some(request.operation_id.clone());
        let worker = session
            .worker
            .as_mut()
            .ok_or_else(|| OpFailure::new(kind::IO_ERROR, "the Python worker did not start"))?;
        // Cut off before the worker answers -- the op's own deadline passed
        // first and this future was dropped -- the code would run on with
        // nobody waiting: kill it now, not at the session's next call.
        let mut cancelled = KillOnCancel(worker.group);
        let exchange = async {
            worker.stdin.write_all(line.as_bytes()).await?;
            worker.stdin.flush().await?;
            let mut answer = String::new();
            worker.stdout.read_line(&mut answer).await?;
            Ok::<String, std::io::Error>(answer)
        };
        let outcome = tokio::time::timeout(timeout, exchange).await;
        cancelled.disarm();
        session.owed = None;
        let mut answer = match outcome {
            Err(_) => {
                // The code is still running: stop it, and the namespace with
                // it. The next call starts a fresh interpreter.
                session.worker = None;
                timed_out(&request.operation_id, timeout)
            }
            Ok(Err(error)) => {
                session.worker = None;
                return Err(OpFailure::new(
                    kind::IO_ERROR,
                    format!("the Python session stopped answering: {error}"),
                ));
            }
            Ok(Ok(line)) if line.trim().is_empty() => {
                session.worker = None;
                return Err(OpFailure::new(
                    kind::IO_ERROR,
                    "the Python session exited; its variables are gone, run the code again",
                ));
            }
            Ok(Ok(line)) => serde_json::from_str::<Value>(&line).map_err(|error| {
                OpFailure::new(
                    kind::IO_ERROR,
                    format!("the Python session answered something unreadable: {error}"),
                )
            })?,
        };
        if answer.get("operation_id").and_then(Value::as_str) != Some(&request.operation_id) {
            session.worker = None;
            return Err(OpFailure::new(
                kind::IO_ERROR,
                "the Python session answered for another operation",
            ));
        }
        bound_error_name(&mut answer);
        // Remembered with its group: a retry of a call whose answer was lost
        // still tells the relay which group to kill when the workspace goes.
        if let (Some(group), Value::Object(fields)) = (group, &mut answer) {
            fields.insert("group".to_owned(), json!(group));
        }
        session.remember(&request.operation_id, &answer);
        Ok(answer)
    }

    /// Stop a session and forget it.
    pub async fn delete(&self, raw: Value) -> Result<Value, OpFailure> {
        #[derive(Deserialize)]
        struct DeleteParams {
            session_id: String,
        }
        let request: DeleteParams = params(raw)?;
        let removed = lock(&self.sessions).remove(&request.session_id);
        let existed = removed.is_some();
        if let Some(session) = removed {
            session.lock().await.worker = None;
        }
        Ok(json!({ "existed": existed }))
    }

    /// Kill every interpreter at once, for a workspace closing.
    pub fn kill_all(&self) {
        let sessions: Vec<_> = lock(&self.sessions)
            .drain()
            .map(|(_, session)| session)
            .collect();
        for session in sessions {
            // A session busy executing is killed when its last holder lets
            // go of it; its group is the relay's to kill meanwhile.
            if let Ok(mut session) = session.try_lock() {
                session.worker = None;
            }
        }
    }
}

/// Clips `error_name` to `MAX_ERROR_NAME_BYTES`, on a character boundary,
/// and says so in `output_truncated`. The state stays what the worker said: a
/// failure keeps its name's start and its message rather than becoming an
/// oversized answer the link would replace with a bare `OP_FAILED`.
fn bound_error_name(answer: &mut Value) {
    let Value::Object(fields) = answer else {
        return;
    };
    let Some(Value::String(name)) = fields.get_mut("error_name") else {
        return;
    };
    if name.len() <= MAX_ERROR_NAME_BYTES {
        return;
    }
    let mut end = MAX_ERROR_NAME_BYTES;
    while !name.is_char_boundary(end) {
        end -= 1;
    }
    name.truncate(end);
    fields.insert("output_truncated".to_owned(), Value::Bool(true));
}

fn timed_out(operation: &str, after: Duration) -> Value {
    json!({
        "operation_id": operation,
        "state": "timed_out",
        "stdout": "",
        "stderr": "",
        "result": null,
        "error_name": "TimeoutError",
        "error_message": format!(
            "the code was still running after {}s and was stopped; the session's variables are gone",
            after.as_secs()
        ),
        "traceback": null,
        "output_truncated": false,
    })
}
