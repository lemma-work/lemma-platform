//! What the rendered manifest says.

use super::*;

#[test]
fn renders_packaged_managed_runtime_without_compatibility_supervisor() {
    let root = tempdir().unwrap();
    let pack = root.path().join("pack");
    fs::create_dir_all(&pack).unwrap();
    fixture(&pack);
    let paths = LocalPaths::new(root.path().join("locald"));
    paths.ensure().unwrap();
    let output = prepare(
        &paths,
        &pack,
        ManagedManifestMaterial {
            postgres_password: "a".repeat(64),
            redis_password: "b".repeat(64),
            bridge_executable: PathBuf::from("/signed/lemma-runtime"),
        },
        &mut Vec::new(),
    )
    .unwrap();
    let manifest: Value = serde_json::from_slice(&fs::read(output).unwrap()).unwrap();
    let frontend_port = manifest["managed_runtime"]["ports"]["frontend"]
        .as_u64()
        .unwrap();
    let backend_port = manifest["managed_runtime"]["ports"]["backend"]
        .as_u64()
        .unwrap();
    let runtime_instance = manifest["services"][0]["env"]["LEMMA_RUNTIME_INSTANCE_ID"]
        .as_str()
        .unwrap();

    assert_eq!(manifest["release"], "6.2.0");
    assert_eq!(manifest["services"].as_array().unwrap().len(), 2);
    // One migration chain: the manager's own database is gone. The
    // connector catalog is seeded straight after it, because a packaged
    // install has no connectors at all until something does.
    assert_eq!(manifest["setup"].as_array().unwrap().len(), 2);
    assert_eq!(manifest["setup"][0]["id"], "migrations");
    assert_eq!(manifest["setup"][1]["id"], "connector-catalog");
    // Seeding reaches the network when a Composio key is set, and a
    // workspace must not fail to start because a third-party catalog was
    // unreachable.
    assert_eq!(manifest["setup"][1]["optional"], true);
    // The Composio key comes from the operator configuration at run time,
    // so the catalog's stamp is completed there, not here.
    assert_eq!(
        manifest["setup"][1]["stamp_env"],
        serde_json::json!(["COMPOSIO_API_KEY"])
    );
    assert_ne!(manifest["setup"][0]["optional"], serde_json::json!(true));
    // No --provider flag: native always, Composio only when a key is set,
    // which is what lets adding a key later work on the next start.
    let catalog = manifest["setup"][1]["command"].as_array().unwrap();
    assert!(catalog.iter().all(|arg| arg.as_str() != Some("--provider")));
    assert_eq!(
        manifest["services"][0]["env"]["WORKSPACE_PROVIDER"],
        "lemma_local"
    );
    assert!(!manifest["services"][0]["command"]
        .as_array()
        .unwrap()
        .iter()
        .any(|argument| argument == "--no-access-log"));
    assert_eq!(
        manifest["services"][0]["env"]["WORKSPACE_CALLBACK_API_URL"],
        format!("http://host.lemma.internal:{backend_port}")
    );
    assert!(manifest["services"][0]["env"]
        .get("FUNCTION_RUNTIME_SECRET")
        .is_none());
    assert_eq!(
        manifest["services"][0]["env"]["DOCUMENT_PROCESSOR"],
        "xberg"
    );
    assert_eq!(
        manifest["services"][0]["env"]["HOME"],
        path_text(&paths.root.join("state").join("home")).unwrap()
    );
    assert_eq!(
        manifest["services"][0]["env"]["XDG_CACHE_HOME"],
        path_text(&paths.root.join("state").join("cache")).unwrap()
    );
    assert_eq!(
        manifest["services"][0]["env"]["TLDEXTRACT_CACHE"],
        path_text(&paths.root.join("state").join("cache").join("tldextract")).unwrap()
    );
    assert_eq!(
        manifest["services"][0]["env"]["SUPERTOKENS_TLDEXTRACT_DISABLE_HTTP"],
        "1"
    );
    // The work runtime's own knob: WORKER_BULK_CONCURRENCY went with the
    // FastStream worker and is ignored now.
    assert_eq!(
        manifest["services"][0]["env"]["WORK_SLOTS_JSON"],
        r#"{"ingestion": 1}"#
    );
    assert!(manifest["services"][0]["env"]
        .get("WORKER_BULK_CONCURRENCY")
        .is_none());
    assert_eq!(
        manifest["services"][0]["env"]["LOCAL_EMBEDDING_CACHE_DIR"],
        path_text(&paths.root.join("state").join("cache").join("fastembed")).unwrap()
    );
    assert_eq!(
        manifest["services"][0]["env"]["SECRET_KEY_PROVIDER"],
        "keychain"
    );
    // A packaged install must never carry the key in its own config; the
    // keychain is the point.
    assert!(manifest["services"][0]["env"]
        .get("SECRET_ENCRYPTION_KEY")
        .is_none());
    assert!(paths
        .root
        .join("state")
        .join("cache")
        .join("tldextract")
        .is_dir());
    assert!(paths
        .root
        .join("state")
        .join("cache")
        .join("fastembed")
        .is_dir());
    assert_eq!(
        manifest["services"][0]["env"]["AUTH_EMAIL_VERIFICATION_REQUIRED"],
        "false"
    );
    // A self-shared Telegram contact matches the owner's unverified profile
    // number: Desktop has no way to verify one otherwise.
    assert_eq!(
        manifest["services"][0]["env"]["SURFACE_ALLOW_UNVERIFIED_PHONE_MATCH"],
        "true"
    );
    assert_eq!(
        manifest["services"][0]["env"]["LOCAL_HTTP_ACCESS_LOGS_ENABLED"],
        "true"
    );
    assert_eq!(
        manifest["services"][0]["env"]["AUTH_ABUSE_PROTECTION_ENABLED"],
        "false"
    );
    assert_eq!(
        manifest["services"][0]["env"]["DESKTOP_AUTH_CREATE_LIMIT"],
        "0"
    );
    // Wide enough to cover the app subdomains. Host-only here is what made
    // every pod app load unauthenticated; see the note beside the value.
    assert_eq!(
        manifest["services"][0]["env"]["SESSION_COOKIE_DOMAIN"],
        LocalDomain::current().cookie_domain()
    );
    assert_eq!(
        manifest["services"][0]["env"]["API_URL"],
        format!(
            "http://{}:{backend_port}",
            LocalDomain::current().frontend_host()
        )
    );
    // And the browser-visible one is NOT widened with it. These cookies are
    // written by `document.cookie`, so a shared domain lets a pod app
    // overwrite the workspace's session state and sign the user out.
    assert_eq!(
        manifest["services"][1]["env"]["NEXT_PUBLIC_SESSION_TOKEN_DOMAIN"],
        ""
    );
    assert_eq!(
        manifest["services"][1]["env"]["NEXT_PUBLIC_API_URL"],
        format!(
            "http://{}:{backend_port}",
            LocalDomain::current().frontend_host()
        )
    );
    assert_eq!(
        manifest["services"][0]["env"]["WORKSPACE_LOCAL_CALLBACK_URL"],
        format!("http://host.lemma.internal:{backend_port}")
    );
    assert_eq!(
        manifest["services"][0]["env"]["WORKSPACE_IMAGE"],
        "workspace@sha256:workspace"
    );
    assert_eq!(
        manifest["services"][0]["env"]["FUNCTION_IMAGE"],
        "function@sha256:function"
    );
    assert_eq!(
        manifest["managed_runtime"]["images"]["postgres"],
        "postgres@sha256:postgres"
    );
    assert!(frontend_port >= 49_152);
    assert!(backend_port >= 49_152);
    assert_ne!(frontend_port, backend_port);
    assert_eq!(
        manifest["services"][0]["env"]["LOCAL_EMBEDDING_STARTUP_MODE"],
        "background"
    );
    assert_eq!(
        manifest["services"][1]["env"]["NEXT_PUBLIC_LEMMA_RUNTIME_INSTANCE_ID"],
        runtime_instance
    );
    assert_eq!(
        manifest["services"][0]["health"]["expected_body"],
        runtime_instance
    );
    assert_eq!(
        manifest["services"][1]["health"]["expected_body"],
        runtime_instance
    );
    assert!(paths.root.join("host.secrets.json").is_file());
}

