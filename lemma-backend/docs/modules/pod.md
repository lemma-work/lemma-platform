# Pod module

## Purpose

`app/modules/pod` is the tenant boundary for team work. It owns pod lifecycle,
pod membership, pod roles, join requests, the permission catalog exposed to
clients, and resource-level grants for users, roles, and workloads.

## Runtime contributions

| Contribution | Behavior |
| --- | --- |
| API routers | Pods, members, roles, effective permissions, join requests, resource access |
| Work kinds | `pod.provision` (the pod's datastore schema, written with the pod), `pod.join_request.email` (`delivery`), `pod.auto_join.org_member_added` (`events`, FAST: a newcomer to the organization joins its default pods) |
| Facts emitted | `PodDeleted` and member removal, which agent, schedule, surfaces and MCP access subscribe to; `PodOutcomeChanged`, which datastore subscribes its weekly reading to |
| Facts consumed | Identity's `OrganizationMemberAdded`, for default pods |

## Main data model

| Table/state | Meaning |
| --- | --- |
| `pods` | Organization-owned resource container with typed `PodConfig` and deletion state |
| `pod_members` | Organization member to pod mapping plus assigned pod-role names |
| `pod_join_requests` | Pending/approved access requests |
| Core authorization tables | Role permission bundles and named resource/workload grants |

Built-in pod roles are normalized in `domain/roles.py`; custom roles and their
permission bundles use the shared authorization repositories.

## API groups

| Routes | What they do |
| --- | --- |
| `/pods` and `/pods/{pod_id}` | Create/read/update/soft-delete pods and list by organization. `PATCH /pods/{pod_id}` (`pod.update`) changes only the fields sent -- a rename is `{"name": ...}`; `PUT` still answers the same way for clients built against it, outside the schema |
| `/organizations/{organization_id}/pods/joinable` | The organization's pods the caller may join and is not in |
| `/pods/by-name` | Which pod an address in names (`/l/{handle}/{pod}`) means, to a caller who could see or walk into it |
| `/pods/{pod_id}/members` | Add, find, list, re-role, and remove members |
| `/pods/{pod_id}/handover`, `/pods/{pod_id}/handover/{user_id}` | What one person owns here, and putting another member's name on it. Agents, apps, functions and workflows move in the request; tables, rows, team automations and contacts' chats follow in each module's own work. What only that person could see moves only when asked for, and only once they have left |
| `/pods/{pod_id}/roles` | CRUD custom roles and replace their permission bundles |
| `/pods/{pod_id}/permissions/*` | Permission catalog and current user's effective permissions |
| `/pods/{pod_id}/resources/.../access` | Read/replace/delete a grantee's resource grant |
| `/pods/{pod_id}/join*` | Direct policy-based join and reviewable join requests |
| `/pods/{pod_id}/outcome` | Set or clear what the pod owns (`PUT`, `DELETE`) |

## Key flows

```mermaid
sequenceDiagram
    participant U as User
    participant API as Pod API
    participant DB as PostgreSQL
    participant Bus as pod_events
    participant DS as Datastore schema manager
    U->>API: POST /pods
    API->>DB: create pod + admin membership + role sync
    DB-->>Bus: PodCreatedEvent after commit
    Bus->>DS: create per-pod PostgreSQL schema
```

Pod deletion is a soft delete followed by events consumed by dependent modules
to clean up schedules and surfaces. A named workload's authority is its own
grants intersected with the invoking user's, so it can never reach past the
person who ran it; the default pod agent holds no grants and mirrors its
invoking user's rights exactly. Destructive operations additionally require
standing authority or a session approval.

## Who may join, and default pods

`PodConfig.join_policy` says who may walk in: `INVITE_ONLY` (the default; a
join request instead), `ORG_MEMBERS`, or `PUBLIC`, which also adds a person
from outside to the organization. Changing it needs `pod.member.manage`, not
`pod.update`, and `PUBLIC` needs the organization itself to be public.

`GET /organizations/{organization_id}/pods/joinable` is the other half of the
pod list, which shows a member only the pods they are in: the organization's
live pods with an open policy that the caller is not in, with each pod's member
count. An organization owner gets none, because they open every pod and
`POST /pods/{pod_id}/join` refuses them. The SQL lives in
`infrastructure/open_pods.py` behind `OpenPodsPort`, apart from
`pod_repositories.py`, which is at the size ratchet.

`PodConfig.auto_join_new_members` makes a pod a default pod: everyone who joins
the organization from then on becomes a pod user in it, the membership a
self-join makes. It is the join policy's to change -- `pod.member.manage` --
and it is refused with 422 `POD_AUTO_JOIN_NEEDS_OPEN_POLICY` on any create or
update whose resulting config is invite-only with it on. Identity emits
`OrganizationMemberAdded` from `OrganizationRepository.add_member`, which every
way into an organization passes; `events/auto_join_work.py` subscribes a FAST
item to it under the organization, deduplicated per organization and person,
and `PodJoinRequestService.join_default_pods` adds the newcomer to every default
pod still open to members. Owners are skipped, someone gone again before it
runs is a no-op, and a pod they are already in is never offered, so a rerun
adds nothing. People in the organization before a pod became a default one are
not added; they find it in the joinable list.

`GET /pods/by-name?organization={handle}&pod={word}` turns the web app's
addresses spelled in names back into a pod id for somebody whose own lists do
not have the pod -- a new account, a member of another organization, or a
member not in it. A name can be guessed where an id cannot, so it answers only
for a pod the caller could already see by name or walk into without asking
(PS-POD-025): theirs, any for the organization's owner, a `PUBLIC` one, and an
`ORG_MEMBERS` one for anyone in the organization or free to join it. Everything
else, a word two pods' names make, and an unknown handle are one 404. The word
rule and the disclosure rule are in `domain/pod_addresses.py`; the SQL that
makes the word from the name is in `infrastructure/named_pods.py`.

## What a pod owns

`PodConfig.outcome` is the one thing a pod owns: a sentence, its kind (`week`, a
bar held every week, or `date`, a finish line by `due`), a target with its unit
(`%` makes it a share from 0 to 100), and a measure -- one read-only SQL query
over the pod's tables that answers a single number. How the work is done, who
holds what and what never happens are not kept here: they are what the pod has
been taught, in its shared memory (`/memory`) and its skills. Nothing tells
the pod's agent what the pod owns, and the agent has no tool to set it: the
outcome is kept for each product line's own numbers later.

It changes only through `PodOutcomeService`. `PUT /pods/{pod_id}/outcome` goes
through `set_outcome`, which needs
`POD_UPDATE` and checks a new or changed measure through the `OutcomeMeasures`
port (`app/core/ports/outcome_measures.py`, implemented by datastore) before
keeping it. A measure is read for the whole pod, so the check refuses anyone who
cannot read every row it counts. The tables with row security a check covered
are kept as `row_security_checked`; an unchanged measure that now counts a
table with row security outside them is checked again, so setting it again is
how someone who administers that table makes it readable. `PodService.create_pod`
and `update_pod` keep the stored outcome whatever a request's config says.
`set_starting_outcome` is the one unchecked path: a Lemma started from a
template keeps the template's measure before its tables exist, for a pod its
caller has just made, with nothing recorded as checked -- so it reads only
while its tables have no row security, which is how every shipped template
brings them.

`since` is stamped the day it is first set and kept while only the wording,
target or measure change. Every change emits `PodOutcomeChanged`.

### The app a pod opens on

`PodConfig.home_app` is the name of the app a pod opens on. Its apps are listed
oldest first, an order nobody chose, and without a choice a pod opens on the
first of them; the frontend reads `home_app` before that order and puts the
chosen app first wherever one pod's apps are shown. Anyone who may update the
pod sets it with `PUT /pods/{pod_id}` (`config.home_app`); `null` hands it back
to the apps' own order. It is always serialized, unlike the empty defaults
beside it, because an update merges the config key by key and a dropped `null`
could never clear it. A name no app has any longer is no choice. A stored value
of the wrong shape reads as none rather than costing the rest of the config.
`contracts/home_app.py` reads and sets it for `pod_bundle`, which carries a
bundle's `pod.json -> home_app` onto the pod it imports into.

## Dependencies

The module uses identity's organization/user models and the icon service. It is
consumed by nearly every pod-scoped module. The datastore consumer eagerly
creates the physical schema from the durable `pod.created` event; first-table
creation also performs the same idempotent bootstrap under an advisory lock.
No infrastructure-job state is stored on the pod aggregate.

## Tests and operations

Tests cover CRUD, custom roles, join policy, the joinable list and default
pods, resource grants, authorization hardening, delegation, and event behavior.
