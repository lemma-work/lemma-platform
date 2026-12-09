"""What the person's screen shows: the call's canvas, as this connection drew it.

Pure bookkeeping: which items this connection put up, which of those were
replayed from before it connected, and each item's title, so the voice can be
told what the person is looking at and a broken item is reported once.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from pydantic import JsonValue

from app.modules.agent.contracts.calls import CanvasItem
from app.modules.calls.services import narration
from app.modules.calls.services.signals import Shown

type Frame = dict[str, JsonValue]


class Screen:
    def __init__(self) -> None:
        self._titles: dict[str, str] = {}
        #: The conversation that showed each item: where a repair goes.
        self._owners: dict[str, UUID] = {}
        #: Canvas items this connection has put on the screen.
        self._on_canvas: set[str] = set()
        #: Of those, the ones replayed from before it connected.
        self._replayed: set[str] = set()
        self._failures_reported: set[str] = set()

    def title(self, item: str) -> str:
        return self._titles.get(item, "")

    def show(self, shown: Shown) -> tuple[Frame, str] | None:
        """The frame that draws it and what the voice is told, or None when it
        is up already: replayed, then heard again on the stream it was shown on."""
        if shown.tool_call_id in self._on_canvas:
            return None
        self._on_canvas.add(shown.tool_call_id)
        title, caption = narration.describe(shown.args)
        self._titles[shown.tool_call_id] = title
        self._owners[shown.tool_call_id] = shown.conversation_id
        frame: Frame = {"type": "canvas.item", "item": shown.as_frame()}
        return frame, narration.now_on_screen(title, caption)

    def replay(self, items: Sequence[CanvasItem]) -> tuple[list[Frame], str | None]:
        """A reconnecting caller's canvas as it stands, and what the voice is
        told the screen now shows: the newest item, with the rest a page back."""
        frames: list[Frame] = []
        described: list[tuple[str, str]] = []
        for item in items:
            shown = Shown(
                conversation_id=item.conversation_id,
                tool_call_id=item.tool_call_id,
                tool_name=item.tool_name,
                args=item.args,
                result=item.result,
            )
            title, caption = narration.describe(shown.args)
            self._titles[item.tool_call_id] = title
            self._owners[item.tool_call_id] = item.conversation_id
            self._on_canvas.add(item.tool_call_id)
            self._replayed.add(item.tool_call_id)
            described.append((title, caption))
            frames.append(
                {"type": "canvas.item", "item": shown.as_frame(), "replay": True}
            )
        return frames, narration.on_screen(described) if described else None

    def failed_to_draw(self, item: str) -> tuple[str, UUID | None] | None:
        """An item the person's screen could not draw: its title and who
        showed it -- once,
        and never for one replayed from before this connection: that one was
        reported when it was first drawn, and each reconnect would otherwise
        start another run for it."""
        if not item or item in self._failures_reported or item in self._replayed:
            return None
        self._failures_reported.add(item)
        return self._titles.get(item, "an item"), self._owners.get(item)
