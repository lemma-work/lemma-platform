# Authorization model

How a pod decides what a workload (an agent or a function — a workflow's nodes run
agents and functions under their own grants) may do. Read this
when a call hits a 403 or you're wiring grants. The one-line version: **named
workloads start with zero access and act on the intersection of what they're granted
and what the person who invoked them could do; deletes and other destructive actions
additionally need an explicit grant or a live user approval.**

## §1 Two ledgers

Authorization reads two ledgers, and a delegated call has to satisfy **both**:

1. **Human roles** — pod members are `VIEWER` < `USER` < `EDITOR` < `ADMIN`. Roles gate
   member-facing actions in the app/CLI, **and they are the ceiling on anything a
   workload does for that member** (§2).
2. **Workload grants** — a named agent or function starts with **zero** access
   and holds a list of explicit resource grants. Grants are **name-based** (a table
   name, a folder path, a pod connector slug, another agent/function name), so they export
   and re-import into any pod.

A grant is a `{resource_type, resource_name, permission_ids}` object living in the
workload's `permissions.grants`:

```json
{
  "name": "triage",
  "permissions": { "grants": [
    { "resource_type": "datastore_table", "resource_name": "tickets",
      "permission_ids": ["datastore.table.read", "datastore.record.read", "datastore.record.write"] },
    { "resource_type": "folder", "resource_name": "/knowledge",
      "permission_ids": ["folder.read"] },
    { "resource_type": "connector", "resource_name": "gmail",
      "permission_ids": ["connector.use"] }
  ]}
}
```

### Telling people something from a function or agent

`channel.write` (writing to anybody, starting groups) is never grantable to a
workload. Three narrower grants are:

| Grant | What it lets the workload do | Call |
|---|---|---|
| `{"resource_type": "pod", "resource_name": "/", "permission_ids": ["channel.notify_self"]}` | Write a line in the **own channel of the person it runs as**, and nobody else's. | `pod.channels.notify_me(text)` (`POST /pods/{pod}/members/me/notices`) |
| `{"resource_type": "pod", "resource_name": "/", "permission_ids": ["channel.notify_member"]}` | Write a line in **any one member's own channel**, one notice at a time; read it back to see where it was pushed. A workload also has its own budget of 10 notices a minute, whoever it runs for. | `pod.channels.notify(to, text)` / `pod.channels.notice(to, message_id)` (`POST /pods/{pod}/members/{member}/notices`) |
| `{"resource_type": "channel", "resource_name": "<group channel id>", "permission_ids": ["channel.post"]}` | Post in **that one group channel**. A person's own channel or a contact's cannot be granted. | `pod.channels.post(channel_id, text)` (`POST /pods/{pod}/channels/{id}/messages`) |

All three follow the intersection rule: the person it runs as must be able to do
the same (members hold them through `channel.write`; a viewer holds none) and,
for `channel.post`, see the channel. The line is said by the agent — a named
agent by itself, a function by the pod's agent — on that person's behalf, never
as them. They share one budget of 20 lines a minute per person per pod (429 with
`Retry-After` past it). A **person-less run** (a function serving a contact or
an anonymous form) has nobody to tell or speak for and may do neither. A
channel grant is named by the channel's id, so a bundle carrying one only
applies in the pod that channel lives in.

## §2 Delegated identity + the intersection rule

When a function or agent runs, it acts **as the user who invoked it** — not a service
account. Row-level security and the personal `/me` area always resolve to *that* user;
a workload never sees more rows than the invoker would.

**The intersection rule.** A named workload may perform an action only when **both**
halves hold:

1. the **workload** holds an explicit grant for it (or the invoker approved that action
   for the session, §3), **and**
2. the **invoking person** could perform the same action on the same resource
   themselves — the ordinary role/ownership/visibility evaluation, run for them.

