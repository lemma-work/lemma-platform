//! What the gate will not pass to Chrome.
//!
//! Chrome runs outside the exec-server's Seatbelt (`chrome.rs` says why), so
//! anything a confined command can make Chrome do to the Mac's files, it can
//! do unconfined. A handful of `DevTools` methods reach local files; the gate
//! answers those itself and never forwards them. Everything else a page or a
//! driver needs -- navigation on the web, input, screenshots, the screencast,
//! request interception -- passes.
//!
//! Refused, by exact method name:
//!
//! - `Page.navigate`, `Target.createTarget`: a `url` that is not `http:`,
//!   `https:` or exactly `about:blank`. `file:` would read the Mac's files;
//!   `chrome:`, `devtools:`, `view-source:`, `data:` and `blob:` have no use
//!   to an agent that is worth reasoning about.
//! - `Fetch.continueRequest`, `Network.continueInterceptedRequest`: a `url`
//!   override that is not `http:` or `https:` (a request rewritten to
//!   `file:`). Without one they pass.
//! - `Browser.setDownloadBehavior`, `Page.setDownloadBehavior`: any `behavior`
//!   but `deny` or `default`, or any `downloadPath`. Unconfined Chrome would
//!   write a download wherever it was told.
//! - `DOM.setFileInputFiles`, `Page.handleFileChooser`: hand a local file to a
//!   page, which can then upload it anywhere.
//! - `Input.dispatchDragEvent` with files in `data.files`: the same, by drag.
//! - `Network.loadNetworkResource`: loads any URL, `file:` included, for
//!   the `DevTools` front end's own use.
//! - `Target.exposeDevToolsProtocol`: gives a page's own JavaScript a CDP
//!   binding that does not go through the gate.
//! - `Extensions.loadUnpacked`: loads an extension from a local folder.
//! - `PWA.install`, `PWA.launchFilesInApp`: install from, or open, local files.
//!
//! `Target.sendMessageToTarget` carries a whole CDP message as a string (the
//! non-flattened session mode); the message inside is judged by these same
//! rules.
//!
//! What is forwarded is the message as parsed here, serialised again, never
//! the client's own bytes: Chrome then reads exactly what was judged, with no
//! room for two JSON parsers to disagree about a duplicated key or an escape.

use serde_json::{Map, Value};

/// The start of every refusal's error message.
pub const REFUSED: &str = "Refused by Lemma: ";

/// The CDP error code a refusal carries: Chrome's own "server error".
pub const REFUSED_CODE: i64 = -32000;

/// What becomes of one client message.
#[derive(Debug, PartialEq, Eq)]
pub enum Judgement {
    /// Send this to Chrome.
    Forward(String),
    /// Send this back to the client instead, and nothing to Chrome.
    Refuse(String),
    /// Not a CDP command: the connection is closed.
    Malformed,
}

/// Judges one text message from a client.
#[must_use]
pub fn judge(text: &str) -> Judgement {
    let Ok(Value::Object(message)) = serde_json::from_str::<Value>(text) else {
        return Judgement::Malformed;
    };
    if !message.get("id").is_some_and(Value::is_u64) {
        return Judgement::Malformed;
    }
    match check(&message) {
        Ok(()) => Judgement::Forward(Value::Object(message).to_string()),
        Err(Refusal::Malformed) => Judgement::Malformed,
        Err(Refusal::Because(reason)) => Judgement::Refuse(refusal(&message, &reason)),
    }
}

enum Refusal {
    Malformed,
    Because(String),
}

impl From<String> for Refusal {
    fn from(reason: String) -> Self {
        Self::Because(reason)
    }
}

/// The refusal reply for `message`: its id, its session, and why.
fn refusal(message: &Map<String, Value>, reason: &str) -> String {
    let mut reply = Map::new();
    reply.insert(
        "id".into(),
        message.get("id").cloned().unwrap_or(Value::Null),
    );
    if let Some(session) = message.get("sessionId") {
        reply.insert("sessionId".into(), session.clone());
    }
    reply.insert(
        "error".into(),
        serde_json::json!({ "code": REFUSED_CODE, "message": format!("{REFUSED}{reason}") }),
    );
    Value::Object(reply).to_string()
}

fn check(message: &Map<String, Value>) -> Result<(), Refusal> {
    let Some(Value::String(method)) = message.get("method") else {
        return Err(Refusal::Malformed);
    };
    let empty = Map::new();
    let params = match message.get("params") {
        None | Some(Value::Null) => &empty,
        Some(Value::Object(params)) => params,
        Some(_) => return Err(Refusal::Malformed),
    };
    check_method(method, params).map_err(Refusal::from)
}

