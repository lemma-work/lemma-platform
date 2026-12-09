//! PostgreSQL and Valkey run on the Mac itself, beside the backend.
//!
//! They used to be containers in the Linux VM, reached through vsock
//! forwarders. Running them here takes the VM off the start path: Lemma comes
//! up with no VM at all unless the Linux sandbox is turned on. The binaries are
//! the host pack's `infra/` tree, built by `scripts/build_native_infra.py`.
//!
//! Both listen on Unix sockets only, in a `0700` folder, and both still demand
//! the installation's passwords: a socket folder keeps out other users, the
//! passwords keep out this user's own confined commands.
//!
//! Neither is a child of locald. `pg_ctl` and Valkey's `daemonize` detach
//! them, and the next start adopts one that is still running -- so a locald
//! that was killed leaves a database that keeps its data safe rather than one
//! a second postmaster fights over.

use std::io::{Read, Write as _};
use std::os::unix::fs::PermissionsExt;
use std::os::unix::net::UnixStream;
use std::process::{Command, Stdio};

use super::*;
use crate::NoConsoleWindow;

/// Where the pack keeps them, relative to its root.
pub(crate) const NATIVE_INFRA_DIR: &str = "infra";
/// Overrides the pack's tree: `dev-local.sh --source` has no pack.
pub(crate) const NATIVE_INFRA_ENV: &str = "LEMMA_LOCALD_NATIVE_INFRA_ROOT";

/// The databases the backend expects to exist before migrations.
const DATABASES: [&str; 2] = ["lemma", "lemma_datastore"];
/// `sun_path` holds 104 bytes on macOS, the terminating NUL included.
const MAX_SOCKET_PATH: usize = 103;
const POSTGRES_PORT: u16 = 5432;
const VALKEY_SOCKET: &str = "valkey.sock";

pub(crate) struct NativeInfra {
    /// The pack's `infra/`: `postgres/{bin,lib,share}` and `valkey/bin`.
    binaries: PathBuf,
    /// `<root>/native`: the database cluster, Valkey's files, the sockets.
    root: PathBuf,
    logs: PathBuf,
    postgres_password: String,
    redis_password: String,
}

impl NativeInfra {
    /// The infra tree to run, if this installation has one.
    ///
    /// `None` keeps the VM's Postgres and Redis, for a pack built before the
    /// tree existed.
    pub(crate) fn locate(pack_root: Option<&Path>) -> Option<PathBuf> {
        let candidate = env::var_os(NATIVE_INFRA_ENV)
            .filter(|value| !value.is_empty())
            .map(PathBuf::from)
            .or_else(|| pack_root.map(|root| root.join(NATIVE_INFRA_DIR)))?;
        candidate
            .join("postgres/bin/postgres")
            .is_file()
            .then_some(candidate)
    }

    pub(crate) fn new(binaries: PathBuf, local_root: &Path, secrets: &InfraSecrets) -> Self {
        Self {
            binaries,
            root: local_root.join("native"),
            logs: local_root.join("logs"),
            postgres_password: secrets.postgres_password.clone(),
            redis_password: secrets.redis_password.clone(),
        }
    }

    pub(crate) fn data_dir(&self) -> PathBuf {
        self.root.join("postgres")
    }

    fn valkey_dir(&self) -> PathBuf {
        self.root.join("valkey")
    }

    pub(crate) fn socket_dir(&self) -> PathBuf {
        self.root.join("run")
    }

    fn postgres_socket(&self) -> PathBuf {
        self.socket_dir().join(format!(".s.PGSQL.{POSTGRES_PORT}"))
    }

    fn valkey_socket(&self) -> PathBuf {
        self.socket_dir().join(VALKEY_SOCKET)
    }

    fn postgres_bin(&self, name: &str) -> PathBuf {
        self.binaries.join("postgres/bin").join(name)
    }

