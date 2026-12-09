//! The gate between a client and a stand-in Chrome that speaks the `DevTools`
//! HTTP endpoints and its WebSocket: what is refused is answered by the gate
//! and never reaches Chrome; what is allowed arrives as it was sent.

use std::sync::{Arc, Mutex};
use std::time::Duration;

use futures_util::{SinkExt as _, StreamExt as _};
use serde_json::{Value, json};
use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};
use tokio::net::{TcpListener, TcpStream};
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::tungstenite::handshake::server::{Request, Response};

use super::cdp_filter::{REFUSED, REFUSED_CODE};
use super::gate;

/// What the stand-in Chrome received: HTTP request lines, WebSocket upgrade
/// headers it was offered, and every CDP message.
#[derive(Default)]
struct Seen {
    http: Vec<String>,
    extensions: Vec<String>,
    messages: Vec<Value>,
}

type Log = Arc<Mutex<Seen>>;

/// A stand-in Chrome: answers `/json/*` with its path, and on a WebSocket
/// answers each command `{"id", "sessionId", "result": {}}`.
async fn fake_chrome(log: Log) -> u16 {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = listener.local_addr().unwrap().port();
    tokio::spawn(async move {
        loop {
            let (stream, _) = listener.accept().await.unwrap();
            let log = Arc::clone(&log);
            tokio::spawn(async move { serve_chrome(stream, log).await });
        }
    });
    port
}

// The handshake callback's error type is tungstenite's, not this test's.
#[allow(clippy::result_large_err)]
async fn serve_chrome(mut stream: TcpStream, log: Log) {
    let mut peek = [0_u8; 4096];
    let Ok(read) = stream.peek(&mut peek).await else {
        return;
    };
    let head = String::from_utf8_lossy(&peek[..read]).to_ascii_lowercase();
    if head.contains("upgrade: websocket") {
        let seen = Arc::clone(&log);
        let callback = move |request: &Request, response: Response| {
            let offered = request
                .headers()
                .get_all("sec-websocket-extensions")
                .iter()
                .map(|value| value.to_str().unwrap_or("").to_owned());
            seen.lock().unwrap().extensions.extend(offered);
            Ok(response)
        };
        let Ok(mut socket) = tokio_tungstenite::accept_hdr_async(stream, callback).await else {
            return;
        };
        while let Some(Ok(message)) = socket.next().await {
            let Message::Text(text) = message else {
                continue;
            };
            let command: Value = serde_json::from_str(&text).unwrap();
            let mut reply = json!({"id": command["id"], "result": {}});
            if let Some(session) = command.get("sessionId") {
                reply["sessionId"] = session.clone();
            }
            log.lock().unwrap().messages.push(command);
            if socket.send(Message::text(reply.to_string())).await.is_err() {
                return;
            }
        }
        return;
    }
    // HTTP, keep-alive, one request at a time.
    let mut buffer = Vec::new();
    loop {
        let mut chunk = [0_u8; 4096];
        match stream.read(&mut chunk).await {
            Ok(0) | Err(_) => return,
            Ok(read) => buffer.extend_from_slice(&chunk[..read]),
        }
        while let Some(end) = buffer.windows(4).position(|w| w == b"\r\n\r\n") {
            let request: Vec<u8> = buffer.drain(..end + 4).collect();
            let line = String::from_utf8_lossy(&request)
                .lines()
                .next()
                .unwrap_or("")
                .to_owned();
            let path = line.split(' ').nth(1).unwrap_or("").to_owned();
            log.lock().unwrap().http.push(line);
            let body = json!({"path": path}).to_string();
            let response = format!(
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{body}",
                body.len()
            );
            if stream.write_all(response.as_bytes()).await.is_err() {
                return;
            }
        }
    }
}

/// A gate in front of `chrome`, as the host serves it.
async fn gate_to(chrome: u16) -> u16 {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let port = listener.local_addr().unwrap().port();
    tokio::spawn(async move {
        loop {
            let (client, _) = listener.accept().await.unwrap();
            tokio::spawn(async move {
                let upstream = TcpStream::connect(("127.0.0.1", chrome)).await.unwrap();
                let _ = gate::relay(client, upstream).await;
            });
        }
    });
    port
}

async fn setup() -> (Log, u16) {
    let log = Log::default();
    let chrome = fake_chrome(Arc::clone(&log)).await;
    (log, gate_to(chrome).await)
}

