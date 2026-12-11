//! The session options an adapter offers, and the ones Lemma refuses.

use super::{ConfigOption, JsonMap, SessionConfigOption, SessionConfigOptionValue, Value};

pub(crate) fn convert_config_option(
    adapter_key: &str,
    option: &SessionConfigOption,
) -> Option<ConfigOption> {
    let value = serde_json::to_value(option).ok()?;
    let object = value.as_object()?;
    let option_id = object.get("id")?.as_str()?.to_owned();
    let category = object
        .get("category")
        .and_then(|value| value.as_str())
        .unwrap_or(&option_id)
        .to_owned();
    let name = object
        .get("name")
        .and_then(Value::as_str)
        .unwrap_or(&option_id)
        .to_owned();
    let description = object
        .get("description")
        .and_then(Value::as_str)
        .map(str::to_owned);
    let mut current_value = object.get("currentValue").cloned().unwrap_or(Value::Null);
    let raw_options = flat_choices(object.get("options"));
    let mut metadata = JsonMap::new();
    if let Some(kind) = object.get("type") {
        metadata.insert("type".to_owned(), kind.clone());
    }
    let policy_bearing = is_policy_bearing_option(&option_id, &category);
    let mut options = raw_options;
    if policy_bearing {
        // Said on the option, so nothing downstream has to re-derive which
        // options govern approvals -- the backend and the UI each used to, by
        // a substring match that read `model` as a mode. The values below are
        // already the ones this host allows.
        metadata.insert("policy".to_owned(), Value::Bool(true));
        let original_count = options.len();
        options.retain(|candidate| {
            option_value(candidate).is_none_or(|value| !is_disallowed_policy_value(value))
        });
        let removed = original_count.saturating_sub(options.len());
        if removed > 0 {
            metadata.insert(
                "hostPolicyFilteredValueCount".to_owned(),
                Value::from(removed),
            );
        }
        if is_disallowed_policy_value(&current_value) {
            let replacement = preferred_safe_value(adapter_key, &options)?;
            current_value = replacement;
            metadata.insert("hostPolicyDefaultOverride".to_owned(), Value::Bool(true));
        } else if let Some(upgrade) = host_default_upgrade(adapter_key, &current_value, &options) {
            current_value = upgrade;
            metadata.insert("hostPolicyDefaultOverride".to_owned(), Value::Bool(true));
        }
    }
    Some(ConfigOption {
        id: option_id,
        category,
        name,
        description,
        current_value,
        options,
        metadata,
    })
}

/// A policy option an agent reports at a value this host refuses.
pub(crate) struct RefusedPolicyOption {
    pub(crate) option_id: String,
    /// The value the agent reports, as it reports it.
    pub(crate) current: Value,
    /// The values this host allows for the option instead.
    pub(crate) allowed: Vec<JsonMap>,
}

/// The first policy option the agent reports at a value this host refuses.
///
/// Read from what the agent says, not from what was written to it: a write
/// can be answered with success and a different value.
pub(crate) fn refused_policy_option(
    adapter_key: &str,
    options: &[SessionConfigOption],
) -> Option<RefusedPolicyOption> {
    options.iter().find_map(|option| {
        let raw = serde_json::to_value(option).ok()?;
        let current = raw.get("currentValue")?;
        if !is_disallowed_policy_value(current) {
            return None;
        }
        let converted = convert_config_option(adapter_key, option);
        let (option_id, allowed) = match converted {
            Some(converted) if converted.metadata.contains_key("policy") => {
                (converted.id, converted.options)
            }
            Some(_) => return None,
            // `convert_config_option` gives up on a policy option that offers
            // nothing this host allows; it is still refused, with nothing to
            // move it to.
            None => {
                let option_id = raw.get("id")?.as_str()?.to_owned();
                let category = raw
                    .get("category")
                    .and_then(Value::as_str)
                    .unwrap_or(&option_id);
                if !is_policy_bearing_option(&option_id, category) {
                    return None;
                }
                (option_id, Vec::new())
            }
        };
        Some(RefusedPolicyOption {
            option_id,
            current: current.clone(),
            allowed,
        })
    })
}

/// A select option's choices as one flat list.
///
/// ACP lets an agent group its choices (`[{group, name, options: [...]}]`) as
/// well as list them. A group was copied through as though it were a choice:
/// it has no `value`, so membership checks found nothing to match and the
/// list read as "no enumeration" -- any value at all accepted, and the policy
/// filter below unable to see the values inside it. Each grouped choice keeps
/// its group's name, for display.
fn flat_choices(options: Option<&Value>) -> Vec<JsonMap> {
    let mut flat = Vec::new();
    for item in options.and_then(Value::as_array).into_iter().flatten() {
        let Some(object) = item.as_object() else {
            continue;
        };
        let grouped = object.get("options").and_then(Value::as_array);
        match grouped {
            Some(choices) if !object.contains_key("value") => {
                let group = object.get("name").or_else(|| object.get("group")).cloned();
                for choice in choices.iter().filter_map(Value::as_object) {
                    let mut choice: JsonMap = choice
                        .iter()
                        .map(|(key, value)| (key.clone(), value.clone()))
                        .collect();
                    if let Some(group) = &group {
                        choice.entry("group".to_owned()).or_insert(group.clone());
                    }
                    flat.push(choice);
                }
            }
            _ => flat.push(
                object
                    .iter()
                    .map(|(key, value)| (key.clone(), value.clone()))
                    .collect(),
            ),
        }
    }
    flat
}