    /// The environment the backend reaches them by.
    pub(crate) fn backend_environment(&self) -> io::Result<HashMap<String, String>> {
        let sockets = runtime_path_value(&self.socket_dir())?;
        let valkey = runtime_path_value(&self.valkey_socket())?;
        let database = |name: &str| {
            format!(
                "postgresql+asyncpg://postgres:{}@/{name}?host={}",
                self.postgres_password,
                encode_query_value(&sockets)
            )
        };
        Ok(HashMap::from([
            ("DATABASE_URL".into(), database("lemma")),
            ("DATASTORE_DATABASE_URL".into(), database("lemma_datastore")),
            (
                "REDIS_URL".into(),
                format!("unix://:{}@{valkey}", self.redis_password),
            ),
        ]))
    }

    /// Start both, creating the cluster on first use.
    pub(crate) fn start_postgres(&self) -> io::Result<()> {
        self.prepare_folders()?;
        if !self.data_dir().join("PG_VERSION").is_file() {
            self.initialize_cluster()?;
        }
        self.write_postgres_settings()?;
        // Running but unreachable: its socket file was removed under it -- by
        // another postmaster that shared the path exiting, or by hand. A
        // server cannot recreate its socket, so restart it rather than adopt it.
        if self.postgres_running() && !self.postgres_socket().exists() {
            self.stop_postgres()?;
        }
        if !self.postgres_running() {
            let log = self.logs.join("postgres.log");
            let output = Command::new(self.postgres_bin("pg_ctl"))
                .no_console_window()
                .arg("start")
                .arg("-D")
                .arg(self.data_dir())
                .args(["-w", "-t", "90", "-s", "-l"])
                .arg(&log)
                .stdin(Stdio::null())
                .output()?;
            if !output.status.success() {
                return Err(io::Error::other(format!(
                    "PostgreSQL did not start: {}{}",
                    String::from_utf8_lossy(&output.stderr).trim(),
                    tail_of(&log)
                        .map(|tail| format!("; its log ends: {tail}"))
                        .unwrap_or_default()
                )));
            }
        }
        self.ensure_databases()
    }

    pub(crate) fn start_valkey(&self) -> io::Result<()> {
        self.prepare_folders()?;
        if self.valkey_answers() {
            return Ok(());
        }
        // A pid file whose server does not answer: one left by a locald that
        // was killed, or a stale file. Stop the first; either way start over.
        self.stop_valkey()?;
        let config = self.valkey_dir().join("valkey.conf");
        lemma_private_file::write_atomic(&config, self.valkey_config()?.as_bytes())?;
        let status = Command::new(self.binaries.join("valkey/bin/valkey-server"))
            .no_console_window()
            .arg(&config)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()?;
        if !status.success() {
            return Err(io::Error::other(format!(
                "Valkey did not start ({status}){}",
                tail_of(&self.logs.join("valkey.log"))
                    .map(|tail| format!("; its log ends: {tail}"))
                    .unwrap_or_default()
            )));
        }
        let deadline = Instant::now() + Duration::from_secs(60);
        while Instant::now() < deadline {
            if self.valkey_answers() {
                return Ok(());
            }
            thread::sleep(Duration::from_millis(100));
        }
        Err(io::Error::new(
            io::ErrorKind::TimedOut,
            "Valkey started but did not answer within 60 seconds",
        ))
    }

    /// Both answering, for the status monitor.
    pub(crate) fn healthy(&self) -> io::Result<()> {
        if !self.postgres_running() || !self.postgres_socket().exists() {
            return Err(io::Error::new(
                io::ErrorKind::NotConnected,
                "PostgreSQL is not running or not reachable",
            ));
        }
        if !self.valkey_answers() {
            return Err(io::Error::new(
                io::ErrorKind::NotConnected,
                "Valkey is not answering",
            ));
        }
        Ok(())
    }

