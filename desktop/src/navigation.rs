use super::*;

pub(crate) fn same_origin(url: &tauri::Url, target: &str) -> bool {
    let Ok(target) = tauri::Url::parse(target) else {
        return false;
    };
    url.scheme() == target.scheme()
        && url.host_str() == target.host_str()
        && url.port_or_known_default() == target.port_or_known_default()
}

/// Whether `host` is the workspace host of a domain this build knows.
pub(crate) fn trusted_local_workspace_host(host: &str) -> bool {
    TRUSTED_LOCAL_BASES
        .iter()
        .any(|base| host == format!("app.{base}"))
}

pub(crate) fn trusted_workspace_urls(app_base: &str, api_base: &str) -> bool {
    let (Ok(app), Ok(api)) = (tauri::Url::parse(app_base), tauri::Url::parse(api_base)) else {
        return false;
    };
    if app.username() != ""
        || app.password().is_some()
        || app.query().is_some()
        || app.fragment().is_some()
        || api.username() != ""
        || api.password().is_some()
        || api.query().is_some()
        || api.fragment().is_some()
        || app.path() != "/"
    {
        return false;
    }

    if app.host_str().is_some_and(trusted_local_workspace_host) {
        let (Some(app_port), Some(api_port)) = (app.port(), api.port()) else {
            return false;
        };
        return app.scheme() == "http"
            && api.scheme() == "http"
            // The same host as the workspace, which the allowlist above has
            // already vetted. Checking the literal twice let the two drift;
            // what this arrangement actually requires is one hostname on two
            // ports.
            && api.host_str() == app.host_str()
            && api.path() == "/"
            && app_port >= 49_152
            && api_port >= 49_152
            && app_port != api_port;
    }

    same_origin(&api, app_base)
        && api.path() == "/_lemma/api"
        && matches!(app.scheme(), "http" | "https")
        && (app.scheme() == "https" || local_destination(&app, api_base))
}

pub(crate) fn is_desktop_browser_auth_url(url: &tauri::Url) -> bool {
    matches!(url.scheme(), "http" | "https")
        && url.path().starts_with("/auth")
        && url
            .query_pairs()
            .any(|(key, value)| key == "desktop_browser" && value == "1")
}

pub(crate) fn navigation_context(app: &AppHandle) -> (String, String, String) {
    let shell: State<Shell> = app.state();
    let ui = shell.ui.lock_or_recover();
    (ui.mode.clone(), ui.url.clone(), ui.api_url.clone())
}

/// The domain this installation is served under, from the API base it was given.
///
/// `http://app.lemma.localhost:63288` -> `lemma.localhost`. Derived rather
/// than compiled in, because the shell does not link locald -- it launches it --
/// so the hostname arrives at runtime in the `ready` event and this is the only
/// honest source for it.
pub(crate) fn local_base_domain(api_base: &str) -> Option<String> {
    let host = tauri::Url::parse(api_base)
        .ok()?
        .host_str()?
        .to_ascii_lowercase();
    let (_first, rest) = host.split_once('.')?;
    (!rest.is_empty()).then(|| rest.to_owned())
}

pub(crate) fn local_destination(url: &tauri::Url, api_base: &str) -> bool {
    let Some(host) = url.host_str() else {
        return false;
    };
    let host = host.to_ascii_lowercase();
    if host == "localhost" || host.ends_with(".localhost") {
        return true;
    }
    // The domain this installation serves itself under is a local destination
    // whatever it resolves through. Today that is `lemma.localhost`, already
    // caught above; kept so the gate still holds if the domain ever moves to a
    // name that is not `.localhost` -- a public name answering 127.0.0.1 would
    // otherwise read as "an ordinary internet site" and be allowed.
    if let Some(base) = local_base_domain(api_base) {
        if host == base || host.ends_with(&format!(".{base}")) {
            return true;
        }
    }
    let Ok(address) = host.parse::<IpAddr>() else {
        return false;
    };
    match address {
        IpAddr::V4(address) => {
            address.is_loopback()
                || address.is_private()
                || address.is_link_local()
                || address.is_unspecified()
        }
        IpAddr::V6(address) => {
            address.is_loopback()
                || address.is_unique_local()
                || address.is_unicast_link_local()
                || address.is_unspecified()
        }
    }
}

pub(crate) fn owned_published_app(url: &tauri::Url, api_base: &str) -> bool {
    let Ok(api) = tauri::Url::parse(api_base) else {
        return false;
    };
    url.scheme() == "http"
        && api.scheme() == "http"
        && url.port() == api.port()
        && url.host_str().is_some_and(|host| {
            TRUSTED_LOCAL_BASES
                .iter()
                .any(|base| host.ends_with(&format!(".apps.{base}")))
        })
}

