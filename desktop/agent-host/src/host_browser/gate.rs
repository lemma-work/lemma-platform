//! One connection through the gate: the `DevTools` HTTP endpoints, request by
//! request, and its WebSocket, message by message, with every client message
//! judged by `cdp_filter` before Chrome sees it.
//!
//! **HTTP.** Each request's head is read, checked against the few `/json`
//! endpoints a driver uses, and forwarded; Chrome's response is relayed whole
//! before the next request is read, so a pipelined request is judged like the
//! first. A request with a chunked body, an unknown path or a `/json/new` that
//! would open a local file is answered `403` here and the connection closed.
//!
//! **WebSocket.** An upgrade on `/devtools/browser/…` or `/devtools/page/…` is
//! forwarded without `Sec-WebSocket-Extensions`, so nothing is compressed, and
//! Chrome's `101` goes back unchanged (its `Sec-WebSocket-Accept` answers the
//! client's own key). From there both sides are real WebSocket endpoints
//! (`tokio-tungstenite`): frames from the client are unmasked, reassembled and
//! judged as whole messages, then sent to Chrome masked, as a client's must
//! be; Chrome's messages go back to the client as they are. Pings are answered
//! on each side by the endpoint that receives them; a close on either side is
//! passed on and ends the connection. A binary or malformed client message
//! closes it (`1008`), and so does one over `MAX_CLIENT_MESSAGE`.

use std::fmt::Write as _;
use std::time::Duration;

use futures_util::{SinkExt as _, StreamExt as _};
use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};
use tokio::net::TcpStream;
use tokio_tungstenite::WebSocketStream;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::tungstenite::protocol::frame::coding::CloseCode;
use tokio_tungstenite::tungstenite::protocol::{CloseFrame, Role, WebSocketConfig};

use super::cdp_filter::{self, Judgement};

/// The largest message a client may send Chrome. A command is small; the
/// largest a driver sends is a script or a document's content. Chrome's own
/// messages to the client -- screenshots, PDFs -- are larger, and capped only
/// by `MAX_CHROME_MESSAGE`.
pub const MAX_CLIENT_MESSAGE: usize = 16 << 20;
const MAX_CHROME_MESSAGE: usize = 512 << 20;
const MAX_HEAD: usize = 16 * 1024;
const MAX_REQUEST_BODY: usize = 64 * 1024;
const HEAD_TIMEOUT: Duration = Duration::from_secs(30);

/// Relays one client connection to Chrome's debugging port.
pub async fn relay(client: TcpStream, chrome: TcpStream) -> std::io::Result<()> {
    let mut client = Peer::new(client);
    let mut chrome = Peer::new(chrome);
    loop {
        let Some(head) = client.read_head().await? else {
            return Ok(());
        };
        // Exactly `METHOD target HTTP/x`: the target judged is the one Chrome
        // reads, with no second one hidden after a space.
        let Some(request) = Request::parse(&head).filter(|request| {
            let parts: Vec<&str> = request.first_line.split(' ').collect();
            matches!(parts.as_slice(), [_, _, version] if version.starts_with("HTTP/"))
        }) else {
            return forbid(&mut client.stream, "not an HTTP request").await;
        };
        match route(&request) {
            Err(reason) => return forbid(&mut client.stream, reason).await,
            Ok(Route::Http) => {
                let body = match request.content_length() {
                    Ok(Some(length)) if length <= MAX_REQUEST_BODY => length,
                    Ok(None) => 0,
                    _ => {
                        return forbid(&mut client.stream, "a request body the gate does not take")
                            .await;
                    }
                };
                if request.header("transfer-encoding").is_some() {
                    return forbid(&mut client.stream, "a request body the gate does not take")
                        .await;
                }
                chrome.stream.write_all(&request.serialize()).await?;
                client.copy_body(&mut chrome.stream, body).await?;
                if !relay_response(&mut chrome, &mut client.stream, &request).await? {
                    return Ok(());
                }
            }
            Ok(Route::WebSocket) => {
                chrome.stream.write_all(&request.serialize()).await?;
                let Some(response) = chrome.read_head().await? else {
                    return Ok(());
                };
                client.stream.write_all(&response).await?;
                if status(&response) != Some(101) {
                    return Ok(());
                }
                proxy_websocket(client, chrome).await;
                return Ok(());
            }
        }
    }
}

