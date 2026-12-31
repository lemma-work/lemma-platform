"""Resend email surface operations (send + reply via the Resend API).

Resend is a system-credentialed email surface: outbound mail goes to the Resend
REST API, inbound mail arrives via a webhook (parsed by ``ResendInboundParser``).
Rendering and attachment handling reuse the shared email modules.
"""

from __future__ import annotations

from app.modules.agent_surfaces.domain.adapter_port import IDEMPOTENCY_KEY
from app.modules.contacts.contracts.outreach import (
    UNSUBSCRIBE_TOKEN_KEY,
    unsubscribe_headers,
)
from app.modules.agent_surfaces.domain.reply_targets import (
    EmailReplyTarget,
    reply_target_as,
)

import base64
from collections.abc import Mapping
from email.utils import formataddr
from typing import Any
from uuid import uuid4

import httpx

from app.core.config import reveal_secret
from app.modules.agent_surfaces.domain.credentials import (
    CredentialsLike,
    ResendCredentials,
)
from app.modules.agent_surfaces.platforms.common import assert_safe_api_base
from app.modules.agent_surfaces.platforms.outbound_http import outbound_http

from app.modules.agent_surfaces.domain.entities import ParsedInboundSurfaceEvent
from app.modules.agent_surfaces.domain.errors import AgentSurfaceValidationError
from app.modules.agent_surfaces.domain.models import (
    ColdEmailSendResult,
    SurfaceSenderProfile,
)
from app.modules.agent_surfaces.platforms.email_render import render_email_content
from app.modules.agent_surfaces.platforms.email_sender_identity import (
    sender_display_name,
)
from app.modules.agent_surfaces.platforms.delivery import (
    DeliveryClassification,
    RetryPolicy,
    with_retry,
)
from app.modules.agent_surfaces.platforms.email_text import reply_subject

_RESEND_API_BASE = "https://api.resend.com"

# A send can carry attachments of ~37 MB once base64-encoded (the platform cap is
# 40 MB on the wire), and httpx's default is five seconds for the whole request.
# The other Resend calls here use 30 s for a small JSON body; a send has to be
# given time to upload, or a large attachment timed out and the reply was lost.
_SEND_TIMEOUT = httpx.Timeout(120.0, connect=10.0)


def classify_resend_error(exc: Exception) -> DeliveryClassification:
    """Transient for 429 / 5xx / network errors; permanent for other 4xx.

    The same rule as the other platforms, over ``httpx`` -- Resend is a plain
    REST API, so a failed send arrives as ``HTTPStatusError`` from
    ``raise_for_status``.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 429 or status >= 500:
            return DeliveryClassification.TRANSIENT
        return DeliveryClassification.PERMANENT
    if isinstance(exc, httpx.RequestError):
        return DeliveryClassification.TRANSIENT
    return DeliveryClassification.PERMANENT


def _wants_full_width(metadata: Mapping[str, object] | None) -> bool:
    """Whether this send asked for a body that fills the window.

    Read off metadata rather than added to every signature between here and the
    caller, the same seam ``agent_display_name`` and ``attachments`` already
    travel on. A body is a readable 640px column unless somebody says
    otherwise, which is right for a reply and wrong for the occasional message
    whose whole point is a wide table or layout. Only a real ``True`` asks: the
    metadata is untyped, and ``bool("false")`` would drop the cap.
    """
    return (metadata or {}).get("full_width") is True


def _idempotency_key(metadata: dict[str, Any] | None) -> str | None:
    key = (metadata or {}).get(IDEMPOTENCY_KEY)
    return str(key) if key else None


def _unsubscribe_headers(
    metadata: dict[str, Any] | None, *, mailto: str | None
) -> dict[str, str]:
    """``List-Unsubscribe`` and one-click for an email to a contact: the send's
    metadata carries the token when the contact's rules let it through."""
    token = (metadata or {}).get(UNSUBSCRIBE_TOKEN_KEY)
    if not isinstance(token, str) or not token:
        return {}
    return unsubscribe_headers(token, mailto=mailto)


def _mail_headers(
    in_reply_to: str | None,
    references: list[str],
    extra: dict[str, str] | None,
) -> dict[str, str]:
    """The thread's headers, and whatever else the send carries
    (``List-Unsubscribe`` to a contact)."""
    headers = dict(extra or {})
    if in_reply_to:
        headers["In-Reply-To"] = in_reply_to
    if references:
        headers["References"] = " ".join(references)
    return headers