type Socket = tokio_tungstenite::WebSocketStream<tokio_tungstenite::MaybeTlsStream<TcpStream>>;

async fn connect(gate: u16) -> Socket {
    let mut request =
        tokio_tungstenite::tungstenite::client::IntoClientRequest::into_client_request(format!(
            "ws://127.0.0.1:{gate}/devtools/browser/x"
        ))
        .unwrap();
    request.headers_mut().insert(
        "sec-websocket-extensions",
        "permessage-deflate; client_max_window_bits"
            .parse()
            .unwrap(),
    );
    tokio_tungstenite::connect_async(request).await.unwrap().0
}

async fn call(socket: &mut Socket, command: &Value) -> Value {
    socket
        .send(Message::text(command.to_string()))
        .await
        .unwrap();
    loop {
        let message = tokio::time::timeout(Duration::from_secs(10), socket.next())
            .await
            .expect("an answer")
            .expect("the socket is open")
            .unwrap();
        if let Message::Text(text) = message {
            return serde_json::from_str(&text).unwrap();
        }
    }
}

#[tokio::test]
async fn a_refused_command_is_answered_by_the_gate_and_never_reaches_chrome() {
    let (log, gate) = setup().await;
    let mut socket = connect(gate).await;

    let allowed = json!({"id": 1, "method": "Page.navigate", "params": {"url": "https://example.com/"}, "sessionId": "S"});
    let reply = call(&mut socket, &allowed).await;
    assert_eq!(reply, json!({"id": 1, "result": {}, "sessionId": "S"}));

    for (id, method, params) in [
        (2, "Page.navigate", json!({"url": "file:///etc/passwd"})),
        (3, "Target.createTarget", json!({"url": "file:///Users"})),
        (
            4,
            "Browser.setDownloadBehavior",
            json!({"behavior": "allow", "downloadPath": "/tmp"}),
        ),
        (
            5,
            "DOM.setFileInputFiles",
            json!({"files": ["/etc/passwd"], "nodeId": 1}),
        ),
    ] {
        let reply = call(
            &mut socket,
            &json!({"id": id, "method": method, "params": params, "sessionId": "S"}),
        )
        .await;
        assert_eq!(reply["id"], id);
        assert_eq!(reply["sessionId"], "S");
        assert_eq!(reply["error"]["code"], REFUSED_CODE);
        assert!(
            reply["error"]["message"]
                .as_str()
                .unwrap()
                .starts_with(REFUSED)
        );
    }

    // And the connection carries on.
    let after = json!({"id": 6, "method": "Runtime.evaluate", "params": {"expression": "1"}});
    assert_eq!(call(&mut socket, &after).await["id"], 6);

    let seen = log.lock().unwrap();
    assert_eq!(
        seen.messages,
        [allowed, after],
        "only the allowed reached Chrome"
    );
    assert!(
        seen.extensions.is_empty(),
        "no compression was offered to Chrome: {:?}",
        seen.extensions
    );
}

#[tokio::test]
async fn a_large_command_under_the_cap_passes() {
    let (log, gate) = setup().await;
    let mut socket = connect(gate).await;
    let script = "x".repeat(3 << 20);
    let command = json!({"id": 1, "method": "Runtime.evaluate", "params": {"expression": script}});
    assert_eq!(call(&mut socket, &command).await["id"], 1);
    assert_eq!(log.lock().unwrap().messages.len(), 1);
}

#[tokio::test]
async fn what_is_not_cdp_closes_the_connection() {
    for message in [
        Message::text("not json"),
        Message::binary(b"{\"id\":1,\"method\":\"Page.reload\"}".to_vec()),
    ] {
        let (log, gate) = setup().await;
        let mut socket = connect(gate).await;
        socket.send(message).await.unwrap();
        let next = tokio::time::timeout(Duration::from_secs(10), socket.next())
            .await
            .expect("an answer");
        match next {
            Some(Ok(Message::Close(Some(frame)))) => {
                assert_eq!(u16::from(frame.code), 1008);
            }
            other => panic!("not closed for policy: {other:?}"),
        }
        assert!(log.lock().unwrap().messages.is_empty());
    }
}