/// The documents a frame renders without fetching anything: the content document
/// of an `srcdoc` iframe, and the blank document a frame starts life on.
pub(crate) fn frame_content_url(url: &tauri::Url) -> bool {
    url.scheme() == "about" && matches!(url.path(), "srcdoc" | "blank")
}

pub(crate) fn navigation_disposition(
    url: &tauri::Url,
    mode: &str,
    app_base: &str,
    api_base: &str,
) -> NavigationDisposition {
    if is_desktop_browser_auth_url(url) {
        NavigationDisposition::OpenExternal
    } else if frame_content_url(url) {
        // This handler sees every navigation in the window, not just the top
        // frame's: WKWebView asks its navigation delegate about subframes too,
        // and nothing between here and it filters on isMainFrame. So an iframe
        // rendering inline HTML arrives here as `about:srcdoc`, the scheme gate
        // below answered Cancel, and the frame stayed blank — no error, no
        // console entry. That was every HTML and .docx preview in the document
        // viewer, on macOS only, because the Windows webview reports main-frame
        // navigation alone.
        //
        // Admitting these two costs nothing at the top level: WebKit will not
        // navigate a main frame to `about:srcdoc` at all, and `about:blank` is
        // already reachable by any script the page can already run on itself.
        // `new_window_disposition` still refuses `about:blank` popups.
        NavigationDisposition::Allow
    } else if trusted_native_asset_url(url) {
        // Our own bundled pages, whichever origin this build serves them from.
        // Testing `scheme() == "tauri"` alone was right for a packaged app and
        // silently wrong for a dev one: `cargo tauri dev` serves those same
        // files over loopback http, and the local-mode branch below denies
        // every local http destination that is not the workspace. So the
        // splash was refused before it could paint, and the window stayed white
        // until the workspace URL replaced it a minute later.
        NavigationDisposition::Allow
    } else if !matches!(url.scheme(), "http" | "https") {
        NavigationDisposition::Deny
    } else if mode != "local"
        || same_origin(url, app_base)
        || same_origin(url, api_base)
        || owned_published_app(url, api_base)
        || !local_destination(url, api_base)
    {
        NavigationDisposition::Allow
    } else {
        NavigationDisposition::Deny
    }
}

/// Whether a top-level page load takes a local workspace's window off to
/// somebody else's site, and should go to the browser instead.
///
/// `navigation_disposition` allows those, and has to: it is asked about every
/// frame, and an embedded video or document preview is an iframe on another
/// host. But the window a local workspace lives in is the one holding its IPC
/// grant, its session and its look, and a top-level page there reads as Lemma
/// whatever it says. Hosted mode is left alone -- its sign-in and billing
/// round trips are top-level visits to other hosts by design.
pub(crate) fn main_frame_leaves_app(
    url: &tauri::Url,
    mode: &str,
    app_base: &str,
    api_base: &str,
) -> bool {
    mode == "local"
        && matches!(url.scheme(), "http" | "https")
        && !trusted_native_asset_url(url)
        && !is_desktop_browser_auth_url(url)
        && !same_origin(url, app_base)
        && !same_origin(url, api_base)
        && !owned_published_app(url, api_base)
        && !local_destination(url, api_base)
}

/// Whether a page the main window finished loading as its top page is one of
/// ours that belongs in a window of its own: a pod app, or a page the API
/// serves (a widget, a file). The main window has no back button, so either
/// one left there replaced the workspace with no way back short of quitting.
///
/// Asked when the load finishes, not when it starts, so a round trip that
/// only passes through the API on its way back to the workspace is left alone.
/// A local install serves its API under the workspace's own origin
/// (`/_lemma/api`), so the API is told apart by path, not origin.
pub(crate) fn main_frame_belongs_elsewhere(
    url: &tauri::Url,
    app_base: &str,
    api_base: &str,
) -> bool {
    if !matches!(url.scheme(), "http" | "https") || is_desktop_browser_auth_url(url) {
        return false;
    }
    if owned_published_app(url, api_base) {
        return true;
    }
    let Ok(api) = tauri::Url::parse(api_base) else {
        return false;
    };
    if !same_origin(url, api_base) {
        return false;
    }
    let prefix = api.path().trim_end_matches('/');
    if prefix.is_empty() {
        // The API has an origin of its own (hosted), unless it is the
        // workspace's too, in which case nothing tells them apart.
        return !same_origin(url, app_base);
    }
    url.path() == prefix || url.path().starts_with(&format!("{prefix}/"))
}

/// Whether the main window may open the inspector.
pub(crate) fn main_window_devtools(debug_build: bool, requested: Option<&str>) -> bool {
    debug_build || requested == Some("1")
}