enum Route {
    Http,
    WebSocket,
}

fn route(request: &Request) -> Result<Route, &'static str> {
    let (path, query) = request
        .target
        .split_once('?')
        .unwrap_or((request.target.as_str(), ""));
    // Any upgrade at all is a WebSocket's, or refused: Chrome reads the
    // header's tokens more loosely than one exact value.
    let upgrades: Vec<&str> = request.headers_named("upgrade").collect();
    if !upgrades.is_empty() {
        let websocket =
            matches!(upgrades.as_slice(), [one] if one.eq_ignore_ascii_case("websocket"));
        let devtools =
            path.starts_with("/devtools/browser/") || path.starts_with("/devtools/page/");
        return if websocket && devtools {
            Ok(Route::WebSocket)
        } else {
            Err("not a DevTools WebSocket")
        };
    }
    let trimmed = path.trim_end_matches('/');
    match trimmed {
        "/json" | "/json/list" | "/json/version" | "/json/protocol" => Ok(Route::Http),
        "/json/new" if cdp_filter::new_tab_allowed(query) => Ok(Route::Http),
        "/json/new" => Err("/json/new may only open http(s) pages or about:blank"),
        _ if trimmed.starts_with("/json/activate/") || trimmed.starts_with("/json/close/") => {
            Ok(Route::Http)
        }
        _ => Err("not a DevTools endpoint the gate serves"),
    }
}

/// Relays Chrome's response to `request`. False when the connection ends
/// with it: Chrome said so, or the body runs to the close.
async fn relay_response(
    chrome: &mut Peer<TcpStream>,
    client: &mut TcpStream,
    request: &Request,
) -> std::io::Result<bool> {
    let Some(head) = chrome.read_head().await? else {
        return Ok(false);
    };
    client.write_all(&head).await?;
    let response = Request::parse(&head);
    let code = status(&head).unwrap_or(0);
    let bodyless =
        request.method == "HEAD" || code == 204 || code == 304 || (100..200).contains(&code);
    let closes = response
        .as_ref()
        .and_then(|response| response.header("connection"))
        .is_some_and(|value| value.eq_ignore_ascii_case("close"));
    let length = response
        .as_ref()
        .map_or(Ok(None), Request::content_length)
        .unwrap_or(None);
    match length {
        _ if bodyless => Ok(!closes),
        Some(length) => {
            chrome.copy_body(client, length).await?;
            Ok(!closes)
        }
        None => {
            client
                .write_all(&std::mem::take(&mut chrome.buffer))
                .await?;
            tokio::io::copy(&mut chrome.stream, client).await?;
            Ok(false)
        }
    }
}

