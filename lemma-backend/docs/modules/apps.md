# Apps module

## Purpose

`app/modules/apps` hosts pod-specific operator applications. It owns app
metadata, versioned source/dist releases, bundle validation and storage,
authenticated pod asset access, public slug routing, browser SDK delivery,
runtime configuration injection into HTML entrypoints, and the reserved assets
that let a published app be installed to a home screen.

## Runtime contributions

| Contribution | Behavior |
| --- | --- |
| Pod API router | App CRUD, widget-to-app creation, bundle upload, assets, source/dist archive download |
| Public app router | Resolve an app by host/slug and serve its built assets |
| Public SDK router | Serve `lemma-client.js`, legacy alias, and `lemma-ui.js` |
| Middleware | `AppHostRoutingMiddleware` maps app subdomains/hosts to public app routes |

There are no event consumers or worker tasks in this module. Builds performed
during pod-bundle import use the sandbox runtime from the bundle module.

## Data and storage

| Table/storage | Meaning |
| --- | --- |
| `apps` | Pod/name, public slug, metadata, readiness/current release |
| `app_releases` | Immutable source/dist object keys, hashes, sizes, and release state |
| Object storage/local store | Source and distribution zip archives plus extracted assets |

## API groups

| Routes | What they do |
| --- | --- |
| `/pods/{pod_id}/apps` | Create/list/read/update/delete app records |
| `/.../apps/from-widget` | Promote a conversation widget into an app definition |
| `/.../apps/{name}/bundle` | Upload source and/or built distribution archives and finalize a release |
| `/.../assets...` | Serve an authenticated pod app asset |
| `/.../source/archive`, `/.../dist/archive` | Download stored release archives |
| `/public/apps...` | Host-based public app entrypoint/assets |
| `/apps/access/tickets` | One-minute ticket for the app host named by `Origin` (not in OpenAPI) |
| `/_lemma/app-access/redeem` | Trade a ticket for the app host's access cookie (not in OpenAPI) |
| `/.lemma/...` | Manifest, icons, service worker, offline page and cover (on the app host) |
| `/public/sdk/*` | Browser SDK and web-component bundles |

## Release and serve flow

```mermaid
flowchart LR
    U["Bundle upload"] --> V["Validate and hash archives"]
    V --> S["Stage source/dist bytes"]
    S --> DB["Commit app release"]
    DB --> C["Promote staged storage"]
    C --> R["READY current release"]
    R --> H["Host/slug routing"]
    H --> I{"Entrypoint HTML?"}
    I -- yes --> J["Inject window.__LEMMA_CONFIG__"]
    I -- no --> A["Serve immutable asset"]
```

Storage uses a stage/commit/promote pattern with cleanup compensation. HTML
lint is advisory and reports obsolete SDK usage; it does not reject app code.
Entrypoints are no-cache and receive pod/API/auth context at serve time, while
hashed static assets use immutable caching and ETags.
An entrypoint served on the app's own origin is also told the pod's web widgets
it may embed, as `webWidgets` (`name`, `publicKey`, `scriptUrl`): those switched
on and allowing that origin, and none while `PUBLIC_WEB_ENABLED` is off. The
agent surfaces module decides which (`contracts/web_widgets.py`), read on the
resolving session through `AppRepository.page_web_widgets`, and the list is in
the ETag, so a widget switched on or off reaches cached pages. A widget's public
key is publishable, so this holds for every visibility; a pod with no such
widget adds nothing to the config, and its apps' ETags do not move.
An app that is not public is served on its hosted HTTPS address only to a
holder of that host's `__Host-lemmaAppAccess` cookie; anyone else, and any
absent slug, gets the same sign-in page. The page trades the API session for a
signed one-minute ticket bound to the requesting origin, then redeems it on the
app host for a signed 12-hour cookie (`services/app_access.py`; no server-side
records). Each read rechecks the session, the account and `app.read` --
`app.update` too on a release preview -- at most every
`app_access_cache_ttl_seconds`, through Redis. Private responses, here and on the
authenticated asset route, are `private, no-cache` with ETags, so a 304 follows
only an allowed check. The cookie never authenticates an API operation.

An agent's browser (`lemma apps open`) carries a delegated token, and gets a
ticket too, narrower than its person's: only for an app in the pod the
delegation names, only if the agent's own grants reach it (the pod's assistant
acts with its person's), and only for agents, not functions. The ticket and
cookie carry the delegation, so every recheck is the agent's -- its pod, its
grants, its delegated session -- and the cookie lasts 15 minutes, not 12
hours, because nothing revokes a delegated session when its run ends. An
agent's refusal is one answer, app or no app (`APP_ACCESS_AGENT_REFUSED`), and
the sign-in page says the rule rather than "not shared with you".
`AppsSettings` owns source/dist/combined upload ceilings and archive-entry,
expanded-size, and compression-ratio protections.

