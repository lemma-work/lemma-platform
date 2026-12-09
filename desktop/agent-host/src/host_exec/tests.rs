//! The exec-server's ops, driven through `ExecServer::handle` as the relay
//! drives them, against real processes and a real filesystem.

use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::{Duration, Instant};

use base64::Engine;
use base64::engine::general_purpose::STANDARD;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

use super::server::{ExecServer, ServerConfig};
use super::wire::{ExecRequest, OpFailure, kind, method};

struct Fixture {
    _directory: tempfile::TempDir,
    server: Arc<ExecServer>,
    root: PathBuf,
    outside: PathBuf,
}

async fn call(server: &ExecServer, method: &str, params: Value) -> Result<Value, OpFailure> {
    server_call(server, method, params, Some(30_000)).await
}

async fn server_call(
    server: &ExecServer,
    method: &str,
    params: Value,
    deadline_ms: Option<u64>,
) -> Result<Value, OpFailure> {
    server
        .handle(ExecRequest {
            id: "1".into(),
            workspace: "w".into(),
            method: method.into(),
            params,
            deadline_ms,
        })
        .await
}

async fn fixture() -> Fixture {
    let directory = tempfile::tempdir().unwrap();
    let base = directory.path().join("lemma");
    let tmp = directory.path().join("tmp");
    let outside = directory.path().join("outside");
    for folder in [&base, &tmp, &outside] {
        std::fs::create_dir_all(folder).unwrap();
    }
    let server = ExecServer::new(ServerConfig {
        root_base: base,
        home: directory.path().to_path_buf(),
        tmp,
    });
    let opened = call(
        &server,
        method::WORKSPACE_OPEN,
        json!({ "slug": "demo", "date": "2026-09-25", "conversation_id": null }),
    )
    .await
    .unwrap();
    let root = PathBuf::from(opened["root"].as_str().unwrap());
    Fixture {
        server,
        root,
        outside: std::fs::canonicalize(outside).unwrap(),
        _directory: directory,
    }
}

fn text(chunks: &Value) -> String {
    chunks
        .as_array()
        .unwrap()
        .iter()
        .map(|chunk| {
            String::from_utf8(STANDARD.decode(chunk["data"].as_str().unwrap()).unwrap()).unwrap()
        })
        .collect()
}

/// Read until the process has exited, gathering everything it wrote.
async fn read_to_exit(server: &ExecServer, process_id: &str) -> (Value, String) {
    let mut after = 0;
    let mut output = String::new();
    let deadline = Instant::now() + Duration::from_secs(20);
    loop {
        let read = call(
            server,
            method::PROCESS_READ,
            json!({ "process_id": process_id, "after_sequence": after, "wait_ms": 2000 }),
        )
        .await
        .unwrap();
        output.push_str(&text(&read["chunks"]));
        after = read["next_sequence"].as_u64().unwrap() - 1;
        if read["state"] != "running" {
            return (read, output);
        }
        assert!(Instant::now() < deadline, "the process never exited");
    }
}

async fn start(server: &ExecServer, params: Value) -> String {
    call(server, method::PROCESS_START, params).await.unwrap()["process_id"]
        .as_str()
        .unwrap()
        .to_owned()
}

#[tokio::test]
async fn a_workspace_opens_at_the_conversation_folder_and_ops_need_it_open() {
    let fixture = fixture().await;
    assert!(fixture.root.ends_with("lemma/c/2026-09-25/demo"));
    assert!(fixture.root.is_dir());
    let error = fixture
        .server
        .handle(ExecRequest {
            id: "1".into(),
            workspace: "never-opened".into(),
            method: method::FILE_STAT.into(),
            params: json!({ "path": "x" }),
            deadline_ms: None,
        })
        .await
        .unwrap_err();
    assert_eq!(error.kind, kind::WORKSPACE_NOT_OPEN);
    let error = call(&fixture.server, "file.shred", json!({}))
        .await
        .unwrap_err();
    assert_eq!(error.kind, kind::INVALID_REQUEST);
}