    /// Stop both. Valkey first: nothing durable waits on it.
    pub(crate) fn stop(&self) -> io::Result<()> {
        let valkey = self.stop_valkey();
        let postgres = self.stop_postgres();
        valkey.and(postgres)
    }

    /// Stop both and delete their data, returning the bytes freed.
    pub(crate) fn discard_data(&self) -> io::Result<u64> {
        self.stop()?;
        let freed = tree_bytes(&self.root);
        match fs::remove_dir_all(&self.root) {
            Err(error) if error.kind() != io::ErrorKind::NotFound => return Err(error),
            _ => {}
        }
        Ok(freed)
    }

    fn prepare_folders(&self) -> io::Result<()> {
        for directory in [
            self.root.clone(),
            self.socket_dir(),
            self.valkey_dir(),
            self.logs.clone(),
        ] {
            fs::create_dir_all(&directory)?;
        }
        for directory in [self.root.clone(), self.socket_dir(), self.valkey_dir()] {
            fs::set_permissions(&directory, fs::Permissions::from_mode(0o700))?;
        }
        for socket in [
            self.socket_dir().join(format!(".s.PGSQL.{POSTGRES_PORT}")),
            self.valkey_socket(),
        ] {
            let length = socket.as_os_str().len();
            if length > MAX_SOCKET_PATH {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    format!(
                        "the local database socket path is {length} bytes, longer than macOS \
                         allows ({MAX_SOCKET_PATH}): {}",
                        socket.display()
                    ),
                ));
            }
        }
        Ok(())
    }

    fn initialize_cluster(&self) -> io::Result<()> {
        let data = self.data_dir();
        // An earlier attempt that stopped half-way leaves a folder initdb
        // refuses to use. Nothing in it was ever started, so nothing is lost.
        match fs::remove_dir_all(&data) {
            Err(error) if error.kind() != io::ErrorKind::NotFound => return Err(error),
            _ => {}
        }
        let password_file = self.root.join("initdb.password");
        lemma_private_file::write_atomic(&password_file, self.postgres_password.as_bytes())?;
        let output = Command::new(self.postgres_bin("initdb"))
            .no_console_window()
            .arg("-D")
            .arg(&data)
            .args([
                "-U",
                "postgres",
                "--auth=scram-sha-256",
                "--encoding=UTF8",
                "--locale=C",
                "--no-instructions",
            ])
            .arg(format!("--pwfile={}", password_file.display()))
            .stdin(Stdio::null())
            .output();
        let _ = fs::remove_file(&password_file);
        let output = output?;
        if !output.status.success() {
            let _ = fs::remove_dir_all(&data);
            return Err(io::Error::other(format!(
                "could not create the local database: {}",
                String::from_utf8_lossy(&output.stderr).trim()
            )));
        }
        // Every setting locald owns lives in one file it rewrites on each start.
        let mut conf = fs::OpenOptions::new()
            .append(true)
            .open(data.join("postgresql.conf"))?;
        conf.write_all(b"\n# Lemma Desktop\ninclude_if_exists = 'lemma.conf'\n")?;
        Ok(())
    }

    fn write_postgres_settings(&self) -> io::Result<()> {
        let sockets = runtime_path_value(&self.socket_dir())?;
        let settings = format!(
            "# Written by lemma-locald on every start; edits are replaced.\n\
             listen_addresses = ''\n\
             port = {POSTGRES_PORT}\n\
             unix_socket_directories = '{}'\n\
             unix_socket_permissions = 0700\n\
             max_connections = 200\n\
             shared_buffers = '128MB'\n\
             logging_collector = off\n",
            sockets.replace('\'', "''")
        );
        lemma_private_file::write_atomic(&self.data_dir().join("lemma.conf"), settings.as_bytes())
    }

    fn postgres_running(&self) -> bool {
        Command::new(self.postgres_bin("pg_ctl"))
            .no_console_window()
            .arg("status")
            .arg("-D")
            .arg(self.data_dir())
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .is_ok_and(|status| status.success())
    }

    fn stop_postgres(&self) -> io::Result<()> {
        if !self.data_dir().join("postmaster.pid").exists() {
            return Ok(());
        }
        let output = Command::new(self.postgres_bin("pg_ctl"))
            .no_console_window()
            .arg("stop")
            .arg("-D")
            .arg(self.data_dir())
            .args(["-m", "fast", "-w", "-t", "60", "-s"])
            .stdin(Stdio::null())
            .output()?;
        if output.status.success() || !self.postgres_running() {
            return Ok(());
        }
        Err(io::Error::other(format!(
            "PostgreSQL did not stop: {}",
            String::from_utf8_lossy(&output.stderr).trim()
        )))
    }

    fn psql(&self, sql: &str) -> io::Result<String> {
        let output = Command::new(self.postgres_bin("psql"))
            .no_console_window()
            .arg("-h")
            .arg(self.socket_dir())
            .args([
                "-p",
                &POSTGRES_PORT.to_string(),
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-X",
                "-q",
                "-t",
                "-A",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                sql,
            ])
            .env("PGPASSWORD", &self.postgres_password)
            .env("PGCONNECT_TIMEOUT", "10")
            .stdin(Stdio::null())
            .output()?;
        if !output.status.success() {
            return Err(io::Error::other(format!(
                "the local database refused a setup query: {}",
                String::from_utf8_lossy(&output.stderr).trim()
            )));
        }
        Ok(String::from_utf8_lossy(&output.stdout).into_owned())
    }

    fn ensure_databases(&self) -> io::Result<()> {
        let existing = self.psql("SELECT datname FROM pg_database")?;
        for database in DATABASES {
            if !existing.lines().any(|line| line.trim() == database) {
                self.psql(&format!("CREATE DATABASE {database}"))?;
            }
        }
        Ok(())
    }

    fn valkey_config(&self) -> io::Result<String> {
        let quote = |path: &Path| -> io::Result<String> {
            let value = runtime_path_value(path)?;
            if value.contains(['"', '\\', '\n']) {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    format!("Valkey cannot be given this path: {value}"),
                ));
            }
            Ok(format!("\"{value}\""))
        };
        Ok(format!(
            "# Written by lemma-locald on every start; edits are replaced.\n\
             port 0\n\
             unixsocket {}\n\
             unixsocketperm 700\n\
             daemonize yes\n\
             pidfile {}\n\
             dir {}\n\
             logfile {}\n\
             requirepass {}\n\
             protected-mode yes\n\
             appendonly yes\n\
             save \"\"\n\
             maxmemory 384mb\n\
             maxmemory-policy noeviction\n",
            quote(&self.valkey_socket())?,
            quote(&self.valkey_dir().join("valkey.pid"))?,
            quote(&self.valkey_dir())?,
            quote(&self.logs.join("valkey.log"))?,
            self.redis_password,
        ))
    }

    /// `AUTH` then `PING` over the socket, answered `+OK` and `+PONG`.
    ///
    /// A server still replaying its append-only file answers `-LOADING`, which
    /// is not an answer yet.
    fn valkey_answers(&self) -> bool {
        let Ok(mut stream) = UnixStream::connect(self.valkey_socket()) else {
            return false;
        };
        let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
        let _ = stream.set_write_timeout(Some(Duration::from_secs(2)));
        let password = &self.redis_password;
        let request = format!(
            "*2\r\n$4\r\nAUTH\r\n${}\r\n{password}\r\n*1\r\n$4\r\nPING\r\n",
            password.len()
        );
        if stream.write_all(request.as_bytes()).is_err() {
            return false;
        }
        let mut answer = Vec::new();
        let mut buffer = [0_u8; 64];
        while !answer.ends_with(b"+PONG\r\n") && answer.len() < 512 {
            match stream.read(&mut buffer) {
                Ok(0) | Err(_) => return false,
                Ok(read) => answer.extend_from_slice(&buffer[..read]),
            }
            if answer.starts_with(b"-") || answer.windows(2).filter(|w| w == b"\r\n").count() >= 2 {
                break;
            }
        }
        answer == b"+OK\r\n+PONG\r\n"
    }

    fn valkey_pid(&self) -> Option<libc::pid_t> {
        let raw = fs::read_to_string(self.valkey_dir().join("valkey.pid")).ok()?;
        let pid = raw.trim().parse::<libc::pid_t>().ok()?;
        (pid > 1 && process_is(pid, "valkey-server")).then_some(pid)
    }

    fn stop_valkey(&self) -> io::Result<()> {
        let Some(pid) = self.valkey_pid() else {
            let _ = fs::remove_file(self.valkey_dir().join("valkey.pid"));
            return Ok(());
        };
        // SAFETY: plain signal to a pid just confirmed to be valkey-server.
        unsafe { libc::kill(pid, libc::SIGTERM) };
        let deadline = Instant::now() + Duration::from_secs(20);
        while Instant::now() < deadline {
            if !process_is(pid, "valkey-server") {
                return Ok(());
            }
            thread::sleep(Duration::from_millis(100));
        }
        // SAFETY: as above; it ignored SIGTERM for twenty seconds.
        unsafe { libc::kill(pid, libc::SIGKILL) };
        Ok(())
    }
}

