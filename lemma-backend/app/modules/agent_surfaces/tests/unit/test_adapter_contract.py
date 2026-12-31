"""The adapter contract: what shared code may call on any platform.

`AppEventHandler` and the ingress service reach for an adapter by platform and
call methods on whatever comes back. Nothing checked that every adapter could
answer those calls, so #303 added `parse_channel_setup` to Slack alone and every
Telegram and WhatsApp webhook raised `AttributeError` in the worker.

The rules these tests enforce: a method an adapter exposes publicly is either on
the port every adapter implements (with a default on `BaseSurfaceAdapter` where
a platform may not do it) or on the optional `InChatSetup` capability, which a
caller asks for with `in_chat_setup` rather than calling blind. Anything
genuinely private to one platform is underscored.
"""

from __future__ import annotations

import inspect

import pytest

from app.modules.agent_surfaces.domain.envelope import SurfaceEnvelope
from app.modules.agent_surfaces.infrastructure.adapters.registry import (
    SurfacePlatformAdapterRegistry,
)
from app.modules.agent_surfaces.domain.adapter_port import (
    InboundParser,
    InboundReader,
    InChatSetup,
    OutboundDelivery,
    MessageRetractor,
    PlacePrivacyReader,
    ReplyWindowReopener,
    in_chat_setup,
    reply_window_reopener,
)
from app.modules.agent_surfaces.platforms.base import BaseSurfaceAdapter

# Every adapter must implement these itself; the base deliberately declares no
# default, because a platform that cannot do them is not a surface at all.
REQUIRED_OF_EVERY_ADAPTER = (
    "parse_inbound_event",
    "send_message",
    "add_processing_indicator",
    "fetch_sender_profile",
)


def _registered_adapters() -> list[tuple[str, object]]:
    registry = SurfacePlatformAdapterRegistry()
    return [
        (platform, registry.get(platform)) for platform in registry.list_platforms()
    ]


def _public_methods(cls: type) -> set[str]:
    return {
        name
        for name, value in vars(cls).items()
        if not name.startswith("_") and callable(value)
    }


def _port_methods(protocol: type) -> set[str]:
    return {
        name
        for name, value in vars(protocol).items()
        if not name.startswith("_") and callable(value)
    }


_PORT = (
    _port_methods(InboundParser)
    | _port_methods(InboundReader)
    | _port_methods(OutboundDelivery)
)
_IN_CHAT_SETUP = _port_methods(InChatSetup)
_REPLY_WINDOW = _port_methods(ReplyWindowReopener)
_PLACE_PRIVACY = _port_methods(PlacePrivacyReader)
_RETRACTS = _port_methods(MessageRetractor)


@pytest.mark.parametrize("platform, adapter", _registered_adapters())
def test_adapter_exposes_nothing_the_port_does_not_name(platform, adapter):
    """Every public adapter method is on the port or on `InChatSetup`."""
    exposed = {
        name
        for cls in type(adapter).__mro__
        if cls is not object
        for name in _public_methods(cls)
    }
    undeclared = sorted(
        exposed - _PORT - _IN_CHAT_SETUP - _REPLY_WINDOW - _PLACE_PRIVACY - _RETRACTS
    )
    assert not undeclared, (
        f"{platform} exposes {undeclared}, which no port declares. Shared code "
        "reaches adapters through the port, so a method it does not name is "
        "either unreachable or called on the wrong type. Declare it, or make it "
        "private to this adapter."
    )


@pytest.mark.parametrize("platform, adapter", _registered_adapters())
def test_every_adapter_answers_the_whole_port(platform, adapter):
    missing = sorted(
        name for name in _PORT if not callable(getattr(adapter, name, None))
    )
    assert not missing, f"{platform} does not answer {missing}"


