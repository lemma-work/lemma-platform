# Design

- Keep the conversation visible; stage tabs retain mounted apps.
- Use shared tokens in `src/styles/tokens.css` and `accents.css` for both themes.
  Keep the page neutral; concentrate identity color in teammate cards and marks.
- Schibsted Grotesk for UI, Newsreader for documents, DM Mono for code and
  metadata. Font weight stays at or below 500 except documented allowances:
  the badge wordmark, and bold inside a page's prose.
- Pair fills with their ink tokens: `--field-ink`, `--on-accent`, `--on-ok`,
  `--on-bad`. Measure contrast in both themes; never assume white text works.
- The Lemma mark is the three rising bars of `app/icon.svg`, in
  `--brand-bars`, everywhere the logo appears. Use Phosphor icons and local brand SVGs. Keep human and teammate identities
  distinct. Never invent user information or connected state.
- Show explicit loading, empty, error and retry states. Keep sample work labeled.
- Respect reduced motion. Provide accessible names, visible keyboard focus,
  dialog focus containment/return, Escape handling and 44px touch targets.
- On mobile, use an overlay sidebar and prevent page-wide horizontal overflow.
- Persist display preferences, not private conversations or credentials.

For visual changes, inspect 1440, 1024, 768 and 375px widths, light/dark themes,
and reduced motion. Run the checks listed in [README.md](README.md); authenticated
flows also need a live session. Design checks: `npm run check:design`.

The landing page is for a founder or a small team deciding whether to try
it. Its art direction is Anthropic's calm (warm ground, a serif for big type,
a lot of air), Linear's precision (real screens at one scale, the live
workspace on a dark band) and PostHog's wit (the cast, used sparingly). It
runs: the claim over a looping film, where it answers, Kit's live space, how it
works, the apps it builds, who sees what, how it learns, trust, open source,
and one way in.

- The headline is "Hire an AI teammate. Give it a space." The line under it
  says what the space is — the docs, lists and apps for its job, where your
  people work with it — so "space" never stands alone.
- The hero film shows adults at work, never children, and fills only the
  right of the hero so the words sit on clean ground. It plays forward and back
  so it never seams; with reduced motion it stays on its poster.
- The live workspace is the real sample at `/demo/landing`, put on a screen by
  the Try buttons under it. It takes the wheel only after a click: until then a
  clear layer lets the page scroll, with "Click to look around". Once clicked
  the frame is ringed; leaving it, clicking outside, or scrolling it mostly out
  of view hands scrolling back to the page. Nothing follows the scroll.
- Every other picture is a real screen from the sample workspace, captured at
  2x by `scripts/capture-landing-shots.mjs` into `public/landing/`. When the
  product changes, run the script; never edit or draw the images.
- The cast appears in four places on the landing: Kit on the live workspace,
  the three steps, the open-source picture and the closing line-up. A product
  page shows only its own teammate's face: on its screen and at its close.
- Claims stay inside what the code does ("approvals where a person should
  decide", not "approvals on everything").

Each part of a teammate's space has a page of its own under `/product/<part>`:
pages, tables, workflows, apps, memory and channels (groups joins when it
ships). The words are in `src/marketing/product-pages.ts`.

- Each page shows a different sample teammate's job (Scout's research,
  Remy's pipeline, June's imports), so no one name carries the site. The copy
  says "your teammate" or "it"; names appear only on the screens.
- Screens and the short loops come from `scripts/capture-product-shots.mjs`
  against the same sample, whose tables, pages and workflows are in
  `src/marketing/sample-spaces.ts` and `preview-fixtures.ts`.
- A part with no screen worth showing yet says its piece in words.
- A little life, and no more: things rise in once as they arrive, margin
  notes draw their arrow, loops play only while on screen, and the page's
  teammate sits on its closing band. Nothing follows the scroll, and reduced
  motion gets none of it (`lively.tsx`).

The plugin listing (`/templates`) and each plugin's page (`/templates/<slug>`)
are drawn from one generated file, `src/site/plugins/generated/catalog.json`,
written with the pictures in `public/plugins/` by the plugins repository's
`_build/site_catalog.py`. Run it again rather than editing either.

- The built plugins come first and big, each with a real picture of its app
  on made-up sample data, in the site's light or dark. Never a drawn screen.
- A plugin's hero puts its first picture beside the words; "Try it" swaps it
  for the app itself, the plugin's demo on made-up rows, loaded only when
  asked for and told the site's theme (`lemma-app-theme`) on load, when it
  says it is listening, and on every change. Its own bar moves between apps,
  which `next.config.ts` serves folder by folder.