/// Whether a set of resolved addresses is loopback and nothing else.
pub(crate) fn loopback_only(addresses: &[IpAddr]) -> bool {
    !addresses.is_empty() && addresses.iter().all(IpAddr::is_loopback)
}

/// Whether the page's host is this Mac, asked now rather than trusted from launch.
///
/// A `*.localhost` host is loopback by the resolver convention WebKit applies
/// itself, and that is the only kind of host a shipped build serves its
/// workspace on. Anything else (a development override) is only loopback
/// because a resolver says so, so a privileged command asks again, at the
/// moment it is called, and refuses unless every answer is loopback.
pub(crate) fn page_host_is_loopback(
    page: &tauri::Url,
    resolve: impl Fn(&str) -> Vec<IpAddr>,
) -> bool {
    let Some(host) = page.host_str() else {
        return false;
    };
    let host = host.to_ascii_lowercase();
    if host == "localhost" || host.ends_with(".localhost") {
        return true;
    }
    if let Ok(address) = host.trim_matches(['[', ']']).parse::<IpAddr>() {
        return address.is_loopback();
    }
    loopback_only(&resolve(&host))
}

/// The system resolver's current answer for `host`.
pub(crate) fn resolve_host(host: &str) -> Vec<IpAddr> {
    use std::net::ToSocketAddrs;
    (host, 80)
        .to_socket_addrs()
        .map(|found| found.map(|address| address.ip()).collect())
        .unwrap_or_default()
}

/// The canonical app URL a pod-app alias frame stands for, if `url` is one.
///
/// An alias is `http://<workspace host>:<alias port>/...`: the workspace's own
/// host on a port locald handed this shell for one app (see
/// `pod_app_alias.rs`). Only ports in `aliases` count, and never the
/// workspace's or the API's own port -- those are the workspace, not an app.
pub(crate) fn app_alias_target(
    url: &tauri::Url,
    app_base: &str,
    api_base: &str,
    aliases: &HashMap<u16, String>,
) -> Option<String> {
    let (Ok(app), Ok(api)) = (tauri::Url::parse(app_base), tauri::Url::parse(api_base)) else {
        return None;
    };
    let port = url.port()?;
    if url.scheme() != "http"
        || app.scheme() != "http"
        || url.host_str().is_none()
        || url.host_str() != app.host_str()
        || !app.host_str().is_some_and(trusted_local_workspace_host)
        || Some(port) == app.port()
        || Some(port) == api.port()
    {
        return None;
    }
    let canonical = aliases.get(&port)?;
    let mut rest = url.path().to_owned();
    if let Some(query) = url.query() {
        rest.push('?');
        rest.push_str(query);
    }
    if let Some(fragment) = url.fragment() {
        rest.push('#');
        rest.push_str(fragment);
    }
    Some(format!("{}{rest}", canonical.trim_end_matches('/')))
}

pub(crate) fn new_window_disposition(
    url: &tauri::Url,
    mode: &str,
    app_base: &str,
    api_base: &str,
) -> NewWindowDisposition {
    if url.as_str() == "about:blank" {
        NewWindowDisposition::Deny
    } else if is_desktop_browser_auth_url(url) {
        NewWindowDisposition::OpenExternal
    } else if navigation_disposition(url, mode, app_base, api_base) == NavigationDisposition::Allow
        && owned_published_app(url, api_base)
    {
        // Tested before the in-app branch, which used to claim these: an app
        // opened "in a new window" replaced the workspace in the only window
        // there was, and the user's way back was to quit.
        NewWindowDisposition::OpenAppWindow
    } else if navigation_disposition(url, mode, app_base, api_base) == NavigationDisposition::Allow
        && url.scheme() == "tauri"
    {
        NewWindowDisposition::NavigateInApp
    } else if navigation_disposition(url, mode, app_base, api_base) == NavigationDisposition::Allow
        && (same_origin(url, app_base) || same_origin(url, api_base))
    {
        // A page of our own asked for in a new window -- a widget's "open in
        // new tab", a workspace link with `target=_blank` -- gets a window of
        // its own, signed in like the workspace. It used to replace the
        // workspace in the main window, which has no back button: the user
        // was left on a bare page with quitting as the only way out.
        NewWindowDisposition::OpenAppWindow
    } else if navigation_disposition(url, mode, app_base, api_base) == NavigationDisposition::Allow
    {
        NewWindowDisposition::OpenExternal
    } else {
        NewWindowDisposition::Deny
    }
}