/// Percent-encode what a URL query value cannot carry as is: the socket folder
/// of a packaged install is under "Application Support".
fn encode_query_value(value: &str) -> String {
    let mut encoded = String::with_capacity(value.len());
    for byte in value.bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' | b'/' => {
                encoded.push(byte as char)
            }
            _ => encoded.push_str(&format!("%{byte:02X}")),
        }
    }
    encoded
}

/// Whether `pid` is alive and running an executable of that name.
fn process_is(pid: libc::pid_t, name: &str) -> bool {
    #[cfg(target_os = "macos")]
    {
        let mut buffer = vec![0_u8; libc::PROC_PIDPATHINFO_MAXSIZE as usize];
        // SAFETY: the buffer is the size the call is told it is.
        let length =
            unsafe { libc::proc_pidpath(pid, buffer.as_mut_ptr().cast(), buffer.len() as u32) };
        if length <= 0 {
            return false;
        }
        buffer.truncate(length as usize);
        Path::new(std::ffi::OsStr::from_bytes(&buffer))
            .file_name()
            .is_some_and(|file| file == name)
    }
    #[cfg(not(target_os = "macos"))]
    {
        fs::read_link(format!("/proc/{pid}/exe"))
            .ok()
            .and_then(|path| path.file_name().map(|file| file == name))
            .unwrap_or(false)
    }
}