- How they stack is worked out from what each plugin carries and the shared
  tables it reads (`src/site/plugins/stack.ts`), not drawn by hand.
- The plugins not built yet are one line each, in build order by line, and
  their pages say only what is known: the line, the place in the order, what
  they will build on.
- Until a plugin is published its button says "Coming soon"; there is no Add
  that goes nowhere. Each plugin wears one clay face, small, as its mark.
- The listing and the older plugin page set their words in Albert Sans, the
  app frame's face, at every size.
- Every plugin page and the listing sit in the website's own frame (the
  routes live in `app/(marketing)/templates/`; `MarketingFrame` in
  `site/plugins/page/frame.tsx`): the pinned nav, the footer, the warm
  ground. Their tokens get a dark rendition there (`theme.module.css`)
  because a plugin's pictures come in light and dark; in light the page is
  the home page's to the pixel.
- A plugin whose `listing.json` has `moments` gets a landing page
  (`page/landing.tsx`), drawn with the product pages' own pieces, not a
  second system: the centred hero ("Plugins · Mail", the serif promise, how
  it keeps it, the violet "Try it live" and a quiet "Coming soon") over the
  plugin's window playing its main job, which "Try it live" swaps for the
  demo; how it works as the home page's three numbered steps, each ending on
  its close-up; then each moment as a product-page claim beside its proof:
  an eyebrow, a serif headline and a short body on one side, and on the
  other a violet or sand panel holding the capture in the plugin's window,
  its face in the title bar, with a note in the margin on the one detail the
  claim is about. Then what builds on it and what stays private in the trust
  columns, questions as the product pages' points, and the violet close. No
  tables, notes or other plumbing. The rest keep the older page until
  theirs are written; its words stay in Albert Sans.
- Its pictures are captures of the plugin's own demo, made by the plugins'
  `_kit/bin/moments.mjs` from `.lemma/moments.json`: close-ups at 2x and
  4 to 10 second loops (mp4 and webm, muted, with a poster), in light and dark,
  and again in the app's phone layout wherever the wide crop would be too
  small to read on a phone. Never a whole screen shrunk, never drawn: a
  close-up keeps the size it was taken at. A crop that cuts through
  something on purpose runs off the panel's foot. Loops play only while on
  screen, and with reduced motion they stay on the poster.

Appearance includes Chat text size: Small (14px), Default (15px), and Large
(17px), with a live preview and a browser-local preference restored before paint.
Only message prose, its headings, and the composer follow this setting; navigation
and document tabs retain their type scale. On touch devices, the composer keeps a
16px minimum to avoid focus zoom.

Reply bubbles can use the full conversation column independently of chat text
size, so smaller text fits more on each line. Short messages still size naturally
to their content.

On mobile, conversation edges use a 10px gutter and replies place attribution
above the full-width body. Bubble padding is 12px horizontally; the composer
uses the same outer gutter without a second inset, retaining 44px controls and
the device's bottom safe area.

Conversation titles live in the history sidebar, with an inline Rename action.
Enter or blur saves, Escape cancels, and a failed save restores the prior title.
The transcript has no separate title row.

Every teammate has an Apps tab, including before the first app is built. Existing
apps stay reachable above an idea catalog. Personal, Marketing, Product, Sales and
Engineering each show four distinct illustrated app ideas, in a responsive card
grid. Example previews are labeled. Build actions use the current teammate name
and prepare an editable composer draft without sending it.

Messages expose Copy on hover or keyboard focus (always on touch screens). Code
blocks, quotes and tables have separate copy controls with success or failure feedback.
Email links use the configured mail handler in the current browsing context.

## Alive, and honest

The way in (`src/arrival/`) is where these were worked out; every surface
follows them. It is one living scene: a Lemma being put together while its
person answers, so each answer shows where it went.

How it looks and moves:

- A Lemma is its character on its own tint: a rounded tile, never inside a
  ring or halo. Where a page is about one Lemma it draws the live rig
  (`CharacterPuppet`, which breathes, blinks, follows the pointer and greets);
  everywhere else the still. One rig per page.
- What a person adds attaches to the Lemma where they can see it: apps as
  round spots around its face, the places it can be reached as badges at its
  foot, its people beside it. A change made on one side of the screen shows
  on the other.