#[test]
fn managed_infrastructure_images_must_be_digest_pinned() {
    let root = tempdir().unwrap();
    let pack = root.path().join("pack");
    fs::create_dir_all(&pack).unwrap();
    fixture(&pack);
    let mut release: Value = read_json(&pack.join("release.json"), "fixture").unwrap();
    release["infra"]["redis"] = Value::String("redis:latest".into());
    fs::write(
        pack.join("release.json"),
        serde_json::to_vec(&release).unwrap(),
    )
    .unwrap();
    let paths = LocalPaths::new(root.path().join("locald"));
    paths.ensure().unwrap();
    let error = build(
        &paths,
        &pack,
        &ManagedManifestMaterial {
            postgres_password: "a".repeat(64),
            redis_password: "b".repeat(64),
            bridge_executable: PathBuf::from("/signed/lemma-runtime"),
        },
        load_or_allocate(&paths).unwrap(),
        None,
        &mut Vec::new(),
        &LocalDomain::default(),
    )
    .unwrap_err();
    assert!(error.to_string().contains("Redis image must be pinned"));
}

/// Every setting the local pack switches off is a decision somebody made.
///
/// The pack turns abuse controls off because only this Mac can reach the
/// installation, and `sharing_environment` is what runs when that stops being
/// true. That overlay used to rewrite URLs and nothing else; three controls
/// were added to it, and `DESKTOP_AUTH_CREATE_LIMIT` was missed -- so a shared
/// installation had an unbounded desktop-auth-handoff endpoint, and the miss
/// was invisible because nothing compared the two lists.
///
/// This compares them. Anything the pack disables must be either restored when
/// the installation is shared, or recorded below as deliberately left off. A
/// new `AUTH_..._ENABLED=false` or `..._LIMIT=0` added to the pack fails here
/// until somebody says which it is.
#[test]
fn every_control_the_pack_switches_off_is_restored_or_recorded() {
    /// Off whether the installation is shared or not, each for its own reason.
    ///
    /// None of these is an oversight, and the reason is part of the entry
    /// because the reason is the whole content of the decision. The auth ones
    /// depend on SMTP or on a public URL that a local install does not have, so
    /// switching them on when the address becomes reachable would lock the
    /// owner out of their own account rather than protect it. The last two are
    /// features, not controls: they cost resources and reaching the address
    /// does not change whether somebody wanted them.
    const OFF_BY_DESIGN: &[(&str, &str)] = &[
        (
            "AUTH_EMAIL_VERIFICATION_REQUIRED",
            "no SMTP: mail is written to a directory",
        ),
        (
            "AUTH_EMAIL_DELIVERABILITY_CHECKS_ENABLED",
            "no SMTP to check against",
        ),
        (
            "AUTH_DISPOSABLE_EMAIL_DOMAINS_ENABLED",
            "no SMTP: the address is the owner's own",
        ),
        (
            "AUTH_WHATSAPP_MOBILE_VERIFICATION_ENABLED",
            "needs Lemma's global number",
        ),
        (
            "LOCAL_KREUZBERG_ENABLED",
            "OCR document processing: opt-in, and heavy",
        ),
        (
            "OBSERVABILITY_ENABLED",
            "traces and metrics nobody is collecting locally",
        ),
    ];

    let root = tempdir().unwrap();
    let pack = root.path().join("pack");
    fs::create_dir_all(&pack).unwrap();
    fixture(&pack);
    let paths = LocalPaths::new(root.path().join("locald"));
    paths.ensure().unwrap();
    let output = prepare(
        &paths,
        &pack,
        ManagedManifestMaterial {
            postgres_password: "a".repeat(64),
            redis_password: "b".repeat(64),
            bridge_executable: PathBuf::from("/signed/lemma-runtime"),
        },
        &mut Vec::new(),
    )
    .unwrap();
    let manifest: Value = serde_json::from_slice(&fs::read(output).unwrap()).unwrap();
    let packed = manifest["services"][0]["env"].as_object().unwrap();

    let (shared, _) = crate::daemon::sharing_environment(
        "https://lemma.example.com",
        crate::sharing::SharingMode::Public,
        crate::sharing::WhoCanJoin::InviteOnly,
    );
    let recorded: Vec<&str> = OFF_BY_DESIGN.iter().map(|(key, _)| *key).collect();

    // What "switched off" looks like in these files: a disabled flag, or a cap
    // of zero, which the backend documents as no cap at all.
    let switched_off = |key: &str, value: &str| {
        (value == "false" && key.ends_with("_ENABLED"))
            || (value == "false" && key.contains("_REQUIRED"))
            || (value == "0" && key.contains("LIMIT"))
    };

    let mut unclassified = Vec::new();
    for (key, value) in packed {
        let value = value.as_str().unwrap_or_default();
        if !switched_off(key, value) || recorded.contains(&key.as_str()) {
            continue;
        }
        // Naming the control is not restoring it. `contains_key` alone accepted
        // an overlay that carried the key forward still disabled -- so an
        // overlay setting AUTH_ALTCHA_ENABLED=false would have satisfied the
        // gate whose whole purpose is to require it be switched back on.
        if shared
            .get(key.as_str())
            .is_some_and(|shared_value| !switched_off(key, shared_value))
        {
            continue;
        }
        unclassified.push(format!("{key}={value}"));
    }
    unclassified.sort();
    assert!(
        unclassified.is_empty(),
        "the local pack switches these off and nothing says what happens when \
         the installation is shared. Either add them to `sharing_environment`, \
         or record them in OFF_BY_DESIGN with the reason:\n  {}",
        unclassified.join("\n  "),
    );

    // And the list stays honest: something recorded as deliberately off has to
    // actually be off in the pack, or it is describing a decision nobody made.
    for (key, reason) in OFF_BY_DESIGN {
        assert_eq!(
            packed.get(*key).and_then(Value::as_str),
            Some("false"),
            "{key} is recorded as deliberately off ({reason}) and the pack does \
             not switch it off",
        );
    }
}