def _resend_retry_after(exc: Exception) -> float | None:
    if not isinstance(exc, httpx.HTTPStatusError):
        return None
    try:
        return float(exc.response.headers.get("retry-after") or "") or None
    except ValueError:
        return None


class ResendPlatformService:
    def __init__(self, credentials: CredentialsLike):
        resend = ResendCredentials.of(credentials)
        # Revealed into a service built for the call at hand.
        self._api_key = reveal_secret(resend.api_key) or ""
        self._from_address = resend.from_address or ""
        self._from_name = resend.from_name or "Lemma"
        self._api_base = resend.api_base_url or _RESEND_API_BASE
        self._retry_policy = RetryPolicy()

    def _sender_name(self, metadata: dict[str, Any] | None) -> str:
        """The display name for this send, from whatever the caller knew.

        Read off metadata rather than added to every signature between here and
        the push path (``notification_dispatch``): ``agent_display_name`` already travels that
        way for the chat platforms, and both send paths already forward the
        dict. ``email_sender_name`` is mail's own key and wins where it is set:
        it names the pod when the pod's assistant is writing, and a chat bot
        answering to the pod's name is not what that key is for. A caller that
        knows neither gets ``self._from_name`` back, which is what the header
        said before any of this existed. A present ``email_sender_name`` of
        ``None`` is an answer -- the pod's name could not be found -- and the
        chat name beside it is ``Lem``, which names no pod, so it does not stand
        in.
        """
        data = metadata or {}
        return sender_display_name(
            sender_name=(
                data["email_sender_name"]
                if "email_sender_name" in data
                else data.get("agent_display_name")
            ),
            product_name=self._from_name,
        )

    async def fetch_sender_profile(
        self, event: ParsedInboundSurfaceEvent
    ) -> SurfaceSenderProfile | None:
        email = (
            event.sender_email
            or reply_target_as(event, EmailReplyTarget).recipient_email
        )
        if not email:
            return None
        return SurfaceSenderProfile(
            external_user_id=str(email),
            email=str(email),
            display_name=event.sender_display_name,
        )

    async def send_message(
        self,
        event: ParsedInboundSurfaceEvent,
        message: str,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        """Send the reply; Resend's id for the email, which its later bounce
        report names."""
        target = reply_target_as(event, EmailReplyTarget)
        sent = await self._send_email(
            recipient_email=target.recipient_email or "",
            subject=target.subject,
            in_reply_to=target.in_reply_to,
            references=list(target.references),
            content=message,
            content_type="markdown",
            full_width=_wants_full_width(metadata),
            attachments=list((metadata or {}).get("attachments") or []),
            from_name=self._sender_name(metadata),
            cc=list(target.cc),
            idempotency_key=_idempotency_key(metadata),
            extra_headers=_unsubscribe_headers(metadata, mailto=self._from_address),
        )
        email_id = sent.get("id")
        return str(email_id) if email_id else None

    def _raise_unsendable(self, recipient_email: str) -> None:
        """Say which part is missing, and raise something delivery can catch.

        ``AgentSurfaceError``, not ``ValueError``: a push
        (``notification_dispatch``) catches the former per channel and records
        it as the reason on the line's delivery, while a bare ``ValueError``
        escapes and fails the delivery with no reason a member can read. Naming the
        missing field matters too: this message has been read three times as
        "Resend is unconfigured" when the key was present and only the
        surface-derived sender was absent.
        """
        missing = [
            name
            for name, value in (
                ("api_key", self._api_key),
                ("from_address", self._from_address),
                ("recipient", recipient_email),
            )
            if not value
        ]
        raise AgentSurfaceValidationError(
            f"Resend send is missing: {', '.join(missing)}."
        )

    async def fetch_received_email(self, email_id: str) -> dict[str, Any]:
        """Retrieve a received email's body, headers and attachment metadata.

        Resend's ``email.received`` webhook is metadata only — it carries no
        body and no headers beyond ``message_id`` — so this call is not an
        enrichment nicety, it is the only way to learn what the person wrote.
        """
        if not self._api_key:
            raise AgentSurfaceValidationError("Resend receive requires an api_key.")
        if not email_id:
            raise AgentSurfaceValidationError("Resend receive requires an email id.")
        await assert_safe_api_base(self._api_base, platform="Resend")
        async with outbound_http(30.0) as client:
            response = await client.get(
                f"{self._api_base.rstrip('/')}/emails/receiving/{email_id}",
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            response.raise_for_status()
            return response.json() if response.content else {}

    async def fetch_sent_email(self, email_id: str) -> dict[str, Any]:
        """Retrieve an email we sent: its ``message_id`` (the RFC 5322
        ``Message-ID`` Resend gave it) and its ``subject`` among the rest.

        The send's own response names the email by Resend's id only, so this
        is how the next email in a thread learns what to reference. A key
        restricted to sending is refused here (401): the caller treats that as
        not knowing, never as a failed send.
        """
        if not self._api_key:
            raise AgentSurfaceValidationError("Resend lookup requires an api_key.")
        if not email_id:
            raise AgentSurfaceValidationError("Resend lookup requires an email id.")
        await assert_safe_api_base(self._api_base, platform="Resend")
        async with outbound_http(30.0) as client:
            response = await client.get(
                f"{self._api_base.rstrip('/')}/emails/{email_id}",
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            response.raise_for_status()
        try:
            sent = response.json() if response.content else {}
        except ValueError as malformed:
            raise AgentSurfaceValidationError(
                "Resend lookup returned no JSON."
            ) from malformed
        if not isinstance(sent, dict):
            raise AgentSurfaceValidationError("Resend lookup returned no email.")
        return sent

    async def list_received_emails(
        self, *, after: str | None = None, limit: int = 20
    ) -> dict[str, Any]:
        """List recently received emails, newest first, for polling ingestion.

        The counterpart to the inbound webhook for runtimes without one (the
        desktop app): the poller walks this list to discover new email ids, then
        ``fetch_received_email`` fills each body in. ``after`` is a Resend cursor
        (an email id) for pagination. Returns ``{"data": [...], "has_more": ...}``.
        """
        if not self._api_key:
            raise AgentSurfaceValidationError("Resend receive requires an api_key.")
        params: dict[str, Any] = {"limit": max(1, min(limit, 100))}
        if after:
            params["after"] = after
        await assert_safe_api_base(self._api_base, platform="Resend")
        async with outbound_http(30.0) as client:
            response = await client.get(
                f"{self._api_base.rstrip('/')}/emails/receiving",
                headers={"Authorization": f"Bearer {self._api_key}"},
                params=params,
            )
            response.raise_for_status()
            return response.json() if response.content else {}

    async def download_attachment_bytes(
        self,
        event: ParsedInboundSurfaceEvent,
        attachment: dict[str, Any],
    ) -> tuple[bytes, str, str] | None:
        """Fetch one inbound attachment, so the agent gets a real file.

        Two hops, because Resend does not serve the bytes from its API: the
        attachment endpoint returns metadata with a short-lived signed
        ``download_url``, and the content comes from there. ``email_id`` is the
        same handle the body fetch uses, carried on the event's metadata.
        """
        email_id = str((event.metadata or {}).get("email_id") or "").strip()
        attachment_id = str(attachment.get("id") or "").strip()
        if not (self._api_key and email_id and attachment_id):
            return None

        await assert_safe_api_base(self._api_base, platform="Resend")
        async with outbound_http(30.0) as client:
            described = await client.get(
                f"{self._api_base.rstrip('/')}/emails/receiving/"
                f"{email_id}/attachments/{attachment_id}",
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            described.raise_for_status()
            payload = described.json() if described.content else {}
            url = str(payload.get("download_url") or "").strip()
            if not url:
                return None
            # The signed URL is not the Resend API and must not carry the key.
            # It also comes out of a response body, so it is the least trusted
            # URL in this file: guarded before anything is fetched from it.
            await assert_safe_api_base(url, platform="Resend attachment")
            content = await client.get(url)
            content.raise_for_status()
            name = str(
                payload.get("filename") or attachment.get("name") or "attachment"
            )
            mime = str(
                payload.get("content_type")
                or attachment.get("content_type")
                or "application/octet-stream"
            )
            return content.content, name, mime

    async def send_cold_email(
        self,
        *,
        recipient_email: str,
        subject: str,
        message: str,
        thread_seed_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> ColdEmailSendResult:
        """First contact: no thread to reply into, so address the mailbox.

        The seed goes in ``References`` and ``In-Reply-To`` stays empty. A reply's
        ``References`` is the original's plus the original's ``Message-ID``, so
        the seed lands first and the inbound parser — which reads
        ``references[0]`` as the thread root — recognises it. Resend generates
        the ``Message-ID`` itself and its response ``id`` is a Resend object id,
        not an RFC one, so seeding the chain is the only handle we get.
        """
        response = await self._send_email(
            recipient_email=recipient_email,
            subject=subject,
            in_reply_to=None,
            references=[thread_seed_id],
            content=message,
            content_type="markdown",
            full_width=_wants_full_width(metadata),
            attachments=[],
            is_reply=False,
            from_name=self._sender_name(metadata),
            # The delivery's key: its later tries are this same email.
            idempotency_key=_idempotency_key(metadata),
            extra_headers=_unsubscribe_headers(metadata, mailto=self._from_address),
        )
        return ColdEmailSendResult(
            external_thread_id=thread_seed_id,
            external_message_id=str((response or {}).get("id") or "").strip() or None,
            reply_target={
                "recipient_email": recipient_email,
                "subject": subject,
                # Keeps a follow-up we send before they reply on the same thread.
                "references": [thread_seed_id],
            },
        )

    async def add_processing_indicator(
        self,
        event: ParsedInboundSurfaceEvent,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        # Email has no typing indicator.
        return None

    async def _send_email(
        self,
        *,
        recipient_email: str,
        subject: str | None,
        in_reply_to: str | None,
        references: list[str],
        content: str,
        content_type: str,
        attachments: list[tuple[str, bytes, str]],
        full_width: bool = False,
        is_reply: bool = True,
        from_name: str | None = None,
        cc: list[str] | None = None,
        idempotency_key: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if not recipient_email or not self._api_key or not self._from_address:
            self._raise_unsendable(recipient_email)

        plain_text, html_body = render_email_content(
            content=content,
            content_type=content_type,  # type: ignore[arg-type]
            full_width=full_width,
        )
        # ``formataddr``, never an f-string. The display name now carries an
        # agent name, which is 255 characters of unvalidated free text: an agent
        # called "Priya, Ops" interpolated bare produces a header that parses as
        # *two* addresses, and one called "x <evil@example.com>" is worse. This
        # quotes the specials and RFC 2047-encodes anything non-ASCII, so a
        # hostile name degrades to an inert display name on the right address.
        sender = formataddr((from_name or self._from_name, self._from_address))
        payload: dict[str, Any] = {
            "from": sender,
            "to": [recipient_email],
            # ``reply_subject`` prefixes "Re:", which is right for a reply and
            # wrong for first contact — a notification nobody has ever seen
            # arriving as "Re: Standup" reads as a message you have lost.
            "subject": reply_subject(subject) if is_reply else (subject or "").strip(),
            "text": plain_text,
        }
        if html_body:
            payload["html"] = html_body
        if cc:
            # Reply to all: the thread's other people stay on it, as a person
            # replying would keep them.
            payload["cc"] = cc
        headers = _mail_headers(in_reply_to, references, extra_headers)
        if headers:
            payload["headers"] = headers
        if attachments:
            payload["attachments"] = [
                {
                    "filename": name,
                    "content": base64.b64encode(file_bytes).decode("ascii"),
                }
                for name, file_bytes, _mime in attachments
            ]

        await assert_safe_api_base(self._api_base, platform="Resend")
        # One key for every attempt of this send. A retry after a timeout may be
        # retrying a request Resend already accepted, and without the key that
        # is a second email; with it Resend returns the first one's result. A
        # caller sending a delivery passes its own, so the delivery's later
        # tries are the same email too.
        idempotency_key = idempotency_key or str(uuid4())

        async def post_email_once() -> dict[str, Any]:
            async with outbound_http(_SEND_TIMEOUT) as client:
                resp = await client.post(
                    f"{self._api_base.rstrip('/')}/emails",
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                        "Idempotency-Key": idempotency_key,
                    },
                )
                resp.raise_for_status()
                return resp.json() if resp.content else {}

        return await with_retry(
            post_email_once,
            policy=self._retry_policy,
            classify=classify_resend_error,
            retry_after=_resend_retry_after,
        )