A grant is therefore a **ceiling on the workload, never a promotion for the person
driving it**. A `POD_VIEWER` who chats with an agent granted `datastore.record.write`
still cannot write through it; the refusal is `DELEGATION_EXCEEDS_INVOKER`, and the fix
is the *person's* role, not more grants. It is also what makes a delegation expire with
its person: someone removed from the pod holds nothing, so the intersection is empty on
their very next request. (Ground truth:
`lemma-backend/app/core/authorization/workload_authority.py`.)

**Headless runs** — a run with no invoking person — are authorized on the workload's
grants alone, because there is no second set to intersect with. In practice almost
nothing is person-less: a `TIME`, `WEBHOOK`, or `DATASTORE` fire runs as a real person
(the schedule's owner, or for a change to an RLS row that row's owner — see
`schedules-and-triggers.md`), so **the ceiling applies to automation too**. Design for
it: a schedule owned by a viewer is a schedule that cannot write.

Two consequences worth designing around:

- **Grants are still mandatory.** Being an admin does not lend a workload access — the
  workload's own grant half is unchanged, and a missing grant is still
  `MISSING_WORKLOAD_RESOURCE_GRANT`.
- **The person's seat is now part of the test.** Test an agent as a normal member and
  as the member who will actually invoke it in production, not only as yourself.

