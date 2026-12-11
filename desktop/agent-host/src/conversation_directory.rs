//! Resolve a persisted workspace cwd without accepting remote host paths.

use std::path::{Path, PathBuf};

use uuid::Uuid;

pub fn workspace_root() -> anyhow::Result<PathBuf> {
    let root = std::env::var_os("LEMMA_AGENT_HOST_WORKSPACE_ROOT")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join("lemma")))
        .or_else(|| std::env::var_os("USERPROFILE").map(|home| PathBuf::from(home).join("lemma")))
        .ok_or_else(|| anyhow::anyhow!("cannot determine the Lemma working directory"))?;
    anyhow::ensure!(root.is_absolute(), "Lemma workspace root must be absolute");
    Ok(root)
}

/// The sandbox root a persisted conversation cwd is written under.
///
/// One, now that the root is settled and the conversations that predate it have
/// been repointed. It is deliberately the same trailing name as the host
/// directory these map onto — `~/lemma` in the sandbox, `~/lemma` here — so the
/// two sides of a dispatched run are not two vocabularies.
///
/// A host binary carries this constant, and Desktop installs an update only when
/// its person agrees to one, so a copy installed before this release rejects a
/// conversation created after it until it is updated. That is the cost of
/// moving the root at all; it is paid once.
const SANDBOX_ROOT: &str = "/home/user/lemma/";

fn suffix(cwd: &str) -> anyhow::Result<&str> {
    let suffix = cwd
        .strip_prefix(SANDBOX_ROOT)
        .ok_or_else(|| anyhow::anyhow!("conversation cwd must be beneath {SANDBOX_ROOT}"))?;
    anyhow::ensure!(
        safe_relative(suffix),
        "conversation cwd contains an unsafe path component"
    );
    Ok(suffix)
}

fn safe_relative(relative: &str) -> bool {
    relative.len() <= 4096
        && relative.split('/').all(|part| {
            !part.is_empty()
                && part != "."
                && part != ".."
                && part != ".lemma"
                && !part.contains(['\\', ':'])
                && !part.chars().any(char::is_control)
        })
}

/// The folder `relative` under `root`, claimed for `target` and made, with
/// every folder above it, as `prepare` makes a conversation's.
///
/// For a folder several of one workspace's conversations share -- a
/// repository's clone, which every worktree of it points into -- so, unlike
/// `prepare`, it may already hold files: they are this workspace's own. One
/// another paired workspace owns is refused, because its worktrees' history
/// and hooks would be this workspace's agents' to rewrite.
pub fn claim_shared(root: &Path, target: Uuid, relative: &str) -> anyhow::Result<PathBuf> {
    anyhow::ensure!(
        safe_relative(relative),
        "{relative} contains an unsafe path component"
    );
    let mut connection = open_registry(root)?;
    let transaction =
        connection.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let target = target.to_string();
    let owners = overlapping_owners(&transaction, relative)?;
    anyhow::ensure!(
        owners.iter().all(|(_, owner)| owner == &target),
        "{relative} belongs to another paired workspace"
    );
    let mut path = root.to_path_buf();
    for part in relative.split('/') {
        path.push(part);
        directory(&path)?;
    }
    transaction.execute(
        "INSERT OR IGNORE INTO directory_owners (path, target) VALUES (?1, ?2)",
        [relative, &target],
    )?;
    transaction.commit()?;
    Ok(path)
}