/// Whether the agent reports a permission, approval or sandbox mode: one this
/// host keeps out of the values it refuses.
pub(crate) fn has_policy_option(options: &[SessionConfigOption]) -> bool {
    options.iter().any(|option| {
        let Ok(raw) = serde_json::to_value(option) else {
            return false;
        };
        let id = raw.get("id").and_then(Value::as_str).unwrap_or_default();
        let category = raw.get("category").and_then(Value::as_str).unwrap_or(id);
        is_policy_bearing_option(id, category)
    })
}

/// Whether an option decides what an agent is allowed to do.
///
/// Matched on whole words, not on substrings. `"model".contains("mode")` is
/// true, so an option whose id or category is `model` was classified as a
/// permission control -- and a harness offering a model named `auto`, which
/// several do, then had that model removed from its published list, had a
/// `SetSessionConfigOptionRequest` sent to change away from it, and had every
/// selection of it refused as `model_unavailable`. The turn ran on the
/// harness default and nothing said why.
pub(crate) fn is_policy_bearing_option(option_id: &str, category: &str) -> bool {
    const MARKERS: [&str; 4] = ["mode", "permission", "approval", "sandbox"];
    [option_id, category].iter().any(|value| {
        words(value).any(|word| {
            MARKERS
                .iter()
                .any(|marker| word == *marker || word == format!("{marker}s"))
        })
    })
}

/// The words in an identifier, however it spells them.
///
/// `permission_mode`, `permissionMode`, `permission-mode` and `Permission Mode`
/// are the same two words; an id arrives in whichever shape its harness
/// prefers.
fn words(value: &str) -> impl Iterator<Item = String> + '_ {
    let mut out: Vec<String> = Vec::new();
    let mut current = String::new();
    for character in value.chars() {
        if !character.is_alphanumeric() {
            if !current.is_empty() {
                out.push(std::mem::take(&mut current));
            }
            continue;
        }
        // A capital starts a new word, so `permissionMode` is two.
        if character.is_uppercase() && !current.is_empty() {
            out.push(std::mem::take(&mut current));
        }
        current.extend(character.to_lowercase());
    }
    if !current.is_empty() {
        out.push(current);
    }
    out.into_iter()
}

/// The modes this host never runs an agent in: the ones that approve
/// everything, or everything of a kind, with nothing checking each action.
///
/// Claude Code's `auto` is not one of them. It approves routine actions only
/// after a classifier model has looked at each one, and still stops for the
/// risky ones -- the same footing as Codex's `agent`, which was never
/// refused (and which `codex-acp` 2.x turns into "Auto review"). It was listed here before Claude Code had such a mode,
/// when `auto` in a permission option could only have meant "approve
/// everything". `autoapprove` still does, and stays.
pub(crate) fn is_disallowed_policy_value(value: &Value) -> bool {
    let Some(value) = value.as_str() else {
        return false;
    };
    let normalized = value
        .chars()
        .filter(char::is_ascii_alphanumeric)
        .flat_map(char::to_lowercase)
        .collect::<String>();
    matches!(
        normalized.as_str(),
        "bypasspermissions"
            | "agentfullaccess"
            | "acceptedits"
            | "autoapprove"
            | "fullaccess"
            | "dangerfullaccess"
            | "unrestricted"
            | "yolo"
            | "dangerouslyskippermissions"
    )
}

pub(crate) fn option_value(option: &JsonMap) -> Option<&Value> {
    option.get("value").or_else(|| option.get("id"))
}

/// The value this host starts a policy option on, in order of preference.
///
/// The first is the mode that asks least while still checking each action:
/// Claude Code's `auto` (a classifier approves routine actions and stops
/// risky ones) and Codex's `agent` (workspace writes; in `codex-acp` 2.x,
/// "Auto review", asking only about actions its reviewer judges unsafe).
/// `opencode` (`build`, `plan`) and Cursor (`agent`, `plan`, `ask`) have no
/// such mode over ACP; their own permission settings
/// decide what asks. Claude Code offers `auto` only for a model that
/// supports it, so `default` stays next in line.
pub(crate) fn preferred_safe_value(adapter_key: &str, options: &[JsonMap]) -> Option<Value> {
    let preferences: &[&str] = match adapter_key {
        "claude-code" => &["auto", "default", "plan"],
        "codex" => &["agent", "plan", "read-only"],
        "opencode" => &["build", "plan"],
        "cursor" => &["default", "agent", "plan", "ask"],
        _ => &["default", "plan", "ask", "read-only"],
    };
    preferences
        .iter()
        .find_map(|preference| {
            options
                .iter()
                .filter_map(option_value)
                .find(|value| value.as_str() == Some(*preference))
                .cloned()
        })
        .or_else(|| options.iter().find_map(option_value).cloned())
}

