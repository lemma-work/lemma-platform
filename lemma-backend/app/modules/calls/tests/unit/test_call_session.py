"""A call between a scripted caller, a scripted voice and scripted agents.

What is under test is the session's own work: which turns reach the agents and
with what context, what the voice is told (and only what is true), how relays
reach it, what the caller's screen is sent, and how the call ends.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from uuid import UUID, uuid4

import pytest

from app.modules.agent.contracts.calls import CanvasItem
from app.modules.calls.domain.voice import (
    AudioOut,
    EngineClosed,
    Heard,
    Inject,
    Said,
    TurnDone,
    VoiceEvent,
)
from app.modules.calls.domain.board import TaskState
from app.modules.calls.services.agent_coordinator import AgentCoordinator
from app.modules.calls.services.coordinator import Handled, Say, Turn
from app.modules.calls.services.agents import CallAgents
from app.modules.calls.services.signals import (
    AgentSignal,
    Failed,
    Finished,
    Relay,
    RunStarted,
    Shown,
    TaskUpdate,
    Working,
)
from app.modules.calls.services.gate import Route
from app.modules.calls.services.session import CallLimits, CallSession, CallStats
from app.modules.calls.services.transcript import Transcript

pytestmark = pytest.mark.unit


class Caller:
    def __init__(self) -> None:
        self.inbox: asyncio.Queue[bytes | str | None] = asyncio.Queue()
        self.frames: list[dict[str, object]] = []
        self.audio: list[bytes] = []

    async def send_bytes(self, data: bytes) -> None:
        self.audio.append(data)

    async def send_text(self, data: str) -> None:
        self.frames.append(json.loads(data))

    async def receive_message(self) -> bytes | str | None:
        return await self.inbox.get()

    def of(self, kind: str) -> list[dict[str, object]]:
        return [frame for frame in self.frames if frame["type"] == kind]


class Voice:
    output_sample_rate = 24_000

    def __init__(self) -> None:
        self.out: asyncio.Queue[VoiceEvent] = asyncio.Queue()
        self.heard: list[bytes] = []
        self.injected: list[tuple[str, Inject]] = []

    async def open(self) -> None: ...

    async def push_audio(self, pcm: bytes) -> None:
        self.heard.append(pcm)

    async def inject(self, text: str, mode: Inject) -> None:
        self.injected.append((text, mode))

    async def events(self) -> AsyncIterator[VoiceEvent]:
        while True:
            event = await self.out.get()
            yield event
            if isinstance(event, EngineClosed):
                return

    async def close(self) -> None: ...


class Agents:
    call_id = uuid4()

    def __init__(self, canvas: list[CanvasItem] | None = None) -> None:
        self.turns: list[str] = []
        self.notes: list[str] = []
        self.recorded: list[str] = []
        self.started = False
        self.working = False
        self.restored: list[TaskUpdate] = []
        self.signals_in: asyncio.Queue[AgentSignal] = asyncio.Queue()
        self._canvas = canvas or []

    async def start(self) -> list[TaskUpdate]:
        self.started = True
        return self.restored

    async def still_working(self) -> bool:
        return self.working

    async def send_turn(self, content: str) -> None:
        self.turns.append(content)

    async def record(self, transcript: str) -> None:
        self.recorded.append(transcript)

    async def canvas(self) -> list[CanvasItem]:
        return self._canvas

    async def note(self, text: str) -> None:
        self.notes.append(text)

    async def signals(self) -> AsyncIterator[AgentSignal]:
        while True:
            yield await self.signals_in.get()


class Gate:
    """Answers from a script, and remembers what it was asked."""

    def __init__(self, answers: dict[str, Route]) -> None:
        self.answers = answers
        self.asked: list[str] = []
        self.statuses: list[str] = []

    async def __call__(self, turn: str, recent: Sequence[str], status: str) -> Route:
        self.asked.append(turn)
        self.statuses.append(status)
        return self.answers.get(turn, Route.TEAM)


#: A chart shown the way any run shows one: a `show` widget given data, with
#: the line the voice is told about it as its `fallback`.
CHART: dict[str, object] = {
    "type": "WIDGET",
    "path": "/skills/lemma-widget/library/show/chart.html",
    "data": {"title": "Venue prices", "spec": {"mark": "bar"}},
    "fallback": "nightly rate by venue",
}


def _gate(answers: dict[str, Route]) -> Gate:
    return Gate(answers)


def _session(caller: Caller, voice: Voice, agents: Agents, gate) -> CallSession:
    return CallSession(
        socket=caller,
        engine=voice,  # type: ignore[arg-type]
        agents=agents,  # type: ignore[arg-type]
        coordinator=AgentCoordinator(team=agents, gate=gate),
        limits=CallLimits(max_seconds=30, quiet_window_ms=0),
    )


async def _until(condition, *, within: float = 2.0) -> None:
    """Let the session's tasks run until ``condition`` holds."""
    async with asyncio.timeout(within):
        while not condition():
            await asyncio.sleep(0)


