//! The Seatbelt profile an exec-server runs under, and how it is invoked.
//!
//! The profile is compiled into the binary rather than shipped beside it, as
//! the adapter manifest is: nothing has to be packaged, a sandboxed process
//! cannot rewrite the policy it will be confined by next time, and the profile
//! a test proves is byte for byte the one that runs.

use std::ffi::OsString;
use std::path::{Path, PathBuf};

/// `resources/host-sandbox.sb`.
pub const PROFILE: &str = include_str!("../../resources/host-sandbox.sb");

/// Where macOS keeps the sandbox launcher.
pub const SANDBOX_EXEC: &str = "/usr/bin/sandbox-exec";

/// The most granted folders the profile has parameters for (`GRANT_0` ..
/// `GRANT_7`). A workspace asking for more is refused rather than silently
/// given fewer.
pub const MAX_GRANTS: usize = 8;

/// Every credential path the profile denies under `HOME`, relative to it, as
/// a `subpath` or a `literal`.
///
/// The profile names them itself; this copy exists to find the ones that are
/// symbolic links, whose targets the kernel matches instead (see
/// `resolved_credentials`), and to keep a CLI root from widening reads over
/// any of them (`lemma_cli_root`). A test holds the two lists together, in
/// both directions.
pub const CREDENTIAL_PATHS: &[&str] = &[
    ".ssh",
    ".aws",
    ".gnupg",
    ".config/gcloud",
    ".azure",
    ".kube",
    ".docker/config.json",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    ".config/git/credentials",
    ".pgpass",
    ".my.cnf",
    ".vault-token",
    ".cargo/credentials",
    ".cargo/credentials.toml",
    ".gem/credentials",
    ".terraform.d",
    ".config/op",
    ".password-store",
    ".codex/auth.json",
    ".claude/.credentials.json",
    ".zsh_history",
    ".zsh_sessions",
    ".bash_history",
    ".bash_sessions",
    ".local/share/fish/fish_history",
    ".python_history",
    ".node_repl_history",
    ".psql_history",
    ".mysql_history",
    ".sqlite_history",
    ".irb_history",
    "Library/Keychains",
    "Library/Application Support/Google/Chrome",
    "Library/Application Support/Chromium",
    "Library/Application Support/Microsoft Edge",
    "Library/Application Support/Vivaldi",
    "Library/Application Support/com.operasoftware.Opera",
    "Library/Application Support/Firefox",
    "Library/Application Support/Arc",
    "Library/Application Support/BraveSoftware",
    "Library/Application Support/Slack",
    "Library/Application Support/discord",
    "Library/Safari",
    "Library/Mail",
    "Library/Messages",
    "Library/Cookies",
    "Library/Application Support/Lemma",
    "Library/Caches/lemma-desktop",
    "Library/Preferences/lemma-desktop.plist",
    ".lemma",
];

/// The credential names the profile denies by `prefix` under `HOME`: every
/// copy of the desktop app's own data, whatever its bundle id.
pub const CREDENTIAL_PREFIXES: &[&str] = &[
    "Library/Application Support/work.lemma.",
    "Library/WebKit/work.lemma.",
    "Library/HTTPStorages/work.lemma.",
    "Library/Caches/work.lemma.",
    "Library/Preferences/work.lemma.",
];

/// The coding agents' and tools' settings folders the profile keeps as they
/// are (`keep-as-is`): each can name a program that something outside the
/// sandbox runs without being asked.
pub const KEPT_FOLDERS: &[&str] = &[
    ".claude",
    ".codex",
    ".gemini",
    ".opencode",
    ".cursor",
    ".vscode",
    ".idea",
];

/// The single files of the same kind.
pub const KEPT_FILES: &[&str] = &["opencode.json", ".mcp.json", ".envrc"];

/// How deep under the root and each grant `existing_repositories` looks for
/// a repository the owner already has: a bound folder of projects holds a
/// repository per project, and a project holds its submodules.
const REPOSITORY_DEPTH: usize = 6;
/// The most folders one start reads, so a bound folder the size of a disk
/// does not hold the exec-server's start up.
const REPOSITORY_SEARCH_BUDGET: usize = 20_000;
/// The most repositories one profile keeps.
const MAX_KEPT_REPOSITORIES: usize = 128;
/// Folders that hold dependencies and build output, never a repository of
/// the owner's.
const NOT_SEARCHED: &[&str] = &[
    "node_modules",
    ".venv",
    "venv",
    "target",
    "__pycache__",
    ".cache",
];

/// Whether this machine can confine commands at all.
#[must_use]
pub fn available() -> bool {
    cfg!(target_os = "macos") && Path::new(SANDBOX_EXEC).is_file()
}

