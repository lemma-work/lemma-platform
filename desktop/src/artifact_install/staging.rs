//! Turning a release manifest into an installed runtime.
//!
//! One staging directory per attempt, promoted into place only once every
//! artifact has been verified and expanded -- downloaded, or copied from an
//! installed release that holds the same archive's contents (see `reuse`).

use super::*;

#[cfg(test)]
pub(crate) fn install_from_manifest(
    manifest_path: &Path,
    install_root: &Path,
    required_release: &str,
    progress: &mut dyn FnMut(InstallProgress<'_>),
) -> io::Result<InstalledRuntime> {
    stage_from_manifest(
        manifest_path,
        install_root,
        required_release,
        true,
        true,
        progress,
    )
}

#[cfg(test)]
pub(crate) fn reinstall_from_manifest(
    manifest_path: &Path,
    install_root: &Path,
    required_release: &str,
    progress: &mut dyn FnMut(InstallProgress<'_>),
) -> io::Result<InstalledRuntime> {
    stage_from_manifest(
        manifest_path,
        install_root,
        required_release,
        false,
        true,
        progress,
    )
}

/// Install a release, with its guest runtime only when `with_guest`.
///
/// A Mac runs Lemma natively and boots the Linux VM only for the Linux
/// sandbox, which is off unless somebody turns it on: without it the guest
/// runtime -- about a third of the download -- is never used. Such a release
/// gets an empty `managed-runtime/`, and [`install_guest`] fills it the moment
/// the sandbox is wanted. Windows always runs the VM, so it always asks.
pub(crate) fn install_runtime(
    manifest_path: &Path,
    install_root: &Path,
    required_release: &str,
    reinstall: bool,
    with_guest: bool,
    progress: &mut dyn FnMut(InstallProgress<'_>),
) -> io::Result<InstalledRuntime> {
    stage_from_manifest(
        manifest_path,
        install_root,
        required_release,
        !reinstall,
        with_guest || !cfg!(target_os = "macos"),
        progress,
    )
}

pub(crate) fn stage_from_manifest(
    manifest_path: &Path,
    install_root: &Path,
    required_release: &str,
    reuse_existing: bool,
    with_guest: bool,
    progress: &mut dyn FnMut(InstallProgress<'_>),
) -> io::Result<InstalledRuntime> {
    let allow_local_artifacts = local_artifacts_enabled(manifest_path);
    let manifest = load_manifest_with_policy(manifest_path, allow_local_artifacts)?;
    if manifest.version != required_release {
        return Err(invalid(format!(
            "signed runtime release {} does not match desktop release {required_release}",
            manifest.version
        )));
    }
    let host = artifact_for(&manifest.host_packs, host_target(), "native host pack")?;
    let guest = artifact_for(
        &manifest.guest_runtimes,
        guest_target(),
        "managed guest runtime",
    )?;
    validate_artifact_target(
        host,
        host_platform(),
        host_architecture(),
        "native host pack",
    )?;
    validate_artifact_target(guest, "linux", host_architecture(), "managed guest runtime")?;
    let identity = artifact_identity(&manifest.version, host, guest);
    let releases = install_root.join("releases");
    let legacy = releases.join(&manifest.version);
    let legacy_runtime = installed_runtime(&legacy, &manifest.version);
    if reuse_existing
        && legacy_runtime.is_complete()
        && installed_artifacts_match(&legacy, &identity)
    {
        if with_guest && !legacy_runtime.has_guest() {
            install_guest(manifest_path, install_root, &legacy_runtime, progress)?;
        }
        return Ok(legacy_runtime);
    }
    let identity_bytes = serde_json::to_vec(&identity).map_err(io::Error::other)?;
    let destination = releases.join(format!(
        "{}-{}",
        manifest.version,
        short_identity(&identity_bytes)
    ));
    let installed = installed_runtime(&destination, &manifest.version);
    if reuse_existing
        && installed.is_complete()
        && installed_artifacts_match(&destination, &identity)
    {
        if with_guest && !installed.has_guest() {
            install_guest(manifest_path, install_root, &installed, progress)?;
        }
        return Ok(installed);
    }
    let destination = if destination.try_exists()? {
        releases.join(format!(
            "{}-{}-{}",
            destination.file_name().unwrap().to_string_lossy(),
            std::process::id(),
            unix_millis()?
        ))
    } else {
        destination
    };

    // The release's own limits, on the whole of it, whatever ends up reused.
    installation_space_required(
        host.size
            .checked_add(guest.size)
            .ok_or_else(|| invalid("combined artifact size overflow"))?,
        host.expanded_size
            .checked_add(guest.expanded_size)
            .ok_or_else(|| invalid("combined expanded artifact size overflow"))?,
    )?;
    let guest_expanded = if with_guest { guest.expanded_size } else { 0 };
    let expanded_total = host.expanded_size + guest_expanded;
    let resource_root = manifest_path.parent().unwrap_or_else(|| Path::new("."));
    // Before this one is created, so an install that was killed cannot leave
    // its expanded runtime on the disk for ever. See `prune_abandoned_staging`:
    // the retired-release prune skips hidden entries on purpose and can never
    // do this.
    let started_at = unix_millis()?;
    prune_abandoned_staging(install_root, started_at);
    let staging = install_root.join("releases").join(format!(
        ".{}-{}-{}.staging",
        manifest.version,
        std::process::id(),
        started_at
    ));
    fs::create_dir_all(&staging)?;
    let mut downloaded_archives = Vec::new();
    let install_result: io::Result<()> = (|| {
        // Reused first, so the downloads below -- and the progress that
        // reports them -- are only the archives that are really fetched. A
        // repair reuses nothing: it exists to replace what is on this disk.
        let mut reused: HashMap<&'static str, String> = HashMap::new();
        if reuse_existing {
            for (component, artifact) in [(Component::Host, host), (Component::Guest, guest)] {
                if component == Component::Guest && !with_guest {
                    continue;
                }
                if let Some(digest) =
                    reuse_installed_component(install_root, component, artifact, &staging, progress)
                {
                    reused.insert(component.name(), digest);
                }
            }
        }
        let fetch_host = !reused.contains_key(Component::Host.name());
        let fetch_guest = with_guest && !reused.contains_key(Component::Guest.name());
        let download_total =
            if fetch_host { host.size } else { 0 } + if fetch_guest { guest.size } else { 0 };
        let expanded_remaining = if fetch_host { host.expanded_size } else { 0 }
            + if fetch_guest { guest.expanded_size } else { 0 };
        preflight_free_space(
            install_root,
            installation_space_required(download_total, expanded_remaining)?,
        )?;
        let downloads = install_root.join("downloads").join(&manifest.version);
        fs::create_dir_all(&downloads)?;
        let client = download_client()?;
        let host_archive = if fetch_host {
            let archive = download_artifact(
                &client,
                host,
                &downloads.join("host-pack.zip"),
                "Downloading application runtime",
                ProgressSpan {
                    completed_before: 0,
                    total: download_total,
                },
                resource_root,
                allow_local_artifacts,
                progress,
            )?;
            downloaded_archives.push(archive.clone());
            Some(archive)
        } else {
            None
        };
        let guest_archive = if fetch_guest {
            let archive = download_artifact(
                &client,
                guest,
                &downloads.join("guest-runtime.zip"),
                "Downloading private runtime",
                ProgressSpan {
                    completed_before: if fetch_host { host.size } else { 0 },
                    total: download_total,
                },
                resource_root,
                allow_local_artifacts,
                progress,
            )?;
            downloaded_archives.push(archive.clone());
            Some(archive)
        } else {
            None
        };

        progress(InstallProgress {
            stage: "verify",
            component: "runtime",
            label: "Verifying and installing runtime",
            current: download_total,
            total: download_total,
            bytes: true,
        });
        if let Some(archive) = &host_archive {
            extract_archive(
                archive,
                &staging,
                host.expanded_size,
                "host-extract",
                "host",
                "Installing application runtime",
                ProgressSpan {
                    completed_before: 0,
                    total: expanded_total,
                },
                progress,
            )?;
        }
        if let Some(archive) = &guest_archive {
            extract_archive(
                archive,
                &staging.join(Component::Guest.tree()),
                guest.expanded_size,
                "guest-extract",
                "guest",
                "Installing private runtime",
                ProgressSpan {
                    completed_before: host.expanded_size,
                    total: expanded_total,
                },
                progress,
            )?;
        }
        if !with_guest {
            // Empty, and so recognisably a release without its guest: see
            // `install_runtime`. locald wants the directory to exist.
            fs::create_dir_all(staging.join(Component::Guest.tree()))?;
        }
        progress(InstallProgress {
            stage: "validate",
            component: "runtime",
            label: "Validating installed runtime",
            current: 0,
            total: 1,
            bytes: false,
        });
        let staged = installed_runtime(&staging, &manifest.version);
        validate_installed(&staged)?;
        write_installed_artifacts(&staging, &identity)?;
        record_installed_contents(&staging, host, with_guest.then_some(guest), &reused)?;
        fs::create_dir_all(
            destination
                .parent()
                .ok_or_else(|| invalid("release destination has no parent"))?,
        )?;
        if destination.try_exists()? {
            return Err(invalid("candidate runtime destination already exists"));
        }
        fs::rename(&staging, &destination)?;
        sync_directory(
            destination
                .parent()
                .ok_or_else(|| invalid("release destination has no parent"))?,
        )?;
        Ok(())
    })();
    if install_result.is_err() {
        let _ = fs::remove_dir_all(&staging);
    }
    install_result?;
    for archive in downloaded_archives {
        let _ = fs::remove_file(archive);
    }

    let installed = installed_runtime(&destination, &manifest.version);
    validate_installed(&installed)?;
    if !installed_artifacts_match(&destination, &identity) {
        return Err(invalid(
            "installed runtime artifact identity does not match the signed manifest",
        ));
    }
    Ok(installed)
}

/// A short, stable name for one exact set of artifacts.
///
/// The whole SHA-256 used to go in the directory name, and 64 hex characters
/// is 56 more than this needs. On Windows those 56 characters are the
/// difference between an installation that works and one that does not: the
/// deepest file in the host pack sits 193 characters below this directory, and
/// `MAX_PATH` is 260. Measured on a real installation, 1,349 files landed past
/// that limit -- written, because Rust addresses them as `\\?\`, and then
/// unreadable by everything that does not, including the pack's own Python.
/// The backend could not import a module that was sitting right there.
///
/// Eight hex characters is 2^32 of namespace for a directory that holds at
/// most a handful of releases, and a collision is not silent anyway: the
/// caller checks the recorded identity and, on a mismatch, installs beside it
/// under a suffixed name.
pub(crate) fn short_identity(identity_bytes: &[u8]) -> String {
    let digest = Sha256::digest(identity_bytes);
    hex::encode(&digest[..4])
}

/// Add the guest runtime to an installed release that was installed without
/// it (see [`install_runtime`]), for the Linux sandbox. Reused from another
/// installed release when one holds the same archive's contents, downloaded
/// otherwise; expanded beside the releases and moved into place only once it
/// validates, so a failed or killed attempt leaves the release as it was.
pub(crate) fn install_guest(
    manifest_path: &Path,
    install_root: &Path,
    runtime: &InstalledRuntime,
    progress: &mut dyn FnMut(InstallProgress<'_>),
) -> io::Result<()> {
    if runtime.has_guest() {
        return Ok(());
    }
    let allow_local_artifacts = local_artifacts_enabled(manifest_path);
    let manifest = load_manifest_with_policy(manifest_path, allow_local_artifacts)?;
    if manifest.version != runtime.release {
        return Err(invalid(format!(
            "signed runtime release {} does not match the installed release {}",
            manifest.version, runtime.release
        )));
    }
    let host = artifact_for(&manifest.host_packs, host_target(), "native host pack")?;
    let guest = artifact_for(
        &manifest.guest_runtimes,
        guest_target(),
        "managed guest runtime",
    )?;
    validate_artifact_target(guest, "linux", host_architecture(), "managed guest runtime")?;
    let release_root = runtime
        .host_pack_root
        .parent()
        .ok_or_else(|| invalid("installed runtime has no release root"))?;
    if !installed_artifacts_match(
        release_root,
        &artifact_identity(&manifest.version, host, guest),
    ) {
        return Err(invalid(
            "the installed runtime was not installed from this release manifest",
        ));
    }
    preflight_free_space(
        install_root,
        installation_space_required(guest.size, guest.expanded_size)?,
    )?;
    let started_at = unix_millis()?;
    prune_abandoned_staging(install_root, started_at);
    // Named as `stage_from_manifest` names its own, so a killed attempt is
    // pruned the same way.
    let staging = install_root.join("releases").join(format!(
        ".{}-{}-{}.staging",
        manifest.version,
        std::process::id(),
        started_at
    ));
    fs::create_dir_all(&staging)?;
    let tree = staging.join(Component::Guest.tree());
    let mut downloaded = None;
    let result: io::Result<()> = (|| {
        let digest = match reuse_installed_component(
            install_root,
            Component::Guest,
            guest,
            &staging,
            progress,
        ) {
            Some(digest) => digest,
            None => {
                let downloads = install_root.join("downloads").join(&manifest.version);
                fs::create_dir_all(&downloads)?;
                let archive = download_artifact(
                    &download_client()?,
                    guest,
                    &downloads.join("guest-runtime.zip"),
                    "Downloading the Linux sandbox",
                    ProgressSpan {
                        completed_before: 0,
                        total: guest.size,
                    },
                    manifest_path.parent().unwrap_or_else(|| Path::new(".")),
                    allow_local_artifacts,
                    progress,
                )?;
                downloaded = Some(archive.clone());
                extract_archive(
                    &archive,
                    &tree,
                    guest.expanded_size,
                    "guest-extract",
                    "guest",
                    "Installing the Linux sandbox",
                    ProgressSpan {
                        completed_before: 0,
                        total: guest.expanded_size,
                    },
                    progress,
                )?;
                tree_digest(&tree, &mut |_| {})?.0
            }
        };
        validate_installed(&InstalledRuntime {
            release: runtime.release.clone(),
            host_pack_root: runtime.host_pack_root.clone(),
            managed_runtime_root: tree.clone(),
        })?;
        // `new`, not `Default`: it carries the schema version.
        let mut contents = match read_installed_contents(release_root) {
            Some(contents) => contents,
            None => InstalledContents::new(),
        };
        contents.set(
            Component::Guest,
            ComponentContents {
                archive_sha256: guest.sha256.clone(),
                tree_sha256: digest,
            },
        );
        // The record is written create-only, so the new one is written beside
        // the guest's staging and renamed over the old: replaced whole or not.
        // Before the guest is published, so a crash between the two never
        // leaves a guest the record leaves out -- which nothing repairs, and
        // which makes the next update download it again. The other order is
        // harmless: a record naming a guest that is not there is re-hashed
        // before any reuse, fails, and is downloaded; `has_guest` is still
        // false, so this runs again and publishes it.
        write_installed_contents(&staging, &contents)?;
        fs::rename(
            staging.join(INSTALLED_CONTENTS_FILE),
            release_root.join(INSTALLED_CONTENTS_FILE),
        )?;
        sync_directory(release_root)?;
        // One step: POSIX `rename` replaces an empty directory atomically and
        // refuses a populated one, so there is no moment with no
        // `managed-runtime/` (which locald and validation both require), and
        // a guest another install already published is never overwritten.
        // Only reached on macOS: every other platform installs the guest up
        // front.
        fs::rename(&tree, &runtime.managed_runtime_root)?;
        sync_directory(release_root)
    })();
    let _ = fs::remove_dir_all(&staging);
    if let Some(archive) = downloaded {
        let _ = fs::remove_file(archive);
    }
    result
}
