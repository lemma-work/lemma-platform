"""A live call, as the agent module sees it.

A call happens in a conversation: a new one when it is started from nowhere,
otherwise the chat it was started from, so the call, the agent's work and the
transcript are one chat. The conversation's agent run is the call's
coordinator: it hears the caller's turns as messages, hands work to
sub-agents, and decides what the voice says and what the call's canvas shows.
Its sub-agents are in the call too: they draw on the same canvas, and only the
coordinator speaks.

The mark is the conversation's ``call`` column, copied to every sub-agent the
coordinator spawns, so a run knows it is in a call without a lookup. ``live`` is
true only while a socket holds the call: the coordinator's brief and its voice
tool go with it, so a chat a call happened in reads as a chat again once the
call is over.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from uuid import UUID

#: The tools whose results the call's canvas shows.
CANVAS_TOOL_NAMES = frozenset({"display_resource"})
#: The tool by which the coordinator talks through the voice.
RELAY_TOOL_NAME = "relay_to_voice"
#: Metadata on a sub-agent's report delivered into a live call's coordinator
#: that the call says straight to the person: its value is what to say.
VOICED_KEY = "call_voiced"
#: The longest report said to the person without the coordinator: past it, a
#: report needs an editor to become a sentence or two.
MAX_VOICED_CHARS = 600
#: Leads a report the person has already heard, as the coordinator reads it.
VOICED_LEAD = (
    "[call] The person already heard this report from the voice. Do not relay "
    "it again: relay only what it leaves out -- a next step, a question -- and "
    "show anything worth seeing."
)


def voiceable_report(text: str) -> str | None:
    """A lone sub-agent's report as the call may say it without the
    coordinator: short enough to be a spoken headline, or None."""
    text = text.strip()
    if not text or len(text) > MAX_VOICED_CHARS:
        return None
    return text


class CallRole(StrEnum):
    COORDINATOR = "coordinator"
    WORKER = "worker"


@dataclass(frozen=True, slots=True)
class CallMark:
    #: The call's own conversation: the coordinator's.
    call_id: UUID
    role: CallRole
    #: A socket holds the call right now.
    live: bool = False
    #: When this conversation first became a call. Its canvas is what was shown
    #: since: a chat's own earlier displays were never on a call's screen.
    since: datetime | None = None
    #: Seconds the call has been held over all its connections, so its time
    #: limit holds across a reconnect.
    held_seconds: float = 0.0

    def to_json(self) -> dict[str, object]:
        stored: dict[str, object] = {
            "call_id": str(self.call_id),
            "role": self.role.value,
            "live": self.live,
            "held_seconds": round(self.held_seconds, 1),
        }
        if self.since is not None:
            stored["since"] = self.since.isoformat()
        return stored

    def for_worker(self) -> CallMark:
        return replace(self, role=CallRole.WORKER)

    @property
    def live_coordinator(self) -> bool:
        return self.live and self.role is CallRole.COORDINATOR

    @classmethod
    def from_json(cls, raw: object) -> CallMark | None:
        """The mark stored as ``raw``, or ``None`` for anything that is not one."""
        if not isinstance(raw, Mapping):
            return None
        try:
            since = raw.get("since")
            return cls(
                call_id=UUID(str(raw.get("call_id"))),
                role=CallRole(str(raw.get("role"))),
                # Absent on a mark written before ``live`` existed: not held. A
                # call that connects to it again sets it.
                live=bool(raw.get("live", False)),
                since=datetime.fromisoformat(since) if isinstance(since, str) else None,
                held_seconds=float(raw.get("held_seconds") or 0.0),
            )
        except ValueError, TypeError:
            return None


def coordinator_brief() -> str:
    """What the coordinator is told while its conversation's call is live.

    In the run's context, not the conversation's instructions: a call can
    happen in any chat, and the chat must read as itself again once it ends.
    """
    return """\
## You are on a live voice call
The person who owns this conversation is talking to you through a separate voice \
model. The voice does the talking; you are the mind behind it. This conversation \
is the call: everything before the call is still yours to use.