fn check_method(method: &str, params: &Map<String, Value>) -> Result<(), String> {
    match method {
        "Page.navigate" | "Target.createTarget" => {
            let url = params.get("url").and_then(Value::as_str).unwrap_or("");
            if navigable(url) {
                Ok(())
            } else {
                Err(format!(
                    "{method} may only open http(s) pages or about:blank in the agent's browser"
                ))
            }
        }
        "Fetch.continueRequest" | "Network.continueInterceptedRequest" => match params.get("url") {
            None => Ok(()),
            Some(Value::String(url)) if web(url) => Ok(()),
            Some(_) => Err(format!("{method} may only rewrite a request to http(s)")),
        },
        "Browser.setDownloadBehavior" | "Page.setDownloadBehavior" => {
            let behavior = params.get("behavior").and_then(Value::as_str);
            if matches!(behavior, Some("deny" | "default")) && !params.contains_key("downloadPath")
            {
                Ok(())
            } else {
                Err(format!(
                    "{method}: the agent's browser runs outside the sandbox and does not save downloads"
                ))
            }
        }
        "Input.dispatchDragEvent" => {
            let files = params
                .get("data")
                .and_then(|data| data.get("files"))
                .and_then(Value::as_array);
            if files.is_some_and(|files| !files.is_empty()) {
                Err(format!("{method} may not drag local files into a page"))
            } else {
                Ok(())
            }
        }
        "DOM.setFileInputFiles" | "Page.handleFileChooser" => Err(format!(
            "{method}: the agent's browser runs outside the sandbox and cannot hand local files to a page"
        )),
        "Network.loadNetworkResource"
        | "Target.exposeDevToolsProtocol"
        | "Extensions.loadUnpacked"
        | "PWA.install"
        | "PWA.launchFilesInApp" => {
            Err(format!("{method} is not available in the agent's browser"))
        }
        "Target.sendMessageToTarget" => {
            let inner = params
                .get("message")
                .and_then(Value::as_str)
                .and_then(|text| serde_json::from_str::<Value>(text).ok());
            match inner {
                Some(Value::Object(inner)) => match check(&inner) {
                    Ok(()) => Ok(()),
                    Err(Refusal::Because(reason)) => Err(reason),
                    Err(Refusal::Malformed) => {
                        Err(format!("{method} carries a message that is not CDP"))
                    }
                },
                _ => Err(format!("{method} carries a message that is not CDP")),
            }
        }
        _ => Ok(()),
    }
}

/// Whether the agent's browser may open `url`: an `http:` or `https:` page,
/// or `about:blank`. Parsed as the WHATWG URL standard does, as Chrome does,
/// so case, whitespace and tabs inside the scheme decide nothing.
#[must_use]
pub fn navigable(url: &str) -> bool {
    web(url) || url::Url::parse(url).is_ok_and(|parsed| parsed.as_str() == "about:blank")
}

fn web(url: &str) -> bool {
    url::Url::parse(url).is_ok_and(|parsed| matches!(parsed.scheme(), "http" | "https"))
}

/// Whether `/json/new?<query>` may open a tab: Chrome percent-decodes the
/// query and opens it, or `about:blank` when there is none.
#[must_use]
pub fn new_tab_allowed(query: &str) -> bool {
    if query.is_empty() {
        return true;
    }
    let decoded = percent_decode(query);
    // The decoded form is what Chrome opens; the raw form is checked too in
    // case a Chrome ever stops decoding it.
    navigable(&decoded) && (url::Url::parse(query).is_err() || navigable(query))
}