/// What one exec-server is confined to. Every path is canonical: the kernel
/// matches real paths, so `/var/...` has to arrive as `/private/var/...`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Confinement {
    pub root: PathBuf,
    pub home: PathBuf,
    /// This exec-server's own `$TMPDIR`.
    pub tmp: PathBuf,
    /// The owner's per-user temporary folder, which `mktemp` and the system
    /// frameworks use whatever `$TMPDIR` says.
    pub user_tmp: PathBuf,
    /// Where package managers keep their caches for host commands, instead of
    /// the owner's own (`cache_environment`).
    pub cache: PathBuf,
    pub grants: Vec<PathBuf>,
    /// Lemma's own `lemma` CLI for this workspace's commands: a folder whose
    /// `bin/` goes first on `PATH`, readable even where Lemma's data is not
    /// (`lemma_cli_root`).
    pub lemma_cli: Option<PathBuf>,
    /// How this workspace's commands reach the agent's browser, which runs
    /// outside this confinement (`host_browser`): the gate's loopback port,
    /// Chrome's own debugging port, which commands may not connect to or bind
    /// (`BROWSER_CHROME_PORT`), and the one folder a command may connect a
    /// Unix socket in, for `agent-browser`'s own daemon (`BROWSER_SOCKETS`).
    pub browser: Option<crate::host_browser::Wiring>,
}

impl Confinement {
    /// `sandbox-exec`'s own arguments, up to and not including the command.
    ///
    /// `-p` rather than `-f`: the profile is in this binary, and writing it to
    /// a file first would only add a file for something to tamper with.
    ///
    /// # Errors
    /// When something the profile must keep as it is cannot be spelt in it --
    /// a repository whose path is not UTF-8, which a regular expression cannot
    /// name -- the exec-server is not started at all rather than started with
    /// that repository's config and hooks writable.
    pub fn sandbox_arguments(&self) -> std::io::Result<Vec<OsString>> {
        let mut arguments: Vec<OsString> = vec!["-p".into(), PROFILE.into()];
        let mut define = |name: &str, value: &Path| {
            arguments.push("-D".into());
            let mut pair = OsString::from(format!("{name}="));
            pair.push(value.as_os_str());
            arguments.push(pair);
        };
        define("ROOT", &self.root);
        define("HOME", &self.home);
        define("TMP", &self.tmp);
        define("USER_TMP", &self.user_tmp);
        define("CACHE", &self.cache);
        let grants: Vec<&PathBuf> = self.grants.iter().take(MAX_GRANTS).collect();
        for (index, grant) in grants.iter().enumerate() {
            define(&format!("GRANT_{index}"), grant);
        }
        for (index, resolved) in resolved_credentials(&self.home).iter().enumerate() {
            define(&format!("RESOLVED_{index}"), resolved);
        }
        let registry = registry_inside(&self.root);
        if let Some(registry) = &registry {
            define("REGISTRY", registry);
            // The root base: an Agent Host run starts somewhere in it, and
            // fetches in its own clones there.
            define("HOST_CLONES", &self.root.join("repos"));
        }
        if let Some(cli) = &self.lemma_cli {
            define("LEMMA_CLI", cli);
        }
        if let Some(browser) = &self.browser {
            define("BROWSER_SOCKETS", &browser.sockets);
            if let Some(commands) = &browser.commands {
                define("BROWSER_COMMANDS", commands);
            }
        }
        let unrepresentable = |what: &Path| {
            std::io::Error::other(format!(
                "cannot confine commands here: {} is not a UTF-8 path, which the sandbox profile cannot keep as it is",
                what.display()
            ))
        };
        let repositories = existing_repositories(&self.root, &grants);
        if let Some(git) = repositories.iter().find(|git| git.to_str().is_none()) {
            return Err(unrepresentable(git));
        }
        // On the root base `KEEP_ANY_DEPTH` keeps every `.git` under the root
        // wherever it is moved to, and its folders are conversations' to
        // tidy away: only the grants' repositories need their folders kept.
        let moveable: Vec<PathBuf> = repositories
            .iter()
            .filter(|git| registry.is_none() || !git.starts_with(&self.root))
            .cloned()
            .collect();
        let mut texts = vec![
            ("KEEP_REPOSITORIES", repositories_pattern(&repositories)),
            (
                "KEEP_REPOSITORY_ENTRIES",
                repository_entries_pattern(&moveable, &self.root, &grants),
            ),
        ];
        if registry.is_some() {
            let any_depth = any_depth_pattern(&self.root);
            if any_depth.is_none() {
                return Err(unrepresentable(&self.root));
            }
            texts.push(("KEEP_ANY_DEPTH", any_depth));
        }
        if let Some(browser) = &self.browser {
            texts.push(("BROWSER_CHROME_PORT", Some(browser.chrome_port.to_string())));
        }
        for (name, value) in texts {
            if let Some(value) = value {
                arguments.push("-D".into());
                arguments.push(format!("{name}={value}").into());
            }
        }
        Ok(arguments)
    }

