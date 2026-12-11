from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class SurfaceSenderProfile(BaseModel):
    external_user_id: str | None = None
    email: str | None = None
    phone: str | None = None
    display_name: str | None = None
    raw_profile: dict[str, Any] = Field(default_factory=dict)


class SurfaceMessageMetadata(BaseModel):
    """Who said this, and where they said it.

    Stored on the message, not just the conversation, because on a channel the
    two answers differ: one Lemma conversation is one person's slice of a place
    many people write in, so "which place" belongs to the conversation and "who
    wrote this line" belongs to each message.
    """

    surface_platform: str
    sender_display_name: str | None = None
    sender_email: str | None = None
    sender_phone: str | None = None
    #: ``DM``, ``CHANNEL`` or ``EMAIL`` -- the shape of the thread, which is what
    #: a reader needs to know before the platform's name means anything. A Slack
    #: DM and a Slack channel are not the same thing to look at.
    conversation_kind: str | None = None
    external_channel_id: str | None = None
    #: Resolved from the surface's own routes; ``None`` when nobody named it.
    channel_name: str | None = None
    event_metadata: dict[str, Any] = Field(default_factory=dict)

    def as_message_metadata(self) -> dict[str, Any]:
        return {
            "surface_platform": self.surface_platform,
            "sender_display_name": self.sender_display_name,
            "sender_email": self.sender_email,
            "sender_phone": self.sender_phone,
            "conversation_kind": self.conversation_kind,
            "external_channel_id": self.external_channel_id,
            "channel_name": self.channel_name,
            **self.event_metadata,
        }


class SurfaceChannelInfo(BaseModel):
    """A channel/group the surface bot can be configured to respond in."""

    id: str
    name: str | None = None
    is_member: bool | None = None


class SurfaceContextMessage(BaseModel):
    """One recent message from the thread/channel, fetched fresh per run to give
    the agent continuity in a group (where each user has a separate conversation).

    Background context only — never an instruction to act on.
    """

    author: str | None = None
    #: The platform id its author was sent under, where the platform gives one
    #: beside the name it shows. A fetched history can say who spoke; only the
    #: pod can say whether they hold access, and it knows a person on a platform
    #: by this id (``services/live_group_roster.pod_members_in_lines``). Left unset where
    #: the line carries no id to check, and then its author is nobody the pod
    #: vouches for.
    author_external_id: str | None = None
    text: str
    ts: str | None = None
    #: Written by somebody outside the pod. Known where the line came from the
    #: pod's own group log, and where the platform marks the workspace it came
    #: from (Slack) -- which is another company's, not merely another person.
    outside_pod: bool = False
    #: Posted by an app rather than a person -- the bot's own earlier answers
    #: among them. Background still, but nobody to name on a group's roster.
    from_bot: bool = False


class SurfaceGroupParticipant(BaseModel):
    """Somebody the pod knows is in a group, and whether they are in the pod.

    A member's turn in a group runs with the member's own access and posts where
    everybody in the group reads it, so who else is there -- and which of them
    hold no access to the pod at all -- is what decides how it answers. The
    pod's own log is the only thing that knows: it names everyone who has spoken
    in the group, and pod membership tells the two kinds apart.
    """

    name: str
    #: A member of this pod, so the run may speak from the access they hold.
    #: False for somebody the pod does not know, who reads only what the pod has
    #: made Public.
    in_pod: bool = False


class SurfaceDisplayAction(BaseModel):
    label: str
    url: str
    kind: str = "open"


