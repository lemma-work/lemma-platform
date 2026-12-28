//! Which permission mode a session starts on, and which ones it never may.

use super::*;
use serde_json::json;

/// A `mode` option as each harness reports it.
fn mode(current: &str, values: &[&str]) -> SessionConfigOption {
    serde_json::from_value(json!({
        "id": "mode",
        "name": "Mode",
        "category": "mode",
        "type": "select",
        "currentValue": current,
        "options": values
            .iter()
            .map(|value| json!({"value": value, "name": value}))
            .collect::<Vec<_>>(),
    }))
    .expect("the option parses")
}

/// Claude Code's modes on a model that can run `auto`.
const CLAUDE_WITH_AUTO: [&str; 6] = [
    "auto",
    "default",
    "acceptEdits",
    "plan",
    "dontAsk",
    "bypassPermissions",
];
/// And on one that cannot (Haiku, today).
const CLAUDE_WITHOUT_AUTO: [&str; 5] = [
    "default",
    "acceptEdits",
    "plan",
    "dontAsk",
    "bypassPermissions",
];

fn values(option: &ConfigOption) -> Vec<&str> {
    option
        .options
        .iter()
        .filter_map(option_value)
        .filter_map(Value::as_str)
        .collect()
}

fn overridden(option: &ConfigOption) -> bool {
    option.metadata.get("hostPolicyDefaultOverride") == Some(&Value::Bool(true))
}

/// Claude Code's `auto` asks a classifier about every action, so it is
/// published and selectable; the modes that approve with nothing checking
/// are not.
#[test]
fn claude_code_auto_is_offered_and_the_unchecked_modes_are_not() {
    let converted = convert_config_option("claude-code", &mode("auto", &CLAUDE_WITH_AUTO))
        .expect("it is published");
    assert_eq!(values(&converted), ["auto", "default", "plan", "dontAsk"]);
    assert_eq!(converted.current_value, json!("auto"));
    assert!(!overridden(&converted), "auto is left where it is");
    assert!(selection_is_allowed(&converted, &json!("auto")));
    for refused in ["bypassPermissions", "acceptEdits"] {
        assert!(
            !selection_is_allowed(&converted, &json!(refused)),
            "{refused}"
        );
    }
}

/// A Claude Code session reporting Manual -- the person's setting, an older
/// adapter's start, or a conversation resumed from before `auto` was allowed
/// -- is moved to `auto` when its model offers it.
#[test]
fn claude_code_on_manual_starts_on_auto_instead() {
    let converted =
        convert_config_option("claude-code", &mode("default", &CLAUDE_WITH_AUTO)).unwrap();
    assert_eq!(converted.current_value, json!("auto"));
    assert!(overridden(&converted));
}

/// Without `auto` on offer, Manual is the start, as it was before.
#[test]
fn claude_code_without_auto_stays_on_manual() {
    let converted =
        convert_config_option("claude-code", &mode("default", &CLAUDE_WITHOUT_AUTO)).unwrap();
    assert_eq!(converted.current_value, json!("default"));
    assert!(!overridden(&converted));
}

/// Any other mode the agent reports was someone's choice, and is kept.
#[test]
fn claude_code_keeps_a_mode_someone_chose() {
    for chosen in ["plan", "dontAsk"] {
        let converted =
            convert_config_option("claude-code", &mode(chosen, &CLAUDE_WITH_AUTO)).unwrap();
        assert_eq!(converted.current_value, json!(chosen));
        assert!(!overridden(&converted), "{chosen}");
    }
}