    /// `PATH` for this workspace's commands: Lemma's CLI first, then the
    /// pack's workspace toolchain when it ships one, then the agent's
    /// browser's `agent-browser`, then the owner's own. First, so the `lemma`
    /// a command runs is the one this Lemma shipped -- the same release as the
    /// server it talks to -- rather than whatever version the owner installed
    /// themselves, if any. The toolchain (`tools/bin`: `python3` with pandas
    /// and matplotlib, `lit`, `pnpm`, ...) is the VM sandbox's, so an agent
    /// finds the libraries it was told about; it sits inside the CLI root,
    /// which is already readable to commands. The `agent-browser` is the one
    /// pointed at the agent's browser, not an owner's own driving their Chrome.
    #[must_use]
    pub fn path_with_cli(&self, owners: Option<&std::ffi::OsStr>) -> Option<OsString> {
        let root = self.lemma_cli.as_ref();
        let commands = self
            .browser
            .as_ref()
            .and_then(|browser| browser.commands.clone());
        if root.is_none() && commands.is_none() {
            return None;
        }
        let mut entries: Vec<PathBuf> = Vec::new();
        if let Some(root) = root {
            entries.push(root.join("bin"));
            let tools = root.join(TOOLS_BIN);
            if tools.is_dir() {
                entries.push(tools);
            }
        }
        entries.extend(commands);
        if let Some(owners) = owners {
            entries.extend(std::env::split_paths(owners));
        }
        // Last: the pack's `node`, for a Mac without one. An owner's own Node
        // -- the version their projects pin -- wins.
        if let Some(fallback) = root.map(|root| root.join(TOOLS_FALLBACK_BIN))
            && fallback.is_dir()
        {
            entries.push(fallback);
        }
        std::env::join_paths(entries).ok()
    }

    /// What else the toolchain needs in a command's environment: the pack's
    /// Node libraries (readability, turndown, jsdom) on `NODE_PATH`, so a
    /// script run by whichever `node` resolves can `require` them, as in the
    /// VM sandbox.
    #[must_use]
    pub fn tools_environment(&self) -> Vec<(&'static str, PathBuf)> {
        let Some(root) = &self.lemma_cli else {
            return Vec::new();
        };
        let modules = root.join(TOOLS_NODE_MODULES);
        if modules.is_dir() {
            vec![("NODE_PATH", modules)]
        } else {
            Vec::new()
        }
    }
}

/// The pack's workspace toolchain inside a CLI root: see `path_with_cli`.
pub const TOOLS_BIN: &str = "tools/bin";
/// The toolchain's commands that give way to the owner's own.
pub const TOOLS_FALLBACK_BIN: &str = "tools/fallback-bin";
/// The toolchain's Node libraries.
pub const TOOLS_NODE_MODULES: &str = "tools/node/node_modules";

/// Where Lemma's own data sits under the owner's home that a CLI root may
/// be in: the host packs, which hold code and nothing secret. The rest of
/// that folder -- pairing secrets, the app's database and vault -- stays
/// denied however a root is named.
pub const CLI_ROOT_EXCEPTION: &str = "Library/Application Support/Lemma/runtime";

/// Where the Agent Host keeps the CLIs it downloads for hosted runs, in its
/// default data directory (`lemma_cli::download`). Code and nothing secret,
/// like the host packs; the host's pairing secrets beside it stay denied.
pub const DOWNLOADED_CLI_EXCEPTION: &str = "Library/Application Support/Lemma/agent-host/cli";

/// The `lemma` CLI root Lemma named for a workspace, if it is one commands
/// may be given.
///
/// Lemma names it -- the server knows which CLI is its own release -- and
/// this host decides whether to widen what commands can read to it, as it
/// does for every folder Lemma names. A root is a folder holding `bin/lemma`.
/// It may not be the home folder or contain it, and it may not sit inside a
/// credential path the profile denies, except the host packs'
/// (`CLI_ROOT_EXCEPTION`): allowing a read there would undo the denial.
#[must_use]
pub fn lemma_cli_root(raw: &str, home: &Path) -> Option<PathBuf> {
    let root = std::fs::canonicalize(raw).ok()?;
    if !root.join("bin/lemma").is_file() || home.starts_with(&root) {
        return None;
    }
    let excepted = [CLI_ROOT_EXCEPTION, DOWNLOADED_CLI_EXCEPTION]
        .iter()
        .any(|exception| root.starts_with(home.join(exception)));
    // The profile allows the CLI root's reads after every denial, so a root
    // that holds a denied path -- `~/Library`, which holds the keychains and
    // every browser's profile -- would make that path readable too. Refused
    // whatever else it holds; a pack's own folder holds none.
    let with_real = |path: PathBuf| {
        let real = std::fs::canonicalize(&path).ok();
        std::iter::once(path).chain(real)
    };
    let denied = CREDENTIAL_PATHS
        .iter()
        .flat_map(|relative| with_real(home.join(relative)))
        .any(|denied| denied.starts_with(&root) || (!excepted && root.starts_with(&denied)));
    // A prefix names no folder of its own: the folder it is in may not be
    // inside the root, and the root may not start with it.
    let prefixed = CREDENTIAL_PREFIXES.iter().any(|prefix| {
        let prefix = home.join(prefix);
        let holds = prefix.parent().is_some_and(|folder| {
            with_real(folder.to_path_buf()).any(|folder| folder.starts_with(&root))
        });
        let inside = root
            .to_str()
            .zip(prefix.to_str())
            .is_some_and(|(root, prefix)| root.starts_with(prefix));
        holds || inside
    });
    (!denied && !prefixed).then_some(root)
}