/// Sharing switches ALTCHA on, and ALTCHA without a key refuses every challenge.
///
/// The overlay only flips `AUTH_ALTCHA_ENABLED`; the key has to already be in
/// the pack. When it was not, the challenge endpoint answered 503 the moment an
/// installation was shared, and the portal -- which asks for a proof before
/// sign-in as well as sign-up -- could sign nobody in, the owner included.
#[test]
fn the_pack_carries_a_stable_per_install_altcha_key() {
    let root = tempdir().unwrap();
    let pack = root.path().join("pack");
    fs::create_dir_all(&pack).unwrap();
    fixture(&pack);
    let paths = LocalPaths::new(root.path().join("locald"));
    paths.ensure().unwrap();
    let render = || {
        let output = prepare(
            &paths,
            &pack,
            ManagedManifestMaterial {
                postgres_password: "a".repeat(64),
                redis_password: "b".repeat(64),
                bridge_executable: PathBuf::from("/signed/lemma-runtime"),
            },
            &mut Vec::new(),
        )
        .unwrap();
        let manifest: Value = serde_json::from_slice(&fs::read(output).unwrap()).unwrap();
        manifest["services"][0]["env"].clone()
    };
    let first = render();
    let key = first["AUTH_ALTCHA_HMAC_KEY"].as_str().unwrap_or_default();
    assert!(
        key.len() >= 32,
        "the ALTCHA key is missing or short: {key:?}"
    );
    // Its own key, not another one reused under a second name.
    for other in ["WORKSPACE_RUNTIME_CREDENTIAL_KEY", "SECRET_ENCRYPTION_KEY"] {
        assert_ne!(
            first[other].as_str(),
            Some(key),
            "{other} doubles as the ALTCHA key"
        );
    }
    // Stable across renders: a challenge issued before a restart has to verify
    // after it.
    assert_eq!(render()["AUTH_ALTCHA_HMAC_KEY"].as_str(), Some(key));

    let (shared, _) = crate::daemon::sharing_environment(
        "http://192.168.1.20:61234",
        crate::sharing::SharingMode::LocalNetwork,
        crate::sharing::WhoCanJoin::InviteOnly,
    );
    assert_eq!(
        shared.get("AUTH_ALTCHA_ENABLED").map(String::as_str),
        Some("true")
    );
    // The overlay must not blank the key the pack supplies.
    assert!(!shared.contains_key("AUTH_ALTCHA_HMAC_KEY"));
}