/// Make `folder`, a folder under `base`, one real folder at a time, and
/// answer its canonical path.
///
/// For host execution's default workspace roots. Every folder below `base`
/// must be a real folder, not a link -- a command in a workspace can replace
/// one with a link to the home folder, and following it would hand the next
/// workspace opened there the home folder as its root -- and the folder that
/// results must be under `base` as `base` really is. `base` itself may be a
/// link: the owner can keep `~/lemma` anywhere.
pub fn make_beneath(base: &Path, folder: &Path) -> anyhow::Result<PathBuf> {
    let relative = folder
        .strip_prefix(base)
        .map_err(|_| anyhow::anyhow!("{} is not under {}", folder.display(), base.display()))?;
    anyhow::ensure!(
        relative
            .components()
            .all(|component| matches!(component, std::path::Component::Normal(_))),
        "{} is not a plain folder under {}",
        folder.display(),
        base.display()
    );
    let mut builder = std::fs::DirBuilder::new();
    builder.recursive(true);
    #[cfg(unix)]
    std::os::unix::fs::DirBuilderExt::mode(&mut builder, 0o700);
    builder.create(base)?;
    let real_base = std::fs::canonicalize(base)?;
    let mut path = real_base.clone();
    // Unix makes each folder relative to the descriptor of the one above it,
    // never by path: a command that swaps an ancestor for a link between two
    // steps cannot steer a later step outside `base`, so nothing is made
    // through a link before the check below would reject the result.
    #[cfg(unix)]
    {
        let start = rustix::fs::open(
            &real_base,
            rustix::fs::OFlags::DIRECTORY
                | rustix::fs::OFlags::RDONLY
                | rustix::fs::OFlags::CLOEXEC,
            rustix::fs::Mode::empty(),
        )
        .map_err(std::io::Error::from)?;
        make_chain(
            start,
            relative.components().map(std::path::Component::as_os_str),
        )?;
        path.push(relative);
    }
    #[cfg(not(unix))]
    for part in relative.components() {
        path.push(part);
        directory(&path)?;
    }
    let real = std::fs::canonicalize(&path)?;
    anyhow::ensure!(
        real == path && real.starts_with(&real_base),
        "conversation directory cannot contain symbolic links: {}",
        folder.display()
    );
    Ok(real)
}

/// Make each of `parts` in turn beneath the folder `start` is open on: each
/// made relative to its parent's descriptor and opened without following a
/// link, so a link in place of any of them is refused rather than walked
/// through, however the paths above it change meanwhile.
#[cfg(unix)]
fn make_chain<'a>(
    start: std::os::fd::OwnedFd,
    parts: impl IntoIterator<Item = &'a std::ffi::OsStr>,
) -> anyhow::Result<()> {
    use rustix::fs::{Mode, OFlags};

    let mut parent = start;
    for part in parts {
        match rustix::fs::mkdirat(&parent, part, Mode::RWXU) {
            Ok(()) | Err(rustix::io::Errno::EXIST) => (),
            Err(error) => return Err(std::io::Error::from(error).into()),
        }
        parent = rustix::fs::openat(
            &parent,
            part,
            OFlags::DIRECTORY | OFlags::NOFOLLOW | OFlags::RDONLY | OFlags::CLOEXEC,
            Mode::empty(),
        )
        .map_err(|error| {
            // The I/O error itself, under the sentence: a caller tells a link
            // or a file in the way (`ELOOP`, `ENOTDIR`) from the filesystem
            // failing (`EMFILE`, `EACCES`) by downcasting to it.
            let obstructed = matches!(error, rustix::io::Errno::LOOP | rustix::io::Errno::NOTDIR);
            let context = if obstructed {
                "conversation directory cannot contain symbolic links or files"
            } else {
                "could not open a conversation directory folder"
            };
            anyhow::Error::new(std::io::Error::from(error))
                .context(format!("{context}: {}", Path::new(part).display()))
        })?;
    }
    Ok(())
}

fn directory(path: &Path) -> anyhow::Result<()> {
    #[cfg(unix)]
    let created = {
        use std::os::unix::fs::DirBuilderExt;
        std::fs::DirBuilder::new().mode(0o700).create(path)
    };
    #[cfg(not(unix))]
    let created = std::fs::create_dir(path);
    match created {
        Ok(()) => (),
        Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => (),
        Err(error) => return Err(error.into()),
    }
    let metadata = std::fs::symlink_metadata(path)?;
    anyhow::ensure!(
        metadata.is_dir() && !metadata.file_type().is_symlink(),
        "conversation directory cannot contain symbolic links or files: {}",
        path.display()
    );
    Ok(())
}