/// The conversation directory registry, when the root holds it: a root that
/// is the whole root base (`OpenParams::machine`). Which folder each paired
/// workspace owns is the host's record, not a command's to rewrite, so the
/// profile keeps it read-only there. Read from the disk when the exec-server
/// starts, as `existing_repositories` is; the relay makes the registry before
/// it starts one on the root base.
fn registry_inside(root: &Path) -> Option<PathBuf> {
    let folder = crate::conversation_directory::registry_folder(root);
    std::fs::symlink_metadata(folder.join("directories.sqlite3"))
        .is_ok_and(|metadata| metadata.is_file())
        .then_some(folder)
}

/// The `.git` of every repository in the root and each grant, at any depth
/// up to `REPOSITORY_DEPTH`, where one exists now: a bound folder of
/// projects, a project's submodules and nested checkouts.
///
/// Read when an exec-server starts, not when a workspace is chosen, so a
/// repository a command made becomes the owner's to keep from the next start
/// on -- and a folder gaining one does not count as a different workspace.
/// Symbolic links are not followed: what a link reaches is not in the folder.
///
/// The root's and each grant's own repository are looked for first and kept
/// whatever the search below finds: a root full of repositories must not use
/// up `MAX_KEPT_REPOSITORIES` before a grant's own `.git` is reached.
fn existing_repositories(root: &Path, grants: &[&PathBuf]) -> Vec<PathBuf> {
    let folders = || std::iter::once(root).chain(grants.iter().map(|grant| grant.as_path()));
    let mut found: Vec<PathBuf> = Vec::new();
    for folder in folders() {
        let git = folder.join(".git");
        if found.len() < MAX_KEPT_REPOSITORIES
            && std::fs::symlink_metadata(&git).is_ok()
            && !found.contains(&git)
        {
            found.push(git);
        }
    }
    let mut budget = REPOSITORY_SEARCH_BUDGET;
    for folder in folders() {
        let mut pending = vec![(folder.to_path_buf(), 0)];
        while let Some((directory, depth)) = pending.pop() {
            if budget == 0 || found.len() >= MAX_KEPT_REPOSITORIES {
                tracing::warn!(
                    root = %root.display(),
                    "more folders or repositories than the sandbox profile keeps; the rest are not kept"
                );
                return found;
            }
            budget -= 1;
            let git = directory.join(".git");
            if std::fs::symlink_metadata(&git).is_ok() && !found.contains(&git) {
                found.push(git);
            }
            if depth == REPOSITORY_DEPTH {
                continue;
            }
            let Ok(entries) = std::fs::read_dir(&directory) else {
                continue;
            };
            for entry in entries.flatten() {
                let name = entry.file_name();
                let searched = entry.file_type().is_ok_and(|kind| kind.is_dir())
                    && name != ".git"
                    && !NOT_SEARCHED.iter().any(|skipped| name == *skipped);
                if searched {
                    pending.push((entry.path(), depth + 1));
                }
            }
        }
    }
    found
}

/// One regular expression for the profile's `KEEP_REPOSITORIES`: each `.git`,
/// its config and hooks, and the config and hooks of the submodules under its
/// `modules`. A path that is not UTF-8 cannot be spelt in one and is left out.
fn repositories_pattern(gits: &[PathBuf]) -> Option<String> {
    let alternatives: Vec<String> = gits
        .iter()
        .filter_map(|git| git.to_str())
        .map(regex_quote)
        .collect();
    (!alternatives.is_empty()).then(|| {
        format!(
            "^({})((/modules/.+)?/(config|hooks(/.*)?))?$",
            alternatives.join("|")
        )
    })
}

/// One regular expression for the profile's `KEEP_REPOSITORY_ENTRIES`: every
/// folder from the root or a grant (not included: the profile keeps those
/// itself) down to each repository in `gits`, the repository's own folder
/// included, matched exactly. Renaming any of them would move the `.git`
/// away from the path `KEEP_REPOSITORIES` keeps.
fn repository_entries_pattern(
    gits: &[PathBuf],
    root: &Path,
    grants: &[&PathBuf],
) -> Option<String> {
    let bases: Vec<&Path> = std::iter::once(root)
        .chain(grants.iter().map(|grant| grant.as_path()))
        .collect();
    let mut entries: Vec<&Path> = Vec::new();
    for git in gits {
        let mut folder = git.parent();
        while let Some(current) = folder {
            if bases.contains(&current) || !bases.iter().any(|base| current.starts_with(base)) {
                break;
            }
            if !entries.contains(&current) {
                entries.push(current);
            }
            folder = current.parent();
        }
    }
    let alternatives: Vec<String> = entries
        .iter()
        .filter_map(|entry| entry.to_str())
        .map(regex_quote)
        .collect();
    (!alternatives.is_empty()).then(|| format!("^({})$", alternatives.join("|")))
}

/// One regular expression for the profile's `KEEP_ANY_DEPTH`: under `root`,
/// at any depth, every kept settings folder and file, and every repository's
/// `.git` with its config and hooks.
fn any_depth_pattern(root: &Path) -> Option<String> {
    let alternatives = |names: &[&str]| {
        names
            .iter()
            .map(|name| regex_quote(name))
            .collect::<Vec<_>>()
            .join("|")
    };
    Some(format!(
        r"^{}/(.+/)?(({})(/.*)?|{}|\.git((/modules/.+)?/(config|hooks(/.*)?))?)$",
        regex_quote(root.to_str()?),
        alternatives(KEPT_FOLDERS),
        alternatives(KEPT_FILES),
    ))
}