- Motion means something happened. A ticked app flies to its spot; progress
  fills a ring around the thing in progress, not a bar somewhere else; a real
  moment (made, first message heard, ready) gets one burst of the logo's
  bars and a wave. Nothing moves for decoration, and with reduced motion
  everything is still and nothing breaks.
- App icons sit in circles, so the ring that says how far along wraps them.
  A pill holds one short phrase on one line.
- One centred column for the task, its buttons right under it, never pinned
  to the bottom of the window. One solid button moves on; a pick is a blue
  tint with a tick; words are ink; structure is lines.
- The Lemma speaks for itself, in the first person, by name: "I'll add the
  apps that fit", "Write to me from anywhere".

How it thinks:

- Nobody waits on the machine. Long work runs on the server, says what it is
  doing in plain words ("Putting its app together"), and lets the person
  carry on; the Lemma tells them in their chat when it is done.
- Show what is possible even where it is not available here, and say why in
  the row, plainly, with who can fix it. Never hide a capability, and never
  offer a button that can only fail.
- Every question ends in a change the person can see. Ask once and remember
  (a name, a time zone).
- Land on the payoff: the first app open, the first thing worth asking, the
  first message answered where it was sent.
- Say only what is true. Examples are labelled; a step that has not happened
  is not shown as done.

## States

Loading, failing, missing and signed out are said the same way everywhere,
in the frame's own look (`outcomes/calm.tsx`, `ui/skeleton.tsx`, the kit's
`.kcalm`, `.kproblem` and `.ksk`). The approved mock is "Lemma People and
Dialogs" v8, its States scene.

- Loading: nothing for the first 300ms, so a quick read never flashes; then
  the shape of what is coming (`SkeletonRows`, `SkeletonCards`) under the
  page's real header; words only after 2.5s: "Still reading Sales's files.
  It's slower than usual." Never a spinner alone on a page, never "Loading…".