fn percent_decode(text: &str) -> String {
    let bytes = text.as_bytes();
    let mut decoded = Vec::with_capacity(bytes.len());
    let mut index = 0;
    while index < bytes.len() {
        let hex = bytes
            .get(index + 1..index + 3)
            .and_then(|pair| std::str::from_utf8(pair).ok())
            .and_then(|pair| u8::from_str_radix(pair, 16).ok());
        match (bytes[index], hex) {
            (b'%', Some(byte)) => {
                decoded.push(byte);
                index += 3;
            }
            (byte, _) => {
                decoded.push(byte);
                index += 1;
            }
        }
    }
    String::from_utf8_lossy(&decoded).into_owned()
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn verdict(message: &Value) -> Judgement {
        judge(&message.to_string())
    }

    fn refused(message: &Value) -> Value {
        match verdict(message) {
            Judgement::Refuse(reply) => serde_json::from_str(&reply).unwrap(),
            other => panic!("{message} was not refused: {other:?}"),
        }
    }

    fn forwarded(message: &Value) {
        match verdict(message) {
            Judgement::Forward(text) => {
                assert_eq!(serde_json::from_str::<Value>(&text).unwrap(), *message);
            }
            other => panic!("{message} was not forwarded: {other:?}"),
        }
    }

    #[test]
    fn what_the_backend_and_agent_browser_send_passes() {
        for (method, params) in [
            (
                "Target.createTarget",
                json!({"url": "about:blank", "background": true}),
            ),
            (
                "Target.createTarget",
                json!({"url": "https://example.com/sign-in"}),
            ),
            (
                "Target.attachToTarget",
                json!({"targetId": "T", "flatten": true}),
            ),
            ("Target.detachFromTarget", json!({"sessionId": "S"})),
            ("Target.closeTarget", json!({"targetId": "T"})),
            ("Target.setDiscoverTargets", json!({"discover": true})),
            (
                "Runtime.evaluate",
                json!({"expression": "location.href = 'file:///etc/passwd'"}),
            ),
            ("Page.navigate", json!({"url": "http://localhost:3000/"})),
            ("Page.navigate", json!({"url": "HTTPS://Example.com"})),
            ("Page.reload", json!({})),
            ("Page.navigateToHistoryEntry", json!({"entryId": 3})),
            ("Page.getNavigationHistory", json!({})),
            ("Page.startScreencast", json!({"format": "jpeg"})),
            ("Page.screencastFrameAck", json!({"sessionId": 1})),
            ("Page.printToPDF", json!({})),
            ("Page.captureScreenshot", json!({"format": "png"})),
            ("Input.insertText", json!({"text": "hi"})),
            (
                "Input.dispatchMouseEvent",
                json!({"type": "mousePressed", "x": 1, "y": 2}),
            ),
            (
                "Input.dispatchDragEvent",
                json!({"type": "drop", "x": 1, "y": 2, "data": {"items": [], "dragOperationsMask": 1}}),
            ),
            (
                "Input.dispatchDragEvent",
                json!({"type": "drop", "x": 1, "y": 2, "data": {"items": [], "files": [], "dragOperationsMask": 1}}),
            ),
            (
                "Fetch.enable",
                json!({"patterns": [{"requestStage": "Request"}]}),
            ),
            ("Fetch.continueRequest", json!({"requestId": "R"})),
            (
                "Fetch.continueRequest",
                json!({"requestId": "R", "url": "https://example.com/"}),
            ),
            (
                "Fetch.failRequest",
                json!({"requestId": "R", "errorReason": "BlockedByClient"}),
            ),
            (
                "Browser.setWindowBounds",
                json!({"windowId": 1, "bounds": {"width": 10}}),
            ),
            ("Browser.setDownloadBehavior", json!({"behavior": "deny"})),
            ("Page.setDownloadBehavior", json!({"behavior": "default"})),
            (
                "Page.setInterceptFileChooserDialog",
                json!({"enabled": true}),
            ),
            ("Storage.getCookies", json!({})),
        ] {
            forwarded(&json!({"id": 7, "method": method, "params": params, "sessionId": "S"}));
        }
        forwarded(&json!({"id": 1, "method": "Browser.getVersion"}));
    }

    #[test]
    fn local_files_are_refused() {
        for (method, params) in [
            ("Page.navigate", json!({"url": "file:///etc/passwd"})),
            (
                "Page.navigate",
                json!({"url": "  FILE:///Users/someone/Library/Application%20Support/Lemma"}),
            ),
            ("Page.navigate", json!({"url": "fi\tle:///etc/passwd"})),
            (
                "Page.navigate",
                json!({"url": "view-source:file:///etc/passwd"}),
            ),
            ("Page.navigate", json!({"url": "chrome://version"})),
            ("Page.navigate", json!({"url": "data:text/html,hi"})),
            ("Page.navigate", json!({"url": "about:blank#x"})),
            ("Page.navigate", json!({"url": "/etc/passwd"})),
            ("Page.navigate", json!({})),
            ("Target.createTarget", json!({"url": "file:///"})),
            (
                "Fetch.continueRequest",
                json!({"requestId": "R", "url": "file:///etc/passwd"}),
            ),
            (
                "Network.continueInterceptedRequest",
                json!({"interceptionId": "I", "url": "file:///"}),
            ),
            (
                "Browser.setDownloadBehavior",
                json!({"behavior": "allow", "downloadPath": "/Users/x/.ssh"}),
            ),
            (
                "Browser.setDownloadBehavior",
                json!({"behavior": "allowAndName", "downloadPath": "/tmp"}),
            ),
            (
                "Browser.setDownloadBehavior",
                json!({"behavior": "default", "downloadPath": "/tmp"}),
            ),
            (
                "Page.setDownloadBehavior",
                json!({"behavior": "allow", "downloadPath": "/tmp"}),
            ),
            (
                "DOM.setFileInputFiles",
                json!({"files": ["/etc/passwd"], "nodeId": 1}),
            ),
            (
                "Page.handleFileChooser",
                json!({"action": "accept", "files": ["/etc/passwd"]}),
            ),
            (
                "Input.dispatchDragEvent",
                json!({"type": "drop", "x": 1, "y": 1, "data": {"items": [], "files": ["/etc/passwd"], "dragOperationsMask": 1}}),
            ),
            (
                "Network.loadNetworkResource",
                json!({"url": "file:///etc/passwd", "options": {}}),
            ),
            ("Target.exposeDevToolsProtocol", json!({"targetId": "T"})),
            ("Extensions.loadUnpacked", json!({"path": "/tmp/x"})),
            (
                "PWA.install",
                json!({"manifestId": "m", "installUrlOrBundleUrl": "file:///x"}),
            ),
            (
                "PWA.launchFilesInApp",
                json!({"manifestId": "m", "files": ["/etc/passwd"]}),
            ),
        ] {
            let reply =
                refused(&json!({"id": 9, "method": method, "params": params, "sessionId": "S"}));
            assert_eq!(reply["id"], 9);
            assert_eq!(reply["sessionId"], "S");
            assert_eq!(reply["error"]["code"], REFUSED_CODE);
            let message = reply["error"]["message"].as_str().unwrap();
            assert!(message.starts_with(REFUSED), "{message}");
            assert!(message.contains(method), "{message}");
        }
        let reply = refused(&json!({"id": 2, "method": "DOM.setFileInputFiles", "params": {}}));
        assert!(
            reply.get("sessionId").is_none(),
            "no session, none in the reply"
        );
    }

    #[test]
    fn a_message_inside_send_message_to_target_is_judged_too() {
        let inner =
            json!({"id": 1, "method": "Page.navigate", "params": {"url": "file:///etc/passwd"}});
        let reply = refused(&json!({
            "id": 4, "method": "Target.sendMessageToTarget",
            "params": {"sessionId": "S", "message": inner.to_string()},
        }));
        assert!(
            reply["error"]["message"]
                .as_str()
                .unwrap()
                .contains("Page.navigate")
        );
        refused(
            &json!({"id": 5, "method": "Target.sendMessageToTarget", "params": {"message": "{"}}),
        );
        let fine =
            json!({"id": 1, "method": "Page.navigate", "params": {"url": "https://example.com"}});
        forwarded(&json!({
            "id": 6, "method": "Target.sendMessageToTarget",
            "params": {"sessionId": "S", "message": fine.to_string()},
        }));
    }

    #[test]
    fn what_is_forwarded_is_what_was_judged() {
        // Escapes in the method name are decoded before matching.
        let escaped = concat!(
            r#"{"id":1,"method":"Page.navig"#,
            r"\u0061",
            r#"te","params":{"url":"file:///etc/passwd"}}"#
        );
        assert!(matches!(judge(escaped), Judgement::Refuse(_)));
        // With a key given twice, the one judged is the one Chrome receives.
        let twice = r#"{"id":1,"method":"Page.navigate","params":{"url":"https://a.example","url":"file:///etc/passwd"}}"#;
        if let Judgement::Forward(text) = judge(twice) {
            assert!(!text.contains("file:"), "{text}");
        }
        let twice = r#"{"id":1,"method":"Page.navigate","params":{"url":"file:///etc/passwd","url":"https://a.example"}}"#;
        match judge(twice) {
            Judgement::Forward(text) => assert!(!text.contains("file:"), "{text}"),
            other => panic!("{other:?}"),
        }
    }

    #[test]
    fn what_is_not_a_cdp_command_is_malformed() {
        for text in [
            "not json",
            "[]",
            r#"{"method":"Page.reload"}"#,
            r#"{"id":"1","method":"Page.reload"}"#,
            r#"{"id":-1,"method":"Page.reload"}"#,
            r#"{"id":1}"#,
            r#"{"id":1,"method":7}"#,
            r#"{"id":1,"method":"Page.navigate","params":"file:///etc/passwd"}"#,
        ] {
            assert_eq!(judge(text), Judgement::Malformed, "{text}");
        }
    }

    #[test]
    fn a_new_tab_over_http_is_web_or_blank() {
        for query in [
            "",
            "about:blank",
            "https://example.com/",
            "http%3A%2F%2Flocalhost%3A3000%2F",
            "http://example.com/?q=file:///etc/passwd",
        ] {
            assert!(new_tab_allowed(query), "{query}");
        }
        for query in [
            "file:///etc/passwd",
            "file%3A%2F%2F%2Fetc%2Fpasswd",
            "%66ile:///etc/passwd",
            "FILE:///etc/passwd",
            "chrome://settings",
            "data:text/html,x",
            "relative/path",
        ] {
            assert!(!new_tab_allowed(query), "{query}");
        }
    }
}