#[tokio::test]
async fn a_message_over_the_cap_is_not_forwarded() {
    let (log, gate) = setup().await;
    let mut socket = connect(gate).await;
    let script = "x".repeat(gate::MAX_CLIENT_MESSAGE + 1);
    let command = json!({"id": 1, "method": "Runtime.evaluate", "params": {"expression": script}});
    let _ = socket.send(Message::text(command.to_string())).await;
    let next = tokio::time::timeout(Duration::from_secs(10), socket.next())
        .await
        .expect("the gate ends it");
    assert!(!matches!(next, Some(Ok(Message::Text(_)))), "{next:?}");
    assert!(log.lock().unwrap().messages.is_empty());
}

async fn http(gate: u16, method: &str, path: &str) -> (u16, String) {
    let client = reqwest::Client::builder().no_proxy().build().unwrap();
    let response = client
        .request(
            method.parse().unwrap(),
            format!("http://127.0.0.1:{gate}{path}"),
        )
        .send()
        .await
        .unwrap();
    (response.status().as_u16(), response.text().await.unwrap())
}

#[tokio::test]
async fn only_the_devtools_endpoints_a_driver_uses_are_served() {
    let (log, gate) = setup().await;
    for path in [
        "/json/version",
        "/json/version/",
        "/json/list",
        "/json",
        "/json/protocol",
        "/json/activate/ABC",
        "/json/close/ABC",
    ] {
        let (status, body) = http(gate, "GET", path).await;
        assert_eq!(status, 200, "{path}");
        assert_eq!(serde_json::from_str::<Value>(&body).unwrap()["path"], path);
    }
    let (status, _) = http(gate, "PUT", "/json/new?https://example.com/").await;
    assert_eq!(status, 200);
    let (status, _) = http(gate, "PUT", "/json/new").await;
    assert_eq!(status, 200);
    for (method, path) in [
        ("PUT", "/json/new?file:///etc/passwd"),
        ("GET", "/json/new?file:///etc/passwd"),
        ("PUT", "/json/new/?file%3A%2F%2F%2Fetc%2Fpasswd"),
        ("PUT", "/json/new?view-source:file:///etc/passwd"),
        ("GET", "/devtools/inspector.html"),
        ("GET", "/"),
    ] {
        let (status, body) = http(gate, method, path).await;
        assert_eq!(status, 403, "{method} {path}");
        assert!(body.starts_with(REFUSED), "{body}");
    }
    let seen = log.lock().unwrap();
    assert!(
        !seen
            .http
            .iter()
            .any(|line| line.contains("file") || line.contains("inspector")),
        "{:?}",
        seen.http
    );
}

#[tokio::test]
async fn a_pipelined_request_is_judged_like_the_first() {
    let (log, gate) = setup().await;
    let mut stream = TcpStream::connect(("127.0.0.1", gate)).await.unwrap();
    stream
        .write_all(
            b"GET /json/version HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\nPUT /json/new?file:///etc/passwd HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
        )
        .await
        .unwrap();
    let mut answer = Vec::new();
    let _ = tokio::time::timeout(Duration::from_secs(10), stream.read_to_end(&mut answer)).await;
    let answer = String::from_utf8_lossy(&answer);
    assert!(answer.starts_with("HTTP/1.1 200 OK"), "{answer}");
    assert!(answer.contains("HTTP/1.1 403 Forbidden"), "{answer}");
    assert_eq!(log.lock().unwrap().http, ["GET /json/version HTTP/1.1"]);
}

#[tokio::test]
async fn a_request_chrome_might_read_differently_is_refused() {
    for request in [
        // An upgrade anywhere but DevTools' WebSockets.
        &b"GET /json/version HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: foo, websocket\r\nConnection: Upgrade\r\n\r\n"[..],
        // A second target after the first.
        b"PUT /json/version /json/new?file:///etc/passwd HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
        // A body whose length is ambiguous.
        b"PUT /json/version HTTP/1.1\r\nHost: 127.0.0.1\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
        b"PUT /json/version HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\nab",
    ] {
        let (log, gate) = setup().await;
        let mut stream = TcpStream::connect(("127.0.0.1", gate)).await.unwrap();
        stream.write_all(request).await.unwrap();
        let mut answer = Vec::new();
        let _ =
            tokio::time::timeout(Duration::from_secs(10), stream.read_to_end(&mut answer)).await;
        let text = String::from_utf8_lossy(request);
        assert!(
            String::from_utf8_lossy(&answer).starts_with("HTTP/1.1 403"),
            "{text}"
        );
        assert!(log.lock().unwrap().http.is_empty(), "{text}");
    }
}