async def test_chit_chat_waits_and_rides_along_with_the_next_real_request() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    gate = _gate({"hey there": Route.VOICE})
    session = _session(caller, voice, agents, gate)
    running = asyncio.create_task(session.run())
    await voice.out.put(Heard("hey there", final=True))
    await voice.out.put(Said("Hi! What can I do?", final=True))
    await _until(lambda: "hey there" in gate.asked)
    assert agents.turns == []
    await voice.out.put(Heard("plan a Goa offsite for twelve", final=True))
    await _until(lambda: agents.turns)
    assert len(agents.turns) == 1
    turn = agents.turns[0]
    assert turn.startswith("[caller] plan a Goa offsite for twelve")
    # Labelled for what they are: said on the call, never sent to the agents
    # -- not "already handled", which marked a misrouted request done.
    assert "Said on the call since your last turn (not sent to you)" in turn
    assert "Caller: hey there" in turn and "Voice: Hi! What can I do?" in turn
    caller.inbox.put_nowait(None)
    await running
    assert session.transcript().splitlines()[0] == "Caller: hey there"


async def test_the_voice_may_say_a_request_is_in_hand_only_once_it_reached_the_team() -> (
    None
):
    # The dev symptom: "I'm looking that up" while nothing ran. The voice is
    # told a request was passed on only when it was, and never for a turn
    # kept for the voice alone.
    caller, voice, agents = Caller(), Voice(), Agents()
    gate = _gate({"how are you": Route.VOICE})
    running = asyncio.create_task(_session(caller, voice, agents, gate).run())
    await voice.out.put(Heard("how are you", final=True))
    await _until(lambda: "how are you" in gate.asked)
    await voice.out.put(Heard("find the q3 report", final=True))
    await _until(lambda: agents.turns and voice.injected)
    caller.inbox.put_nowait(None)
    await running
    passed = [text for text, _ in voice.injected if "Passed on" in text]
    assert passed == [
        (
            '[team] Passed on to your team: "find the q3 report". You may now '
            "tell the person it is being looked into."
        )
    ]


async def test_microphone_audio_reaches_the_voice_unless_muted_and_its_audio_reaches_the_caller() -> (
    None
):
    caller, voice, agents = Caller(), Voice(), Agents()
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    caller.inbox.put_nowait(b"\x01\x02")
    caller.inbox.put_nowait(json.dumps({"type": "mute", "muted": True}))
    caller.inbox.put_nowait(b"\x03\x04")
    await voice.out.put(AudioOut(b"\x05\x06", 24_000))
    await _until(lambda: caller.audio)
    # The caller's frames are taken in order, so once `end` ends the call,
    # everything sent before it has been handled.
    caller.inbox.put_nowait(json.dumps({"type": "end"}))
    await running
    assert voice.heard == [b"\x01\x02"]
    assert caller.audio == [b"\x05\x06"]


async def test_relays_are_known_at_once_or_spoken_at_the_next_pause() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    await agents.signals_in.put(Relay("research started", "context"))
    await agents.signals_in.put(Relay("three venues found", "when_idle"))
    await voice.out.put(AudioOut(b"\x00\x00", 24_000))  # the voice is mid-sentence
    await _until(lambda: voice.injected and caller.audio)
    assert voice.injected[0] == ("[team] research started", Inject.CONTEXT)
    await voice.out.put(TurnDone())
    await _until(lambda: ("[team] three venues found", Inject.SPEAK) in voice.injected)
    caller.inbox.put_nowait(None)
    await running