@pytest.mark.parametrize("platform, adapter", _registered_adapters())
def test_in_chat_setup_is_all_or_nothing(platform, adapter):
    """Half a set-up flow is a modal that opens and a submit nobody parses."""
    present = {name for name in _IN_CHAT_SETUP if hasattr(adapter, name)}
    assert present in (set(), _IN_CHAT_SETUP), (
        f"{platform} implements {sorted(present)} of InChatSetup, not all of it"
    )
    assert (in_chat_setup(adapter) is not None) == bool(present)


def test_only_a_platform_with_a_reply_window_can_reopen_one():
    """WhatsApp's 24 hours; nowhere else closes a chat on the bot."""
    reopening = sorted(
        platform
        for platform, adapter in _registered_adapters()
        if reply_window_reopener(adapter) is not None
    )
    assert reopening == ["WHATSAPP"]


def test_the_base_adapter_claims_no_in_chat_setup():
    """Inert defaults on the base made every platform read as configurable."""
    assert in_chat_setup(BaseSurfaceAdapter()) is None


@pytest.mark.parametrize("platform, adapter", _registered_adapters())
@pytest.mark.parametrize("method", REQUIRED_OF_EVERY_ADAPTER)
def test_adapter_implements_the_required_core(platform, adapter, method):
    assert callable(getattr(adapter, method, None)), (
        f"{platform} does not implement {method}(), which every surface needs."
    )


@pytest.mark.parametrize("platform, adapter", _registered_adapters())
def test_adapter_overrides_accept_every_argument_the_base_declares(platform, adapter):
    """An override must take what the shared caller is entitled to pass.

    Names alone are not the contract. #303 added `metadata` to
    `stream_progress` on the base and on Slack, and the Telegram and Teams
    overrides kept the old signature — so every progress update on those two
    raised TypeError into a broad `except`, and live progress silently stopped
    working on both. Nothing failed; it just went quiet.
    """
    mismatches: list[str] = []
    for name, base_method in inspect.getmembers(BaseSurfaceAdapter, inspect.isfunction):
        if name.startswith("_"):
            continue
        override = getattr(type(adapter), name, None)
        if override is None or override is base_method:
            continue
        base_params = inspect.signature(base_method).parameters
        override_params = inspect.signature(override).parameters
        if any(
            p.kind is inspect.Parameter.VAR_KEYWORD for p in override_params.values()
        ):
            continue
        missing = [
            param
            for param, spec in base_params.items()
            if spec.kind is inspect.Parameter.KEYWORD_ONLY
            and param not in override_params
        ]
        if missing:
            mismatches.append(f"{name}() is missing {missing}")
    assert not mismatches, (
        f"{platform} overrides drift from BaseSurfaceAdapter: {mismatches}. The "
        "shared caller passes what the base declares, so a narrower override "
        "raises TypeError at runtime — swallowed wherever the call is "
        "best-effort."
    )


def _overrides(adapter: object, name: str) -> bool:
    """Does this adapter supply ``name`` itself, rather than inheriting the base?"""
    return any(
        name in vars(cls)
        for cls in type(adapter).__mro__
        if cls is not BaseSurfaceAdapter and issubclass(cls, BaseSurfaceAdapter)
    )


@pytest.mark.parametrize("platform, adapter", _registered_adapters())
def test_a_platform_that_parses_interactions_also_acknowledges_them(platform, adapter):
    """The two halves of an interaction are one capability, not two.

    `acknowledge_interaction` had a silent no-op default and only Telegram
    overrode it, so on Slack, Teams and WhatsApp a tapped Approve produced no
    confirmation, left the buttons live, and — because `handle_interaction`
    routes every failure through this same call — reported a failed submission
    to nobody at all while the run stayed WAITING.

    A platform that cannot receive interactions is free to implement neither.
    Implementing only the inbound half is what is banned.
    """
    if not _overrides(adapter, "parse_inbound_interaction"):
        pytest.skip(f"{platform} receives no interactions")
    assert _overrides(adapter, "acknowledge_interaction"), (
        f"{platform} parses interactions but inherits the no-op "
        "acknowledge_interaction(), so a person tapping a button is told nothing."
    )