/// Render a pack's manifest and return its backend service's environment.
fn backend_env_of(pack: &Path, root: &Path) -> (Value, u64) {
    let paths = LocalPaths::new(root.join("locald"));
    paths.ensure().unwrap();
    let output = prepare(
        &paths,
        pack,
        ManagedManifestMaterial {
            postgres_password: "a".repeat(64),
            redis_password: "b".repeat(64),
            bridge_executable: PathBuf::from("/signed/lemma-runtime"),
        },
        &mut Vec::new(),
    )
    .unwrap();
    let manifest: Value = serde_json::from_slice(&fs::read(output).unwrap()).unwrap();
    let backend_port = manifest["managed_runtime"]["ports"]["backend"]
        .as_u64()
        .unwrap();
    (manifest["services"][0]["env"].clone(), backend_port)
}

/// A pod's function runtime runs on this Mac, so it reaches the backend on
/// loopback, not at the VM's `host.lemma.internal`; it runs from the pack's
/// own tree with the pack's Python; and the pack's `uv` builds its
/// dependencies (docs/architecture/desktop-host-functions.md).
#[test]
fn a_pack_with_the_function_runtime_runs_functions_on_this_mac() {
    let root = tempdir().unwrap();
    let pack = root.path().join("pack");
    fs::create_dir_all(&pack).unwrap();
    fixture(&pack);
    let runtime = pack.join("backend/function-runtime");
    fs::create_dir_all(runtime.join("app/sandbox_runtime/function")).unwrap();
    fs::create_dir_all(pack.join("backend/bin")).unwrap();
    fs::write(pack.join("backend/bin/uv"), b"fixture").unwrap();

    let (env, backend_port) = backend_env_of(&pack, root.path());

    assert_eq!(
        env["FUNCTION_HOST_RUNTIME_GATEWAY_URL"],
        format!("http://127.0.0.1:{backend_port}")
    );
    let function_root = env["WORKSPACE_HOST_FUNCTION_ROOT"].as_str().unwrap();
    assert!(
        Path::new(function_root).ends_with("function-runtimes"),
        "{function_root}"
    );
    let runtime_path = env["WORKSPACE_HOST_FUNCTION_RUNTIME_PATH"]
        .as_str()
        .unwrap();
    assert!(
        Path::new(runtime_path).ends_with("backend/function-runtime"),
        "{runtime_path}"
    );
    let python = env["WORKSPACE_HOST_FUNCTION_PYTHON"].as_str().unwrap();
    assert!(
        Path::new(python).ends_with("backend/python/bin/python3"),
        "{python}"
    );
    let uv = env["FUNCTION_BUILDER_EXECUTABLE"].as_str().unwrap();
    assert!(Path::new(uv).ends_with("backend/bin/uv"), "{uv}");
}