class SurfaceDisplayRenderPlan(BaseModel):
    """Platform-neutral resource display plan for external surfaces."""

    resource_type: str
    title: str
    summary: str | None = None
    detail_lines: list[str] = Field(default_factory=list)
    # Rows of the thing itself, already laid out in fixed-width columns. Kept
    # apart from ``detail_lines`` because every platform has to wrap it in its
    # own monospace fence -- proportional text turns aligned columns into
    # ragged ones, which reads worse than not showing the rows at all.
    preview_block: str | None = None
    actions: list[SurfaceDisplayAction] = Field(default_factory=list)
    tool_call_id: str | None = None
    request: dict[str, Any] = Field(default_factory=dict)

    @property
    def primary_action(self) -> SurfaceDisplayAction | None:
        return self.actions[0] if self.actions else None

    def to_plain_text(self) -> str:
        lines = [self.title]
        if self.summary:
            lines.append(self.summary)
        lines.extend(line for line in self.detail_lines if line)
        if self.preview_block:
            lines.append(self.preview_block)
        action = self.primary_action
        if action:
            lines.append(f"{action.label}: {action.url}")
        return "\n".join(lines)

    def to_caption(self) -> str:
        """Title + summary + details, WITHOUT the action URL.

        For surfaces where a card or button already carries the link (Teams
        adaptive card, Slack blocks): the caption is used as the accompanying/
        notification text so the raw URL is never dumped inline next to the card.
        """
        lines = [self.title]
        if self.summary:
            lines.append(self.summary)
        lines.extend(line for line in self.detail_lines if line)
        return "\n".join(lines)


# Suffix marking a native "Other (type your own)" free-text input whose answer,
# when filled, overrides the selected option for the question keyed by the prefix.
OTHER_ANSWER_SUFFIX = "__other"


class SurfaceQuestionOption(BaseModel):
    """One selectable answer option for an ``ask_user`` question."""

    label: str
    description: str = ""
    recommended: bool = False


class SurfaceQuestion(BaseModel):
    """One ``ask_user`` question rendered as native tappable choices.

    ``header`` doubles as the answer key, so a native submission's values come
    back keyed by header and map straight into ``AskUserResponse.answers``.
    """

    header: str
    question: str
    options: list[SurfaceQuestionOption]
    multi_select: bool = False


class SurfaceQuestionRenderPlan(BaseModel):
    """Platform-neutral plan for rendering ``ask_user`` questions in-chat.

    Built from an ``ask_user`` request. ``callback_id`` carries the conversation
    + tool_call id so the submission can be routed back to the waiting agent run.
    ``allow_other`` reflects ask_user's always-available free-text "Other".
    """

    title: str
    questions: list[SurfaceQuestion]
    callback_id: str
    submit_label: str = "Submit"
    allow_other: bool = True

    def to_plain_text(self) -> str:
        """The reading of these questions for a platform with no native choices.

        Defined here, beside the part, rather than in a renderer a delivery has
        to remember to reach for -- that is what makes "never dropped for lack
        of native support" a property of the content instead of a promise each
        platform keeps separately. Names ``to_plain_text`` to match
        ``SurfaceApprovalRenderPlan``, so a delivery degrades every part the
        same way.
        """
        blocks: list[str] = []
        multiple = len(self.questions) > 1
        for index, question in enumerate(self.questions, start=1):
            header = f"{index}. {question.question}" if multiple else question.question
            lines = [header]
            for opt_index, option in enumerate(question.options, start=1):
                suffix = " (recommended)" if option.recommended else ""
                detail = f" — {option.description}" if option.description else ""
                lines.append(f"  {opt_index}. {option.label}{detail}{suffix}")
            blocks.append("\n".join(lines))
        prompt = "Reply with your choice"
        if any(question.multi_select for question in self.questions):
            prompt += " (you can pick more than one)"
        prompt += ", or type your own answer."
        return "\n\n".join(blocks + [prompt])


# Canonical decision values a native approval button carries back. These match
# ``AgentRunApprovalDecision`` values but are kept as plain strings so the
# ``agent_surfaces`` domain never imports the agent module.
APPROVAL_DECISION_APPROVE = "APPROVE_ONCE"
APPROVAL_DECISION_DENY = "DENY"
APPROVAL_DECISION_SESSION = "APPROVE_FOR_SESSION"


class SurfaceApprovalButton(BaseModel):
    """One tappable approval choice (approve / deny / approve-for-session)."""

    label: str
    decision: str  # one of APPROVAL_DECISION_*
    style: str = "default"  # default | primary | danger — advisory per platform