# Outbound conversation content goes through `deliver` and nowhere else. These
# two are the delivery port's remaining public sends, and both are deliberate:
#
#   send_message   — the text primitive `deliver` itself degrades onto, and the
#                    only way to say something before a conversation exists
#                    (the signup and setup replies in fallback_reply_service).
#   send_cold_email — not a reply at all. It opens a thread rather than landing
#                    in one, which is the one thing email can do that chat
#                    cannot, and it has no envelope to belong to.
_PUBLIC_SENDS_THAT_ARE_NOT_CONTENT = {"send_message", "send_cold_email"}


def test_the_delivery_port_exposes_no_public_verb_for_a_kind_of_content():
    """One seam for content, so a new kind cannot add a hole per platform.

    Each of `send_questions`, `send_approval`, `send_voice_note`,
    `send_file_attachment` and `send_display_resource` was a public verb every
    platform had to answer and most answered with a default `return False` --
    indistinguishable from a platform that genuinely declined. They are
    `_render_*` hooks now, reachable only from `deliver`.

    Chrome is not in scope: naming a thread is not content, and App Home,
    modals and setup prompts are `InChatSetup`, which the base does not
    implement.
    """
    delivery_only = {
        name
        for cls in (BaseSurfaceAdapter,)
        for name in dir(cls)
        if name.startswith(("send_", "publish_", "open_", "set_thread"))
        and name != "set_thread_title"
    }
    unexpected = sorted(delivery_only - _PUBLIC_SENDS_THAT_ARE_NOT_CONTENT)
    assert not unexpected, (
        f"{unexpected} are public outbound verbs on the delivery port. A kind of "
        "content belongs in SurfaceEnvelope with a `_render_*` hook."
    )


def test_in_chat_setup_is_a_separate_contract_from_delivery():
    """The split that stopped every non-Slack platform reading as half-done.

    An App Home tab is not a message, and a platform with none is not missing
    a feature.
    """
    assert "publish_home_view" in _IN_CHAT_SETUP
    assert "publish_home_view" not in _PORT
    assert "deliver" in _port_methods(OutboundDelivery)
    assert "deliver" not in _IN_CHAT_SETUP


def test_nothing_outside_the_delivery_mixin_renders_content_itself():
    """The seam is only a seam while everything goes through it.

    A static check rather than a typed one, because Python cannot express
    "protected" — and the failure this prevents is precisely someone reaching
    past `deliver` for one platform's native render and quietly reintroducing
    the ladder that used to be copied at every call site.
    """
    from pathlib import Path

    module_root = Path(__file__).resolve().parents[2]
    assert module_root.name == "agent_surfaces", module_root
    allowed = {"envelope_delivery.py", "base.py"}
    scanned = 0
    offenders: list[str] = []
    for path in module_root.rglob("*.py"):
        if path.name in allowed or "/tests/" in path.as_posix():
            continue
        source = path.read_text()
        scanned += 1
        for hook in (
            "_render_choices",
            "_render_decision",
            "_render_file",
            "_render_voice",
            "_render_resource",
        ):
            # A definition is a platform implementing its half. A call is the
            # thing being banned.
            if f".{hook}(" in source and f"def {hook}(" not in source:
                offenders.append(f"{path.name}:{hook}")
    assert scanned > 50, f"the scan found only {scanned} files; it is not looking"
    assert not offenders, (
        f"{offenders} call a render hook directly. Build a SurfaceEnvelope and "
        "call deliver() so the part degrades the same way it does everywhere else."
    )