/// A pack built before the runtime shipped has neither: the backend then
/// keeps its own defaults rather than being pointed at paths that are not
/// there, and only the loopback gateway and the folder are set.
#[test]
fn a_pack_without_the_function_runtime_names_none_of_its_paths() {
    let root = tempdir().unwrap();
    let pack = root.path().join("pack");
    fs::create_dir_all(&pack).unwrap();
    fixture(&pack);

    let (env, backend_port) = backend_env_of(&pack, root.path());

    assert_eq!(
        env["FUNCTION_HOST_RUNTIME_GATEWAY_URL"],
        format!("http://127.0.0.1:{backend_port}")
    );
    assert!(env.get("WORKSPACE_HOST_FUNCTION_ROOT").is_some());
    assert!(env.get("WORKSPACE_HOST_FUNCTION_RUNTIME_PATH").is_none());
    assert!(env.get("WORKSPACE_HOST_FUNCTION_PYTHON").is_none());
    assert!(env.get("FUNCTION_BUILDER_EXECUTABLE").is_none());
}

/// A macOS pack ships one Node, under `backend/tools`, where sandboxed host
/// commands can read it; the frontend is started on that same binary. Not on
/// Windows, whose pack keeps `frontend/node/node.exe` and spells paths with
/// backslashes.
#[cfg(not(windows))]
#[test]
fn starts_the_frontend_on_the_tools_node_when_the_pack_ships_only_that() {
    let root = tempdir().unwrap();
    let pack = root.path().join("pack");
    fs::create_dir_all(&pack).unwrap();
    fixture(&pack);
    fs::remove_dir_all(pack.join("frontend/node")).unwrap();
    let shared = pack.join("backend/tools/node/bin/node");
    fs::create_dir_all(shared.parent().unwrap()).unwrap();
    fs::write(&shared, b"fixture").unwrap();
    let paths = LocalPaths::new(root.path().join("locald"));
    paths.ensure().unwrap();
    let output = prepare(
        &paths,
        &pack,
        ManagedManifestMaterial {
            postgres_password: "a".repeat(64),
            redis_password: "b".repeat(64),
            bridge_executable: PathBuf::from("/signed/lemma-runtime"),
        },
        &mut Vec::new(),
    )
    .unwrap();
    let rendered = fs::read_to_string(output).unwrap();
    assert!(
        rendered.contains("backend/tools/node/bin/node"),
        "the frontend should run on the tools' Node: {rendered}"
    );
}