class SurfaceApprovalRenderPlan(BaseModel):
    """Platform-neutral plan for rendering a ``request_approval`` prompt in-chat.

    Built from a paused ``request_approval`` call. ``callback_id`` carries the
    conversation + tool_call id so a tapped Approve/Deny button routes back to the
    waiting run (the tapped button's ``decision`` becomes the run's approval
    decision). ``buttons`` always contains at least Approve + Deny; the optional
    approve-for-session button is included only when the action carries a real
    permission gate.
    """

    title: str
    reason: str | None = None
    action_summary: str | None = None  # inner tool_name, e.g. "exec_command"
    callback_id: str
    buttons: list[SurfaceApprovalButton]

    def to_plain_text(self) -> str:
        """Text fallback used when a platform can't render native buttons.

        Feeds the typed-reply resume path, so the wording and
        ``classify_approval_reply`` (agent module) have to agree: every phrase quoted here is
        one that path accepts.
        """
        lines = [f"Approval needed: {self.title}"]
        if self.reason:
            lines.append(self.reason)
        if self.action_summary:
            lines.append(f"Action: {self.action_summary}")
        lines.append(f"\n{self.reply_instruction()}")
        return "\n".join(lines)

    def reply_instruction(self) -> str:
        """How to answer in text, naming only the choices this card really has.

        Derived from ``buttons`` rather than hardcoded. Approve-for-session
        exists only when the paused call carries a real permission gate, and a
        fixed "approve or deny" line silently dropped it everywhere the native
        render was unavailable — so the agent re-prompted for every repeat of an
        action the person had already meant to allow.
        """
        decisions = {button.decision for button in self.buttons}
        choices: list[str] = []
        if APPROVAL_DECISION_APPROVE in decisions:
            choices.append('"approve" to run it')
        if APPROVAL_DECISION_SESSION in decisions:
            choices.append(
                '"approve session" to allow it for the rest of this conversation'
            )
        if APPROVAL_DECISION_DENY in decisions:
            choices.append('"deny" to cancel')
        if not choices:
            return "Reply with your decision."
        if len(choices) == 1:
            return f"Reply {choices[0]}."
        return f"Reply {', '.join(choices[:-1])}, or {choices[-1]}."


class ColdEmailSendResult(BaseModel):
    """What a platform reports after starting an email thread from nothing.

    ``external_thread_id`` is whatever that platform's *inbound parser* will
    derive as the thread root when the reply arrives — the seed we planted in
    ``References`` for Resend, the provider's own thread id for Gmail. Anything
    else here would look correct and still route the reply into a brand-new
    conversation, which is the silent failure this type exists to prevent.
    """

    external_thread_id: str
    external_message_id: str | None = None
    reply_target: dict[str, Any] = Field(default_factory=dict)


class SentEmail(BaseModel):
    """An email we sent, as the mail provider keeps it: what the next email in
    its thread has to name.

    ``message_id`` is the RFC 5322 ``Message-ID`` the provider gave it -- not
    the provider's own id for the send. A mail client threads a message only on
    a reference to a ``Message-ID`` it holds, so a second email from a
    conversation before the person has answered the first names this one.
    """

    message_id: str
    subject: str | None = None


class ProgressHandleKind(StrEnum):
    """What kind of thing a live progress line is, which decides how it ends."""

    #: An ordinary message, edited in place and deleted at the end (Telegram,
    #: Teams).
    MESSAGE = "message"
    #: Telegram's rich draft: shown while the run works, replaced by the answer,
    #: so there is nothing to delete.
    DRAFT = "draft"
    #: A Slack chat stream, closed *with* the answer as one message.
    STREAM = "stream"


@dataclass(frozen=True, slots=True)
class ProgressHandle:
    """Where a live progress message is, so the next update edits it.

    Each platform used to hand back a mapping of its own -- ``message_id``,
    ``activity_id``, ``ts`` with a ``channel`` and a ``stream`` flag -- that only
    it could read, and nothing said which keys a caller might find there.
    """

    kind: ProgressHandleKind
    #: The platform's id for it: a Telegram message or draft id, a Teams
    #: activity id, a Slack message ``ts``.
    message_id: str
    #: Where it lives, where the platform needs telling (a Slack channel).
    channel_id: str | None = None
    #: A stream that already carries answer text: closing it with an empty
    #: answer still delivers.
    streamed_text: bool = False


@dataclass(frozen=True, slots=True)
class StreamAppendResult:
    handle: ProgressHandle | None
    appended: bool