async def test_what_is_shown_goes_to_the_screen_and_the_voice_is_told_what_is_on_it() -> (
    None
):
    caller, voice = Caller(), Voice()
    earlier = CanvasItem(
        conversation_id=uuid4(),
        tool_call_id="t-0",
        tool_name="display_resource",
        args={"type": "FILE", "path": "/me/plan.pdf"},
        result={"success": True},
        shown_at=__import__("datetime").datetime.now(),
    )
    agents = Agents(canvas=[earlier])
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    child: UUID = uuid4()
    await agents.signals_in.put(
        Shown(
            conversation_id=child,
            tool_call_id="t-1",
            tool_name="display_resource",
            args=CHART,
            result={"success": True, "item_id": "t-1"},
        )
    )
    await agents.signals_in.put(Working(running=True))
    await agents.signals_in.put(Working(running=True))
    # Signals are handled in order: once this one lands, so have the rest.
    await agents.signals_in.put(Relay("done", "context"))
    await _until(lambda: ("[team] done", Inject.CONTEXT) in voice.injected)
    items = caller.of("canvas.item")
    assert [item.get("replay") for item in items] == [True, None]
    assert items[1]["item"] == {
        "conversation_id": str(child),
        "tool_call_id": "t-1",
        "tool_name": "display_resource",
        "args": CHART,
        "result": {"success": True, "item_id": "t-1"},
    }
    assert (
        "[canvas] Now on the person's screen: Venue prices -- nightly rate by venue",
        Inject.CONTEXT,
    ) in voice.injected
    assert caller.of("work") == [{"type": "work", "running": True}]
    # The voice is told the team is working, once for the one change.
    assert [t for t, _ in voice.injected if "working on it" in t] == [
        "[team] Your team is working on it right now."
    ]
    # The person paging back to the earlier file is told to the voice.
    caller.inbox.put_nowait(json.dumps({"type": "canvas.focus", "tool_call_id": "t-0"}))
    failed = json.dumps(
        {"type": "canvas.render_failed", "tool_call_id": "t-1", "error": "Parse error"}
    )
    # Reported twice, as a screen redrawing on reconnect would: told once.
    caller.inbox.put_nowait(failed)
    caller.inbox.put_nowait(failed)
    caller.inbox.put_nowait(json.dumps({"type": "end"}))
    await running
    assert len(agents.turns) == 1
    assert (
        "[canvas] The person is looking at: plan.pdf",
        Inject.CONTEXT,
    ) in voice.injected
    assert "'Venue prices' could not be drawn" in agents.turns[0]


async def test_a_voice_that_drops_ends_the_call_with_its_reason() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    session = _session(caller, voice, agents, _gate({}))
    running = asyncio.create_task(session.run())
    await voice.out.put(
        EngineClosed("The voice connection dropped. Please call again.")
    )
    await running
    assert caller.of("ended") == [
        {"type": "ended", "reason": "The voice connection dropped. Please call again."}
    ]


async def test_a_request_the_agents_never_got_is_not_promised() -> None:
    caller, voice = Caller(), Voice()

    class Failing(Agents):
        async def send_turn(self, content: str) -> None:
            raise ConnectionError("database unavailable")

    agents = Failing()
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    await voice.out.put(Heard("book the cheapest one", final=True))
    await _until(lambda: voice.injected and agents.notes)
    assert "book the cheapest one" in agents.notes[0]
    assert (
        voice.injected and "did not receive the last request" in voice.injected[-1][0]
    )
    caller.inbox.put_nowait(None)
    await running


def test_the_session_takes_call_agents() -> None:
    # The stand-in above mirrors these; a renamed method should fail here first.
    for name in (
        "start",
        "still_working",
        "send_turn",
        "record",
        "note",
        "canvas",
        "signals",
    ):
        assert hasattr(CallAgents, name)