/// `text`, matched literally by a Seatbelt regular expression.
fn regex_quote(text: &str) -> String {
    let mut quoted = String::with_capacity(text.len());
    for character in text.chars() {
        if r"\.+*?()[]{}^$|".contains(character) {
            quoted.push('\\');
        }
        quoted.push(character);
    }
    quoted
}

/// Where each credential path really is, for the ones that are symbolic
/// links somewhere else. The kernel matches the resolved path, so a denial of
/// `~/.ssh` alone does nothing for a `~/.ssh` that links into a dotfiles
/// repository.
///
/// Every one of them, however many: the profile denies each `RESOLVED_n` it
/// is given. And every entry a `CREDENTIAL_PREFIXES` name matches as it is
/// now, since a `prefix` rule is matched against the resolved path too: a
/// linked `~/Library/WebKit/work.lemma.desktop` is denied where it points.
#[must_use]
pub fn resolved_credentials(home: &Path) -> Vec<PathBuf> {
    let mut paths: Vec<PathBuf> = CREDENTIAL_PATHS
        .iter()
        .map(|relative| home.join(relative))
        .collect();
    for prefix in CREDENTIAL_PREFIXES {
        let prefix = home.join(prefix);
        let (Some(folder), Some(start)) = (prefix.parent(), prefix.file_name()) else {
            continue;
        };
        let Ok(entries) = std::fs::read_dir(folder) else {
            continue;
        };
        paths.extend(entries.flatten().filter_map(|entry| {
            let name = entry.file_name();
            name.as_encoded_bytes()
                .starts_with(start.as_encoded_bytes())
                .then(|| folder.join(name))
        }));
    }
    let mut resolved = Vec::new();
    for path in paths {
        let Ok(real) = std::fs::canonicalize(&path) else {
            continue;
        };
        if real != path && !resolved.contains(&real) {
            resolved.push(real);
        }
    }
    resolved
}