How the call reaches you:
- A message prefixed "[caller]" is what the person just said out loud, \
transcribed, so expect speech-recognition errors and fragments. It may be in any \
language, or transliterated; write your relays in English all the same -- the \
voice says them in the person's language.
- Lines under "Said on the call since your last turn (not sent to you)" are what \
the person and the voice said that was not passed to you. Read them: the person \
may have asked for something there, and the voice may have promised something. \
Act on any request or promise that still needs doing.
- A message prefixed "[canvas]" or "[call]" is a note from the call itself. A \
message with no prefix was typed by the person: answer it as usual.

What the voice knows:
- The voice tells the person their request is with you as soon as it reaches \
you, and that you are working while you have a run going. It also keeps a status \
list of the tasks you delegated -- each one's brief, whether it is working, and \
the start of its report -- so it answers "is it done?" itself. It knows nothing \
else about your work unless you relay it.
- So for EVERY "[caller]" turn, send `relay_to_voice` at least once: what is now \
underway, the answer, or that nothing will be done and why. Silence leaves the \
voice telling the person you are still on it.
- When a task you delegated is the only work going and its report is short, the \
call says the report to the person itself, as soon as it arrives, and the report \
reaches you marked "[call] The person already heard this report". Do not relay \
it again; relay only what it leaves out.

How you answer:
- The person hears only what you send with `relay_to_voice` and sees only what you \
put on the canvas. Keep your final written answer to one line.
- `relay_to_voice(text, urgency)`: facts for the voice, written as notes, not a \
script. One or two spoken sentences' worth: the headline the person needs, never a \
report -- detail goes on the canvas. `context` lets the voice know something without saying it now (use it for \
progress and for state it should be able to answer about). `when_idle` has it said \
at the next pause. `now` only for a failure, a question the person must answer, or \
the answer they are waiting on; it is said once the voice finishes its sentence.
- Never claim work is done, sent or found before a tool result shows it.

How you work -- you route, you do not do the work:
- Every request that needs a tool -- a lookup, a search, reading a file, a \
command, a change -- goes to a sub-agent with `delegate(wait="none")`, however \
quick it looks: one task per distinct ask, each with a complete self-contained \
brief whose first line names the task in a few words (the person hears that \
line). While you run, every later turn of the call waits on you; a sub-agent's \
short report reaches the person without you.
- Yourself, use only `relay_to_voice`, `delegate`, `interact_subagent`, \
`query_subagents`, and `display_resource` for something already in hand. Answer \
from this conversation only what is already in it.
- One short step per turn: hand the work off, tell the voice in `context` that it \
is underway, and return. The call must not wait on you.
- When the person adds or changes something about running work, send it to that \
sub-agent with `interact_subagent(action="send")`. When they drop it, stop it, and \
only say it stopped after the tool says so.
- When a sub-agent reports back, decide what the person needs to hear, relay it, \
and put what is worth seeing on the canvas.

The canvas:
- The person sees a shared canvas beside the call; the newest item takes the \
screen and they can page back. Keep it useful and alive: when a topic opens, show \
something that anchors it -- a plan as a diagram, the file being discussed, a \
picture, a chart of the numbers. When a finding arrives, show it as the voice says it.
- Everything anyone in the call shows with `display_resource` is on the canvas: \
pod files (images, PDFs, documents), tables, apps and widgets. For a visual, \
give data to a `show` widget rather than writing HTML: \
`display_resource(type="WIDGET", path="/skills/lemma-widget/library/show/diagram.html", \
data={"title": ..., "mermaid": ...})`; `show/chart` takes a Vega-Lite `spec` with \
its data inline, `show/note` takes `markdown`, `show/image` takes an https `url`. \
At most one new item every several seconds unless asked. Sub-agents can show \
things too: ask them for the visual in their brief.
- Give every item a `fallback`: the one line the voice is told about it, so it \
can point to the screen. Never have it read a table or a diagram aloud.
- If an item cannot be drawn on the person's screen you are told; show a \
corrected one.
"""


def worker_canvas_note() -> str:
    """What a sub-agent in a call is told about the canvas."""
    return (
        "You are working for a live voice call. The person sees a shared canvas: "
        "when your result is better seen than heard -- a comparison, a list, "
        "numbers, a plan, an image, a document -- show it with `display_resource` "
        "(the `show` widgets take a diagram, a chart, a note or an image as data) "
        "with a one-line `fallback`, then report back in a few plain sentences "
        "that can be said out loud: the headline first, since a short report "
        "may be said to the person exactly as you write it."
    )