async def test_a_turn_heard_while_another_is_routed_is_not_called_handled() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    release = asyncio.Event()

    class Slow(Gate):
        async def __call__(
            self, turn: str, recent: Sequence[str], status: str
        ) -> Route:
            self.asked.append(turn)
            if turn == "find venues":
                await release.wait()
            return Route.TEAM

    running = asyncio.create_task(_session(caller, voice, agents, Slow({})).run())
    await voice.out.put(Heard("find venues", final=True))
    await voice.out.put(Heard("and flights too", final=True))
    await _until(lambda: len(caller.of("transcript")) == 2)
    release.set()
    await _until(lambda: len(agents.turns) == 2)
    first, second = agents.turns
    # The second request was not sent to the agents as already handled
    # context of the first: it arrives as its own turn.
    assert "and flights too" not in first
    assert second.startswith("[caller] and flights too")
    caller.inbox.put_nowait(None)
    await running


def test_a_canvas_item_whose_data_is_json_text_is_described_by_its_title() -> None:
    from app.modules.calls.services.narration import describe

    args = {"type": "WIDGET", "data": json.dumps({"title": "Venues"})}
    assert describe(args)[0] == "Venues"


async def test_a_call_counts_the_audio_and_turns_it_carried() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    session = _session(caller, voice, agents, _gate({"hello": Route.VOICE}))
    running = asyncio.create_task(session.run())
    caller.inbox.put_nowait(b"\x00" * 640)
    caller.inbox.put_nowait(json.dumps({"type": "mute", "muted": True}))
    caller.inbox.put_nowait(b"\x00" * 640)  # muted: not counted
    await voice.out.put(Heard("hello", final=True))
    await voice.out.put(Said("Hi there.", final=True))
    await _until(lambda: session.stats.voice_lines)
    caller.inbox.put_nowait(json.dumps({"type": "text", "text": "and Pune?"}))
    caller.inbox.put_nowait(json.dumps({"type": "end"}))
    await running
    # A typed turn is a turn too.
    assert session.stats == CallStats(audio_in_bytes=640, caller_turns=2, voice_lines=1)


async def test_a_resumed_call_tells_the_voice_what_the_screen_shows() -> None:
    # On dev the voice said the match scores were on the screen after a
    # reconnect that showed nothing. The replayed screen and what the voice
    # believes it shows have to be the same thing.
    from datetime import datetime

    def shown(call_id: str, name: str, fallback: str) -> CanvasItem:
        return CanvasItem(
            conversation_id=uuid4(),
            tool_call_id=call_id,
            tool_name="display_resource",
            args={"type": "WIDGET", "name": name, "fallback": fallback},
            result={"success": True},
            shown_at=datetime.now(),
        )

    caller, voice = Caller(), Voice()
    agents = Agents(
        canvas=[
            shown("a", "Fixtures", "This week's fixtures"),
            shown("b", "Scores", "India 2-0 up in NZ"),
        ]
    )
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    await _until(lambda: voice.injected)
    caller.inbox.put_nowait(None)
    await running
    replayed = [f for f in caller.frames if f.get("type") == "canvas.item"]
    assert [f["item"]["tool_call_id"] for f in replayed] == ["a", "b"]
    [(note, mode)] = voice.injected
    assert mode is Inject.CONTEXT
    assert "screen shows: Scores -- India 2-0 up in NZ" in note
    assert "page back to: Fixtures" in note


def test_a_resumed_voice_is_told_what_was_said_most_recent_kept() -> None:
    from app.modules.calls.domain.voice_brief import voice_brief

    earlier = "Caller: hello\n" + "x" * 10_000 + "\nVoice: India won by 4 wickets"
    brief = voice_brief(teammate="Ria", pod="Personal", earlier=earlier)
    assert "This call is being resumed" in brief
    assert "India won by 4 wickets" in brief
    assert "Caller: hello" not in brief  # the oldest is what is cut
    assert "being resumed" not in voice_brief(teammate="Ria", pod="Personal")