- A read that failed: the page's header stays, and under it a warm `Calm`:
  "Couldn't read Sales's files", what is still true ("Nothing in them
  changed"), the status code where there is one, and Try again. Never an
  empty state over a failed read: "No apps yet" or "Nothing needs you" over
  an error sends somebody away from what is there.
- One wording: "Couldn't read …" and "Try again". Not "Could not", "Unable
  to", "did not load", "can't be read", and not "Retry". Said plainly, not by
  the Lemma: a read failing is the connection's doing, not the Lemma's.
- An action that failed says so where it happened -- in the row, under the
  field (`Problem`) -- with Try again, and nothing moves on as if it worked.
  No toasts.
- Missing, not allowed and broken are three answers. Not found says what is
  gone and where to go instead; not in it says whose it is and offers Ask to
  join; a server error is an error, with Try again. None is a dead end.
- The connection: offline says "You're offline"; a server that isn't
  answering says "Can't reach Lemma", counts down to its next try and offers
  Try now; coming back says the page is up to date, once it has been read
  again. Never "restarting" for something that isn't.
- Starting up is one screen: the frame's own shape, quietly loading, with one
  line ("Checking you're signed in…") only after about two seconds.
- Signed out while working: a small dialog over the page, which stays
  readable; Sign in again brings the reader back to the same address.
- An app opening in the frame: its mark and a thin bar, after 300ms; slow
  after a few seconds (with "Open in a new tab"); didn't open when nothing
  answered in 30 seconds, with Try again and "Ask <Lemma> to look"; going in
  shows its ring and the install's own steps.

## Teammates and their spaces

A teammate and its space are one pod seen from two sides: the teammate is who
you talk to, the space is what you share. The app has two altitudes.

- Zoomed out, `/t/teammates`: every teammate in the organization as a card —
  its face, its job (the pod's `description`), one line of news (what is
  waiting on you, or its latest conversation) and the people in its space.
  Those that need you come first; there are never more than two groups.
- About opens on an overview that fits one screen: the face, name and job,
  then ten tiles in two columns (Default model, Skills / Memory, Agents /
  Connections, Standing work / Channels, MCP / People, Teammates), named with
  plain nouns — "Agents", not "Hands work to". Each tile carries one live
  line of what is true there and a dot when it waits on a person. A tile
  opens its part as a page of its own, `/t/{pod}/about/{part}`, so Back
  steps out and a link can name it.
- A part's page uses the width it has. Nothing on it is a compact widget
  carried over from a long page: the default model is the full list of the
  organization's models, one row each, with a link to Settings → Models;
  skills wrap in a grid rather than travelling in a carousel; channels are
  the whole channel manager, not a strip of chips with a sheet behind it.
  Connections (`/t/{pod}/about/connections`, which the server's
  `/pods/{pod}/connections?connector=` links redirect to) is the pod's own
  connectors: each with its purpose, whose account it runs as ("Your
  account", or "Shared · support@ · by Alice"), my standing with Connect or
  Reconnect; editors add, point and remove them. Below, my accounts in the
  pod, which only I can share or withdraw. A pod that requires a per-member
  connector I have not connected says so in a line over the pod and its
  apps. The organization's installations, models and usage stay in
  Settings.
- Zoomed in, `/t/{pod}/…`: one teammate's space. Its face and job head the
  sidebar and open About (`/t/{pod}/about`), which holds everything about how
  it works — people, channels, skills, standing work, the agents it hands work
  to, its model. Settings keeps what is about the space: coding agents, the
  organization's models, usage.
- The rail of faces is there at both altitudes. Its mark zooms out; a face
  zooms into that teammate. Collapsed, the rail is all that is left.

Faces tell the three apart: a teammate is its character on its own tint in a
rounded square, a person is initials in a circle, an agent is its initial on
a plain tile. The space's own agent is the teammate — named as the teammate
everywhere, never "Lem", "main bot" or "assistant". Say "space" only where the
place is the point (who can open something, where it is kept), and never bare:
"Kit's space", "its space", or "here". A bare "space" now reads as ChatGPT
Space. Everywhere else the teammate's name does the work.

### Over time

Time shows up three ways, and each gets its own words: tenure ("Hired 12
March by Priya", on About, from the pod's `created_at` and `user_id`),
reliability (run history on standing work, never called learning), and
learning (what it wrote down).

- About has Memory beside Skills. Skills are what people write; memory is
  what the teammate writes
  under `/memory`, `/memory/agents/pod-default` and, privately,
  `/me/agents/pod-default`. One line a note, indexes (`AGENTS.md`) left out,
  a filled dot for a note changed this week. Shared and Personal are two
  tabs, the words and the split the Files view already uses.
- Under a reply, "Kit noted this · Pricing" appears when the turn wrote a
  memory note and the write came back successful. It is drawn from the tool
  call, not from the model saying so; the model still writes silently.
- Any message can be sent back as "Remember this": an ordinary message, so
  what follows is visible the usual way.
- Nothing here claims more than the files show. No counts of lessons, no
  "gets better" figures, no attribution ("from Priya") and no undo until
  memory has a revision history that records who changed what.

"Needs you" is one queue in two parts: workflow forms, and conversations
paused on a question, an approval or an Agent Host permission request
(scheduled runs and sub-agents included). The rail badge, the Teammates page,
Home and the Waiting on you inbox all read both; a conversation row in the
history says "Needs you" in place of its time. Nothing is pushed or repeated —
a pause never expires, so the queue is where it waits. An ask left for more than a
week goes quiet: it stops counting on the rail and the Teammates page, and
Home folds it behind "N older". Any ask can be dismissed from Home, which
archives the conversation — the same put-away the chat list offers, so it
leaves every device and stays readable under Archived.

Memory folders are found by walking down from ones that exist (`/`, then
`/memory`, then `agents`…; `/me` for private notes). Listing a folder nobody
created is a 400, not an empty list, so paths are never asked for blind.

## Channels

A space's channels are a place in it: `/t/{pod}/channels`, and one channel at
`/t/{pod}/channel/{id}`, behind the flag Groups had (`groups`). A channel is one
shared timeline, fed by outside places — a WhatsApp or Telegram group, a Slack
channel, an email thread, a web chat — or by none. `/groups` and `/group/{id}`
still open the list. Styles in `src/styles/channels.css`; words and readers in
`src/channels/model.ts`, `sources.ts` and `mentions.ts`.

- The list is cut three ways: your own channel with the space (another
  member's is never listed), the groups, and — for an editor — each contact's.
  A row says where it is fed from, its last line, and what is new for you:
  a count, an @ for a mention, a dot for a question only you can answer. A
  contact asking for a person says "Needs a person". The sidebar's badge is
  the inbox's: questions first, then mentions, then channels with news.
- New channel makes one in Lemma with people of the space. Add to a group
  offers only what the space can do. A platform its own bot is not connected
  to is offered as connecting it. WhatsApp's number makes the group and you
  share the link, Telegram adds the bot through a one-use link, Slack is
  `/invite` — and each sheet waits, visibly, for the group's channel to arrive.
- A channel's page reads oldest to newest and keeps your place while you read
  back. A line says who said it — an agent's says whom it acted for, "Lem,
  for Priya" — where, and when. A note to members is set apart; an answer
  made with another member's access says whom it answered and that only they
  can read it; a deleted line keeps its place, empty. A question waiting on
  you is answered on the line, as the bell answers it; anyone else's says
  whom it waits on.
- An agent answers when @mentioned; in your own channel the space answers
  every line. Where something outside hears the channel, a line can be a
  note to members only; where several places do, it can go to one of them.
- About this channel: what it is, how you hear of it, who is in it, and its
  places. A group's places carry their settings — who answers people outside
  the space, from what is Public, and the invite link. Only the member who
  answers for its outsiders, or an admin of the space, switches it or takes
  it over; anybody else is told who can. A contact's channel offers who it
  is assigned to, its status, when it is handed back to the agent, and an
  "Agent answers" switch.
- The sample answers from `SAMPLE_CHANNELS`, one of each thing a page draws.

## Contacts

The people a space's bots answer who are not in it are a place in it:
`/t/{pod}/contacts`, behind the `contacts` flag. Styles in
`src/styles/contacts.css`; words in `src/data/contacts.ts`.

- Three parts, each a thing a member does: **People** (who has written; one
  opens in a sheet with how they are known, a name, a box to write back, and
  Export / Forget), **On your website** (the space's chat, with its link and
  code to paste), **What contacts can use** (switches for contact-owned
  tables and for functions opened to contacts).
- Forms are not here. A form is a table opened to people outside: **Collect
  responses** in a table's header (`src/library/collect-responses.tsx`, words
  in `src/data/public-rows.ts`) picks who can answer and which columns, then
  gives the hosted link, the script tag, plain HTML, and "ask for a custom
  design". It reuses the space's first web chat as the door, making one named
  "Website" if there is none.
- A host id is never shown — "Signed in on your site". Every handle says who
  vouched for it in plain words.
- A signing secret is shown once, in its own sheet, with the code to paste
  after it; New signing secret shows the new one the same way.
- A follow-up that cannot go says why (unsubscribed, WhatsApp's day has
  passed, never wrote) — never a generic failure when the API gave a reason.
- A bot's setting is one select in its settings, "Private messages from
  people outside {space}", disabled with a reason on a bot that is not the
  space's own. The organization's cap sits in its Usage.

## Empty places

An empty list is most people's first sight of every place in a new space, so
it teaches the model or it does not. `src/space/empty-copy.ts` holds the words
for every place, as one set; `SpaceEmpty` draws them.

- Drawn instead of the list, never under its headings. A search or a filter
  that finds nothing is a different answer and keeps its one line: "Nothing
  matches."
- A picture of what the place will hold (`empty-art.tsx`): the page's greys
  and the one colour its kind wears in the list. Never a face — a teammate's
  face appears once per altitude.
- A short title, then one sentence on what belongs here and who makes it —
  usually the teammate, by name. Never "the bot", never a bare "space".
- At least one way in that needs no typing: a button (New page, Upload files,
  New row, New chat), a whole-sentence ask that can be sent as it stands, or
  the catalog under the place (page templates, app ideas). An ask that ends
  mid-sentence is for somebody who already knows what they want.
- Asks go in the floating chat's box and are never sent from here: the person
  finishes them, or sends them. The run that follows refreshes the space's
  lists as it ends, so what it made appears where the empty state was.
- Files take files: the empty state and the list accept a drop, and New has
  Upload files and New folder. A folder dropped from the desktop is read, not
  refused: its folders are made and what is inside them is uploaded.

## The tour

What Lemma is, in one card, then where everything is — six stops, each
lighting the real control rather than a drawing of it (`src/tour/`).

- One sentence per stop. The words echo the landing page's beats; the
  category word appears only on the welcome and the rail, the teammate's name
  everywhere else.
- Offered once, on Home, in an account's first week, after any dialog already
  up. Asked for any time from the rail's help button or `?tour=1`, which go
  Home first. Never in the sample source unless asked, never in the landing
  preview.
- While it is up nothing underneath can be pressed and the app's shortcuts
  are held; Escape ends it, the arrow keys move through it, focus stays in
  the card and goes back where it was.
- A stop in the sidebar opens the drawer on a phone and unfolds a collapsed
  sidebar; below 640px the card is a sheet on the edge away from what is lit.
- When it ends, a line beside the help button says the tour and the guides
  live there.

## Place guides

How one place works — the gestures nothing on screen advertises — for
somebody standing in it (`src/tour/guides.ts`, drawn by `PlaceGuide`).

- Three layers, from most to least pushy, and nothing else: the place says
  it where it is used (a placeholder, a hint, a note under a section); a
  guide card when asked; a guide learned by trying. Never a popup on a first
  visit, never a tour per place — somebody who opened a page came to write.
- Asked for from the help menu, whose first item is the guide to the place
  on screen, or from the place's empty state. The card sits beside the help
  button, or along the bottom on a phone; nothing dims or steps, and Escape
  or a click elsewhere closes it.
- A line is a gesture, set like a key, and one sentence of what it does; four
  or five lines, the teammate by name.
- Trying is real: "Open the guide page" opens the page that explains pages
  by being one, made from its template the first time; other guides put a
  whole-sentence ask in the chat box, unsent.
- A place that already explains each of its parts gets no card: About has a
  line on every tile and a note atop every part.

## Desktop

The workspace also runs inside the Lemma desktop app, which loads it from a
local or hosted origin. Everything the app adds lives in `src/desktop/`, and all
of it renders nothing in a browser.

- **One door to the shell.** Call it only through `invoke` in
  `src/desktop/bridge.ts`, which accepts the commands in `WORKSPACE_COMMANDS`
  and nothing else. Each one must be granted in
  `desktop/capabilities/workspace.json` and registered in `desktop/src/app.rs`;
  `tests/desktop-ipc.test.ts` reads both. Never read `__TAURI__` elsewhere.
- **Gate by what you need.** `isDesktop()` for "in the app at all" (hosted or
  local); `desktopBridgeAvailable()` for commands that act on this installation
  (local deployment and the shell). Read either through its hook
  (`useIsDesktop`, `useDesktopBridge`) during render, so the server's "browser"
  answer is reconciled rather than kept.
- **Clipboard.** The local workspace is `http://*.localhost`, not a secure
  context, so `navigator.clipboard` is absent there. Always copy with
  `copyText` from `src/desktop/clipboard.ts`, and keep the call site's
  success and failure feedback.
- **External links.** Open with `openExternal`; for a URL that arrives after
  an await, `openExternalWhenReady`. The shell decides where it lands: a pod
  app gets its own window, anything else the system browser. Never treat a
  `null` from `window.open` as "blocked".
- **Report, don't prompt.** This computer connects itself; the Models page
  shows one ranked state with Try again only after a real failure. Background
  work (the sandbox download) gets one quiet corner notice, never a modal.
- **Name the machine.** "This Mac", "This PC", or "This computer" from
  `this-computer.ts`; never "this Mac" on every platform.
- **Pod apps on macOS** open in their own window where a frame would load
  signed out (`crossSiteFramesCarryCookies`), with a panel in the frame's place.
- **Settings from the shell.** The menu and tray raise
  `lemma:open-settings` with `{ section }`; the shell opens Settings there.
  An optional `focus` names the part to open at (Advanced's Google form).
- **This Mac settings.** A third group in Settings, after You and the
  organization, named with the machine's noun: Overview, Server setup,
  Coding agents, Sharing, Updates. Only in the app's own window, on a local
  install, on this installation's loopback origin (`thisMacAvailability` in
  `this-mac.ts`); a browser or a shared-address visitor sees no hint of it. Each
  setting is one row — its name, one line of what it does, its control — in
  `.thismac-row`; choices reuse `.theme__modes`, lists `.mgroup`/`.mrow`,
  fields `.field`/`.check`. No environment-variable names in copy.
- **Server setup is by capability.** One card per thing the server can do,
  with its status (Ready, Needs setup, Optional), one line of what it
  unlocks, a Test, and where to get its keys. Only the AI model is required;
  the way in asks for it (its AI step), the rest is asked where it is used,
  and Settings shows a dot beside Server setup while the model is missing.
- **Configure at the point of need.** A connector or channel missing this
  computer's OAuth app or bot shows "Set up on this Mac"
  (`SetUpOnThisMac`), only while that form is empty; a run that failed for
  want of a model offers `SetUpAiModelLink`. Models suggests local
  model servers it found answering, rather than asking for a URL.
- **Consent belongs to the shell.** Public sharing, repair and update install
  are confirmed natively by the shell; the page never draws its own "are you
  sure" for them.
- Desktop styles live in `src/styles/desktop.css`, built from the Models
  page's own pieces, under the same token and weight rules as everything else.