def _single_part_envelope(field: str):
    """An envelope carrying exactly one kind of content, for `field`."""
    from app.modules.agent_surfaces.domain.envelope import (
        EnvelopeFile,
        EnvelopeVoice,
    )
    from app.modules.agent_surfaces.domain.models import (
        APPROVAL_DECISION_APPROVE,
        SurfaceApprovalButton,
        SurfaceApprovalRenderPlan,
        SurfaceDisplayRenderPlan,
        SurfaceQuestion,
        SurfaceQuestionOption,
        SurfaceQuestionRenderPlan,
    )

    made = {
        "text": lambda: SurfaceEnvelope(text="something to say"),
        "resources": lambda: SurfaceEnvelope(
            resources=[SurfaceDisplayRenderPlan(resource_type="TABLE", title="Orders")]
        ),
        "files": lambda: SurfaceEnvelope(
            files=[
                EnvelopeFile(
                    file_name="q3.pdf", content=b"%PDF", mime_type="application/pdf"
                )
            ]
        ),
        "voice": lambda: SurfaceEnvelope(
            voice=EnvelopeVoice(
                file_name="answer.ogg", content=b"OggS", mime_type="audio/ogg"
            )
        ),
        "choices": lambda: SurfaceEnvelope(
            choices=SurfaceQuestionRenderPlan(
                title="Pick",
                callback_id="conv|tool",
                questions=[
                    SurfaceQuestion(
                        header="which",
                        question="Which one?",
                        options=[SurfaceQuestionOption(label="Red")],
                    )
                ],
            )
        ),
        "decision": lambda: SurfaceEnvelope(
            decision=SurfaceApprovalRenderPlan(
                title="Delete the table?",
                callback_id="conv|tool",
                buttons=[
                    SurfaceApprovalButton(
                        label="Approve", decision=APPROVAL_DECISION_APPROVE
                    )
                ],
            )
        ),
    }
    builder = made.get(field)
    assert builder is not None, (
        f"SurfaceEnvelope grew a {field!r} field and this test does not know how "
        "to build one. Add it here — that is the point of the test."
    )
    return builder()


@pytest.mark.parametrize("platform, adapter", _registered_adapters())
@pytest.mark.parametrize("field", sorted(SurfaceEnvelope.model_fields))
async def test_every_envelope_field_reaches_the_person_on_every_platform(
    platform, adapter, field
):
    """A part `deliver` does not handle is a part that reaches nobody, silently.

    This is the hole the seam was supposed to close and did not. `SurfaceEnvelope`
    grew a `voice` field; `EmailOneReplyMixin._render_one` folded five of the six
    and never read it — so `say` on an email surface composed an empty body, sent
    nothing, and returned a receipt saying nothing was undelivered. Every other
    contract test here checks a method *exists*; none checked that the one method
    that matters covers everything it is handed.

    Driven against a stubbed transport, so this asserts the envelope was walked,
    not that a real platform accepted it.
    """
    from unittest.mock import AsyncMock

    from app.modules.agent_surfaces.domain.entities import (
        ConversationType,
        ParsedInboundSurfaceEvent,
    )

    adapter.send_message = AsyncMock()
    receipt = await adapter.deliver(
        credentials={},
        event=ParsedInboundSurfaceEvent(
            platform=platform,
            conversation_type=ConversationType.EXTERNAL_DM,
            external_thread_id="thread-1",
            message_text="hi",
        ),
        envelope=_single_part_envelope(field),
    )
    assert field in receipt.parts or any(
        name.startswith(f"{field}[") for name in receipt.parts
    ), (
        f"{platform} delivered an envelope carrying only {field!r} and the receipt "
        f"never mentions it ({sorted(receipt.parts)}). A part `deliver` does not "
        "walk is a part that reaches nobody with nothing saying so."
    )


#: How a platform can deliver a kind of content natively. Two entries, because
#: there are two ways: the part's own render hook, or the one-reply fold that a
#: platform delivering a single message per turn uses instead. Resend renders no
#: `_render_file` and still attaches files to the mail it sends, so a test that
#: only looked for the hook would call the registry a liar for being right.
_NATIVE_PATHS = {
    "supports_native_files": ("_render_file", "_render_one"),
    "supports_native_choices": ("_render_choices",),
    # The prompt says `say` is "a native voice note" only where this is True, so
    # the claim has to be the adapter's own `_render_voice` and nothing else.
    "supports_native_voice": ("_render_voice",),
}