async def test_a_request_the_team_cannot_take_says_why_instead_of_asking_again() -> (
    None
):
    # On dev the coordinator ran on another member's own Claude Code: every
    # turn was refused, and the voice -- told only that the request was lost --
    # asked the person to repeat themselves for the whole call.
    from app.core.domain.errors import DomainError

    caller, voice = Caller(), Voice()
    reason = "This Lemma runs on Deepak's own Claude Code, which only they can use."

    class Refusing(Agents):
        async def send_turn(self, content: str) -> None:
            raise DomainError(reason, code="runtime_profile_not_shareable")

    agents = Refusing()
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    await voice.out.put(Heard("what has the factory done this week", final=True))
    await _until(lambda: agents.notes)
    await voice.out.put(Heard("are you there", final=True))
    await _until(lambda: len(voice.injected) == 2)
    caller.inbox.put_nowait(None)
    await running
    # Written into the conversation to read later -- once, not per turn.
    assert len(agents.notes) == 1 and reason in agents.notes[0]
    note = voice.injected[0][0]
    assert reason in note
    assert "say it again" not in note and "Do not ask them to repeat" in note
    assert {"type": "notice", "text": reason} in caller.frames


async def test_a_failed_run_is_said_at_once_shown_and_kept_in_the_chat() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    await agents.signals_in.put(Failed(reason="The usage limit is reached."))
    await _until(
        lambda: any(mode is Inject.SPEAK for _, mode in voice.injected) and agents.notes
    )
    caller.inbox.put_nowait(None)
    await running
    [spoken] = [text for text, mode in voice.injected if mode is Inject.SPEAK]
    assert "failed: The usage limit is reached." in spoken
    assert {"type": "notice", "text": "The usage limit is reached."} in caller.frames
    assert "The usage limit is reached." in agents.notes[0]


async def test_a_run_that_ends_without_a_word_still_reaches_the_person() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    await agents.signals_in.put(Finished(answer="Three venues; Goa Palms is cheapest."))
    await _until(lambda: any(mode is Inject.SPEAK for _, mode in voice.injected))
    caller.inbox.put_nowait(None)
    await running
    [spoken] = [text for text, mode in voice.injected if mode is Inject.SPEAK]
    assert spoken == "[team] Your team finished: Three venues; Goa Palms is cheapest."


async def test_a_replayed_item_is_not_drawn_twice_or_reported_broken_again() -> None:
    from datetime import datetime

    caller, voice = Caller(), Voice()
    replayed = CanvasItem(
        conversation_id=uuid4(),
        tool_call_id="old",
        tool_name="display_resource",
        args=CHART,
        result={"success": True},
        shown_at=datetime.now(),
    )
    agents = Agents(canvas=[replayed])
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    # The same item arriving on the stream after the replay read it.
    await agents.signals_in.put(
        Shown(
            conversation_id=replayed.conversation_id,
            tool_call_id="old",
            tool_name="display_resource",
            args=CHART,
            result={"success": True},
        )
    )
    await agents.signals_in.put(Relay("marker", "context"))
    await _until(lambda: ("[team] marker", Inject.CONTEXT) in voice.injected)
    caller.inbox.put_nowait(
        json.dumps(
            {"type": "canvas.render_failed", "tool_call_id": "old", "error": "x"}
        )
    )
    caller.inbox.put_nowait(json.dumps({"type": "end"}))
    await running
    assert agents.started
    assert len(caller.of("canvas.item")) == 1
    assert agents.turns == []


async def test_a_loop_that_fails_ends_the_call_with_a_reason() -> None:
    caller, voice = Caller(), Voice()

    class Broken(Agents):
        async def signals(self) -> AsyncIterator[AgentSignal]:
            raise RuntimeError("stream gone")
            yield  # pragma: no cover

    session = _session(caller, voice, Broken(), _gate({}))
    await session.run()
    assert caller.of("ended") == [
        {"type": "ended", "reason": "Something went wrong on the call."}
    ]


async def test_a_call_held_elsewhere_ends_here() -> None:
    class Lost:
        async def still_held(self) -> bool:
            return False

    caller, voice, agents = Caller(), Voice(), Agents()
    session = CallSession(
        socket=caller,
        engine=voice,  # type: ignore[arg-type]
        agents=agents,  # type: ignore[arg-type]
        coordinator=AgentCoordinator(team=agents, gate=_gate({})),
        limits=CallLimits(max_seconds=30, quiet_window_ms=0),
        holding=Lost(),
        guard_seconds=0.01,
    )
    await session.run()
    assert session.end_reason == "This call continued somewhere else."