/// `path` is the primary key, so SQLite keeps a unique index on it and both
/// queries below are ranges of that index. Nothing else is stored, and nothing
/// here needs a migration: this is the table that has always been written.
const REGISTRY_SCHEMA: &str =
    "CREATE TABLE IF NOT EXISTS directory_owners (path TEXT PRIMARY KEY, target TEXT NOT NULL)";

/// One directory, by its exact path.
const OWNER_OF: &str = "SELECT target FROM directory_owners WHERE path = ?1";

/// Everything registered beneath a directory.
const OWNERS_BENEATH: &str =
    "SELECT path, target FROM directory_owners WHERE path > ?1 AND path < ?2";

/// `a/b/c` as `a`, `a/b`, `a/b/c` -- every directory that contains it, and it.
fn ancestors(relative: &str) -> impl Iterator<Item = &str> {
    relative
        .match_indices('/')
        .map(|(index, _)| &relative[..index])
        .chain(std::iter::once(relative))
}

/// Every registered directory that overlaps `relative`, and who owns it.
///
/// Overlapping means one contains the other, so the answer is the ancestors of
/// `relative` -- itself included -- and its descendants. Both are ranges of the
/// primary key: the ancestors are at most one point lookup per path component,
/// and the descendants are a single scan bounded to the keys that begin
/// `relative/`.
///
/// This used to be `SELECT path, target` with no `WHERE` and the prefix work
/// done in Rust, which meant every conversation start read every directory the
/// workspace had ever registered. The cost of opening a conversation grew with
/// how much the workspace had been used, on the path a person is waiting on.
///
/// `0` is the byte after `/`, so the upper bound stops exactly where the
/// `relative/...` keys stop. A sibling that merely shares a textual prefix --
/// `proj` beside `project` -- sorts outside it, which is the same boundary the
/// `format!("{path}/")` comparisons drew before.
fn overlapping_owners(
    transaction: &rusqlite::Transaction<'_>,
    relative: &str,
) -> rusqlite::Result<Vec<(String, String)>> {
    use rusqlite::OptionalExtension;

    let mut found = Vec::new();
    let mut owner_of = transaction.prepare(OWNER_OF)?;
    for prefix in ancestors(relative) {
        if let Some(owner) = owner_of
            .query_row([prefix], |row| row.get::<_, String>(0))
            .optional()?
        {
            found.push((prefix.to_owned(), owner));
        }
    }
    let mut beneath = transaction.prepare(OWNERS_BENEATH)?;
    let rows = beneath.query_map([format!("{relative}/"), format!("{relative}0")], |row| {
        Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
    })?;
    for row in rows {
        found.push(row?);
    }
    Ok(found)
}

/// The folder holding the registry under `root`.
#[must_use]
pub fn registry_folder(root: &Path) -> PathBuf {
    root.join(".lemma")
}

/// Make the registry under `root` if it is not there yet: before a
/// workspace rooted at `root` itself starts, so it is the host's and not
/// something a command there wrote first.
pub fn ensure_registry(root: &Path) -> anyhow::Result<()> {
    open_registry(root).map(drop)
}

/// The registry under `root`, created if it is not there yet.
fn open_registry(root: &Path) -> anyhow::Result<rusqlite::Connection> {
    anyhow::ensure!(root.is_absolute(), "Lemma workspace root must be absolute");
    directory(root)?;
    let state = registry_folder(root);
    directory(&state)?;
    let database = state.join("directories.sqlite3");
    if let Ok(metadata) = std::fs::symlink_metadata(&database) {
        anyhow::ensure!(
            metadata.is_file() && !metadata.file_type().is_symlink(),
            "invalid directory registry"
        );
    }
    let connection = rusqlite::Connection::open(database)?;
    connection.busy_timeout(std::time::Duration::from_secs(5))?;
    connection.execute_batch(REGISTRY_SCHEMA)?;
    Ok(connection)
}

