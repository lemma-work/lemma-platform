"""Telegram surface adapter."""

from __future__ import annotations

from app.modules.agent_surfaces.domain.groups import ParsedGroupUpdate
from app.modules.agent_surfaces.domain.line_changes import ParsedLineChange
from app.modules.agent_surfaces.platforms.telegram.line_changes import (
    telegram_line_changes,
)
from app.modules.agent_surfaces.platforms.telegram.membership import (
    group_membership_updates,
)

from app.modules.agent_surfaces.platforms.telegram.addressing import (
    addressed_to_this_bot,
    mention_is_provisional,
)

from app.modules.agent_surfaces.platforms.common import platform_transport_errors

from app.modules.agent_surfaces.domain.models import ProgressHandle

from app.modules.agent_surfaces.domain.credentials import SurfaceCredentials

from typing import Any

from app.modules.agent_surfaces.domain.entities import (
    ParsedInboundSurfaceEvent,
    ParsedSurfaceInteraction,
    ParsedSurfaceLifecycleEvent,
)
from app.modules.agent_surfaces.platforms.telegram.membership import (
    joined_group_event,
)
from app.modules.agent_surfaces.domain.decision_card import (
    CardRetirement,
    DecisionCardHandle,
)
from app.modules.agent_surfaces.domain.envelope import PartDelivery
from app.modules.agent_surfaces.domain.models import (
    SurfaceApprovalRenderPlan,
    SurfaceContextMessage,
    SurfaceDisplayRenderPlan,
    SurfaceQuestionRenderPlan,
    SurfaceSenderProfile,
)
from app.modules.agent_surfaces.platforms.base import BaseSurfaceAdapter
from app.modules.agent_surfaces.platforms.telegram.callback_token_store import (
    CallbackTokenUnreadable,
    get_callback_token,
)
from app.core.log.log import get_logger
from app.modules.agent_surfaces.platforms.telegram.client import TelegramClient
from app.modules.agent_surfaces.platforms.telegram.message_experience import (
    retire_decision_card as retire_telegram_card,
)
from app.modules.agent_surfaces.platforms.telegram.parser import TelegramMessageParser
from app.modules.agent_surfaces.platforms.telegram.choice_cards import (
    OTHER_CALLBACK_VALUE,
)
from app.modules.agent_surfaces.platforms.telegram.service import (
    TelegramPlatformService,
)

logger = get_logger(__name__)

_CONTACT_REQUEST_MARKUP = {
    "keyboard": [
        [
            {
                "text": "Share my phone number",
                "request_contact": True,
            }
        ]
    ],
    "one_time_keyboard": True,
    "resize_keyboard": True,
}


def _tap_origin(
    payload: dict[str, Any], callback_query: dict[str, Any]
) -> dict[str, Any]:
    """Where the tap came from, and where an answer to it goes."""
    message = callback_query.get("message") or {}
    chat = message.get("chat") or {}
    from_user = callback_query.get("from") or {}
    chat_id = str(chat.get("id") or "").strip() or None
    thread_id = message.get("message_thread_id")
    return {
        "platform": "TELEGRAM",
        "external_channel_id": chat_id,
        "external_thread_id": str(thread_id) if thread_id is not None else chat_id,
        "external_user_id": str(from_user.get("id") or "").strip() or None,
        "reply_target": {"chat_id": chat_id} if chat_id else {},
        "dedup_id": str(callback_query.get("id") or "").strip() or None,
        "raw_payload": payload,
    }


def _interaction_from_token(
    stored: dict[str, Any] | None, origin: dict[str, Any]
) -> ParsedSurfaceInteraction:
    """What the stored token says the tap meant.

    Anything unreadable -- no token, no callback id, an ask_user answer with no
    header -- comes back as ``expired``, so the message path (a typed reply)
    takes over rather than the tap being silently dropped.
    """
    if not stored:
        return ParsedSurfaceInteraction(interaction_state="expired", **origin)
    action = str(stored.get("action") or "").strip()
    if action:
        return ParsedSurfaceInteraction(action=action, **origin)
    callback_id = str(stored.get("callback_id") or "").strip()
    if not callback_id:
        return ParsedSurfaceInteraction(interaction_state="expired", **origin)

    origin = {**origin, "callback_id": callback_id}
    decision = str(stored.get("decision") or "").strip()
    if decision:
        return ParsedSurfaceInteraction(approval_decision=decision, **origin)
    value = stored.get("value")
    if value == OTHER_CALLBACK_VALUE:
        return ParsedSurfaceInteraction(interaction_state="other", **origin)
    if not str(stored.get("header") or "").strip():
        return ParsedSurfaceInteraction(interaction_state="expired", **origin)
    return ParsedSurfaceInteraction(
        values={str(stored.get("header") or "").strip(): value}, **origin
    )