async def test_the_transcript_is_written_as_the_call_goes_and_the_rest_at_its_end() -> (
    None
):
    caller, voice, agents = Caller(), Voice(), Agents()
    session = _session(caller, voice, agents, _gate({}))
    running = asyncio.create_task(session.run())
    for index in range(9):
        await voice.out.put(Said(f"line {index}", final=True))
    await _until(lambda: agents.recorded and session.stats.voice_lines == 9)
    caller.inbox.put_nowait(None)
    await running
    await session.flush(final=True)
    first, rest = agents.recorded
    assert first.startswith("Said on the call -- by the person and the voice")
    assert "Voice: line 0" in first and "Voice: line 7" in first
    assert "Voice: line 8" in rest and "line 0" not in rest


async def test_a_transcript_chunk_that_failed_to_write_is_written_at_the_end() -> None:
    class FlakyStore(Agents):
        def __init__(self) -> None:
            super().__init__()
            self.failed = False

        async def record(self, transcript: str) -> None:
            if not self.failed:
                self.failed = True
                raise ConnectionError("database unavailable")
            await super().record(transcript)

    caller, voice, agents = Caller(), Voice(), FlakyStore()
    session = _session(caller, voice, agents, _gate({}))
    running = asyncio.create_task(session.run())
    for index in range(9):
        await voice.out.put(Said(f"line {index}", final=True))
    await _until(lambda: agents.failed and session.stats.voice_lines == 9)
    caller.inbox.put_nowait(None)
    await running
    await session.flush(final=True)
    # The failed first chunk, then the rest: nothing said is lost.
    first, rest = agents.recorded
    assert "Voice: line 0" in first and "Voice: line 7" in first
    assert "Voice: line 8" in rest


async def test_a_transcript_write_cancelled_before_it_ran_is_written_at_the_end() -> (
    None
):
    recorded: list[str] = []

    async def record(text: str) -> None:
        recorded.append(text)

    transcript = Transcript(record)
    transcript.lines.extend(f"Voice: line {index}" for index in range(9))
    # The session's drain cancels a write it spawned; here, before it ran.
    write = asyncio.create_task(transcript.write(transcript.take(final=False)))
    write.cancel()
    with pytest.raises(asyncio.CancelledError):
        await write
    await transcript.flush(final=True)
    assert len(recorded) == 1
    assert "Voice: line 0" in recorded[0] and "Voice: line 8" in recorded[0]


async def test_every_run_on_the_call_is_sent_to_the_screen_to_follow() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    await agents.signals_in.put(Working(running=True))
    await agents.signals_in.put(RunStarted(agent_run_id="r1"))
    await agents.signals_in.put(RunStarted(agent_run_id="r2"))
    await _until(lambda: len(caller.of("run")) == 2)
    assert caller.of("run") == [
        {"type": "run", "agent_run_id": "r1"},
        {"type": "run", "agent_run_id": "r2"},
    ]
    caller.inbox.put_nowait(None)
    await running


