//! Chrome for Testing and the `agent-browser` CLI, downloaded once on first
//! use.
//!
//! Downloaded rather than bundled: Chrome is about 200 MB compressed, more
//! than the rest of the online installer together, and most people never open
//! the agent's browser on a given day. The first page an agent opens pays for
//! it once; the host also starts the download in the background as soon as
//! host execution is on, so that first page usually finds it there.
//! `agent-browser` (12 MB) comes the same way so the two arrive and are
//! checked alike, rather than one through the app bundle and one not.
//!
//! The same rules as the `lemma` CLI download (`lemma_cli::download`):
//!
//! - **Which build is not the backend's to choose.** The version, URL, size
//!   and SHA-256 are compiled into this binary from
//!   `resources/chrome-for-testing.lock.json` and
//!   `resources/agent-browser.lock.json`; nothing a paired server sends
//!   changes them. Google publishes no digest of its own, so the pin is ours.
//! - **Nothing half-written is ever used.** The archive lands in a
//!   `.partial-*` folder, is checked, unpacked there, and the tree is renamed
//!   to `<version>` in one step. Only that name is ever resolved.
//! - **One download, however many ask.** One lock per folder; a failure waits
//!   out a backoff that grows before the next try.

use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use anyhow::{Context as _, bail, ensure};
use serde::Deserialize;

use crate::lemma_cli::download::{Staging, fetch, sha256_file, system_tool};

const CHROME_LOCK: &str = include_str!("../../resources/chrome-for-testing.lock.json");
const AGENT_BROWSER_LOCK: &str = include_str!("../../resources/agent-browser.lock.json");

const PARTIAL_PREFIX: &str = ".partial-";
const FIRST_BACKOFF: Duration = Duration::from_secs(30);
const MAX_BACKOFF: Duration = Duration::from_secs(60 * 60);

/// What the pinned download is.
#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Archive {
    /// A zip, unpacked as it is.
    Zip,
    /// The executable itself.
    Executable,
}

/// The pinned build.
#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
pub struct Pin {
    /// What it is, for the log and for errors.
    pub name: String,
    pub version: String,
    pub platform: String,
    pub url: String,
    pub size: u64,
    pub sha256: String,
    pub archive: Archive,
    /// The executable, relative to the installed folder.
    pub executable: String,
}

impl Pin {
    /// The Chrome this binary was compiled with.
    ///
    /// # Panics
    /// Never in a built binary: a test parses the same file.
    #[must_use]
    pub fn chrome() -> Self {
        serde_json::from_str(CHROME_LOCK).expect("chrome-for-testing.lock.json is valid")
    }

    /// The `agent-browser` this binary was compiled with.
    ///
    /// # Panics
    /// Never in a built binary: a test parses the same file.
    #[must_use]
    pub fn agent_browser() -> Self {
        serde_json::from_str(AGENT_BROWSER_LOCK).expect("agent-browser.lock.json is valid")
    }

    /// The major version, for the user agent the browser presents.
    #[must_use]
    pub fn major(&self) -> &str {
        self.version.split('.').next().unwrap_or(&self.version)
    }

    fn check(&self) -> anyhow::Result<()> {
        ensure!(
            self.sha256.len() == 64 && self.sha256.chars().all(|c| c.is_ascii_hexdigit()),
            "the pinned SHA-256 is not a SHA-256"
        );
        ensure!(
            !self.version.is_empty()
                && self.version.chars().all(|c| c.is_ascii_digit() || c == '.'),
            "the pinned version is not a version"
        );
        let relative = Path::new(&self.executable);
        ensure!(
            relative.is_relative()
                && relative
                    .components()
                    .all(|part| matches!(part, std::path::Component::Normal(_))),
            "the pinned executable path must stay inside the archive"
        );
        ensure!(
            self.archive == Archive::Zip || relative.components().count() == 1,
            "a pinned executable download is one file"
        );
        Ok(())
    }
}

#[derive(Default)]
struct Attempts {
    failures: u32,
    next_try: Option<Instant>,
}

/// Installs one pinned download under `folder`, one version at a time.
pub struct Installer {
    folder: PathBuf,
    pin: Pin,
    first_backoff: Duration,
    attempts: tokio::sync::Mutex<Attempts>,
}

impl Installer {
    #[must_use]
    pub fn new(folder: PathBuf, pin: Pin) -> Self {
        Self {
            folder,
            pin,
            first_backoff: FIRST_BACKOFF,
            attempts: tokio::sync::Mutex::default(),
        }
    }

    /// With a different first retry delay. Tests use this.
    #[must_use]
    pub fn with_backoff(mut self, first: Duration) -> Self {
        self.first_backoff = first;
        self
    }

    #[must_use]
    pub fn pin(&self) -> &Pin {
        &self.pin
    }

    /// Where the pinned version is once installed. Only ever made by a rename,
    /// so if it exists it is whole.
    #[must_use]
    pub fn installed_dir(&self) -> PathBuf {
        self.folder.join(&self.pin.version)
    }

    /// The executable of the installed version.
    #[must_use]
    pub fn executable(&self) -> PathBuf {
        self.installed_dir().join(&self.pin.executable)
    }

    #[must_use]
    pub fn is_installed(&self) -> bool {
        self.executable().is_file()
    }