def _implements(adapter: object, name: str) -> bool:
    """Does anything in this adapter's ancestry supply `name` itself?

    Not `_overrides`, which only looks at classes deriving from
    `BaseSurfaceAdapter` -- and `_render_one` is contributed by a mixin that does
    not, so that helper cannot see the one path Resend delivers files through.
    Comparing the resolved attribute against the base's answers the question for
    any shape of ancestry, including a hook the base never declared.
    """
    own = getattr(type(adapter), name, None)
    return own is not None and own is not getattr(BaseSurfaceAdapter, name, None)


@pytest.mark.parametrize("platform, adapter", _registered_adapters())
@pytest.mark.parametrize("claim", sorted(_NATIVE_PATHS))
def test_the_registry_claims_only_what_some_adapter_path_implements(
    platform, adapter, claim
):
    """The capability registry calls itself the single source of truth. Prove it.

    Nothing in production reads `supports_native_files` or
    `supports_native_choices` -- the delivery decision lives in
    `EnvelopeDeliveryMixin`, which tries the native hook and degrades without
    consulting either. Their only reader is the text the agent is given about
    what it can do here. So a wrong value fails nothing and tells the model
    something untrue, which is worse than a red test because nobody finds out.
    The registry already carries a hand-written note explaining that Teams'
    `False` "is not an oversight"; this is that note, executed.

    Asserted against the adapter's implementation rather than against a delivery
    receipt. A receipt is the better oracle in principle -- it is what the person
    actually got -- but `deliver` degrades when the upload fails, and an upload
    with no credentials always fails, so under a stub every platform looks
    incapable. That measures the stub, not the claim.
    """
    from app.modules.agent_surfaces.platforms.platform_capabilities import (
        get_platform_capabilities,
    )

    capabilities = get_platform_capabilities(platform)
    assert capabilities is not None, (
        f"{platform} has a registered adapter and no capability entry"
    )
    implemented = any(_implements(adapter, hook) for hook in _NATIVE_PATHS[claim])
    assert getattr(capabilities, claim) == implemented, (
        f"{platform}.{claim} says {getattr(capabilities, claim)} while "
        f"{_NATIVE_PATHS[claim]} are {'implemented' if implemented else 'base stubs'}. "
        "Work out which side is wrong before touching either -- editing the "
        "constant to match is how this drifted in the first place."
    )


@pytest.mark.parametrize("platform, adapter", _registered_adapters())
@pytest.mark.parametrize(
    "claim, hook",
    [
        ("can_cold_open", "send_cold_email"),
        ("is_channel_capable", "fetch_thread_context"),
    ],
)
def test_the_registry_claims_only_what_the_adapter_implements(
    platform, adapter, claim, hook
):
    """The two claims about *reach* rather than about how a part degrades.

    `can_cold_open` has eight production readers and decides whether a
    notification may open a conversation with somebody who never wrote first.
    `is_channel_capable` has none -- it is a third field whose only reader is the
    agent's standing guidance, which is exactly how it came to say False for a
    platform whose group history the adapter fetches.
    """
    from app.modules.agent_surfaces.platforms.platform_capabilities import (
        get_platform_capabilities,
    )

    capabilities = get_platform_capabilities(platform)
    assert capabilities is not None
    implemented = _overrides(adapter, hook)
    if claim == "is_channel_capable" and capabilities.bot_creates_groups:
        # A bot that creates its groups has a second source of background: the
        # pod's own log of every group it created (`services/group_log`), since
        # WhatsApp hands back no history and no quoted message to fetch.
        implemented = True
    assert getattr(capabilities, claim) == implemented, (
        f"{platform}.{claim} says {getattr(capabilities, claim)} while "
        f"{hook} is {'overridden' if _overrides(adapter, hook) else 'the base stub'}."
    )