#[tokio::test]
async fn a_command_runs_in_the_root_with_its_streams_and_exit_code() {
    let fixture = fixture().await;
    let id = start(
        &fixture.server,
        json!({
            "shell_command": "pwd; echo out; echo err >&2; echo $GREETING; exit 3",
            "environment": [{ "name": "GREETING", "value": "hello" }],
        }),
    )
    .await;
    let (last, output) = read_to_exit(&fixture.server, &id).await;
    assert_eq!(last["state"], "exited");
    assert_eq!(last["exit_code"], 3);
    assert!(output.contains(fixture.root.to_str().unwrap()), "{output}");
    assert!(output.contains("out") && output.contains("err") && output.contains("hello"));
    // stderr is its own stream when there is no tty.
    let all = call(
        &fixture.server,
        method::PROCESS_READ,
        json!({ "process_id": id, "after_sequence": 0 }),
    )
    .await
    .unwrap();
    let streams: Vec<_> = all["chunks"]
        .as_array()
        .unwrap()
        .iter()
        .map(|chunk| chunk["stream"].as_str().unwrap().to_owned())
        .collect();
    assert!(streams.contains(&"stderr".to_owned()), "{streams:?}");
    assert_eq!(all["chunks"][0]["sequence"], 1);
}

#[tokio::test]
async fn a_retried_start_finds_the_process_it_already_started() {
    let fixture = fixture().await;
    let params = json!({ "operation_id": "op-1", "argv": ["/bin/sleep", "5"] });
    let first = start(&fixture.server, params.clone()).await;
    let second = start(&fixture.server, params).await;
    assert_eq!(first, second);
    // Addressed by the caller's id, which is what every later op names.
    assert_eq!(first, "op-1");
    let listed = call(&fixture.server, method::PROCESS_LIST, json!({}))
        .await
        .unwrap();
    assert_eq!(listed["processes"].as_array().unwrap().len(), 1);
    assert_eq!(listed["processes"][0]["state"], "running");
    assert_eq!(listed["processes"][0]["command"], "/bin/sleep 5");
    call(
        &fixture.server,
        method::PROCESS_TERMINATE,
        json!({ "process_id": first, "grace_ms": 100 }),
    )
    .await
    .unwrap();
}

#[tokio::test]
async fn a_read_waits_for_output_instead_of_returning_empty() {
    let fixture = fixture().await;
    let id = start(
        &fixture.server,
        json!({ "shell_command": "sleep 0.3; echo late; sleep 5" }),
    )
    .await;
    let started = Instant::now();
    let read = call(
        &fixture.server,
        method::PROCESS_READ,
        json!({ "process_id": id, "after_sequence": 0, "wait_ms": 10_000 }),
    )
    .await
    .unwrap();
    assert!(text(&read["chunks"]).contains("late"));
    assert!(started.elapsed() < Duration::from_secs(4));
    assert_eq!(read["state"], "running");
    call(
        &fixture.server,
        method::PROCESS_TERMINATE,
        json!({ "process_id": id, "grace_ms": 100 }),
    )
    .await
    .unwrap();
}