#[cfg(target_os = "macos")]
use std::os::unix::ffi::OsStrExt;

/// The last line of a log, for an error that would otherwise say only "failed".
fn tail_of(path: &Path) -> Option<String> {
    let raw = fs::read(path).ok()?;
    let start = raw.len().saturating_sub(4096);
    String::from_utf8_lossy(&raw[start..])
        .lines()
        .rev()
        .find(|line| !line.trim().is_empty())
        .map(|line| line.trim().to_owned())
}

fn tree_bytes(path: &Path) -> u64 {
    let Ok(metadata) = fs::symlink_metadata(path) else {
        return 0;
    };
    if !metadata.is_dir() {
        return metadata.len();
    }
    fs::read_dir(path)
        .map(|entries| {
            entries
                .filter_map(Result::ok)
                .map(|entry| tree_bytes(&entry.path()))
                .sum()
        })
        .unwrap_or(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_socket_folder_with_a_space_survives_the_database_url() {
        assert_eq!(
            encode_query_value("/Users/a/Library/Application Support/Lemma/native/run"),
            "/Users/a/Library/Application%20Support/Lemma/native/run"
        );
    }

    #[test]
    fn the_backend_reaches_both_over_their_sockets_with_the_installation_passwords() {
        let root = tempfile::tempdir().unwrap();
        let infra = NativeInfra::new(
            root.path().join("infra"),
            root.path(),
            &InfraSecrets {
                postgres_password: "p".repeat(64),
                redis_password: "r".repeat(64),
            },
        );
        let environment = infra.backend_environment().unwrap();
        let sockets = root.path().join("native/run");
        assert_eq!(
            environment["DATABASE_URL"],
            format!(
                "postgresql+asyncpg://postgres:{}@/lemma?host={}",
                "p".repeat(64),
                encode_query_value(sockets.to_str().unwrap())
            )
        );
        assert!(environment["DATASTORE_DATABASE_URL"].contains("@/lemma_datastore?host="));
        assert_eq!(
            environment["REDIS_URL"],
            format!(
                "unix://:{}@{}",
                "r".repeat(64),
                sockets.join("valkey.sock").display()
            )
        );
    }

    /// The real binaries, when a built tree is named: CI's macOS lane and
    /// anyone with `scripts/build_native_infra.py` output. Skipped otherwise.
    #[test]
    fn real_services_start_adopt_and_stop() {
        let Some(binaries) = env::var_os("LEMMA_TEST_NATIVE_INFRA").map(PathBuf::from) else {
            eprintln!("LEMMA_TEST_NATIVE_INFRA is unset; skipping");
            return;
        };
        // Short, so the socket paths fit; tempdir under $TMPDIR may not.
        let root = tempfile::Builder::new()
            .prefix("lni")
            .tempdir_in("/tmp")
            .unwrap();
        let infra = NativeInfra::new(
            binaries,
            root.path(),
            &InfraSecrets {
                postgres_password: "a".repeat(64),
                redis_password: "b".repeat(64),
            },
        );
        infra.start_postgres().unwrap();
        infra.start_valkey().unwrap();
        infra.healthy().unwrap();
        let databases = infra.psql("SELECT datname FROM pg_database").unwrap();
        assert!(databases.lines().any(|line| line == "lemma_datastore"));
        assert!(infra
            .psql("CREATE EXTENSION vector; CREATE EXTENSION btree_gin; SELECT 1")
            .is_ok());
        // A second start finds both running and keeps them.
        let pid = infra.valkey_pid().unwrap();
        infra.start_postgres().unwrap();
        infra.start_valkey().unwrap();
        assert_eq!(infra.valkey_pid(), Some(pid));
        // A server whose socket was removed under it is restarted, not adopted.
        fs::remove_file(infra.postgres_socket()).unwrap();
        assert!(infra.healthy().is_err());
        infra.start_postgres().unwrap();
        infra.healthy().unwrap();
        // The wrong password is refused over the socket.
        let wrong = NativeInfra::new(
            infra.binaries.clone(),
            root.path(),
            &InfraSecrets {
                postgres_password: "c".repeat(64),
                redis_password: "d".repeat(64),
            },
        );
        assert!(wrong.psql("SELECT 1").is_err());
        assert!(!wrong.valkey_answers());
        assert!(
            fs::metadata(infra.socket_dir())
                .unwrap()
                .permissions()
                .mode()
                & 0o777
                == 0o700
        );
        infra.stop().unwrap();
        assert!(infra.healthy().is_err());
        assert!(infra.discard_data().unwrap() > 0);
        assert!(!infra.root.exists());
    }

    #[test]
    fn no_infra_tree_keeps_the_guest_services() {
        let root = tempfile::tempdir().unwrap();
        assert_eq!(NativeInfra::locate(Some(root.path())), None);
        fs::create_dir_all(root.path().join("infra/postgres/bin")).unwrap();
        fs::write(root.path().join("infra/postgres/bin/postgres"), b"").unwrap();
        assert_eq!(
            NativeInfra::locate(Some(root.path())),
            Some(root.path().join("infra"))
        );
    }
}
