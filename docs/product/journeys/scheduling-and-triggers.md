# Scheduling and triggers

**Journey:** A person stops having to be present for the work to happen.

A schedule connects something that happens — a time arriving, a webhook landing,
a record changing — to something the pod does: an agent, a workflow, or a
message on a surface. It is the difference between a pod that answers when asked
and a pod that gets on with it.

The promise here is about a specific kind of trust. A person who sets a schedule
and stops watching is relying on the system to fire when it said it would, to do
the work exactly once even when things go wrong underneath, and to be honest
about it when it eventually cannot.

---

## Capability: Make work happen on a timer

### PS-SCHED-001 — A person schedules work for a time or a repeat
**Status:** covered

- When a person creates a schedule for a repeating time, the system shall fire
  it at each occurrence.
- When a person creates a schedule for a single moment, the system shall fire it
  once and then stop.
- When a schedule is created, the system shall record `schedule.created` with
  what kind of trigger it uses.
- If a person creates a schedule whose timing cannot be interpreted, then the
  system shall refuse at creation rather than accepting it and never firing.
- The system shall interpret a schedule's timing in a time zone the person
  chose, and shall keep firing correctly across daylight-saving changes. A
  timing given without a time zone is read in UTC.
- When a schedule is created, the system shall say when it will next fire, in
  UTC and in the schedule's own time zone.

**Contracts:** `schedule.create`, `schedule.get`, `schedule.created`

### PS-SCHED-002 — A person can pause a schedule without losing it
**Status:** covered

- When a person deactivates a schedule, the system shall stop firing it and
  shall keep its definition and history.
- When a person reactivates a schedule, the system shall resume firing from that
  point and shall not replay the occurrences it missed while paused. Failures
  from before the pause shall not count toward pausing it again.
- When a person changes a schedule's timing, the system shall apply the new
  timing to the next occurrence.

**Contracts:** `schedule.update`, `schedule.get`, `schedule.list`

### PS-SCHED-003 — Deleting a schedule stops it everywhere
**Status:** covered

- When a person deletes a schedule, the system shall stop firing it, including
  in whatever component actually holds the timer.
- When a pod is deleted, the system shall stop every schedule in it.
- The system shall leave no timer running for a schedule that no longer exists.
- When an agent deletes a schedule it created, acting for the same person, the
  system shall not ask that person to approve it; deleting any other schedule
  still needs their approval or a standing grant.

**Contracts:** `schedule.delete`, `pod.delete`

### PS-SCHED-004 — A person can run a timed schedule now, without waiting for it
**Status:** planned

- When a person runs a timed schedule now, the system shall start its work once,
  straight away.
- When a person runs a timed schedule now, the system shall leave its next
  occurrence where it was.
- The system shall run work started this way as the person who started it, not
  as the schedule's owner.
- The system shall hold work started this way to the same limits as the
  schedule's own firings, and shall count it toward them.
- The system shall show work started this way in the schedule's history, saying
  who started it.
- If a person runs a paused schedule now, then the system shall refuse and say
  it is paused.
- If a person runs a schedule that starts on an event now, then the system shall
  refuse, because there is no event for the work to act on.
- If a person who may not change the schedule, or may not run what it starts,
  runs it now, then the system shall refuse.
- If the schedule already has as many runs going as it allows, then the system
  shall refuse and record the run as skipped.

**Contracts:** `schedule.run.create`, `schedule.run.list`

---

## Capability: React to something happening

### PS-SCHED-010 — A pod reacts to a webhook from outside
**Status:** covered

- When a webhook arrives for a source a pod is listening to, the system shall
  match it to the schedules waiting for it and fire them.
- The system shall verify a webhook is genuinely from the source it claims,
  before acting on it.
- If a webhook arrives that matches no schedule, then the system shall accept
  and discard it, rather than erroring at the sender.
- The system shall answer a provider's verification challenge without a person
  having to be signed in, because the provider cannot sign in.

**Contracts:** `schedule.create`, `surface.webhook.verify`

### PS-SCHED-011 — A pod reacts to its own data changing
**Status:** covered

- When a record is added, changed, or removed in a table a schedule is watching,
  the system shall fire that schedule.
- The system shall carry the changed record to whatever the schedule triggers,
  so the work does not have to go looking for it.
- When a change to a row someone in the pod owns fires a schedule, the system
  shall run the work as that person, bounded by what its target may do, so it
  sees exactly what they would see -- unless the schedule is set to run as its
  owner.
- The system shall let only someone who may edit the target create or change a
  schedule that runs as the owners of changed rows, so nobody can write
  instructions that run with other people's access.
- The system shall run changes to rows nobody in the pod owns, changes from
  outside the pod, and batched changes as the schedule's owner.
- When someone changes what a schedule does, the system shall make them its
  owner, and shall refuse the change if they could not have created it.
- If the person a run is for is no longer in the pod, or may not run the
  target, then the system shall skip the run and say why, rather than run it as
  anyone else.

**Contracts:** `schedule.create`, `record.create`, `record.update`, `record.delete`

### PS-SCHED-014 — A service that cannot sign posts to a pod's own address
**Status:** planned