#[tokio::test]
async fn terminate_reaches_children_that_outlive_the_leader() {
    let fixture = fixture().await;
    let pid_file = fixture.root.join("child.pid");
    let id = start(
        &fixture.server,
        json!({
            "shell_command": format!(
                "trap '' TERM; sleep 60 & echo $! > {}; wait",
                pid_file.display()
            ),
        }),
    )
    .await;
    let deadline = Instant::now() + Duration::from_secs(5);
    while !pid_file.exists()
        || std::fs::read_to_string(&pid_file)
            .unwrap()
            .trim()
            .is_empty()
    {
        assert!(Instant::now() < deadline, "the child never started");
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    let child: i32 = std::fs::read_to_string(&pid_file)
        .unwrap()
        .trim()
        .parse()
        .unwrap();
    call(
        &fixture.server,
        method::PROCESS_TERMINATE,
        json!({ "process_id": id, "grace_ms": 200 }),
    )
    .await
    .unwrap();
    let (last, _) = read_to_exit(&fixture.server, &id).await;
    assert_eq!(last["state"], "killed");
    let child = rustix::process::Pid::from_raw(child).unwrap();
    let deadline = Instant::now() + Duration::from_secs(5);
    while rustix::process::test_kill_process(child).is_ok() {
        assert!(Instant::now() < deadline, "the background child survived");
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
}

#[tokio::test]
async fn output_past_the_limit_is_dropped_from_the_front_and_says_where() {
    let fixture = fixture().await;
    let id = start(
        &fixture.server,
        json!({
            "shell_command": "for i in $(seq 1 200); do echo line-$i; sleep 0.001; done",
            "output_limit_bytes": 256,
        }),
    )
    .await;
    read_to_exit(&fixture.server, &id).await;
    let all = call(
        &fixture.server,
        method::PROCESS_READ,
        json!({ "process_id": id, "after_sequence": 0 }),
    )
    .await
    .unwrap();
    let truncated = all["truncated_before_sequence"].as_u64().unwrap();
    assert!(truncated > 1);
    assert_eq!(all["chunks"][0]["sequence"].as_u64().unwrap(), truncated);
    assert!(text(&all["chunks"]).ends_with("line-200\n"));
    assert!(text(&all["chunks"]).len() <= 256);
}

#[tokio::test]
async fn a_tty_process_has_a_terminal_takes_input_and_resizes() {
    let fixture = fixture().await;
    let id = start(
        &fixture.server,
        json!({
            "shell_command": "tty; read line; echo got:$line; stty size",
            "tty": { "rows": 24, "cols": 80 },
        }),
    )
    .await;
    call(
        &fixture.server,
        method::PROCESS_RESIZE,
        json!({ "process_id": id, "rows": 40, "cols": 100 }),
    )
    .await
    .unwrap();
    call(
        &fixture.server,
        method::PROCESS_INPUT,
        json!({ "process_id": id, "data": STANDARD.encode("hello\n") }),
    )
    .await
    .unwrap();
    let (last, output) = read_to_exit(&fixture.server, &id).await;
    assert_eq!(last["exit_code"], 0, "{output}");
    assert!(output.contains("/dev/"), "{output}");
    assert!(output.contains("got:hello"), "{output}");
    assert!(output.contains("40 100"), "{output}");
    let error = call(
        &fixture.server,
        method::PROCESS_RESIZE,
        json!({ "process_id": "nope", "rows": 1, "cols": 1 }),
    )
    .await
    .unwrap_err();
    assert_eq!(error.kind, kind::PROCESS_NOT_FOUND);
}

fn digest(data: &[u8]) -> String {
    format!("sha256:{}", hex::encode(Sha256::digest(data)))
}

#[tokio::test]
async fn a_chunked_upload_lands_whole_and_verified() {
    let fixture = fixture().await;
    let path = fixture.root.join("deep/dir/file.txt");
    let path = path.to_str().unwrap();
    let first = call(
        &fixture.server,
        method::FILE_WRITE,
        json!({ "path": path, "upload_id": "u1", "offset": 0, "data": STANDARD.encode("hello "), "final": false }),
    )
    .await
    .unwrap();
    assert_eq!(first, json!({}));
    // Nobody reading the path sees half a file.
    assert!(!Path::new(path).exists());
    let stat = call(
        &fixture.server,
        method::FILE_WRITE,
        json!({
            "path": path, "upload_id": "u1", "offset": 6, "data": STANDARD.encode("world"),
            "final": true, "expected_sha256": digest(b"hello world"),
        }),
    )
    .await
    .unwrap();
    assert_eq!(std::fs::read_to_string(path).unwrap(), "hello world");
    assert_eq!(stat["sha256"], digest(b"hello world"));
    assert_eq!(stat["kind"], "file");
    assert_eq!(stat["size_bytes"], 11);
    let listed = std::fs::read_dir(Path::new(path).parent().unwrap())
        .unwrap()
        .count();
    assert_eq!(listed, 1, "the temporary was left behind");

    let read = call(
        &fixture.server,
        method::FILE_READ,
        json!({ "path": path, "offset": 6, "length": 3 }),
    )
    .await
    .unwrap();
    assert_eq!(
        STANDARD.decode(read["data"].as_str().unwrap()).unwrap(),
        b"wor"
    );
    assert_eq!(read["eof"], false);
    let read = call(
        &fixture.server,
        method::FILE_READ,
        json!({ "path": path, "offset": 6, "length": 100 }),
    )
    .await
    .unwrap();
    assert_eq!(read["eof"], true);
    let error = call(
        &fixture.server,
        method::FILE_READ,
        json!({ "path": path, "length": 2 * 1024 * 1024 }),
    )
    .await
    .unwrap_err();
    assert_eq!(error.kind, kind::TOO_LARGE);
}

#[tokio::test]
async fn a_digest_mismatch_leaves_nothing_behind() {
    let fixture = fixture().await;
    let path = fixture.root.join("file.txt");
    std::fs::write(&path, "original").unwrap();
    let error = call(
        &fixture.server,
        method::FILE_WRITE,
        json!({
            "path": path, "upload_id": "u2", "data": STANDARD.encode("changed"),
            "final": true, "expected_sha256": digest(b"something else"),
        }),
    )
    .await
    .unwrap_err();
    assert_eq!(error.kind, kind::DIGEST_MISMATCH);
    assert_eq!(std::fs::read_to_string(&path).unwrap(), "original");
    assert_eq!(std::fs::read_dir(&fixture.root).unwrap().count(), 1);
}

#[tokio::test]
async fn an_abandoned_upload_is_swept() {
    let uploads = super::files::Uploads::default();
    let directory = tempfile::tempdir().unwrap();
    let policy = super::paths::PathPolicy::new(directory.path(), directory.path(), &[]).unwrap();
    super::files::file_write(
        &policy,
        &uploads,
        json!({ "path": "big.bin", "upload_id": "u3", "data": STANDARD.encode("part"), "final": false }),
    )
    .await
    .unwrap();
    assert_eq!(std::fs::read_dir(directory.path()).unwrap().count(), 1);
    uploads.sweep(super::files::UPLOAD_TTL);
    assert_eq!(std::fs::read_dir(directory.path()).unwrap().count(), 1);
    uploads.sweep(Duration::ZERO);
    assert_eq!(std::fs::read_dir(directory.path()).unwrap().count(), 0);
}

#[tokio::test]
async fn folders_are_made_listed_moved_and_deleted() {
    let fixture = fixture().await;
    let server = &fixture.server;
    call(server, method::FILE_MKDIR, json!({ "path": "a/b/c" }))
        .await
        .unwrap();
    std::fs::write(fixture.root.join("a/b/c/x.txt"), "x").unwrap();
    let listed = call(server, method::FILE_LIST, json!({ "path": "a/b/c" }))
        .await
        .unwrap();
    assert_eq!(listed["entries"].as_array().unwrap().len(), 1);
    assert_eq!(listed["entries"][0]["kind"], "file");
    let stat = call(server, method::FILE_STAT, json!({ "path": "a" }))
        .await
        .unwrap();
    assert_eq!(stat["kind"], "directory");
    call(
        server,
        method::FILE_MOVE,
        json!({ "source": "a/b/c/x.txt", "destination": "moved/y.txt" }),
    )
    .await
    .unwrap();
    assert!(fixture.root.join("moved/y.txt").exists());
    let error = call(server, method::FILE_DELETE, json!({ "path": "a" }))
        .await
        .unwrap_err();
    assert_eq!(error.kind, kind::IS_A_DIRECTORY);
    let deleted = call(
        server,
        method::FILE_DELETE,
        json!({ "path": "a", "recursive": true }),
    )
    .await
    .unwrap();
    assert_eq!(deleted["existed"], true);
    let deleted = call(server, method::FILE_DELETE, json!({ "path": "a" }))
        .await
        .unwrap();
    assert_eq!(deleted["existed"], false);
    let error = call(server, method::FILE_STAT, json!({ "path": "a" }))
        .await
        .unwrap_err();
    assert_eq!(error.kind, kind::NOT_FOUND);
}

#[tokio::test]
async fn nothing_outside_the_workspace_is_reachable_by_path_dot_dot_or_link() {
    let fixture = fixture().await;
    let server = &fixture.server;
    std::fs::write(fixture.outside.join("secret"), "s").unwrap();
    std::os::unix::fs::symlink(&fixture.outside, fixture.root.join("escape")).unwrap();
    let outside = fixture.outside.join("secret");
    for (method, params) in [
        (method::FILE_READ, json!({ "path": outside })),
        (
            method::FILE_READ,
            json!({ "path": "../../../../outside/secret" }),
        ),
        (method::FILE_READ, json!({ "path": "escape/secret" })),
        (
            method::FILE_WRITE,
            json!({ "path": "escape/new", "upload_id": "u", "data": "", "final": true }),
        ),
        (method::FILE_MKDIR, json!({ "path": "escape/dir" })),
        (
            method::FILE_DELETE,
            json!({ "path": outside, "recursive": true }),
        ),
        (
            method::SECRET_DELIVER,
            json!({ "path": "escape/key", "data": STANDARD.encode("k") }),
        ),
        (
            method::PROCESS_START,
            json!({ "shell_command": "true", "cwd": fixture.outside }),
        ),
    ] {
        let error = call(server, method, params.clone()).await.unwrap_err();
        assert_eq!(error.kind, kind::OUTSIDE_WORKSPACE, "{method} {params}");
    }
    assert!(!fixture.outside.join("new").exists());
    assert!(fixture.outside.join("secret").exists());
    // The link itself is the workspace's, and can go.
    let deleted = call(server, method::FILE_DELETE, json!({ "path": "escape" }))
        .await
        .unwrap();
    assert_eq!(deleted["existed"], true);
    assert!(fixture.outside.join("secret").exists());
}

#[tokio::test]
async fn a_secret_is_owner_only() {
    use std::os::unix::fs::PermissionsExt;
    let fixture = fixture().await;
    call(
        &fixture.server,
        method::SECRET_DELIVER,
        json!({ "path": "creds/token", "data": STANDARD.encode("t0k3n") }),
    )
    .await
    .unwrap();
    let file = fixture.root.join("creds/token");
    assert_eq!(std::fs::read_to_string(&file).unwrap(), "t0k3n");
    let mode = |path: &Path| std::fs::metadata(path).unwrap().permissions().mode() & 0o777;
    assert_eq!(mode(&file), 0o600);
    assert_eq!(mode(&fixture.root.join("creds")), 0o700);
}

#[tokio::test]
async fn closing_a_workspace_kills_what_runs_in_it() {
    let fixture = fixture().await;
    let id = start(&fixture.server, json!({ "argv": ["/bin/sleep", "60"] })).await;
    let listed = call(&fixture.server, method::PROCESS_LIST, json!({}))
        .await
        .unwrap();
    assert_eq!(listed["processes"][0]["process_id"], id);
    call(&fixture.server, method::WORKSPACE_CLOSE, json!({}))
        .await
        .unwrap();
    let error = call(&fixture.server, method::PROCESS_LIST, json!({}))
        .await
        .unwrap_err();
    assert_eq!(error.kind, kind::WORKSPACE_NOT_OPEN);
}

#[tokio::test]
async fn two_tries_of_one_start_arriving_together_start_one_process() {
    let fixture = fixture().await;
    let params = json!({ "operation_id": "op-twice", "argv": ["/bin/sleep", "5"] });
    let (first, second) = tokio::join!(
        call(&fixture.server, method::PROCESS_START, params.clone()),
        call(&fixture.server, method::PROCESS_START, params),
    );
    assert_eq!(first.unwrap()["process_id"], second.unwrap()["process_id"]);
    let listed = call(&fixture.server, method::PROCESS_LIST, json!({}))
        .await
        .unwrap();
    assert_eq!(listed["processes"].as_array().unwrap().len(), 1);
    call(&fixture.server, method::WORKSPACE_CLOSE, json!({}))
        .await
        .unwrap();
}

#[tokio::test]
async fn a_group_that_outlived_its_leader_is_kept_until_it_can_be_stopped() {
    let directory = tempfile::tempdir().unwrap();
    let policy = super::paths::PathPolicy::new(directory.path(), directory.path(), &[]).unwrap();
    let table = super::process::ProcessTable::default();
    let pid_file = directory.path().join("child.pid");
    let started = table
        .start(
            &policy,
            json!({ "shell_command": format!("sleep 60 & echo $! > {}", pid_file.display()) }),
        )
        .await
        .unwrap();
    assert!(started["group"].as_i64().is_some(), "{started}");
    let id = started["process_id"].as_str().unwrap().to_owned();
    // The leader exits at once; its background child is still in the group.
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        let read = table
            .read(json!({ "process_id": id, "after_sequence": 0, "wait_ms": 500 }))
            .await
            .unwrap();
        if read["state"] != "running" && pid_file.exists() {
            break;
        }
        assert!(Instant::now() < deadline, "the leader never exited");
    }
    let child: i32 = std::fs::read_to_string(&pid_file)
        .unwrap()
        .trim()
        .parse()
        .unwrap();
    table.reap_as_of(Instant::now() + Duration::from_secs(3600));
    assert_eq!(
        table.list()["processes"].as_array().unwrap().len(),
        1,
        "a running group was forgotten"
    );
    table.kill_all();
    let child = rustix::process::Pid::from_raw(child).unwrap();
    let deadline = Instant::now() + Duration::from_secs(5);
    while rustix::process::test_kill_process(child).is_ok() {
        assert!(Instant::now() < deadline, "the background child survived");
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    table.reap_as_of(Instant::now() + Duration::from_secs(3600));
    assert!(table.list()["processes"].as_array().unwrap().is_empty());
}

#[tokio::test]
async fn one_read_carries_at_most_a_frame_of_output_and_the_rest_follows() {
    let fixture = fixture().await;
    let total = 3 * super::wire::OP_MAX_DATA_BYTES;
    let id = start(
        &fixture.server,
        json!({
            "shell_command": format!("head -c {total} /dev/zero"),
            "output_limit_bytes": 4 * super::wire::OP_MAX_DATA_BYTES,
        }),
    )
    .await;
    // Let it finish, so the first read could have had everything.
    let deadline = Instant::now() + Duration::from_secs(10);
    loop {
        let listed = call(&fixture.server, method::PROCESS_LIST, json!({}))
            .await
            .unwrap();
        if listed["processes"][0]["state"] != "running" {
            break;
        }
        assert!(Instant::now() < deadline, "the process never exited");
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    let first = call(
        &fixture.server,
        method::PROCESS_READ,
        json!({ "process_id": id, "after_sequence": 0, "wait_ms": 0 }),
    )
    .await
    .unwrap();
    let bytes: usize = first["chunks"]
        .as_array()
        .unwrap()
        .iter()
        .map(|chunk| {
            STANDARD
                .decode(chunk["data"].as_str().unwrap())
                .unwrap()
                .len()
        })
        .sum();
    assert!(
        bytes <= super::wire::OP_MAX_DATA_BYTES,
        "{bytes} bytes in one read"
    );
    assert_eq!(first["state"], "running", "more output is waiting");
    let (last, output) = read_to_exit(&fixture.server, &id).await;
    assert_eq!(last["state"], "exited");
    // Read again from the start, one frame at a time, it is all there.
    assert_eq!(output.len(), total);
}

/// Every method and failure kind here is one the backend's provider knows,
/// and the other way round: both sides are held to the same fixture.
#[test]
fn the_ops_vocabulary_matches_the_contract() {
    let raw = std::fs::read_to_string(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/fixtures/wire_contract.json"
    ))
    .unwrap();
    let contract: Value = serde_json::from_str(&raw).unwrap();
    let sorted = |values: &[&str]| {
        let mut values: Vec<String> = values.iter().map(|value| (*value).to_owned()).collect();
        values.sort();
        values
    };
    let listed = |key: &str| {
        let mut values: Vec<String> = contract["host_execution"][key]
            .as_array()
            .unwrap_or_else(|| panic!("host_execution.{key} is missing"))
            .iter()
            .map(|value| value.as_str().unwrap().to_owned())
            .collect();
        values.sort();
        values
    };
    assert_eq!(sorted(&method::ALL), listed("methods"));
    assert_eq!(sorted(&kind::ALL), listed("failure_kinds"));
    assert_eq!(
        contract["host_execution"]["error_code"],
        super::wire::OP_FAILED
    );
    assert_eq!(
        contract["host_execution"]["max_data_bytes"],
        super::wire::OP_MAX_DATA_BYTES
    );
}

/// What `hello` and `control` say about host execution, and about the
/// browser inside it, is what the backend's model reads: the same fixture.
#[test]
fn the_host_execution_status_matches_the_contract() {
    let raw = std::fs::read_to_string(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/tests/fixtures/wire_contract.json"
    ))
    .unwrap();
    let contract: Value = serde_json::from_str(&raw).unwrap();
    let keys = |value: &Value| {
        let mut keys: Vec<String> = value.as_object().unwrap().keys().cloned().collect();
        keys.sort();
        keys
    };
    let listed = |key: &str| {
        let mut values: Vec<String> = contract["host_execution"]["capability"][key]
            .as_array()
            .unwrap()
            .iter()
            .map(|value| value.as_str().unwrap().to_owned())
            .collect();
        values.sort();
        values
    };
    let mut status = super::wire::HostExecutionStatus::current(true);
    status.browser = Some(crate::host_browser::BrowserStatus {
        cdp_port: 1,
        version: "1".into(),
        installed: true,
        profile: "/p".into(),
    });
    let serialized = serde_json::to_value(&status).unwrap();
    assert_eq!(keys(&serialized), listed("keys"));
    assert_eq!(keys(&serialized["browser"]), listed("browser_keys"));
}

/// The session worker the host pack ships, run by whatever `python3` this
/// machine has: the worker is stdlib-only, as the pack's copy of it is.
fn python_interpreter() -> Option<Value> {
    let python = which_python()?;
    let worker = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../lemma-backend/sandbox_runtime/workspace/python_worker.py");
    let worker = std::fs::canonicalize(worker).ok()?;
    Some(json!([python, worker]))
}

fn which_python() -> Option<String> {
    [
        "/usr/bin/python3",
        "/usr/local/bin/python3",
        "/opt/homebrew/bin/python3",
    ]
    .into_iter()
    .find(|candidate| {
        std::process::Command::new(candidate)
            .arg("-c")
            .arg("pass")
            .output()
            .is_ok_and(|output| output.status.success())
    })
    .map(str::to_owned)
}

async fn execute(fixture: &Fixture, interpreter: &Value, operation: &str, code: &str) -> Value {
    call(
        &fixture.server,
        method::PYTHON_EXECUTE,
        json!({
            "session_id": "s1",
            "cwd": fixture.root,
            "interpreter": interpreter,
            "operation_id": operation,
            "code": code,
            "environment": [{ "name": "GREETING", "value": "hello" }],
            "output_limit_bytes": 4096,
            "timeout_ms": 10_000,
        }),
    )
    .await
    .unwrap()
}

#[tokio::test]
async fn a_python_session_keeps_its_namespace_between_calls() {
    let Some(interpreter) = python_interpreter() else {
        eprintln!("no python3 here; skipped");
        return;
    };
    let fixture = fixture().await;
    let ensured = call(
        &fixture.server,
        method::PYTHON_ENSURE,
        json!({ "session_id": "s1", "cwd": fixture.root, "interpreter": interpreter }),
    )
    .await
    .unwrap();
    assert_eq!(ensured["created"], true);
    assert!(ensured["group"].as_i64().is_some(), "{ensured}");

    let first = execute(
        &fixture,
        &interpreter,
        "op-1",
        "import os\nx = 41\nprint(os.getcwd())",
    )
    .await;
    assert_eq!(first["state"], "succeeded", "{first}");
    assert_eq!(
        std::fs::canonicalize(first["stdout"].as_str().unwrap().trim()).unwrap(),
        std::fs::canonicalize(&fixture.root).unwrap()
    );
    let second = execute(&fixture, &interpreter, "op-2", "x + 1").await;
    assert_eq!(second["result"], "42", "{second}");
    let environment = execute(&fixture, &interpreter, "op-3", "os.environ['GREETING']").await;
    assert_eq!(environment["result"], "'hello'");

    // A retried operation is answered again, not run again.
    let again = execute(&fixture, &interpreter, "op-1", "x = 0").await;
    assert_eq!(again, first);
    let still = execute(&fixture, &interpreter, "op-4", "x").await;
    assert_eq!(still["result"], "41");

    let failed = execute(&fixture, &interpreter, "op-5", "1 / 0").await;
    assert_eq!(failed["state"], "failed");
    assert_eq!(failed["error_name"], "ZeroDivisionError");
}

#[tokio::test]
async fn a_python_session_that_runs_too_long_is_stopped_and_starts_fresh() {
    let Some(interpreter) = python_interpreter() else {
        eprintln!("no python3 here; skipped");
        return;
    };
    let fixture = fixture().await;
    let set = execute(&fixture, &interpreter, "op-1", "x = 1").await;
    assert_eq!(set["state"], "succeeded", "{set}");
    let slow = call(
        &fixture.server,
        method::PYTHON_EXECUTE,
        json!({
            "session_id": "s1",
            "cwd": fixture.root,
            "interpreter": interpreter,
            "operation_id": "op-2",
            "code": "import time\ntime.sleep(30)",
            "timeout_ms": 300,
        }),
    )
    .await
    .unwrap();
    assert_eq!(slow["state"], "timed_out", "{slow}");
    let fresh = execute(&fixture, &interpreter, "op-3", "'x' in dir()").await;
    assert_eq!(fresh["result"], "False", "{fresh}");
}

#[tokio::test]
async fn a_python_session_is_deleted_and_bounded_to_the_workspace() {
    let Some(interpreter) = python_interpreter() else {
        eprintln!("no python3 here; skipped");
        return;
    };
    let fixture = fixture().await;
    execute(&fixture, &interpreter, "op-1", "x = 1").await;
    let deleted = call(
        &fixture.server,
        method::PYTHON_DELETE,
        json!({ "session_id": "s1" }),
    )
    .await
    .unwrap();
    assert_eq!(deleted["existed"], true);
    let fresh = execute(&fixture, &interpreter, "op-2", "'x' in dir()").await;
    assert_eq!(fresh["result"], "False");

    let outside = call(
        &fixture.server,
        method::PYTHON_ENSURE,
        json!({ "session_id": "s2", "cwd": fixture.outside, "interpreter": interpreter }),
    )
    .await
    .unwrap_err();
    assert_eq!(outside.kind, kind::OUTSIDE_WORKSPACE);
    let no_program = call(
        &fixture.server,
        method::PYTHON_ENSURE,
        json!({ "session_id": "s3", "cwd": fixture.root, "interpreter": [] }),
    )
    .await
    .unwrap_err();
    assert_eq!(no_program.kind, kind::INVALID_REQUEST);
}

/// Output that grows when escaped -- a NUL is six bytes on the link -- is
/// clipped so the answer still fits a frame, not turned into an error.
#[tokio::test]
async fn a_python_answer_fits_a_frame_however_its_output_escapes() {
    let Some(interpreter) = python_interpreter() else {
        eprintln!("no python3 here; skipped");
        return;
    };
    let fixture = fixture().await;
    let answer = call(
        &fixture.server,
        method::PYTHON_EXECUTE,
        json!({
            "session_id": "s1",
            "cwd": fixture.root,
            "interpreter": interpreter,
            "operation_id": "op-1",
            "code": "print(chr(0) * 300000)",
            "output_limit_bytes": 256 * 1024,
            "timeout_ms": 10_000,
        }),
    )
    .await
    .unwrap();
    assert_eq!(answer["state"], "succeeded");
    assert_eq!(answer["output_truncated"], true);
    let encoded = serde_json::to_string(&answer).unwrap();
    assert!(
        encoded.len() < crate::link::protocol::MAX_MESSAGE_BYTES,
        "{} bytes",
        encoded.len()
    );
}

/// Code names its own exception, and the worker's output budget does not
/// cover the name: a huge one is clipped, and the failure is still answered
/// as a failure rather than as an oversized frame.
#[tokio::test]
async fn a_python_failure_with_a_huge_exception_name_is_still_answered() {
    let Some(interpreter) = python_interpreter() else {
        eprintln!("no python3 here; skipped");
        return;
    };
    let fixture = fixture().await;
    let answer = execute(
        &fixture,
        &interpreter,
        "op-1",
        "raise type('X' * 1100000, (Exception,), {})()",
    )
    .await;
    assert_eq!(answer["state"], "failed", "{}", answer["error_message"]);
    let name = answer["error_name"].as_str().unwrap();
    assert!(
        name.starts_with("XXXX") && name.len() <= 1024,
        "{} bytes",
        name.len()
    );
    assert_eq!(answer["output_truncated"], true);
    let encoded = serde_json::to_string(&answer).unwrap();
    assert!(
        encoded.len() < crate::link::protocol::MAX_MESSAGE_BYTES,
        "{} bytes",
        encoded.len()
    );
}

/// A call cut off by its op deadline kills the code it started, rather than
/// leave it running until the session is next used.
#[tokio::test]
async fn a_python_call_cut_off_by_its_deadline_stops_its_code() {
    let Some(interpreter) = python_interpreter() else {
        eprintln!("no python3 here; skipped");
        return;
    };
    let fixture = fixture().await;
    let cut_off = server_call(
        &fixture.server,
        method::PYTHON_EXECUTE,
        json!({
            "session_id": "s1",
            "cwd": fixture.root,
            "interpreter": interpreter,
            "operation_id": "op-1",
            "code": "import pathlib, subprocess\n\
                     child = subprocess.Popen(['sleep', '60'])\n\
                     pathlib.Path('child.pid').write_text(str(child.pid))\n\
                     child.wait()",
            "timeout_ms": 30_000,
        }),
        Some(1_500),
    )
    .await
    .unwrap_err();
    assert_eq!(cut_off.kind, kind::TIMEOUT, "{cut_off:?}");
    let pid = std::fs::read_to_string(fixture.root.join("child.pid")).unwrap();
    let alive = || {
        std::process::Command::new("/bin/kill")
            .args(["-0", pid.trim()])
            .stderr(std::process::Stdio::null())
            .status()
            .is_ok_and(|status| status.success())
    };
    let started = Instant::now();
    while alive() && started.elapsed() < Duration::from_secs(5) {
        tokio::time::sleep(Duration::from_millis(50)).await;
    }
    assert!(!alive(), "the cut-off code's child {pid} is still running");
}

/// A retried call whose first answer was lost still names the worker group
/// it started, for the relay to kill when the workspace closes.
#[tokio::test]
async fn a_retried_python_call_still_names_the_group_it_started() {
    let Some(interpreter) = python_interpreter() else {
        eprintln!("no python3 here; skipped");
        return;
    };
    let fixture = fixture().await;
    let first = execute(&fixture, &interpreter, "op-1", "x = 1").await;
    assert!(first["group"].as_i64().is_some(), "{first}");
    let again = execute(&fixture, &interpreter, "op-1", "x = 1").await;
    assert_eq!(again, first);
}