/// An unchecked mode is replaced by `auto` where the model offers it, and by
/// Manual where it does not -- `acceptEdits` included, which is where Claude
/// Code lands when a model switch takes `auto` away.
#[test]
fn claude_code_in_an_unchecked_mode_is_reset_to_auto_or_manual() {
    for (current, offered, expected) in [
        ("bypassPermissions", &CLAUDE_WITH_AUTO[..], "auto"),
        ("bypassPermissions", &CLAUDE_WITHOUT_AUTO[..], "default"),
        ("acceptEdits", &CLAUDE_WITH_AUTO[..], "auto"),
        ("acceptEdits", &CLAUDE_WITHOUT_AUTO[..], "default"),
    ] {
        let converted = convert_config_option("claude-code", &mode(current, offered)).unwrap();
        assert_eq!(converted.current_value, json!(expected), "{current}");
        assert!(overridden(&converted));
    }
}

/// Codex's `agent` is its "Auto review" mode, preferred already; full access
/// in either of its spellings is not offered.
#[test]
fn codex_prefers_auto_review_and_never_full_access() {
    let converted = convert_config_option(
        "codex",
        &mode(
            "danger-full-access",
            &[
                "read-only",
                "workspace-write",
                "agent",
                "agent-full-access",
                "danger-full-access",
            ],
        ),
    )
    .unwrap();
    assert_eq!(
        values(&converted),
        ["read-only", "workspace-write", "agent"]
    );
    assert_eq!(converted.current_value, json!("agent"));
}

/// Only Claude Code's Manual is moved: another harness's `default` is not a
/// prompting mode Lemma knows the alternative to.
#[test]
fn another_harness_on_its_default_is_left_alone() {
    for harness in ["cursor", "opencode", "some-new-agent"] {
        let converted =
            convert_config_option(harness, &mode("default", &["auto", "default", "plan"])).unwrap();
        assert_eq!(converted.current_value, json!("default"), "{harness}");
        assert!(!overridden(&converted), "{harness}");
    }
}

/// A model is not a permission mode: a model named `default` stays chosen
/// even where one named `auto` is offered.
#[test]
fn a_model_called_default_is_not_upgraded_to_auto() {
    let option: SessionConfigOption = serde_json::from_value(json!({
        "id": "model",
        "name": "Model",
        "category": "model",
        "type": "select",
        "currentValue": "default",
        "options": [{"value": "default", "name": "Default"}, {"value": "auto", "name": "Auto"}]
    }))
    .unwrap();
    let converted = convert_config_option("claude-code", &option).unwrap();
    assert_eq!(converted.current_value, json!("default"));
    assert!(!overridden(&converted));
}

/// What the agent reports is what is checked: a mode at `acceptEdits` is
/// refused even when `auto` was the value written, and the values offered in
/// its place leave out every refused one.
#[test]
fn a_mode_reported_at_accept_edits_is_refused_with_the_allowed_values() {
    let refused = refused_policy_option("claude-code", &[mode("acceptEdits", &CLAUDE_WITH_AUTO)])
        .expect("acceptEdits is refused");
    assert_eq!(refused.option_id, "mode");
    assert_eq!(refused.current, Value::from("acceptEdits"));
    let allowed: Vec<&str> = refused
        .allowed
        .iter()
        .filter_map(option_value)
        .filter_map(Value::as_str)
        .collect();
    assert_eq!(allowed, ["auto", "default", "plan", "dontAsk"]);
}

/// A mode this host allows is left alone, `auto` included.
#[test]
fn an_allowed_mode_is_not_refused() {
    for current in ["auto", "default", "plan"] {
        assert!(
            refused_policy_option("claude-code", &[mode(current, &CLAUDE_WITHOUT_AUTO)]).is_none(),
            "{current} is allowed"
        );
    }
}

/// A policy option that offers nothing this host allows is still refused,
/// with nothing to move it to, so the turn is refused rather than run there.
#[test]
fn a_mode_with_no_allowed_value_is_refused_with_nothing_to_move_to() {
    let refused = refused_policy_option(
        "claude-code",
        &[mode(
            "bypassPermissions",
            &["acceptEdits", "bypassPermissions"],
        )],
    )
    .expect("bypassPermissions is refused");
    assert!(refused.allowed.is_empty());
}