/// `path` relative to `root`, when it is a folder a conversation may own
/// there: beneath it, and not in a hidden folder such as the registry's own.
fn owned_relative(root: &Path, path: &Path) -> Option<String> {
    let relative = path.strip_prefix(root).ok()?.to_str()?;
    (!relative.is_empty()
        && relative
            .split('/')
            .all(|part| !part.is_empty() && !part.starts_with('.')))
    .then(|| relative.to_owned())
}

/// Whether host execution may give `path`, a folder under `root`, to a
/// workspace of `target` -- and if so, record that `target` owns it.
///
/// The same registry an Agent Host run's folder is claimed in, so a folder
/// one paired workspace uses is never handed to another's commands. A folder
/// nobody has claimed is claimed now; unlike `prepare`, it may already hold
/// files, because host execution made these folders before it claimed them.
pub fn claim_for_host_execution(root: &Path, target: Uuid, path: &Path) -> anyhow::Result<()> {
    let relative = owned_relative(root, path)
        .ok_or_else(|| anyhow::anyhow!("{} is not a conversation folder", path.display()))?;
    let mut connection = open_registry(root)?;
    let transaction =
        connection.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let target = target.to_string();
    let owners = overlapping_owners(&transaction, &relative)?;
    anyhow::ensure!(
        owners.iter().all(|(_, owner)| owner == &target),
        "{} belongs to another paired workspace",
        path.display()
    );
    transaction.execute(
        "INSERT OR IGNORE INTO directory_owners (path, target) VALUES (?1, ?2)",
        [relative.as_str(), &target],
    )?;
    transaction.commit()?;
    Ok(())
}

/// Whether `target` already owns `path`, or a folder that contains it.
#[must_use]
pub fn owned_by(root: &Path, target: Uuid, path: &Path) -> bool {
    let Some(relative) = owned_relative(root, path) else {
        return false;
    };
    let owned = || -> anyhow::Result<bool> {
        let mut connection = open_registry(root)?;
        let transaction = connection.transaction()?;
        let target = target.to_string();
        let owners = overlapping_owners(&transaction, &relative)?;
        Ok(owners.iter().any(|(owned, owner)| {
            owner == &target && (owned == &relative || relative.starts_with(&format!("{owned}/")))
        }) && owners.iter().all(|(_, owner)| owner == &target))
    };
    owned().unwrap_or(false)
}