async fn proxy_websocket(client: Peer<TcpStream>, chrome: Peer<TcpStream>) {
    let mut from_client = WebSocketConfig::default();
    from_client.max_message_size = Some(MAX_CLIENT_MESSAGE);
    from_client.max_frame_size = Some(MAX_CLIENT_MESSAGE);
    let mut from_chrome = WebSocketConfig::default();
    from_chrome.max_message_size = Some(MAX_CHROME_MESSAGE);
    from_chrome.max_frame_size = None;
    let client = WebSocketStream::from_partially_read(
        client.stream,
        client.buffer,
        Role::Server,
        Some(from_client),
    )
    .await;
    let chrome = WebSocketStream::from_partially_read(
        chrome.stream,
        chrome.buffer,
        Role::Client,
        Some(from_chrome),
    )
    .await;
    let (mut to_client, mut client_messages) = client.split();
    let (mut to_chrome, mut chrome_messages) = chrome.split();
    loop {
        tokio::select! {
            message = client_messages.next() => {
                let outcome = match message {
                    Some(Ok(Message::Text(text))) => match cdp_filter::judge(text.as_str()) {
                        Judgement::Forward(judged) => to_chrome.send(Message::text(judged)).await,
                        Judgement::Refuse(reply) => to_client.send(Message::text(reply)).await,
                        Judgement::Malformed => {
                            policy_close(&mut to_client, "not a CDP command").await;
                            break;
                        }
                    },
                    Some(Ok(Message::Binary(_))) => {
                        policy_close(&mut to_client, "CDP is text").await;
                        break;
                    }
                    Some(Ok(Message::Ping(_) | Message::Pong(_) | Message::Frame(_))) => {
                        to_client.flush().await
                    }
                    Some(Ok(Message::Close(frame))) => {
                        let _ = to_chrome.send(Message::Close(frame)).await;
                        break;
                    }
                    Some(Err(_)) | None => break,
                };
                if outcome.is_err() {
                    break;
                }
            }
            message = chrome_messages.next() => {
                let outcome = match message {
                    Some(Ok(message @ (Message::Text(_) | Message::Binary(_)))) => {
                        to_client.send(message).await
                    }
                    Some(Ok(Message::Ping(_) | Message::Pong(_) | Message::Frame(_))) => {
                        to_chrome.flush().await
                    }
                    Some(Ok(Message::Close(frame))) => {
                        let _ = to_client.send(Message::Close(frame)).await;
                        break;
                    }
                    Some(Err(_)) | None => break,
                };
                if outcome.is_err() {
                    break;
                }
            }
        }
    }
    let _ = to_chrome.close().await;
    let _ = to_client.close().await;
}