/// Where a download's bytes come from, for the purpose of trusting it. Every
/// download the workspace triggers is an `a[download]` click on an object URL
/// the page minted itself, which arrives as `blob:http://origin/uuid` — the
/// creating origin is the opaque path, and it is the only part worth judging.
pub(crate) fn download_source_url(url: &tauri::Url) -> Option<tauri::Url> {
    if url.scheme() == "blob" {
        return tauri::Url::parse(url.path()).ok();
    }
    Some(url.clone())
}

/// Whether to let a download proceed. Registering any policy at all is what
/// makes downloads work: with no download handler the webview cancels the
/// navigation outright, which is why Download buttons did nothing on macOS and
/// said nothing about it. The destination is left as the webview computed it —
/// the user's Downloads folder, uniquified against what is already there.
pub(crate) fn download_disposition(
    url: &tauri::Url,
    mode: &str,
    app_base: &str,
    api_base: &str,
) -> bool {
    let Some(source) = download_source_url(url) else {
        return false;
    };
    // Held to the same test as navigating there would be, which among other
    // things keeps `file:` and `data:` out.
    matches!(source.scheme(), "http" | "https")
        && navigation_disposition(&source, mode, app_base, api_base) == NavigationDisposition::Allow
}

/// Hand a URL to the user's browser.
///
/// The failure is logged rather than dropped. Every path that decides a link
/// belongs outside the app ends here, and a discarded error made a launch that
/// never happened look exactly like a link that was never clicked -- nothing
/// moves, nothing is said, and the only thing left to suspect is the link.
pub(crate) fn open_external(url: &str) {
    #[cfg(target_os = "windows")]
    {
        // Not `explorer.exe <url>`: Explorer parses its own command line and,
        // given a URL it does not take as one -- the hosted sign-in link, with
        // its query string -- opens its default folder instead, which on a
        // OneDrive-backed machine is OneDrive's Documents. ShellExecuteW is the
        // documented way to send a URL to the default browser. Off this thread:
        // it may wait on the shell, and every caller is a UI handler.
        let url = url.to_owned();
        std::thread::spawn(move || {
            if let Err(error) = shell_open(&url) {
                append_install_log(&format!("could not open {url} in the browser: {error}"));
            }
        });
    }
    #[cfg(not(target_os = "windows"))]
    {
        #[cfg(target_os = "macos")]
        let mut command = Command::new("/usr/bin/open");
        #[cfg(not(target_os = "macos"))]
        let mut command = Command::new("xdg-open");
        if let Err(error) = command.arg(url).spawn() {
            append_install_log(&format!("could not open {url} in the browser: {error}"));
        }
    }
}

#[cfg(target_os = "windows")]
fn shell_open(url: &str) -> Result<(), String> {
    use windows_sys::Win32::System::Com::{
        CoInitializeEx, CoUninitialize, COINIT_APARTMENTTHREADED, COINIT_DISABLE_OLE1DDE,
    };
    use windows_sys::Win32::UI::Shell::ShellExecuteW;
    use windows_sys::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL;

    let wide = |text: &str| text.encode_utf16().chain([0]).collect::<Vec<u16>>();
    let (verb, target) = (wide("open"), wide(url));
    // ShellExecute may hand the URL to a shell extension, which needs COM on
    // the calling thread, and this thread is new: initialize it as the
    // ShellExecute documentation says, and undo it only if it took.
    // SAFETY: called once on this thread, paired with CoUninitialize below.
    let com = unsafe {
        CoInitializeEx(
            std::ptr::null(),
            (COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE) as u32,
        )
    };
    // SAFETY: both strings are NUL-terminated UTF-16 that outlive the call, and
    // the remaining pointers are null, which ShellExecuteW accepts.
    let result = unsafe {
        ShellExecuteW(
            std::ptr::null_mut(),
            verb.as_ptr(),
            target.as_ptr(),
            std::ptr::null(),
            std::ptr::null(),
            SW_SHOWNORMAL,
        )
    };
    if com >= 0 {
        // SAFETY: balances the successful CoInitializeEx above, on this thread.
        unsafe { CoUninitialize() };
    }
    // Success is any value above 32; at or below it is an error code.
    if result as isize > 32 {
        Ok(())
    } else {
        Err(format!("ShellExecuteW returned {}", result as isize))
    }
}

pub(crate) fn handle_deep_link(app: &AppHandle, url: &tauri::Url) {
    if url.scheme() != "lemma" || url.host_str() != Some("auth") || url.path() != "/complete" {
        return;
    }
    if let Some(window) = app.get_window("main") {
        let _ = window.show();
        let _ = window.set_focus();
    }
    // Older builds used a second native auth webview. Hide it if it still
    // exists; the main window now owns the one-time session exchange.
    if let Some(window) = app.get_webview_window("auth") {
        let _ = window.hide();
    }
}