class TelegramSurfaceAdapter(BaseSurfaceAdapter):
    platform = "TELEGRAM"

    def __init__(self) -> None:
        self._parser = TelegramMessageParser()

    async def parse_inbound_event(
        self, payload: dict[str, Any], headers: dict[str, str] | None = None
    ) -> ParsedInboundSurfaceEvent | None:
        return self._parser.parse(payload, headers)

    def mention_is_provisional(self, event: ParsedInboundSurfaceEvent) -> bool:
        return mention_is_provisional(event)

    async def settle_mention(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        bot_user_id: str | None,
    ) -> ParsedInboundSurfaceEvent:
        """Settle it against the bot's own @username and id, from getMe.

        ``bot_user_id`` is not trusted for this: a surface records its bot's
        id once, and getMe is what Telegram says now. Best-effort: the event
        is returned unchanged when getMe cannot be asked.
        """
        del bot_user_id
        service = TelegramPlatformService(credentials)
        try:
            return addressed_to_this_bot(
                event,
                bot_username=await service.get_bot_username() or "",
                bot_user_id=await service.get_bot_user_id(),
            )
        except platform_transport_errors():
            logger.warning(
                "agent_surfaces.telegram.mention_unsettled.degraded", exc_info=True
            )
            return event

    def parse_group_updates(
        self, payload: dict[str, object]
    ) -> list[ParsedGroupUpdate]:
        return group_membership_updates(payload)

    def parse_line_changes(self, payload: dict[str, object]) -> list[ParsedLineChange]:
        return telegram_line_changes(payload, self._parser)

    async def parse_inbound_lifecycle(
        self, payload: dict[str, object], headers: dict[str, str] | None = None
    ) -> ParsedSurfaceLifecycleEvent | None:
        """The bot being added to a group, and who added it.

        Only the arrival: a bot leaving, being promoted, or a private chat's
        status changing all arrive as ``my_chat_member`` too, and none of them
        is somebody bringing the bot into a group.
        """
        del headers
        return joined_group_event(payload)

    async def fetch_sender_profile(
        self, *, credentials: SurfaceCredentials, event: ParsedInboundSurfaceEvent
    ) -> SurfaceSenderProfile | None:
        return await TelegramPlatformService(credentials).fetch_sender_profile(event)

    async def send_message(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        message: str,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        return await TelegramPlatformService(credentials).send_message(
            event, message, metadata
        )

    async def _render_resource(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        render_plan: SurfaceDisplayRenderPlan,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        return await TelegramPlatformService(credentials)._render_resource(
            event,
            render_plan,
            metadata,
        )

    async def _render_choices(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        question_plan: SurfaceQuestionRenderPlan,
        metadata: dict[str, Any] | None = None,
    ) -> bool | PartDelivery:
        return await TelegramPlatformService(credentials)._render_choices(
            event, question_plan, metadata
        )

    async def _render_decision(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        approval_plan: SurfaceApprovalRenderPlan,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        return await TelegramPlatformService(credentials)._render_decision(
            event, approval_plan, metadata
        )

    async def parse_inbound_interaction(
        self, payload: dict[str, Any], headers: dict[str, str] | None = None
    ) -> ParsedSurfaceInteraction | None:
        """Resolve an inline-keyboard tap into an ask_user answer or approval.

        The button's ``callback_data`` is a short token that resolves to the
        stored payload — either ``{callback_id, header, value}`` (ask_user) or
        ``{callback_id, decision}`` (request_approval). The "Other" sentinel and
        any unknown/expired token return ``None`` so the message path (typed
        reply) takes over instead.
        """
        del headers
        if not isinstance(payload, dict):
            return None
        callback_query = payload.get("callback_query")
        if not isinstance(callback_query, dict):
            return None
        token = str(callback_query.get("data") or "").strip()
        origin = _tap_origin(payload, callback_query)
        try:
            stored = await get_callback_token(token)
        except CallbackTokenUnreadable:
            logger.warning(
                "agent_surfaces.telegram.callback_token_unreadable.degraded",
                exc_info=True,
            )
            return ParsedSurfaceInteraction(interaction_state="unreadable", **origin)
        return _interaction_from_token(stored, origin)

    async def acknowledge_interaction(
        self,
        *,
        credentials: SurfaceCredentials,
        interaction: ParsedSurfaceInteraction,
        text: str | None = None,
        show_alert: bool = False,
        clear_actions: bool = False,
    ) -> None:
        await TelegramPlatformService(credentials).acknowledge_interaction(
            interaction,
            text=text,
            show_alert=show_alert,
            clear_actions=clear_actions,
        )

    async def retire_decision_card(
        self,
        *,
        credentials: SurfaceCredentials,
        handle: DecisionCardHandle,
        reason: CardRetirement = CardRetirement.SUPERSEDED,
    ) -> None:
        # The card's words stay as written and its keyboard goes, whatever
        # ended the pause: there is no message to rewrite a note into.
        del reason
        await retire_telegram_card(TelegramClient.from_credentials(credentials), handle)

    async def add_processing_indicator(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await TelegramPlatformService(credentials).add_processing_indicator(
            event, metadata
        )

    async def stream_progress(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        progress_text: str,
        progress_handle: ProgressHandle | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ProgressHandle | None:
        # Accepted and unused: Slack authors its stream under the agent's name,
        # Telegram edits a message the bot already owns. Declared because the
        # shared caller passes it to whichever adapter answers.
        del metadata
        return await TelegramPlatformService(credentials).stream_progress(
            event, progress_text, progress_handle
        )

    async def delete_sent_message(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        message_id: str,
    ) -> None:
        await TelegramPlatformService(credentials).delete_message(event, message_id)

    async def end_progress(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        progress_handle: ProgressHandle | None = None,
    ) -> None:
        await TelegramPlatformService(credentials).end_progress(event, progress_handle)

    async def download_attachment(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        attachment: dict[str, Any],
    ) -> tuple[bytes, str, str] | None:
        return await TelegramPlatformService(credentials).download_attachment_bytes(
            event, attachment
        )

    async def fetch_thread_context(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        limit: int = 15,
    ) -> list[SurfaceContextMessage]:
        # Telegram bots cannot read group history; the only context available is
        # the message this one replies to (delivered inline in the update).
        del credentials, limit
        message = (event.raw_payload or {}).get("message") or {}
        reply = message.get("reply_to_message") or {}
        text = (reply.get("text") or reply.get("caption") or "").strip()
        if not text:
            return []
        from_user = reply.get("from") or {}
        author = (
            from_user.get("username") or from_user.get("first_name") or ""
        ).strip() or None
        if from_user.get("is_bot") and not author:
            author = "Lemma"
        return [
            SurfaceContextMessage(
                author=author, text=text, ts=str(reply.get("date") or "") or None
            )
        ]

    async def _render_file(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        file_name: str,
        file_bytes: bytes,
        mime_type: str,
        caption: str | None = None,
    ) -> bool:
        return await TelegramPlatformService(credentials).send_file_bytes(
            event,
            file_name=file_name,
            file_bytes=file_bytes,
            mime_type=mime_type,
            caption=caption,
        )

    async def _render_voice(
        self,
        *,
        credentials: SurfaceCredentials,
        event: ParsedInboundSurfaceEvent,
        file_name: str,
        audio_bytes: bytes,
        mime: str,
        caption: str | None = None,
    ) -> bool:
        # Telegram renders a true voice bubble only via sendVoice (OGG/Opus);
        # sendAudio/sendDocument would attach it as a music/file instead.
        return await TelegramPlatformService(credentials).send_voice_bytes(
            event,
            file_name=file_name,
            audio_bytes=audio_bytes,
            mime_type=mime,
            caption=caption,
        )

    def unresolved_sender_reply(
        self, event: ParsedInboundSurfaceEvent
    ) -> tuple[str, dict[str, Any]] | None:
        # Telegram DMs can link the sender via a shared contact; ask for it
        # instead of pointing an unknown sender at the signup page. Once a
        # phone is known the default signup prompt applies.
        if not event.is_dm or event.sender_phone:
            return None
        if event.metadata.get("contact_shared_by_sender") is False:
            message = (
                "Please use the button below to share your own phone number so I can "
                "link your Telegram account."
            )
        else:
            message = (
                "Please share your phone number once so I can link your Telegram account "
                "to your Lemma user."
            )
        return message, {"reply_markup": _CONTACT_REQUEST_MARKUP}

    def linked_sender_confirmation(
        self, event: ParsedInboundSurfaceEvent
    ) -> tuple[str, dict[str, Any]] | None:
        # A bare contact-share update carries no message text; confirm the link
        # instead of starting an agent run on an empty prompt.
        if not event.metadata.get("contact_shared_by_sender"):
            return None
        if str(event.message_text or "").strip():
            return None
        return (
            "Your phone number is linked now. You can continue chatting with me here.",
            {"reply_markup": {"remove_keyboard": True}},
        )