async fn policy_close<S>(to_client: &mut S, reason: &'static str)
where
    S: futures_util::Sink<Message> + Unpin,
{
    let _ = to_client
        .send(Message::Close(Some(CloseFrame {
            code: CloseCode::Policy,
            reason: format!("{}{reason}", cdp_filter::REFUSED).into(),
        })))
        .await;
}

/// Answers `403` with why, and ends the connection.
async fn forbid(client: &mut TcpStream, reason: &str) -> std::io::Result<()> {
    let body = format!("{}{reason}\n", cdp_filter::REFUSED);
    respond(client, "403 Forbidden", &body).await
}

async fn respond(client: &mut TcpStream, status: &str, body: &str) -> std::io::Result<()> {
    let response = format!(
        "HTTP/1.1 {status}\r\ncontent-type: text/plain\r\ncontent-length: {}\r\nconnection: close\r\n\r\n{body}",
        body.len()
    );
    client.write_all(response.as_bytes()).await?;
    client.shutdown().await
}

/// Tells an HTTP client why there is no browser, rather than a bare close.
/// A WebSocket client reads the same status line as a failed handshake.
pub async fn unavailable(client: &mut TcpStream, reason: &str) -> std::io::Result<()> {
    // Read the request's head first: closing a socket with unread bytes in it
    // resets the connection, and the client sees a reset instead of the reason.
    let mut peer = Peer::new(client);
    let _ = tokio::time::timeout(Duration::from_secs(2), peer.read_head()).await;
    let body = format!("the agent's browser is not available: {reason}\n");
    respond(peer.stream, "503 Service Unavailable", &body).await
}

/// One side of a connection, and what was read from it past the last head.
struct Peer<S> {
    stream: S,
    buffer: Vec<u8>,
}

impl<S: tokio::io::AsyncRead + Unpin> Peer<S> {
    fn new(stream: S) -> Self {
        Self {
            stream,
            buffer: Vec::new(),
        }
    }

    /// The next head, through its blank line; `None` at a clean end of stream.
    async fn read_head(&mut self) -> std::io::Result<Option<Vec<u8>>> {
        let read = async {
            loop {
                if let Some(end) = self.buffer.windows(4).position(|w| w == b"\r\n\r\n") {
                    let rest = self.buffer.split_off(end + 4);
                    return Ok(Some(std::mem::replace(&mut self.buffer, rest)));
                }
                if self.buffer.len() > MAX_HEAD {
                    return Err(std::io::Error::other("a head longer than the gate reads"));
                }
                let mut chunk = [0_u8; 4096];
                let read = self.stream.read(&mut chunk).await?;
                if read == 0 {
                    return Ok(None);
                }
                self.buffer.extend_from_slice(&chunk[..read]);
            }
        };
        tokio::time::timeout(HEAD_TIMEOUT, read)
            .await
            .unwrap_or_else(|_| Err(std::io::ErrorKind::TimedOut.into()))
    }

    /// Copies the next `length` bytes from this side to `to`.
    async fn copy_body<W>(&mut self, to: &mut W, length: usize) -> std::io::Result<()>
    where
        W: tokio::io::AsyncWrite + Unpin,
    {
        let buffered = length.min(self.buffer.len());
        let rest = self.buffer.split_off(buffered);
        to.write_all(&std::mem::replace(&mut self.buffer, rest))
            .await?;
        let remaining = (length - buffered) as u64;
        let copied = tokio::io::copy(&mut (&mut self.stream).take(remaining), to).await?;
        if copied < remaining {
            return Err(std::io::ErrorKind::UnexpectedEof.into());
        }
        Ok(())
    }
}

/// A request's (or a response's) head: its first line and its headers.
struct Request {
    method: String,
    target: String,
    first_line: String,
    headers: Vec<(String, String)>,
}

impl Request {
    fn parse(head: &[u8]) -> Option<Self> {
        let text = std::str::from_utf8(head).ok()?;
        let mut lines = text.split("\r\n");
        let first_line = lines.next()?.to_owned();
        let mut parts = first_line.split(' ');
        let method = parts.next()?.to_owned();
        let target = parts.next()?.to_owned();
        let mut headers = Vec::new();
        for line in lines.filter(|line| !line.is_empty()) {
            let (name, value) = line.split_once(':')?;
            if name.is_empty() || name.contains(char::is_whitespace) {
                return None;
            }
            headers.push((name.to_owned(), value.trim().to_owned()));
        }
        Some(Self {
            method,
            target,
            first_line,
            headers,
        })
    }

    fn headers_named<'a>(&'a self, name: &str) -> impl Iterator<Item = &'a str> {
        self.headers
            .iter()
            .filter(move |(header, _)| header.eq_ignore_ascii_case(name))
            .map(|(_, value)| value.as_str())
    }

    fn header<'a>(&'a self, name: &str) -> Option<&'a str> {
        self.headers_named(name).next()
    }

    /// `Content-Length`: none, or exactly one that is a number.
    fn content_length(&self) -> Result<Option<usize>, ()> {
        let lengths: Vec<&str> = self.headers_named("content-length").collect();
        match lengths.as_slice() {
            [] => Ok(None),
            [length] => length.parse().map(Some).map_err(|_| ()),
            _ => Err(()),
        }
    }

    /// The head to send Chrome: as it came, less any WebSocket extension.
    fn serialize(&self) -> Vec<u8> {
        let mut head = format!("{}\r\n", self.first_line);
        for (name, value) in &self.headers {
            if !name.eq_ignore_ascii_case("sec-websocket-extensions") {
                let _ = write!(head, "{name}: {value}\r\n");
            }
        }
        head.push_str("\r\n");
        head.into_bytes()
    }
}

/// A response head's status code.
fn status(head: &[u8]) -> Option<u16> {
    let line = head.split(|byte| *byte == b'\r').next()?;
    let text = std::str::from_utf8(line).ok()?;
    text.split(' ').nth(1)?.parse().ok()
}