/// Bind paths to a paired workspace before opening an agent. Conversations
/// within the same workspace can share their parent's cwd, just as in a VM.
/// This registry prevents accidental collisions; it is not an OS sandbox.
pub fn prepare(root: &Path, target: Uuid, cwd: &str) -> anyhow::Result<PathBuf> {
    let relative = suffix(cwd)?;
    let mut connection = open_registry(root)?;
    let transaction =
        connection.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
    let target = target.to_string();
    let owners = overlapping_owners(&transaction, relative)?;
    for (_, owner) in &owners {
        anyhow::ensure!(
            owner == &target,
            "conversation directory belongs to another paired workspace"
        );
    }
    let path = root.join(relative);
    if !owners.iter().any(|(owned, owner)| {
        owner == &target && (owned == relative || relative.starts_with(&format!("{owned}/")))
    }) && path.exists()
    {
        anyhow::ensure!(
            std::fs::read_dir(&path)?.next().is_none(),
            "conversation directory already contains unclaimed files; choose another conversation cwd"
        );
    }
    let mut component_path = root.to_path_buf();
    for part in relative.split('/') {
        component_path.push(part);
        directory(&component_path)?;
    }
    transaction.execute(
        "INSERT OR IGNORE INTO directory_owners (path, target) VALUES (?1, ?2)",
        [relative, &target],
    )?;
    transaction.commit()?;
    Ok(path)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn both_sandbox_roots_map_onto_the_same_host_directory() {
        // The root moved, and conversation rows are never rewritten -- so a host
        // meets both spellings, often on the same machine on the same day. They
        // have to land in the same place: a conversation resumed after the
        // backend moved must reopen the directory it already has files in, not
        // a second one beside it.
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path().join("lemma");
        let target = Uuid::new_v4();
        let suffix = "c/2026-09-18/ab3f2k7q";

        let old = prepare(&root, target, &format!("/home/user/lemma/{suffix}")).unwrap();
        let new = prepare(&root, target, &format!("/home/user/lemma/{suffix}")).unwrap();

        assert_eq!(old, new);
    }

    #[test]
    fn saved_suffix_and_files_survive_new_runs_and_host_restarts() {
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path().join("lemma");
        let target = Uuid::new_v4();
        let cwd = "/home/user/lemma/c/2026-09-07/Δ project";
        let first = prepare(&root, target, cwd).unwrap();
        assert_eq!(first, root.join("c/2026-09-07/Δ project"));
        std::fs::write(first.join("work.txt"), "preserved").unwrap();
        assert_eq!(prepare(&root, target, cwd).unwrap(), first);
        assert_eq!(
            std::fs::read_to_string(first.join("work.txt")).unwrap(),
            "preserved"
        );
        assert!(prepare(&root, target, "/home/user/lemma/c/2026-09-07/other").is_ok());
        assert!(prepare(&root, Uuid::new_v4(), cwd).is_err());
        assert!(prepare(&root, Uuid::new_v4(), "/home/user/lemma/c").is_err());
        assert!(
            prepare(
                &root,
                Uuid::new_v4(),
                "/home/user/lemma/c/2026-09-07/Δ project/child"
            )
            .is_err()
        );
    }

    #[test]
    fn unsafe_paths_fail_before_creating_anything() {
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path().join("lemma");
        for cwd in [
            "/workspace",
            "/home/user/lemma/",
            "/etc",
            "/home/user/lemma/../escape",
            "/home/user/lemma/a/./b",
            "/home/user/lemma//b",
            "/home/user/lemma/a\\b",
            "/home/user/lemma/C:drive",
            "/home/user/lemma/a\nb",
            "/home/user/lemma/.lemma/state",
        ] {
            assert!(prepare(&root, Uuid::new_v4(), cwd).is_err(), "{cwd}");
            assert!(!root.exists());
        }
    }

    #[test]
    fn existing_user_files_are_not_claimed() {
        let temp = tempfile::tempdir().unwrap();
        let project = temp.path().join("project");
        std::fs::create_dir(&project).unwrap();
        std::fs::write(project.join("work.txt"), "mine").unwrap();
        assert!(prepare(temp.path(), Uuid::new_v4(), "/home/user/lemma/project").is_err());
        assert_eq!(
            std::fs::read_to_string(project.join("work.txt")).unwrap(),
            "mine"
        );
    }

    /// The registry is consulted on every conversation start, so it has to be
    /// answered from the index. A plan that says SCAN is one that reads every
    /// directory the workspace has ever registered.
    #[test]
    fn overlap_is_answered_from_the_index_rather_than_by_reading_every_row() {
        let connection = rusqlite::Connection::open_in_memory().unwrap();
        connection.execute_batch(REGISTRY_SCHEMA).unwrap();
        for (sql, parameters) in [(OWNER_OF, 1), (OWNERS_BENEATH, 2)] {
            // SQLite plans a prepared statement, so the placeholders have to
            // be bound even though nothing is read back.
            let bound = vec!["a/b"; parameters];
            let plan = connection
                .prepare(&format!("EXPLAIN QUERY PLAN {sql}"))
                .unwrap()
                .query_map(rusqlite::params_from_iter(bound), |row| {
                    row.get::<_, String>(3)
                })
                .unwrap()
                .collect::<Result<Vec<_>, _>>()
                .unwrap()
                .join("; ");
            assert!(plan.contains("SEARCH"), "{sql}\n{plan}");
            assert!(!plan.contains("SCAN"), "{sql}\n{plan}");
        }
    }

    /// The bound between "beneath" and "merely spelled similarly" is a path
    /// separator, not a string prefix. `project` is not inside `proj`, and two
    /// paired workspaces are entitled to one each.
    #[test]
    fn a_sibling_that_only_shares_a_prefix_is_not_an_overlap() {
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path().join("lemma");
        prepare(&root, Uuid::new_v4(), "/home/user/lemma/proj").unwrap();
        prepare(&root, Uuid::new_v4(), "/home/user/lemma/project").unwrap();
        prepare(&root, Uuid::new_v4(), "/home/user/lemma/proj0").unwrap();
        // And the real containment is still refused.
        assert!(prepare(&root, Uuid::new_v4(), "/home/user/lemma/proj/inside").is_err());
    }

    /// Narrowing the query must not narrow what it finds. A conflict buried
    /// among directories that do not overlap is still a conflict, and a
    /// descendant registered by someone else still blocks its parent.
    #[test]
    fn a_conflict_is_still_found_among_directories_that_do_not_overlap() {
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path().join("lemma");
        let mine = Uuid::new_v4();
        for index in 0..64 {
            prepare(
                &root,
                Uuid::new_v4(),
                &format!("/home/user/lemma/other-{index}"),
            )
            .unwrap();
        }
        prepare(&root, mine, "/home/user/lemma/a/b/c").unwrap();

        // An ancestor of a directory somebody else owns.
        assert!(prepare(&root, Uuid::new_v4(), "/home/user/lemma/a").is_err());
        // A descendant of one.
        assert!(prepare(&root, Uuid::new_v4(), "/home/user/lemma/a/b/c/d").is_err());
        // The same directory.
        assert!(prepare(&root, Uuid::new_v4(), "/home/user/lemma/a/b/c").is_err());
        // And its own owner is still let back in.
        assert!(prepare(&root, mine, "/home/user/lemma/a/b/c/d").is_ok());
    }

    /// A clone is shared by its workspace's worktrees, so it may hold files
    /// and is let back in; another workspace is refused, and a path that
    /// climbs out is refused before anything is made.
    #[test]
    fn a_shared_folder_is_claimed_once_and_only_for_its_workspace() {
        let temp = tempfile::tempdir().unwrap();
        let root = temp.path().join("lemma");
        let mine = Uuid::new_v4();
        let clone = claim_shared(&root, mine, "repos/octo/widgets").unwrap();
        assert_eq!(clone, root.join("repos/octo/widgets"));
        std::fs::write(clone.join("objects"), "x").unwrap();
        assert_eq!(
            claim_shared(&root, mine, "repos/octo/widgets").unwrap(),
            clone
        );
        assert!(claim_shared(&root, Uuid::new_v4(), "repos/octo/widgets").is_err());
        assert!(claim_shared(&root, Uuid::new_v4(), "repos/../escape").is_err());
        assert!(!temp.path().join("escape").exists());
    }

    #[cfg(unix)]
    #[test]
    fn symlink_escape_is_rejected_on_first_use_and_reopen() {
        let temp = tempfile::tempdir().unwrap();
        let outside = tempfile::tempdir().unwrap();
        let target = Uuid::new_v4();
        let project = prepare(temp.path(), target, "/home/user/lemma/project").unwrap();
        std::fs::remove_dir(&project).unwrap();
        std::os::unix::fs::symlink(outside.path(), project).unwrap();
        assert!(prepare(temp.path(), target, "/home/user/lemma/project/child").is_err());
        assert!(!outside.path().join("child").exists());
        assert!(prepare(temp.path(), target, "/home/user/lemma/project").is_err());
    }

    #[cfg(unix)]
    #[test]
    fn a_folder_made_beneath_the_base_never_goes_through_a_link() {
        let temp = tempfile::tempdir().unwrap();
        let home = std::fs::canonicalize(temp.path()).unwrap();
        // The base itself may be a link the owner made.
        std::fs::create_dir_all(home.join("elsewhere/lemma")).unwrap();
        std::os::unix::fs::symlink(home.join("elsewhere/lemma"), home.join("lemma")).unwrap();
        let base = home.join("lemma");
        let made = make_beneath(&base, &base.join("c/2026-12-09/s")).unwrap();
        assert_eq!(made, home.join("elsewhere/lemma/c/2026-12-09/s"));
        // A folder under it replaced with a link to the home folder is not.
        std::fs::remove_dir(&made).unwrap();
        std::os::unix::fs::symlink(&home, &made).unwrap();
        assert!(make_beneath(&base, &base.join("c/2026-12-09/s")).is_err());
        std::fs::remove_file(&made).unwrap();
        std::fs::remove_dir(home.join("elsewhere/lemma/c/2026-12-09")).unwrap();
        std::os::unix::fs::symlink(&home, home.join("elsewhere/lemma/c/2026-12-09")).unwrap();
        assert!(make_beneath(&base, &base.join("c/2026-12-09/s")).is_err());
        assert!(!home.join("s").exists());
        assert!(make_beneath(&base, &base.join("c/../x")).is_err());
    }

    /// A link in the way and the filesystem failing are told apart by the
    /// I/O error under the message, not by its text.
    #[cfg(unix)]
    #[test]
    fn the_io_error_survives_a_failed_walk() {
        use std::os::unix::fs::PermissionsExt as _;
        let root = tempfile::tempdir().unwrap();
        let base = root.path().join("lemma");
        std::fs::create_dir_all(base.join("c")).unwrap();
        // A folder nobody may open: the filesystem refusing, not a link.
        let shut = base.join("c").join("shut");
        std::fs::create_dir(&shut).unwrap();
        std::fs::set_permissions(&shut, std::fs::Permissions::from_mode(0o000)).unwrap();
        let error = make_beneath(&base, &shut.join("s")).unwrap_err();
        std::fs::set_permissions(&shut, std::fs::Permissions::from_mode(0o700)).unwrap();
        let io = error
            .downcast_ref::<std::io::Error>()
            .expect("the I/O error is kept");
        assert_eq!(io.kind(), std::io::ErrorKind::PermissionDenied, "{error:#}");

        // A link where a folder should be, under the link sentence.
        std::fs::create_dir_all(root.path().join("elsewhere")).unwrap();
        std::os::unix::fs::symlink(root.path().join("elsewhere"), base.join("c").join("link"))
            .unwrap();
        let error = make_beneath(&base, &base.join("c/link/s")).unwrap_err();
        let io = error
            .downcast_ref::<std::io::Error>()
            .expect("the I/O error is kept");
        // ELOOP, or ENOTDIR where `O_DIRECTORY` is checked first (macOS).
        assert!(
            [rustix::io::Errno::LOOP, rustix::io::Errno::NOTDIR]
                .map(|errno| Some(errno.raw_os_error()))
                .contains(&io.raw_os_error()),
            "{error:#}"
        );
        assert!(format!("{error:#}").contains("symbolic links"), "{error:#}");
    }

    /// An ancestor swapped for a link after the walk has passed it does not
    /// steer the rest of the walk: it carries on in the folder it opened.
    #[cfg(unix)]
    #[test]
    fn a_swapped_ancestor_does_not_steer_the_folders_made_after_it() {
        use rustix::fs::{Mode, OFlags};
        use std::ffi::OsStr;

        let temp = tempfile::tempdir().unwrap();
        let home = std::fs::canonicalize(temp.path()).unwrap();
        let base = home.join("lemma");
        std::fs::create_dir_all(base.join("c")).unwrap();
        let opened = rustix::fs::open(
            base.join("c"),
            OFlags::DIRECTORY | OFlags::RDONLY,
            Mode::empty(),
        )
        .unwrap();
        // A command moves `c` aside and puts a link to the home folder there.
        std::fs::rename(base.join("c"), base.join("moved")).unwrap();
        std::os::unix::fs::symlink(&home, base.join("c")).unwrap();
        make_chain(opened, [OsStr::new("d"), OsStr::new("s")]).unwrap();
        assert!(base.join("moved/d/s").is_dir());
        assert!(!home.join("d").exists());
        // And a link met in the walk itself is refused, not followed.
        let opened =
            rustix::fs::open(&base, OFlags::DIRECTORY | OFlags::RDONLY, Mode::empty()).unwrap();
        assert!(make_chain(opened, [OsStr::new("c"), OsStr::new("d")]).is_err());
        assert!(!home.join("d").exists());
    }
}