The **default pod agent** (the pod's built-in assistant) reaches the same place by a
different route: it holds no grants of its own and *mirrors* the invoking user's pod
permissions, so it is already bounded by them. It is still subject to the destructive
gate (§3).

## §3 Destructive actions & approvals

No workload — the default pod agent included — performs a **destructive** action by
default. Destructive = `pod.delete`, `pod.role.manage`, `pod.member.manage`,
`datastore.table.delete`, `datastore.record.delete`, `folder.delete`,
`function.delete`, `agent.delete`, `workflow.delete`, `app.delete`,
`schedule.delete`, and `pod.connector.manage` (removing a pod connector stops
everything that runs through it; pointing a SHARED one at an account decides
whose credential the pod's calls go out under).
Deleting rows is `datastore.record.delete`, its own permission: a grant of
`datastore.record.write` writes rows but never deletes them. (File deletes via
`folder.write` are **not** destructive.)

Two ways to unlock a destructive action:

- **Explicit grant** — put the destructive permission in the workload's
  `permissions.grants`. This is **standing authority**: it needs nobody watching, so
  it's the path for schedules, webhooks, and workflow runs that nobody is sitting in
  front of. Import and `doctor` flag these as advisories (a workload that can delete
  without a prompt). It still does not lift the §2 ceiling — the person the run belongs
  to must be able to do it too.
- **Session approval** — when a workload hits the gate mid-conversation it can call
  `request_approval`, and the user picks:
  - **Approve once** — the wrapped action runs one time (as the user). The next
    attempt re-prompts.
  - **Approve for session** — the action *type* stays approved for **that agent in
    that conversation** for a bounded window (default 1 hour). A cleanup agent
    deleting five tables asks once, not five times.

Because the default pod agent holds no grants, destructive actions from it always route
through approval — there is no "standing authority" path for it.

**An approval unlocks the gate; it confers no authority.** Passing the destructive gate
only means the workload may *attempt* the action — the §2 intersection still applies
afterwards, so a person cannot approve, for a workload, something they could not do
themselves. An `EDITOR` who approves `pod.member.manage` gets
`DELEGATION_EXCEEDS_INVOKER`, not a member change.

## §4 The 403 decoder

Deny codes come back verbatim in the error `code`. Map each to the fix:

| Code | Meaning | Fix |
| --- | --- | --- |
| `MISSING_WORKLOAD_RESOURCE_GRANT` | The **workload** half failed: no grant for the resource it touched. | Grant it: `lemma agents grant <name> <spec>` or add to `permissions.grants`. The message names the resource. |
| `DELEGATION_EXCEEDS_INVOKER` | The **person** half failed: the workload holds the grant, the person it is acting for does not hold the action. | Fix the **invoker's** role or the resource's visibility. More grants will not help — this is deliberately reported separately so you don't chase the wrong half. |
| `DESTRUCTIVE_ACTION_REQUIRES_APPROVAL` | A delete/manage action with no destructive grant and no session approval. | Grant the destructive permission (headless) **or** have the user approve for session. Clearing this gate still leaves the two halves above to satisfy. |
| `OUTSIDE_TEXT_REQUIRES_APPROVAL` | The agent's run is reading what people outside the pod wrote (a group's lines from guests, a contact's words read from a channel), and the action goes beyond reading and writing the pod's own records and files. | Have the person approve it (`request_approval`). No grant changes it: it lasts while the run reads those lines. |
| `WORKLOAD_NOT_ALLOWED` | A route no agent or function may call at all — minting sessions, MCP consent, org membership and settings, deleting accounts or installs. | Nothing a grant or approval changes. The person does it themselves. |
| `APP_ROUTE_NOT_ALLOWED` | A pod app's page called a route outside its own pod that apps are not opened to — org settings, changing anyone's role or membership, billing, another pod. An app acts as its viewer only in its own pod, plus `/users/me`, its organization's member list and invitations (as a plain member), the connector catalogue and connector setup in its pod's organization (creating and editing installations when its publisher manages them too), the org's runtime profiles, and machines (its pod's and the viewer's own, from a private app). | Nothing a grant changes. Do it in the pod, or send the person to the workspace. |
| `APP_PERSON_ONLY` | A pod app's page, in its own pod, called a route that is the person's own act — sharing their connected account, creating, changing or granting the pod's machines, answering an agent's approval, approving a join request. | Nothing changes it. Send the person to Lemma to do it themselves. |
| `APP_EXCEEDS_AUTHOR` | A pod app's page asked for a change its viewer may make but the person who published the app may not. A page acts as its viewer, never beyond its publisher (reads are the viewer's alone). | Have someone who holds the permission publish the app, or do it in Lemma. |
| `MACHINE_PRIVATE_APPS_ONLY` | An app with `PUBLIC` visibility asked to use a machine. Anybody with a Lemma account can open it, so it runs nothing on anyone's machine. | Set the app's visibility to `POD` or `RESTRICTED`. |
| `MACHINE_IS_THIS_MAC` | An app asked for `"me"` on Lemma Desktop with the Linux sandbox off, where that is the person's own computer. | They turn the Linux sandbox on in Lemma's settings. |
| `PERSON_APPROVAL_REQUIRED` | An agent called a route that is its person's own act — sharing their connected account, asking members to connect, deciding a join request, opening a function to contacts. | Have the person approve it (`request_approval`); their approval makes it theirs. |
| `INSUFFICIENT_PERMISSION` | An **org-scoped** resource (no pod) the invoking user's role can't reach — workload grants are pod rows and have nothing to say here. | Fix the member's role — not a workload-grant problem. |
| `DELEGATION_SCOPE_VIOLATION` | A minimal-scope token (e.g. a function tool scoped to `function.execute`) was used for an unrelated action. | Usually a bug in how the tool is wired, not a grant to add. |
| `PERSONAL_RESOURCE_DENIED` | Another user's PERSONAL resource — privacy trumps grants; no grant unlocks it. | Don't target other users' private resources from a workload. |
| `POD_SCOPE_MISMATCH` / `ORG_SCOPE_MISMATCH` | The resource lives in a different pod/org than the run. | A cross-pod reference that shouldn't exist — fix the name or the target. |

Allow reasons you may see in logs: `POD_VISIBLE`, `WORKLOAD_RESOURCE_GRANT`,
`RESOURCE_OWNER`, `PUBLIC_RESOURCE` (a grant matched, named by the resource's
visibility), `ORG_VISIBLE` (an org resource the person's role reached), and
`SESSION_APPROVAL` (an approve-for-session decision stood in for the grant).

## §4b Authoring grants — the full vocabulary

Two commands write grants, sharing one spec grammar:

```bash
lemma agents grant <name> <spec>...             # edits the BUNDLE file (permissions.grants)
lemma agents permissions add|remove <name> <spec>...   # edits a LIVE pod (read → merge → replace)
```

Same for `lemma functions …`. A spec is `name:perms` (type inferred: a leading
`/` means a folder, else a table) or `type:name:perms`. `perms` is comma-separated
friendly verbs, or raw permission ids when you need one the presets don't cover.

| Spec | Grant it produces | Use it for |
| --- | --- | --- |
| `tickets:read` | `datastore_table` → `datastore.table.read`, `datastore.record.read` | read a table |
| `tickets:read,write` | + `datastore.record.write` | read + write rows (not delete them) |
| `tickets:delete-rows` | `datastore.record.delete` | delete rows (**destructive**: standing authority, no prompt) |
| `tickets:alter` / `tickets:delete` | `datastore.table.update` / `.delete` | change or drop the table itself (**delete is destructive**) |
| `/knowledge:read` | `folder` → `folder.read` | a shared folder **and everything beneath it** |
| `/me/drafts:write` | `folder` → `folder.write` | the invoking user's private area |
| `doc:/contracts/msa.pdf:read` | `document` → `folder.read` | one specific file |
| `/reports:read,share` | `folder` → `folder.read`, `folder.share` | read files and make public links to them |
| `connector:gmail:use` | `connector` → `connector.use` | one of the pod's connectors, by slug (see below) |
| `connector:github:read` | `connector` → `connector.read` | only that connector's read-only operations (§8) |
| `function:score_ticket:execute` | `function` → `function.execute` | expose a function as a tool (§6) |
| `agent:researcher:execute` | `agent` → `agent.execute` | dispatch another agent (§7) |
| `workflow:intake:execute` | `workflow` → `workflow.execute` | start a workflow |
| `schedule:nightly:read` / `:write` | `schedule` → `schedule.read` / `.update` | inspect or retarget a schedule |
| `app:dashboard:read` / `:write` / `:publish` | `app` → `app.*` | a Lemma **app** in this pod |
| `machine:builder:use` | `machine` → `machine.use` | run commands on the pod machine `pod:builder` (below) |
| `pod:/:notify-self` | `pod` `/` → `channel.notify_self` | tell **the person it runs as** something, in their own channel (below) |
| `pod:/:notify-member` | `pod` `/` → `channel.notify_member` | tell **any one member** something, in their own channel |
| `channel:<group channel id>:post` | `channel` → `channel.post` | post in that one group channel |
| `pod:/:assistant` (or `agent:pod_default:execute`) | `pod` `/` → `agent.execute` | start the Lemma's **own assistant** for the person it runs as |

> `app:<name>:use` is the pre-rename spelling of a **connector** grant and still
> works, with a note. Write `connector:<name>:use`. Bare `app:` now means a Lemma app.

A **pod machine** is named on its own, without `pod:`: `machine:builder:use`
(`machine` → `machine.use`, the only grantable permission; managing a machine
stays with members). `lemma agents grant` / `functions grant` write it into the
bundle and `permissions add` onto a live agent or function, merging with the
grants it holds. Naming it as the agent's `machine` also grants it. From the
machine's side, `lemma machines grants set pod:builder --agent <name> --function <name>`
replaces the machine's whole list: read it with `lemma machines grants list pod:builder`
and pass every agent and function that keeps it. Leaving out an agent whose
`machine` still names that machine revokes it only until the agent is next
saved, which grants it again. To take a machine away for good, clear or change
the agent's `machine` first, then set the list without it.

The pod (`/`) takes only three grants: `channel.notify_self`,
`channel.notify_member` and `agent.execute` (its assistant). Anything else a person does
on the pod as a whole is not grantable to a named agent or a function:
`schedule.create` among them, so such a workload cannot make schedules (the
pod's own assistant can, with its person's access). Model "do this later" inside
a workflow instead (`modelling-patterns.md` §1 and §2).

### Connectors: the grant names the pod connector

A workload is granted a **pod connector**, by its slug, and nothing else:

```json
{ "resource_type": "connector", "resource_name": "support-inbox",
  "permission_ids": ["connector.use"] }
```

Which account that runs as is the connector's **mode** (§8), never the grant's
and never the model's. There is no account grant to write: `account:<id>:use`
is refused, because an account is put in front of anyone only by its **owner**.

A slug is pod-local and the same in every pod that declares it, so connector
grants port across pods and orgs as long as the target pod declares the slug.

### Telling the person it runs as

A function or agent that writes a morning note, a brief the evening before or a
weekly review to **the person it runs as** is granted one thing on the pod,
named `/`:

```json
{ "resource_type": "pod", "resource_name": "/",
  "permission_ids": ["channel.notify_self"] }
```

and calls `POST /pods/{pod}/members/me/notices` (`pod.channels.notify_me(text)`
in Python, `channels.notifyMe(podId, text)` in TypeScript). The route names no
recipient: the line goes to that person's own channel and is pushed to them
like any line of theirs. It reaches **nobody else** — `channel.write`, which
writes to anyone, is never grantable to a workload (`400
PERMISSION_RESOURCE_TYPE_MISMATCH`), and a run for a contact or a form has
nobody to tell (403). The person must write in channels themselves: a viewer's
runs are refused.

## §5 Permission implications

Some permissions imply weaker ones, so you don't list both:

- **`execute ⊃ read`** for agents, functions, and workflows — `function.execute` alone
  lets a workload both discover and run the function; you never also grant
  `function.read`.
- **write/delete ⊃ read** within the folder and app families, and for a table's
  own `datastore.table.update` / `.delete`. Rows are not: `datastore.record.write`
  does **not** imply `datastore.record.read` — grant both (`tickets:read,write`).

Redundant ids in an exported bundle (e.g. both read and execute) are harmless — they
just aren't necessary.

## §6 Function as an agent's tool

Grant an agent **`function.execute`** on a function and it gains a `function_<name>`
tool. That is the **only** grant needed:

```json
{ "resource_type": "function", "resource_name": "score_ticket",
  "permission_ids": ["function.execute"] }
```

The function runs under **its own** FUNCTION principal with **its own** grants — the
same identity as when it's run directly or as a job. You grant the tables / files /
connectors it touches to the **function**, never mirrored onto the parent agent. A
`MISSING_WORKLOAD_RESOURCE_GRANT` from a tool call names what the *function* lacks —
fix it on the function.

The chain does not widen the ceiling: every link is still delegated to the **same
invoking person**, so a callee's §2 half is that person's access, not the parent
agent's. A `DELEGATION_EXCEEDS_INVOKER` from deep in a chain is still about the human
who started it.

## §7 Agent as a tool + sub-agents

Grant an agent **`agent.execute`** on another agent and it gains an `agent_<name>` tool
that spawns a child conversation and returns its output — again the child runs under
its own grants. The `SUBAGENTS` toolset lets an agent spawn copies of **itself** with
no agent grant at all (self-spawn is grant-free); to fan out to *other* agents it needs
`agent:<other>:execute`. `doctor` warns when a SUBAGENTS agent has no agent grants
("self-spawn only").

## §8 Pod connectors and pod accounts

Installations and accounts are **organization** things: an admin with
`org.installation.manage` installs Gmail for the org; each person connects
their own account once. A **pod** uses them through rows of its own:

- **Pod connector** — the pod's declaration of one installation under a
  pod-local **slug** (`gmail`, `support-inbox`), with a mode:
  - **PER_MEMBER** — each call runs as the **acting member's own** account. An
    agent or function runs as the person who invoked it; a schedule as its
    owner. A member with no account gets `CONNECTION_REQUIRED` with a
    `connect_url`.
  - **SHARED** — every call runs as **one** pod account its owner shared. A
    shared mailbox, a telemetry key, a bot.
  - **APP** (GitHub only) — every call acts as the organization's GitHub App,
    on an installation an admin of that GitHub organization has bound and
    proven. No account is involved, so nothing stops when a person leaves
    (`connectors.md`, `modelling-patterns.md` §6).
- **Pod account** — one org account in use in the pod, owned by its owner,
  `PERSONAL` (only the owner's own calls), `POD` (shared with the pod) or
  `RESTRICTED` (shared with some members or roles).

Who may do what:

| Permission | Held by | Gates |
| --- | --- | --- |
| `org.installation.manage` | ORG_OWNER, ORG_EDITOR | installing, changing, disabling installations |
| `pod.connector.manage` | POD_EDITOR, POD_ADMIN | declaring pod connectors, choosing a SHARED one's account among accounts already shared, removing a pod account |
| `connector.use` | POD_USER+ (POD-visible connector); grantable to agents, functions, roles, members | running operations through a pod connector |
| `connector.read` | whoever holds `connector.use` (implied); grantable like it | running only operations labelled `read` (fixed safe-method HTTP operations, SQL catalog reads, catalog-curated reads — never the raw `_http_request`, a free-form SQL query, or an MCP tool on its own hint); an unlabelled operation needs `connector.use`. Not exempt from the outside-text approval |
| `connector_account.use` | the owner; POD_USER+ when POD-visible; grantees when RESTRICTED | the account half of a SHARED call |
| `connector_account.share` | **the account's owner only** — no role, never conferrable | widening a pod account's visibility |

A SHARED call is two checks: `connector.use` on the connector, then
`connector_account.use` on the shared account — for an agent or function, the
second is checked against the **person** behind the run. A `POD_VIEWER` holds
neither, so cannot run connectors directly or through a workload.

Refusals are typed and carry their remedy: `CONNECTION_REQUIRED` /
`REAUTH_REQUIRED` (with `connect_url`), `CONNECTOR_NEEDS_ACCOUNT` (a SHARED
connector nobody has shared an account for), `CONNECTOR_UNAVAILABLE` (the
installation is disabled), `CONNECTION_REQUIRES_PERSON` (a PER_MEMBER connector
called by a run with no member behind it). See `connectors.md`.

## §9 Import / export grant semantics

- Grants **travel with the bundle**: export always embeds each workload's
  `permissions.grants`, and import **replaces** them on every upsert (the bundle is
  the source of truth for what a workload may access).
- **`permissions` present vs absent is a real distinction.** A block — even
  `{"grants": []}` — replaces the workload's grants with exactly that list. Omitting
  the key entirely leaves the existing grants alone. So a partial, hand-written
  bundle can't silently strip access, and a full export stays declarative.
- **Creating a workload with no grants is advised, loudly.** It imports fine and then
  403s the first time it touches anything, which is the single most common way a new
  pod arrives broken. `import`, `import --dry-run`, and `lemma pods doctor` all say so.
- The **deferred permissions pass** applies all grants *after* every resource exists,
  so agent/function/table/folder/app cross-references resolve. Both importers (the CLI
  and the backend's async job) defer both agents and functions.
- A grant referencing a table/function/agent/workflow/app/machine the bundle
  neither creates nor finds in the pod is a **hard failure** (import aborts before
  writing). A schedule, folder or document you cannot see is only an advisory —
  it may exist hidden from you — and fails when permissions are set if it really
  is missing (`cli-and-bundles.md` → "Validation on import").
- **`connector` grants name a pod connector slug** — the target pod must declare
  it, and its members (or a SHARED account's owner) connect the accounts there.
- **Destructive grants** import fine but are advised (standing authority, no prompt).

Verify after import — this is one command, not a guess:

```bash
lemma functions permissions get <name>
lemma pods doctor              # zero-grant workloads, dangling + dead-account grants
```