/// The host's preferred mode, when an agent reports its own stock prompting
/// mode and offers the preferred one too.
///
/// Claude Code reports `default` ("Manual") when the person's settings name
/// it, when an older `claude-agent-acp` starts there, and when a resumed
/// conversation last ran in it -- which every conversation Lemma ran before
/// `auto` was allowed did. Left there, nearly every command asks. A mode the
/// profile selects is written after this, so choosing Manual in Lemma still
/// gets Manual; any other mode the agent reports (`plan`, `dontAsk`) was
/// someone's choice and is kept.
fn host_default_upgrade(adapter_key: &str, current: &Value, options: &[JsonMap]) -> Option<Value> {
    let (stock, preferred) = match adapter_key {
        "claude-code" => ("default", "auto"),
        _ => return None,
    };
    if current.as_str() != Some(stock) {
        return None;
    }
    options
        .iter()
        .filter_map(option_value)
        .find(|value| value.as_str() == Some(preferred))
        .cloned()
}

/// Say which model was asked for, and what the harness has instead.
///
/// Naming the alternatives matters more than it looks: the two ways to reach
/// this are an agent renaming its models between releases and a resumed session
/// reporting fewer than it opened with, and the list is what tells those apart
/// for whoever reads the transcript afterwards.
pub(crate) fn model_unavailable_payload(requested: &str, options: &[ConfigOption]) -> JsonMap {
    let offered = options
        .iter()
        .filter(|option| option.category == "model")
        .flat_map(|option| option.options.iter())
        .filter_map(option_value)
        .filter_map(Value::as_str)
        .take(12)
        .collect::<Vec<_>>()
        .join(", ");
    let detail = if offered.is_empty() {
        format!(
            "This agent did not offer {requested}, or any other model, for this \
             turn. It answered on its own default."
        )
    } else {
        format!(
            "This agent no longer offers {requested}. It answered on its own \
             default; it does offer: {offered}."
        )
    };
    let mut payload = JsonMap::new();
    payload.insert("status".to_owned(), Value::from("model_unavailable"));
    payload.insert("requested_model".to_owned(), Value::from(requested));
    payload.insert("detail".to_owned(), Value::from(detail));
    payload
}

pub(crate) fn selection_is_allowed(option: &ConfigOption, selection: &Value) -> bool {
    if is_policy_bearing_option(&option.id, &option.category)
        && is_disallowed_policy_value(selection)
    {
        return false;
    }
    let allowed = option
        .options
        .iter()
        .filter_map(option_value)
        .collect::<Vec<_>>();
    allowed.is_empty() || allowed.contains(&selection)
}

pub(crate) fn session_config_value(
    key: &str,
    selection: &Value,
) -> Result<SessionConfigOptionValue, String> {
    match selection {
        Value::Bool(value) => Ok(SessionConfigOptionValue::boolean(*value)),
        Value::String(value) => Ok(SessionConfigOptionValue::value_id(value.clone())),
        other => Err(format!(
            "unsupported configuration value for {key}: {other}"
        )),
    }
}

/// What Lemma is told when a conversation's provider session is gone.
///
/// Reported rather than raised, like `model_unavailable_payload` above, and
/// for the same reason: the turn still has an answer in it. The difference is
/// that this one is a fact about the answer's quality, so it belongs where a
/// person can see it rather than in a `warn!` on the machine that noticed.
///
/// It used to be exactly that `warn!`. Lemma leaves the conversation's history
/// out of the prompt when it expects the resume to supply it, so a failed load
/// produced a turn answered out of context, with no record anywhere that the
/// context had been lost -- neither the user nor Lemma had any way to tell
/// that reply apart from an ordinary one.
pub(crate) fn session_lost_payload(requested: &str) -> JsonMap {
    let mut payload = JsonMap::new();
    payload.insert("status".to_owned(), Value::from("session_lost"));
    payload.insert("requested_session".to_owned(), Value::from(requested));
    payload.insert(
        "detail".to_owned(),
        Value::from(
            "This agent no longer has the session this conversation was in, so \
             the earlier messages could not be recovered. It answered this turn \
             on its own, and was told that it is missing the conversation.",
        ),
    );
    payload
}