/// The environment that sends package managers to `cache` rather than to the
/// owner's own caches, which the profile does not let a command write -- and
/// which the owner's unconfined terminal would otherwise run code out of.
#[must_use]
pub fn cache_environment(cache: &Path) -> Vec<(&'static str, PathBuf)> {
    vec![
        ("XDG_CACHE_HOME", cache.to_path_buf()),
        ("npm_config_cache", cache.join("npm")),
        ("npm_config_store_dir", cache.join("pnpm-store")),
        ("npm_config_devdir", cache.join("node-gyp")),
        ("YARN_CACHE_FOLDER", cache.join("yarn")),
        ("BUN_INSTALL_CACHE_DIR", cache.join("bun")),
        ("COREPACK_HOME", cache.join("corepack")),
        ("DENO_DIR", cache.join("deno")),
        ("PIP_CACHE_DIR", cache.join("pip")),
        ("UV_CACHE_DIR", cache.join("uv")),
        ("POETRY_CACHE_DIR", cache.join("poetry")),
        ("CARGO_HOME", cache.join("cargo")),
        ("GOMODCACHE", cache.join("go/mod")),
        ("GOCACHE", cache.join("go/build")),
        ("GRADLE_USER_HOME", cache.join("gradle")),
        ("CLANG_MODULE_CACHE_PATH", cache.join("clang")),
        // `pip install --user` lands here, and the pack's `python3` imports
        // it: the pack itself is read-only to commands.
        ("PYTHONUSERBASE", cache.join("python-user")),
        // matplotlib writes its font cache on first import.
        ("MPLCONFIGDIR", cache.join("matplotlib")),
        // `git init` copies its template's hooks into `.git/hooks`, which the
        // profile keeps read-only; an empty template makes none.
        ("GIT_TEMPLATE_DIR", cache.join("git-template")),
    ]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_registry_is_kept_only_where_the_root_holds_it() {
        let directory = tempfile::tempdir().unwrap();
        let root = directory.path().to_path_buf();
        let confinement = |root: &Path| Confinement {
            root: root.to_path_buf(),
            home: "/h".into(),
            tmp: "/t".into(),
            user_tmp: "/u".into(),
            cache: "/c".into(),
            grants: Vec::new(),
            lemma_cli: None,
            browser: None,
        };
        let defines = |confinement: Confinement| -> Vec<String> {
            confinement
                .sandbox_arguments()
                .unwrap()
                .iter()
                .filter_map(|argument| argument.to_str().map(str::to_owned))
                .filter(|argument| argument.starts_with("REGISTRY="))
                .collect()
        };
        // A conversation's folder, even one with a `.lemma` of its own.
        std::fs::create_dir_all(root.join(".lemma")).unwrap();
        assert!(defines(confinement(&root)).is_empty());
        // The root base, which holds the host's registry.
        crate::conversation_directory::ensure_registry(&root).unwrap();
        assert_eq!(
            defines(confinement(&root)),
            vec![format!("REGISTRY={}", root.join(".lemma").display())]
        );
        assert!(PROFILE.contains("(param \"REGISTRY\")"));
    }

    #[test]
    fn every_grant_the_profile_can_express_is_passed_and_no_more() {
        let confinement = Confinement {
            root: "/r".into(),
            home: "/h".into(),
            tmp: "/t".into(),
            user_tmp: "/u".into(),
            cache: "/c".into(),
            grants: (0..10)
                .map(|index| PathBuf::from(format!("/g{index}")))
                .collect(),
            lemma_cli: Some("/cli".into()),
            browser: None,
        };
        let arguments = confinement.sandbox_arguments().unwrap();
        let defines: Vec<_> = arguments
            .iter()
            .filter_map(|argument| argument.to_str())
            .filter(|argument| argument.contains('='))
            .collect();
        assert!(defines.contains(&"ROOT=/r"));
        assert!(defines.contains(&"GRANT_7=/g7"));
        assert!(!defines.iter().any(|define| define.starts_with("GRANT_8")));
        assert!(defines.contains(&"LEMMA_CLI=/cli"));
        assert!(PROFILE.contains("(param \"LEMMA_CLI\")"));
        for index in 0..MAX_GRANTS {
            assert!(
                PROFILE.contains(&format!("(param \"GRANT_{index}\")")),
                "the profile has no rule for GRANT_{index}"
            );
        }
        for name in ["KEEP_REPOSITORIES", "KEEP_ANY_DEPTH", "HOST_CLONES"] {
            assert!(
                PROFILE.contains(&format!("(param \"{name}\")")),
                "the profile has no rule for {name}"
            );
        }
        assert!(PROFILE.contains("(param \"KEEP_REPOSITORY_ENTRIES\")"));
        // RESOLVED_n are walked from 0 until one is missing, not listed.
        assert!(PROFILE.contains("(string-append \"RESOLVED_\" (number->string index))"));
        assert!(PROFILE.contains("(deny-resolved-from 0)"));
    }

    /// Every `(home-path "/…")` the profile's credential denial names, with
    /// whether it is a `prefix`.
    fn profile_credentials() -> Vec<(String, bool)> {
        // A Windows checkout has the profile with CRLF line endings.
        let profile = PROFILE.replace("\r\n", "\n");
        let start = profile
            .find("(deny file-read* file-write*\n  (subpath (home-path")
            .expect("the profile's credential denial");
        let block = &profile[start..];
        let block = &block[..block.find("\n\n").expect("the denial ends")];
        block
            .lines()
            .map(str::trim)
            .filter_map(|line| {
                let prefix = line.starts_with("(prefix ");
                let (_, rest) = line.split_once("(home-path \"/")?;
                let (relative, _) = rest.split_once('"')?;
                Some((relative.to_owned(), prefix))
            })
            .collect()
    }

    #[test]
    fn the_credential_lists_here_are_exactly_the_profiles() {
        let profile = profile_credentials();
        assert!(profile.len() > 40, "{profile:?}");
        for (relative, prefix) in &profile {
            let list = if *prefix {
                CREDENTIAL_PREFIXES
            } else {
                CREDENTIAL_PATHS
            };
            assert!(
                list.contains(&relative.as_str()),
                "the profile denies {relative}, which is not resolved for links here"
            );
        }
        for (list, prefix) in [(CREDENTIAL_PATHS, false), (CREDENTIAL_PREFIXES, true)] {
            for relative in list {
                assert!(
                    profile.contains(&((*relative).to_owned(), prefix)),
                    "{relative} is resolved for links but the profile does not deny it"
                );
            }
        }
    }

    #[test]
    fn the_kept_settings_here_are_the_profiles() {
        for folder in KEPT_FOLDERS {
            assert!(
                PROFILE.contains(&format!("(subpath (string-append folder \"/{folder}\"))")),
                "{folder} is not kept at the top of the root"
            );
        }
        for file in KEPT_FILES {
            assert!(
                PROFILE.contains(&format!("(literal (string-append folder \"/{file}\"))")),
                "{file} is not kept at the top of the root"
            );
        }
    }

    #[test]
    fn repositories_are_found_at_depth_without_following_links() {
        let directory = tempfile::tempdir().unwrap();
        let root = std::fs::canonicalize(directory.path()).unwrap();
        for git in [
            ".git",
            "projects/a/.git",
            "projects/a/vendor/sub/.git",
            "node_modules/x/.git",
        ] {
            std::fs::create_dir_all(root.join(git)).unwrap();
        }
        let outside = tempfile::tempdir().unwrap();
        std::fs::create_dir_all(outside.path().join(".git")).unwrap();
        #[cfg(unix)]
        std::os::unix::fs::symlink(outside.path(), root.join("linked")).unwrap();
        let mut found = existing_repositories(&root, &[]);
        found.sort();
        assert_eq!(
            found,
            [
                root.join(".git"),
                root.join("projects/a/.git"),
                root.join("projects/a/vendor/sub/.git"),
            ]
        );
        let pattern = repositories_pattern(&found).unwrap();
        assert!(pattern.starts_with(&format!("^({}", regex_quote(root.to_str().unwrap()))));
        assert_eq!(regex_quote("/a.b/c+d"), r"/a\.b/c\+d");
        assert!(repositories_pattern(&[]).is_none());
    }

    #[cfg(unix)]
    #[test]
    fn every_folder_between_a_base_and_a_kept_repository_keeps_its_entry() {
        let root = Path::new("/r");
        let grant = PathBuf::from("/g");
        let gits = [
            PathBuf::from("/r/.git"),
            PathBuf::from("/g/projects/app/.git"),
            PathBuf::from("/g/projects/lib/.git"),
        ];
        assert_eq!(
            repository_entries_pattern(&gits, root, &[&grant]).unwrap(),
            "^(/g/projects/app|/g/projects|/g/projects/lib)$"
        );
        // A base's own repository moves only with the base, which the
        // profile keeps itself.
        assert!(repository_entries_pattern(&gits[..1], root, &[&grant]).is_none());
    }

    #[cfg(unix)]
    #[test]
    fn every_linked_credential_is_resolved_however_many_and_prefixed_ones_too() {
        let directory = tempfile::tempdir().unwrap();
        let base = std::fs::canonicalize(directory.path()).unwrap();
        let home = base.join("home");
        let mut expected = Vec::new();
        let mut link = |relative: &str| {
            let target = base.join("elsewhere").join(expected.len().to_string());
            std::fs::create_dir_all(&target).unwrap();
            let path = home.join(relative);
            std::fs::create_dir_all(path.parent().unwrap()).unwrap();
            std::os::unix::fs::symlink(&target, &path).unwrap();
            expected.push(target);
        };
        for relative in CREDENTIAL_PATHS {
            link(relative);
        }
        link("Library/WebKit/work.lemma.desktop");
        link("Library/Caches/work.lemma.desktop.rc");
        // Not a prefix match: left alone.
        std::fs::create_dir_all(base.join("elsewhere/other")).unwrap();
        std::os::unix::fs::symlink(
            base.join("elsewhere/other"),
            home.join("Library/WebKit/com.other"),
        )
        .unwrap();
        let mut resolved = resolved_credentials(&home);
        resolved.sort();
        expected.sort();
        assert_eq!(resolved, expected);
        assert!(resolved.len() > 16);
    }

    #[test]
    fn a_grants_own_repository_is_kept_when_the_root_holds_more_than_the_limit() {
        let directory = tempfile::tempdir().unwrap();
        let base = std::fs::canonicalize(directory.path()).unwrap();
        let root = base.join("root");
        for index in 0..MAX_KEPT_REPOSITORIES + 4 {
            std::fs::create_dir_all(root.join(format!("projects/p{index}/.git"))).unwrap();
        }
        let grant = base.join("grant");
        std::fs::create_dir_all(grant.join(".git")).unwrap();
        std::fs::create_dir_all(root.join(".git")).unwrap();
        let found = existing_repositories(&root, &[&grant]);
        assert_eq!(found.len(), MAX_KEPT_REPOSITORIES);
        assert!(found.contains(&root.join(".git")));
        assert!(
            found.contains(&grant.join(".git")),
            "the grant's own .git is kept"
        );
    }

    #[cfg(unix)]
    #[test]
    fn a_linked_credential_folder_is_denied_where_it_really_is() {
        let directory = tempfile::tempdir().unwrap();
        let base = std::fs::canonicalize(directory.path()).unwrap();
        let home = base.join("home");
        let dotfiles = base.join("dotfiles/ssh");
        std::fs::create_dir_all(&home).unwrap();
        std::fs::create_dir_all(&dotfiles).unwrap();
        std::os::unix::fs::symlink(&dotfiles, home.join(".ssh")).unwrap();
        assert_eq!(resolved_credentials(&home), [dotfiles]);
    }

    #[cfg(unix)]
    fn cli_root(at: &Path) -> PathBuf {
        std::fs::create_dir_all(at.join("bin")).unwrap();
        std::fs::write(at.join("bin/lemma"), "#!/bin/sh\n").unwrap();
        std::fs::canonicalize(at).unwrap()
    }

    #[cfg(unix)]
    #[test]
    fn a_cli_root_is_a_folder_with_bin_lemma_outside_the_owners_secrets() {
        let directory = tempfile::tempdir().unwrap();
        let base = std::fs::canonicalize(directory.path()).unwrap();
        let home = base.join("home");
        std::fs::create_dir_all(&home).unwrap();

        let anywhere = cli_root(&base.join("elsewhere"));
        assert_eq!(
            lemma_cli_root(anywhere.to_str().unwrap(), &home),
            Some(anywhere)
        );

        // A host pack's, inside Lemma's otherwise denied data.
        let pack = cli_root(&home.join(CLI_ROOT_EXCEPTION).join("releases/1/backend"));
        assert_eq!(lemma_cli_root(pack.to_str().unwrap(), &home), Some(pack));

        // Anywhere else in Lemma's data, or in a credential folder, is not
        // widened to commands whatever it holds.
        let pairing = cli_root(&home.join("Library/Application Support/Lemma/agent-host"));
        assert_eq!(lemma_cli_root(pairing.to_str().unwrap(), &home), None);
        let ssh = cli_root(&home.join(".ssh/tools"));
        assert_eq!(lemma_cli_root(ssh.to_str().unwrap(), &home), None);

        // Nor a folder that holds one: the read the profile allows on the
        // root comes after the denials, and would undo them.
        std::fs::create_dir_all(home.join("Library/Keychains")).unwrap();
        let library = cli_root(&home.join("Library"));
        assert_eq!(lemma_cli_root(library.to_str().unwrap(), &home), None);
        let dotfiles = cli_root(&home.join("dotfiles"));
        std::fs::create_dir_all(dotfiles.join("ssh")).unwrap();
        std::os::unix::fs::symlink(dotfiles.join("ssh"), home.join(".ssh-link")).unwrap();
        assert_eq!(
            lemma_cli_root(dotfiles.to_str().unwrap(), &home),
            Some(dotfiles.clone())
        );
        std::fs::remove_dir_all(home.join(".ssh")).unwrap();
        std::os::unix::fs::symlink(dotfiles.join("ssh"), home.join(".ssh")).unwrap();
        assert_eq!(lemma_cli_root(dotfiles.to_str().unwrap(), &home), None);
        let webkit = cli_root(&home.join("Library/WebKit/work.lemma.desktop/x"));
        assert_eq!(lemma_cli_root(webkit.to_str().unwrap(), &home), None);

        // Nor the home folder, nor a folder without the CLI in it.
        cli_root(&home);
        assert_eq!(lemma_cli_root(home.to_str().unwrap(), &home), None);
        assert_eq!(lemma_cli_root(base.to_str().unwrap(), &home), None);
        let empty = base.join("empty");
        std::fs::create_dir_all(&empty).unwrap();
        assert_eq!(lemma_cli_root(empty.to_str().unwrap(), &home), None);
        assert_eq!(lemma_cli_root("/does/not/exist", &home), None);
    }

    // Seatbelt is macOS's; PATH's separator here is the Unix one.
    #[cfg(unix)]
    #[test]
    fn the_cli_goes_first_on_the_owners_path() {
        let confinement = Confinement {
            root: "/r".into(),
            home: "/h".into(),
            tmp: "/t".into(),
            user_tmp: "/u".into(),
            cache: "/c".into(),
            grants: Vec::new(),
            lemma_cli: Some("/pack/backend".into()),
            browser: None,
        };
        assert_eq!(
            confinement.path_with_cli(Some(std::ffi::OsStr::new("/opt/homebrew/bin:/usr/bin"))),
            Some(OsString::from(
                "/pack/backend/bin:/opt/homebrew/bin:/usr/bin"
            ))
        );
        let browser = crate::host_browser::Wiring {
            cdp_port: 4242,
            chrome_port: 4243,
            sockets: "/u/lemma-ab/abc".into(),
            commands: Some("/data/browser/agent-browser/0.44.0".into()),
        };
        let with_browser = Confinement {
            browser: Some(browser.clone()),
            ..confinement.clone()
        };
        assert_eq!(
            with_browser.path_with_cli(Some(std::ffi::OsStr::new("/usr/bin"))),
            Some(OsString::from(
                "/pack/backend/bin:/data/browser/agent-browser/0.44.0:/usr/bin"
            ))
        );
        let browser_only = Confinement {
            lemma_cli: None,
            browser: Some(browser),
            ..confinement.clone()
        };
        assert_eq!(
            browser_only.path_with_cli(Some(std::ffi::OsStr::new("/usr/bin"))),
            Some(OsString::from(
                "/data/browser/agent-browser/0.44.0:/usr/bin"
            ))
        );
        // A pack that ships the workspace toolchain puts it right after.
        let directory = tempfile::tempdir().unwrap();
        let pack = directory.path().join("backend");
        std::fs::create_dir_all(pack.join(TOOLS_BIN)).unwrap();
        std::fs::create_dir_all(pack.join(TOOLS_FALLBACK_BIN)).unwrap();
        std::fs::create_dir_all(pack.join(TOOLS_NODE_MODULES)).unwrap();
        let with_tools = Confinement {
            lemma_cli: Some(pack.clone()),
            ..confinement.clone()
        };
        assert_eq!(
            with_tools.path_with_cli(Some(std::ffi::OsStr::new("/usr/bin"))),
            std::env::join_paths([
                pack.join("bin"),
                pack.join(TOOLS_BIN),
                "/usr/bin".into(),
                pack.join(TOOLS_FALLBACK_BIN),
            ])
            .ok()
        );
        assert_eq!(
            with_tools.tools_environment(),
            [("NODE_PATH", pack.join(TOOLS_NODE_MODULES))]
        );
        assert!(confinement.tools_environment().is_empty());
        let without = Confinement {
            lemma_cli: None,
            ..confinement
        };
        assert_eq!(
            without.path_with_cli(Some(std::ffi::OsStr::new("/usr/bin"))),
            None
        );
    }

    #[test]
    fn package_managers_are_sent_to_the_cache() {
        let environment = cache_environment(Path::new("/c"));
        let named = |name: &str| {
            environment
                .iter()
                .find(|(variable, _)| *variable == name)
                .map(|(_, path)| path.clone())
        };
        assert_eq!(named("npm_config_cache"), Some(PathBuf::from("/c/npm")));
        assert_eq!(named("UV_CACHE_DIR"), Some(PathBuf::from("/c/uv")));
        assert!(environment.iter().all(|(_, path)| path.starts_with("/c")));
    }
}