- When a member makes a hook on a table, the system shall give them an address
  a form tool or an automation service can post JSON to, and show it once.
- When a delivery arrives at that address, the system shall add it to the
  table as one row -- the whole body, or the fields the hook maps -- so a
  schedule watching the table can react to it.
- The system shall treat a hook's row as written from outside the pod: it
  starts only the schedules that accept outside rows, and the work they start
  is told the content is untrusted.
- If a delivery cannot be taken -- the hook is switched off, the body is not
  JSON, it is too large, too many arrive -- then the system shall tell the
  sender why and keep the reason on the hook for its members to see.
- The system shall refuse a delivery to an address whose secret is wrong or
  was rotated, saying nothing about the hook.
- The system shall let only someone who may change the table make, change,
  rotate or delete a hook on it.

**Contracts:** `hook.create`, `hook.update`, `hook.rotate`, `hook.delete`, `hook.list`

### PS-SCHED-013 — Work starts on an event from a server a person connected
**Status:** planned

- When a person has connected an MCP server that offers events, the system
  shall offer those events as something standing work can start on, with a
  field for each argument the event takes.
- When the server reports one of those events, the system shall start the work
  once, carrying what the server sent.
- If the server reports the same event again, then the system shall not start
  the work a second time.
- The system shall listen to the server through the pod connector the work
  names, as the person the work runs as: their own account for a per-member
  connector, the account its owner shared for a shared one, and no one else's.
- If someone other than that person changes what the work listens for, then
  the system shall listen as them from then on, or refuse the change when they
  may not use the connector.
- If a report claims to come from the server but cannot prove it, then the
  system shall ignore it.
- If a report names a listener in another pod, then the system shall not start
  work in this one.
- While the server keeps the work's subscription, the system shall keep it
  renewed without the person doing anything.
- If the server stops accepting the subscription, then the system shall show
  the work as no longer hearing from it.
- If the server stops accepting the subscription for good, then the system
  shall turn the work off and tell its author why.
- If the person who set the work up leaves the pod, then the system shall turn
  the work off and tell them why.
- If the connector no longer reaches the account the work was listening on,
  then the system shall turn the work off and tell its author why.
- When the work is deleted, the system shall stop listening to the server.

**Contracts:** `schedule.event.list`, `schedule.create`, `schedule.update`, `schedule.get`, `schedule.delete`

### PS-SCHED-012 — A person can narrow what actually triggers
**Status:** covered

- Where a schedule carries a condition, the system shall evaluate it before
  triggering the work and shall skip the trigger when it does not hold.
- The system shall record a skipped trigger as skipped, distinctly from one that
  never arrived and one that failed, so a person can tell the three apart.
- When the condition is a judgement about the event rather than a rule, the
  system shall keep the answer that decided a skip, so a person can see why.
- The system shall let a person see a schedule's history with or without its
  skipped triggers.
- If evaluating the condition fails, then the system shall treat the trigger as
  failed rather than silently skipping it, and shall not start the work.
- If a time schedule is given a condition, then the system shall refuse it,
  because no event would ever reach it to be judged.

**Contracts:** `schedule.create`, `schedule.run.list`

---

## Capability: Trust that it ran

### PS-SCHED-020 — Work fires once, however many times the trigger arrives
**Status:** covered

- The system shall do the work once for a given trigger, even when the trigger
  is delivered more than once.
- The system shall keep that guarantee across a restart of any component
  involved.
- If two deliveries of the same trigger race each other, then the system shall
  let exactly one proceed and shall record the other as a duplicate.

**Contracts:** `schedule.run.list`, `schedule_run.completed`

### PS-SCHED-021 — A person can see every firing and how it went
**Status:** covered

- When a person asks for a schedule's history, the system shall list each
  firing, when it happened, and how it ended.
- The system shall distinguish "the work was started" from "the work finished",
  because a schedule's job ends at handing over and a person still needs to know
  what happened after.
- When a firing reaches a conclusion, the system shall record
  `schedule_run.completed` with the outcome.

**Contracts:** `schedule.run.list`, `schedule.get`, `schedule_run.completed`

### PS-SCHED-022 — A firing that fails is retried, and then given up on visibly
**Status:** covered

- If a firing fails for a reason that might pass, then the system shall retry it.
- If a firing keeps failing, then the system shall stop retrying and shall mark
  it as given up rather than retrying forever.
- When a person retries a failed firing by hand, the system shall run it again
  and shall record it as a fresh attempt.

**Contracts:** `schedule.run.retry`, `schedule.run.list`

### PS-SCHED-023 — A schedule that keeps failing is turned off and reported
**Status:** covered

- If a schedule fails repeatedly in a row, then the system shall deactivate it
  rather than continuing to fire work that cannot succeed.
- When the system deactivates a schedule, it shall tell the people responsible
  for the pod, and shall say why.
- The system shall never deactivate a schedule silently.

**Contracts:** `schedule.get`, `schedule.list`

### PS-SCHED-024 — A schedule can be held to a number of runs at once
**Status:** covered

- Where a schedule sets how many of its runs may be in flight at once, when it
  fires while that many are in flight, the system shall skip the firing and
  start nothing.