    /// The installed browser, downloading it first if it is missing and no
    /// recent failure says to wait. Concurrent callers share one download.
    pub async fn ensure(&self) -> anyhow::Result<PathBuf> {
        if self.is_installed() {
            return Ok(self.executable());
        }
        let mut attempts = self.attempts.lock().await;
        if self.is_installed() {
            return Ok(self.executable());
        }
        if let Some(next) = attempts.next_try
            && Instant::now() < next
        {
            bail!(
                "{} could not be downloaded a moment ago; it is tried again in {}s",
                self.pin.name,
                next.saturating_duration_since(Instant::now()).as_secs()
            );
        }
        match self.download().await {
            Ok(()) => {
                *attempts = Attempts::default();
                tracing::info!(
                    name = %self.pin.name,
                    version = %self.pin.version,
                    path = %self.installed_dir().display(),
                    "downloaded for the agent's browser"
                );
                self.remove_stale();
                Ok(self.executable())
            }
            Err(error) => {
                attempts.failures = attempts.failures.saturating_add(1);
                let doublings = attempts.failures.saturating_sub(1).min(16);
                let delay = self
                    .first_backoff
                    .saturating_mul(1 << doublings)
                    .min(MAX_BACKOFF);
                attempts.next_try = Some(Instant::now() + delay);
                tracing::warn!(
                    name = %self.pin.name,
                    error = format!("{error:#}"),
                    failures = attempts.failures,
                    retry_after_seconds = delay.as_secs(),
                    "could not download for the agent's browser"
                );
                Err(error)
            }
        }
    }

    /// Removes every other version, and anything a crashed download left.
    pub fn remove_stale(&self) {
        let Ok(entries) = std::fs::read_dir(&self.folder) else {
            return;
        };
        for entry in entries.flatten() {
            if entry.file_name() == self.pin.version.as_str() {
                continue;
            }
            let path = entry.path();
            let removed = if path.is_dir() && !path.is_symlink() {
                std::fs::remove_dir_all(&path)
            } else {
                std::fs::remove_file(&path)
            };
            if let Err(error) = removed {
                tracing::warn!(%error, path = %path.display(), "could not remove an old download");
            }
        }
    }

    async fn download(&self) -> anyhow::Result<()> {
        self.pin.check()?;
        std::fs::create_dir_all(&self.folder)
            .with_context(|| format!("could not create {}", self.folder.display()))?;
        let staging = Staging::new(
            self.folder
                .join(format!("{PARTIAL_PREFIX}{}", uuid::Uuid::new_v4())),
        )?;
        let archive = staging.path.join("download");
        // The pin's own URL decides the scheme: https in the shipped pin, so
        // `fetch` refuses any redirect to plain http.
        fetch(&self.pin.url, &archive, self.pin.size, &self.pin.url).await?;
        let (size, digest) = {
            let archive = archive.clone();
            tokio::task::spawn_blocking(move || sha256_file(&archive)).await??
        };
        ensure!(
            size == self.pin.size,
            "the {} download is {size} bytes, not the pinned {}",
            self.pin.name,
            self.pin.size
        );
        ensure!(
            digest.eq_ignore_ascii_case(&self.pin.sha256),
            "the {} download's SHA-256 does not match the pin; refusing it",
            self.pin.name
        );
        let tree = staging.path.join("tree");
        std::fs::create_dir(&tree)?;
        match self.pin.archive {
            Archive::Zip => {
                unzip(&archive, &tree).await?;
                std::fs::remove_file(&archive)?;
            }
            Archive::Executable => {
                let executable = tree.join(&self.pin.executable);
                std::fs::rename(&archive, &executable)?;
                // Windows has no mode bit to set: a file there runs by its name.
                #[cfg(unix)]
                make_executable(&executable)?;
            }
        }
        ensure!(
            tree.join(&self.pin.executable).is_file(),
            "the {} download has no {}",
            self.pin.name,
            self.pin.executable
        );
        let installed = self.installed_dir();
        if std::fs::symlink_metadata(&installed).is_ok() {
            let _ = std::fs::remove_dir_all(&installed);
        }
        std::fs::rename(&tree, &installed).with_context(|| {
            format!(
                "could not move {} into {}",
                self.pin.name,
                installed.display()
            )
        })?;
        Ok(())
    }
}

#[cfg(unix)]
fn make_executable(path: &Path) -> std::io::Result<()> {
    use std::os::unix::fs::PermissionsExt as _;
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o755))
}

/// Unpacks a verified zip with `ditto`, which keeps the app bundle's
/// symbolic links, modes and extended attributes as `unzip` does not.
async fn unzip(archive: &Path, into: &Path) -> anyhow::Result<()> {
    let result = tokio::process::Command::new(system_tool("ditto"))
        .args(["-x", "-k"])
        .arg(archive)
        .arg(into)
        .stdin(std::process::Stdio::null())
        .kill_on_drop(true)
        .output()
        .await
        .context("could not run ditto")?;
    if !result.status.success() {
        bail!(
            "unpacking the download failed ({}): {}",
            result.status,
            String::from_utf8_lossy(&result.stderr)
                .trim()
                .chars()
                .take(300)
                .collect::<String>()
        );
    }
    Ok(())
}
