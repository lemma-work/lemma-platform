//! A Mac's install leaves the guest runtime out until the Linux sandbox wants
//! it (`install_runtime`), and `install_guest` adds it to the installed
//! release later.

#![cfg(target_os = "macos")]

use super::*;

/// A local manifest over fabricated archives, as the end-to-end install test
/// builds one.
fn manifest(root: &Path, release: &str) -> PathBuf {
    manifest_with(root, release, host_pack_entries(release))
}

fn manifest_with(root: &Path, release: &str, host: Vec<(String, Vec<u8>)>) -> PathBuf {
    let archive = |name: &str, entries: Vec<(String, Vec<u8>)>, platform: &str| {
        let zip = zip_of(
            &entries
                .iter()
                .map(|(name, bytes)| (name.as_str(), bytes.as_slice()))
                .collect::<Vec<_>>(),
        );
        let expanded: u64 = entries.iter().map(|(_, bytes)| bytes.len() as u64).sum();
        let path = root.join(name);
        fs::write(&path, &zip).unwrap();
        artifact_for_bytes(&path, &zip, expanded, platform, release)
    };
    let manifest = serde_json::json!({
        "schema_version": 1,
        "version": release,
        "host_packs": { host_target(): archive("host.zip", host, host_platform()) },
        "guest_runtimes": { guest_target(): archive("guest.zip", guest_runtime_entries(), "linux") },
    });
    let path = root.join("lemma-local.json");
    fs::write(&path, serde_json::to_vec(&manifest).unwrap()).unwrap();
    std::env::set_var("LEMMA_DESKTOP_ALLOW_LOCAL_ARTIFACTS", "1");
    std::env::set_var("LEMMA_DESKTOP_RELEASE_MANIFEST", &path);
    path
}

#[test]
fn a_mac_install_without_the_sandbox_leaves_the_guest_out_and_adds_it_later() {
    let _guard = env_lock();
    let root = tempfile::tempdir().unwrap();
    let install_root = root.path().join("runtime");
    let release = "0.11.0";
    let manifest = manifest(root.path(), release);
    let mut downloaded = Vec::new();

    let runtime = install_runtime(
        &manifest,
        &install_root,
        release,
        false,
        false,
        &mut |step| {
            if step.stage == "download" {
                downloaded.push(step.label.to_owned());
            }
        },
    )
    .unwrap();
    assert!(
        runtime.is_complete(),
        "a release without its guest is a whole install"
    );
    assert!(runtime.has_recorded_artifact_identity());
    assert!(!runtime.has_guest());
    assert!(
        runtime.managed_runtime_root.is_dir(),
        "locald wants the directory"
    );
    assert!(
        downloaded
            .iter()
            .all(|label| !label.contains("private runtime")),
        "the guest was downloaded: {downloaded:?}"
    );

    install_guest(&manifest, &install_root, &runtime, &mut |_| {}).unwrap();
    assert!(runtime.has_guest());
    assert!(runtime.is_complete());
    let release_root = runtime.host_pack_root.parent().unwrap();
    assert!(
        read_installed_contents(release_root)
            .is_some_and(|contents| contents.get(Component::Guest).is_some()),
        "the guest is recorded, so the next release can reuse it"
    );
    std::env::remove_var("LEMMA_DESKTOP_ALLOW_LOCAL_ARTIFACTS");
    std::env::remove_var("LEMMA_DESKTOP_RELEASE_MANIFEST");
}

#[test]
fn installing_with_the_sandbox_on_completes_a_release_installed_without_it() {
    let _guard = env_lock();
    let root = tempfile::tempdir().unwrap();
    let install_root = root.path().join("runtime");
    let release = "0.11.0";
    let manifest = manifest(root.path(), release);

    let without =
        install_runtime(&manifest, &install_root, release, false, false, &mut |_| {}).unwrap();
    let with =
        install_runtime(&manifest, &install_root, release, false, true, &mut |_| {}).unwrap();
    assert_eq!(
        with.host_pack_root, without.host_pack_root,
        "the same release, completed"
    );
    assert!(with.has_guest());
    std::env::remove_var("LEMMA_DESKTOP_ALLOW_LOCAL_ARTIFACTS");
    std::env::remove_var("LEMMA_DESKTOP_RELEASE_MANIFEST");
}

#[test]
fn a_half_written_guest_is_not_a_release_without_one() {
    let root = tempfile::tempdir().unwrap();
    let runtime = complete_runtime(root.path(), "0.11.0");
    fs::remove_dir_all(&runtime.managed_runtime_root).unwrap();
    fs::create_dir_all(runtime.managed_runtime_root.join(guest_target())).unwrap();
    assert!(!runtime.is_complete());
    fs::remove_dir_all(runtime.managed_runtime_root.join(guest_target())).unwrap();
    assert!(runtime.is_complete(), "empty: left out on purpose");
}

/// A macOS pack ships one Node, under `backend/tools`, and the frontend runs
/// on it: an install without `frontend/node` is complete, not broken.
#[test]
fn a_pack_with_only_the_tools_node_installs() {
    let _guard = env_lock();
    let root = tempfile::tempdir().unwrap();
    let release = "0.11.0";
    let host = host_pack_entries(release)
        .into_iter()
        .map(|(name, bytes)| {
            let name = name.replace("frontend/node/bin/node", "backend/tools/node/bin/node");
            (name, bytes)
        })
        .collect::<Vec<_>>();
    assert!(host
        .iter()
        .any(|(name, _)| name.ends_with("backend/tools/node/bin/node")));
    let manifest = manifest_with(root.path(), release, host);

    let runtime = install_runtime(
        &manifest,
        &root.path().join("runtime"),
        release,
        false,
        false,
        &mut |_| {},
    )
    .unwrap();
    assert!(runtime.is_complete());
    assert!(!runtime
        .host_pack_root
        .join("frontend/node/bin/node")
        .exists());
}