- The system shall record a skipped firing in the schedule's history, saying
  it was skipped because the schedule was full.
- The system shall not count a firing skipped this way as a failure.
- When a run in flight finishes, the system shall let the schedule's next
  firing start work again.
- If a person sets the number below one or above the most a schedule allows,
  then the system shall refuse it.

**Contracts:** `schedule.create`, `schedule.update`, `schedule.run.list`, `record.create`

---

## Capability: Choose what the trigger does

### PS-SCHED-030 — A schedule can drive an agent, a workflow, or a message
**Status:** gap

- When a schedule fires at an agent, the system shall start a conversation with
  it carrying whatever triggered the schedule.
- When a schedule fires at a workflow, the system shall start a run of it
  carrying the same.
- When a schedule fires at a surface, the system shall deliver the message to
  that surface.
- If a schedule's target no longer exists, then the system shall record the
  firing as failed and shall say the target is missing, rather than failing
  silently.

> **Gap:** a schedule can target an agent or a workflow only; firing at a
> surface was removed with the polled email surfaces. See DEV-SCHED-001.

**Contracts:** `schedule.create`, `workflow.run.create`, `agent.conversation.create`, `agent.surface.send`

### PS-SCHED-031 — A schedule says what the work is, not just when it happens
**Status:** covered

- When a person creates a schedule, the system shall let them say what the
  target should do when it fires.
- When a schedule with such an instruction fires at an agent, the system shall
  give the agent those words alongside whatever triggered it, without replacing
  what the agent is already for.
- The system shall keep that instruction with the schedule, so a person reading
  a schedule back can see what it asks for.
- Saying what the work is shall be distinct from saying when to skip it: a
  schedule may carry both, and neither shall stand in for the other.

**Contracts:** `schedule.create`, `schedule.update`, `schedule.get`

### PS-SCHED-032 — The pod's own assistant can be put on a schedule
**Status:** covered

- The system shall let a schedule target the assistant that answers for the pod
  by default, the same as any agent a person has made.
- When such a schedule fires, the system shall start a conversation answered by
  that assistant, carrying the schedule's instruction.
- If a person creates such a schedule without saying what the assistant should
  do, then the system shall refuse it at creation — the assistant has no
  standing purpose of its own to fall back on.
- A schedule shall wake exactly one thing: naming the default assistant shall
  replace any other target, not sit beside it.

**Contracts:** `schedule.create`, `schedule.get`, `agent.conversation.create`

---

## Capability: Decide whose an automation is

### PS-SCHED-040 — A person says whether an automation is theirs or the team's
**Status:** planned

- The system shall show whose each schedule is: one person's, the team's, or
  each member's own.
- The system shall run a personal schedule as its owner.
- If someone other than its owner changes what a personal schedule does, then
  the system shall refuse the change and say whose it is to make.
- When someone who may edit the pod's schedules changes what a team schedule
  does, the system shall run it as them from then on.
- If a member who may not edit the pod's schedules makes one for the team or
  for each member, then the system shall refuse it.
- If the person a team schedule runs as leaves the pod, then the system shall
  turn it off and show the reason on it.
- When the system turns a team schedule off for that reason, it shall tell the
  pod's administrators.

**Contracts:** `schedule.create`, `schedule.update`, `schedule.get`, `schedule.list`

> Proven by the schedule module's own end-to-end tests
> (`schedule/tests/e2e/test_schedule_kinds_e2e.py` and
> `schedule/tests/e2e/test_schedule_authority_e2e.py`), not yet by a product
> scenario.

### PS-SCHED-041 — A member turns a shared automation on for themselves
**Status:** planned

- Where a schedule runs for each member, the system shall run it only for the
  members who turned it on for themselves.
- When such a schedule fires, the system shall run it once for each of those
  members, as that member.
- Where such a schedule waits for an event, the system shall listen on each
  member's own connected account.
- If a member turns on a schedule that listens through a connector they have no
  account of their own on, then the system shall refuse and say what to connect.
- If a schedule that runs for each member listens through a connector whose
  account is shared, then the system shall refuse it.
- When a member turns theirs off, the system shall leave everyone else's on.
- If one member's runs keep failing, then the system shall pause only theirs
  and tell them.
- When a member leaves the pod, the system shall end theirs.

**Contracts:** `schedule.create`, `schedule.enrolment.turn_on`, `schedule.enrolment.turn_off`, `schedule.enrolment.list`, `schedule.run.list`

> Proven by the schedule module's own end-to-end tests
> (`schedule/tests/e2e/test_schedule_kinds_e2e.py` and
> `schedule/tests/e2e/test_per_member_webhook_e2e.py`), not yet by a product
> scenario. The event path is proven with a stand-in for the provider, not a
> real account.

---

## Not covered here

| Concern | Where it lives |
|---|---|
| What the workflow does once started | [Automating work](automating-work.md) |
| What the agent does once started | [Agents and conversations](agents-and-conversations.md) |
| Where a surface message ends up | [Surfaces and notifications](surfaces-and-notifications.md) |
| Which records a schedule may read | [Sharing and permissions](sharing-and-permissions.md) |