async def test_a_run_the_streams_never_announced_is_found_by_the_recheck(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.calls.services import session as session_module

    monkeypatch.setattr(session_module, "_WORKING_RECHECK_SECONDS", 0.0)
    caller, voice, agents = Caller(), Voice(), Agents()
    agents.working = True
    session = CallSession(
        socket=caller,
        engine=voice,  # type: ignore[arg-type]
        agents=agents,  # type: ignore[arg-type]
        coordinator=AgentCoordinator(team=agents, gate=_gate({})),
        limits=CallLimits(max_seconds=30, quiet_window_ms=0),
        guard_seconds=0.01,
    )
    running = asyncio.create_task(session.run())
    await _until(lambda: {"type": "work", "running": True} in caller.of("work"))
    agents.working = False
    await _until(lambda: {"type": "work", "running": False} in caller.of("work"))
    caller.inbox.put_nowait(None)
    await running


async def test_the_chat_beside_the_call_is_told_when_the_call_writes_into_it() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    session = _session(caller, voice, agents, _gate({}))
    running = asyncio.create_task(session.run())
    for index in range(9):
        await voice.out.put(Said(f"line {index}", final=True))
    await _until(lambda: agents.recorded and caller.of("chat"))
    caller.inbox.put_nowait(None)
    await running


class Scripted:
    """A coordinator that answers every turn alike and says what it is told
    to of each report: the session's side of the contract, nothing else."""

    def __init__(self, handled: Handled, says: Sequence[Say] = ()) -> None:
        self.handled = handled
        self.says = says
        self.turns: list[Turn] = []
        self.reports: list[tuple[TaskUpdate, str]] = []
        self.repairs: list[tuple[str, UUID | None]] = []

    async def take(self, turn: Turn) -> Handled:
        self.turns.append(turn)
        return self.handled

    async def repair(self, text: str, *, owner: UUID | None) -> None:
        self.repairs.append((text, owner))

    async def reported(
        self, update: TaskUpdate, *, label: str, status: str, recent: Sequence[str]
    ) -> Sequence[Say]:
        self.reports.append((update, label))
        return self.says


def _with(caller: Caller, voice: Voice, agents: Agents, coordinator) -> CallSession:
    return CallSession(
        socket=caller,
        engine=voice,  # type: ignore[arg-type]
        agents=agents,  # type: ignore[arg-type]
        coordinator=coordinator,
        limits=CallLimits(max_seconds=30, quiet_window_ms=0),
    )


async def test_the_voice_and_the_gate_are_told_what_each_task_is_doing() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    gate = _gate({"is the flight search done": Route.VOICE})
    running = asyncio.create_task(_session(caller, voice, agents, gate).run())
    flights = uuid4()
    await agents.signals_in.put(
        TaskUpdate(flights, TaskState.WORKING, label="Find flights to Goa")
    )
    await agents.signals_in.put(
        TaskUpdate(flights, TaskState.DONE, report="Indigo at 6:10, 4.2k each.")
    )
    done = '"Find flights to Goa": done: Indigo at 6:10, 4.2k each.'
    await _until(lambda: any(done in text for text, _ in voice.injected))
    note = next(text for text, _ in voice.injected if done in text)
    assert (note, Inject.CONTEXT) in voice.injected
    # The status question is judged against the same note, so it can stay
    # with the voice, which already has the answer.
    await voice.out.put(Heard("is the flight search done", final=True))
    await _until(lambda: gate.statuses)
    assert done in gate.statuses[0]
    assert agents.turns == []
    caller.inbox.put_nowait(None)
    await running


async def test_a_finished_task_is_said_as_its_coordinator_decides() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    coordinator = Scripted(
        Handled.PASSED_ON, says=[Say('"Weather" is done: sunny, 31.', "when_idle")]
    )
    running = asyncio.create_task(_with(caller, voice, agents, coordinator).run())
    task = uuid4()
    await agents.signals_in.put(TaskUpdate(task, TaskState.WORKING, label="Weather"))
    await agents.signals_in.put(TaskUpdate(task, TaskState.DONE, report="sunny, 31"))
    said = ('[team] "Weather" is done: sunny, 31.', Inject.SPEAK)
    await _until(lambda: said in voice.injected)
    assert [(update.state, label) for update, label in coordinator.reports] == [
        (TaskState.DONE, "Weather")
    ]
    caller.inbox.put_nowait(None)
    await running


async def test_an_unclear_request_is_asked_about_not_promised() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    coordinator = Scripted(Handled.CLARIFY)
    running = asyncio.create_task(_with(caller, voice, agents, coordinator).run())
    await voice.out.put(Heard("hey", final=True))
    await voice.out.put(Heard("cancel it", final=True))
    await _until(lambda: len(coordinator.turns) == 2)
    await _until(lambda: any("Not passed on yet" in text for text, _ in voice.injected))
    assert not any("Passed on to your team" in text for text, _ in voice.injected)
    # Nothing reached the team, so what was said still goes with the next turn.
    assert coordinator.turns[1].unsent == ["Caller: hey"]
    caller.inbox.put_nowait(None)
    await running


async def test_nothing_running_means_no_task_is_still_shown_working() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    running = asyncio.create_task(_session(caller, voice, agents, _gate({})).run())
    task = uuid4()
    await agents.signals_in.put(TaskUpdate(task, TaskState.WORKING, label="Weather"))
    await agents.signals_in.put(Working(running=True))
    # The task's end was lost; the call hears only that nothing runs.
    await agents.signals_in.put(Working(running=False))
    await _until(lambda: any('"Weather": done' in text for text, _ in voice.injected))
    caller.inbox.put_nowait(None)
    await running


async def test_a_task_read_back_on_reconnect_is_listed_not_reported_again() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    coordinator = Scripted(Handled.PASSED_ON, says=[Say("again", "now")])
    running = asyncio.create_task(_with(caller, voice, agents, coordinator).run())
    task = uuid4()
    await agents.signals_in.put(
        TaskUpdate(task, TaskState.DONE, label="Weather", report="sunny", restored=True)
    )
    await _until(lambda: any('"Weather": done: sunny' in t for t, _ in voice.injected))
    await voice.out.put(Heard("and tomorrow?", final=True))
    await _until(lambda: coordinator.turns)
    assert [view.label for view in coordinator.turns[0].tasks] == ["Weather"]
    assert coordinator.reports == []
    caller.inbox.put_nowait(None)
    await running


async def test_a_request_that_did_not_reach_the_team_keeps_what_was_said() -> None:
    caller, voice = Caller(), Voice()

    class Flaky(Agents):
        async def send_turn(self, content: str) -> None:
            if not self.notes:
                raise ConnectionError("database unavailable")
            await super().send_turn(content)

    agents = Flaky()
    gate = _gate({"for twelve people": Route.VOICE})
    running = asyncio.create_task(_session(caller, voice, agents, gate).run())
    await voice.out.put(Heard("for twelve people", final=True))
    await voice.out.put(Heard("find flights", final=True))
    await _until(lambda: agents.notes)
    await voice.out.put(Heard("find flights to Goa", final=True))
    await _until(lambda: agents.turns)
    # Said again, it carries what the lost one would have.
    assert "Caller: for twelve people" in agents.turns[0]
    caller.inbox.put_nowait(None)
    await running


async def test_a_broken_item_is_reported_to_whoever_showed_it() -> None:
    caller, voice, agents = Caller(), Voice(), Agents()
    coordinator = Scripted(Handled.PASSED_ON)
    running = asyncio.create_task(_with(caller, voice, agents, coordinator).run())
    worker = uuid4()
    await agents.signals_in.put(
        Shown(
            conversation_id=worker,
            tool_call_id="item-1",
            tool_name="display_resource",
            args=CHART,
            result={"success": True},
        )
    )
    await _until(lambda: caller.of("canvas.item"))
    caller.inbox.put_nowait(
        json.dumps(
            {"type": "canvas.render_failed", "tool_call_id": "item-1", "error": "x"}
        )
    )
    await _until(lambda: coordinator.repairs)
    [(text, owner)] = coordinator.repairs
    assert owner == worker and "Venue prices" in text
    caller.inbox.put_nowait(None)
    await running


async def test_the_first_turn_after_a_takeover_is_routed_with_the_tasks_read_back() -> (
    None
):
    caller, voice, agents = Caller(), Voice(), Agents()
    task = uuid4()
    agents.restored = [
        TaskUpdate(task, TaskState.WORKING, label="Flights to Goa", restored=True)
    ]
    coordinator = Scripted(Handled.PASSED_ON)
    running = asyncio.create_task(_with(caller, voice, agents, coordinator).run())
    # Said at once: the board has it before any signal is read.
    await voice.out.put(Heard("is that done yet", final=True))
    await _until(lambda: coordinator.turns)
    assert [view.label for view in coordinator.turns[0].tasks] == ["Flights to Goa"]
    assert any('"Flights to Goa": still working' in t for t, _ in voice.injected)
    caller.inbox.put_nowait(None)
    await running