## Home-screen install

An app is served on an origin of its own, which is what lets it carry a web app
manifest and be installed like any other application. `app.core.app_install`
owns the reserved `/.lemma/` paths and the offer script injected into public
entrypoints; `services/app_install_assets` answers those paths, and
`services/app_icon` draws the icon from the app's name and slug, since apps
carry no uploaded one.

The reserved assets are resolved ahead of the release lookup because none of
them describe a build, so a rebuild leaves an installed icon alone. They are
served through the ordinary public asset route, so the PUBLIC visibility gate
covers them: an unpublished app does not describe itself in a manifest. The
service worker exists only to satisfy the browser's installability check and
caches nothing but the offline page — caching app assets would pin a stale
release onto whoever installed it. It answers navigations from their preload,
not by re-fetching `event.request`: a re-fetched navigation arrives with
`Sec-Fetch-Dest: empty`, and a private app's host decides between its sign-in
page and a bare 401 by whether the request loads a page. The host also accepts
`Sec-Fetch-Mode: navigate` for that, so workers installed before the preload
still reach the sign-in page.

The offer never interrupts a first visit. The workspace marks its
"open in a tab" links with `#install` so the app's builder is asked at the
moment they asked for a tab; everyone else is asked on a second visit. Inside
the workspace's app frame the pill still appears, but installing is a top-level
operation, so it asks the workspace to open the app itself
(`lemma-app-install-request`).

## Cover

Every public entrypoint's Open Graph and Twitter image is the app's own
`/.lemma/cover.png`, 1200×630: what a shared link unfurls with, and what the
workspace's app cards show. Unlike the install assets it is not claimed
outright. A build that ships `.lemma/cover.png` is served that file, and only
when it does not does `services/app_cover` draw one from the app's name,
description and slug — the icon's letter and colour at cover size. Either way
the address is fixed while the picture changes with each release and rename, so
the cover takes the entrypoint's revalidating cache policy, with an ETag over
the release and what the drawing shows.

The host never photographs a running app. A cover leaves Lemma for good, and
any one person's view would show others rows they may not open, so an app's own
cover is rendered by the agent that builds it, from invented sample rows,
through `lemma-skills/lemma-app-design/scripts/cover_serve.py`, which gives the
page a localhost API and no credentials (`references/cover.md` in that skill).

## Authorization and security

Pod management/download routes use the normal pod context. Public apps are
intended to execute app-auth logic through the injected SDK; app origins are
separated by host routing. Path normalization and archive extraction prevent
asset traversal. Apps remain arbitrary user-authored HTML/JS, so isolation by
origin and response headers is part of the security boundary.

An app's page acts as its viewer, with the viewer's whole access, but only in
its own pod (`app/core/app_pin.py`, audit H20). A cookie request whose `Origin`
-- or, through the `/_lemma` door, whose `Host` -- is an app host may call any
`/pods/{its pod}/...` route and the few outside it in
`actor_policy.APP_ROUTES`: `/users/me` (phone number and date of birth left
out), the connector catalogue, connector setup in its own pod's organization,
the chat model catalogue, and its access ticket. Anything else, a pod route for
another pod included, is a 403 `APP_ROUTE_NOT_ALLOWED` naming the route. An app
host that names no app is `APP_HOST_UNKNOWN`. A cookie request with
`Origin: null` is refused on every state-changing method
(`ORIGIN_NULL_NOT_ALLOWED`). A pod named in a body rather than the path -- the
deprecated org-level execute's `pod_id` -- is pinned the same way: an app's page
runs in its own pod whether or not it names one. Inside the pod a page may do
what its viewer may, whoever published it, except manage the pod's members,
roles and grants or delete the pod (`authorization/app_limits`): those are a
person's own, refused with `APP_PERSON_ONLY`. An app creates connector
installations and never edits one, which every member's credentials go
through. The routes that are the viewer's own consent (sharing their account
into the pod or sandboxes, answering an agent's approval or question,
approving a join request) refuse an app the same way. The person's own browser
socket, `/machines/{ref}/browser/view`, refuses any app host's origin. A
person's own bearer token is never read as an app. The token of a process a
page started on a machine is: it names the app (`delegation.AppOrigin`),
`app_pin.acts_for_an_app` recognises it, and it is held to the same limits.
The authenticated asset route serves an app's files with
`Content-Security-Policy: sandbox`, so they never run on the API's own origin.

## Tests and operations

Tests cover lifecycle, host routing, public serving, storage compensation,
archive handling, HTML/SDK injection, CORS, and release deduplication.
