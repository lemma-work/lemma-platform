//! Signing this Mac's owner in, with no email and no password.
//!
//! The workspace's own window opens a desktop sign-in request (a PKCE
//! challenge it keeps the verifier of) and asks the shell to vouch for the
//! owner. The shell -- which answers only this installation's own workspace on
//! its loopback origin -- sends `owner.sign-in` here, and this completes the
//! request at the backend with the owner key: a secret minted once into the
//! credential vault and handed to the backend as `LEMMA_LOCAL_OWNER_KEY`. The
//! window then redeems the request with its verifier, as after a hosted
//! sign-in. The backend half, and who "the owner" is, is
//! `lemma-backend/app/modules/identity/services/mac_owner.py`.
//!
//! The key never leaves this process except to the backend on loopback, and
//! the sharing gateway strips the header it travels in
//! (`crate::sharing::gateway::OWNER_KEY_HEADER`), so nobody reaching this Mac
//! through a shared link can present it.

use super::*;
use std::time::Duration;

use crate::sharing::gateway::OWNER_KEY_HEADER;

/// The backend route that completes a request for the owner.
pub(crate) const OWNER_SIGN_IN_PATH: &str = "/auth/desktop/owner";

/// The shape the backend gives desktop request ids. Checked here too, so a
/// malformed id is refused before it costs a vault read.
pub(crate) fn valid_request_id(value: &str) -> bool {
    (20..=128).contains(&value.len())
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-' || byte == b'_')
}

/// What the backend's answer means, in words the window can show.
pub(crate) fn owner_sign_in_outcome(status: u16) -> Result<(), String> {
    match status {
        200..=299 => Ok(()),
        // Wrong key, no key configured, or a backend older than this route:
        // all one 404 by design. The likeliest on a working install is the
        // last, during the minute an update is half applied.
        404 => {
            Err("Lemma on this Mac couldn't confirm it's you. Restart Lemma and try again.".into())
        }
        409 => {
            Err("This Mac has no owner account to open. Sign in with your email instead.".into())
        }
        429 => Err("Too many sign-in attempts. Wait a minute and try again.".into()),
        status => Err(format!(
            "Lemma on this Mac answered {status}. Try again in a moment."
        )),
    }
}

fn complete_owner_request(backend_port: u16, key: &str, request_id: &str) -> Result<(), String> {
    // no_proxy, like every other client here: this is the stack locald itself
    // supervises, on loopback, and a system proxy has no business seeing it.
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(20))
        .no_proxy()
        .build()
        .map_err(|error| error.to_string())?;
    let response = client
        .post(format!(
            "http://127.0.0.1:{backend_port}{OWNER_SIGN_IN_PATH}"
        ))
        .header(OWNER_KEY_HEADER, key)
        .json(&json!({ "request_id": request_id }))
        .send()
        .map_err(|_| "Lemma on this Mac isn't answering yet. Try again in a moment.".to_owned())?;
    owner_sign_in_outcome(response.status().as_u16())
}

impl Daemon {
    pub(super) fn sign_in_owner(
        self: &Arc<Self>,
        request: Value,
        client: &mpsc::SyncSender<String>,
    ) {
        let id = request.get("id").cloned();
        let request_id = request
            .get("request_id")
            .and_then(Value::as_str)
            .unwrap_or_default()
            .to_owned();
        if !valid_request_id(&request_id) {
            self.send_direct(
                client,
                error_event(
                    "owner-sign-in-invalid",
                    "That sign-in request isn't valid.",
                    id.as_ref(),
                ),
            );
            return;
        }
        let Some((_, backend_port)) = self
            .host_processes
            .as_ref()
            .and_then(|manager| manager.application_ports())
        else {
            self.send_direct(
                client,
                error_event(
                    "owner-sign-in-unavailable",
                    "There's no local Lemma on this Mac to sign in to.",
                    id.as_ref(),
                ),
            );
            return;
        };
        let daemon = Arc::clone(self);
        let client = client.clone();
        // Off the dispatch thread: the vault may stop to ask the person, and the
        // backend may take a moment to make the owner's account.
        thread::spawn(move || {
            let outcome = daemon
                .operator_config
                .installation_owner_key()
                .map_err(|error| error.to_string())
                .and_then(|key| complete_owner_request(backend_port, &key, &request_id));
            let event = match outcome {
                Ok(()) => json!({
                    "v": PROTOCOL_VERSION,
                    "event": "owner.signed-in",
                    "id": id.as_ref(),
                }),
                Err(message) => error_event("owner-sign-in-failed", message, id.as_ref()),
            };
            daemon.send_direct(&client, event);
        });
    }
}

#[cfg(test)]
mod owner_tests {
    use super::*;

    #[test]
    fn request_ids_are_the_backends_shape() {
        assert!(valid_request_id("desktop-request-123456789"));
        assert!(valid_request_id(&"a_b-C".repeat(5)));
        assert!(!valid_request_id("short"));
        assert!(!valid_request_id(&"a".repeat(129)));
        assert!(!valid_request_id("desktop-request-1234/../x"));
        assert!(!valid_request_id("desktop request 123456789"));
    }

    #[test]
    fn only_a_success_signs_in() {
        assert!(owner_sign_in_outcome(200).is_ok());
        for status in [401, 403, 404, 409, 429, 500, 502] {
            assert!(owner_sign_in_outcome(status).is_err(), "{status}");
        }
    }
}
