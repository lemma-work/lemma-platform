from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import BaseModel

from app.core.authorization.actor import Person
from app.modules.connectors.domain.account import AccountStatus
from app.modules.connectors.domain.pod_connector_errors import ReauthRequiredError
from app.modules.connectors.domain.connector import (
    ConnectorKind,
    ConnectorEntity,
)
from app.modules.connectors.domain.errors import (
    ConnectorReauthRequiredError,
    OperationExecutionError,
    OperationExecutionNotFoundError,
)
from app.modules.connectors.domain.connector_operation import (
    ConnectorOperationEntity,
)
from app.modules.connectors.services.connector_operation_service import (
    ConnectorOperationService,
)

pytestmark = pytest.mark.asyncio


def _composio_install_service():
    """A `connector_service` double whose install is Composio-kind.

    The kind decides the executor. It used to default to the vendored-package
    kind when no install was resolvable, which is how these tests reached the
    operation gateway without saying so; the default is now `http`, which
    reaches the OpenAPI executor and asks for a base URL nobody configured.
    Saying which install this is makes the routing explicit rather than
    incidental.
    """
    return SimpleNamespace(
        auth_config_repository=AsyncMock(
            get=AsyncMock(
                return_value=SimpleNamespace(
                    id=uuid4(), kind=ConnectorKind.COMPOSIO, config=None
                )
            )
        )
    )


async def test_list_operations_reads_from_catalog():
    connector_repository = AsyncMock(
        get=AsyncMock(
            return_value=ConnectorEntity(
                id="slack",
                auth_kind=ConnectorKind.HTTP,
            )
        )
    )
    operation_repository = AsyncMock()
    created_operation = ConnectorOperationEntity(
        id="slack:send_message",
        connector_id="slack",
        name="send_message",
        provider_operation_name="send_message",
        description="Send a Slack message",
        input_schema={"type": "object"},
        output_schema={"type": "object"},
    )
    operation_repository.list_by_connector.return_value = [created_operation]

    service = ConnectorOperationService(
        connector_repository=connector_repository,
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    operations = await service.list_operations("slack")

    assert [operation.name for operation in operations] == ["send_message"]
    operation_repository.list_by_connector.assert_awaited_once_with(
        "slack",
        search_query=None,
        limit=None,
    )


async def test_discover_operations_returns_structured_summary():
    connector_repository = AsyncMock(
        get=AsyncMock(
            return_value=ConnectorEntity(
                id="gmail",
                title="Gmail",
                description="Email connector",
                auth_kind=ConnectorKind.COMPOSIO,
            )
        )
    )
    operation_repository = _catalog_double(
        [
            ConnectorOperationEntity(
                id="gmail:send_message",
                connector_id="gmail",
                name="send_message",
                provider_operation_name="send_message",
                description="Send an email message to one or more recipients.",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            ),
            ConnectorOperationEntity(
                id="gmail:list_messages",
                connector_id="gmail",
                name="list_messages",
                provider_operation_name="list_messages",
                description="List messages from the mailbox.",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            ),
        ]
    )

    service = ConnectorOperationService(
        connector_repository=connector_repository,
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    response = await service.discover_operations("gmail")

    assert response.connector_id == "gmail"
    assert response.total_operations == 2
    assert response.returned_count == 2
    assert [item.name for item in response.items] == [
        "send_message",
        "list_messages",
    ]
    assert response.items[0].description.startswith("Send an email message")


async def test_discover_operations_uses_repository_search_for_queries():
    connector_repository = AsyncMock(
        get=AsyncMock(
            return_value=ConnectorEntity(
                id="gmail",
                auth_kind=ConnectorKind.COMPOSIO,
            )
        )
    )
    operation_repository = AsyncMock()

    def _send() -> ConnectorOperationEntity:
        return ConnectorOperationEntity(
            id="gmail:messages_send",
            connector_id="gmail",
            name="messages_send",
            provider_operation_name="messages_send",
            description="Send an email message to recipients.",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

    def _list() -> ConnectorOperationEntity:
        return ConnectorOperationEntity(
            id="gmail:messages_list",
            connector_id="gmail",
            name="messages_list",
            provider_operation_name="messages_list",
            description="List messages from a mailbox.",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

    # Answer on the arguments rather than on call order: the point of this test
    # is that a query reaches the repository's search, not the sequence the
    # service happens to read the total and the page in.
    async def _list_by_connector(
        _connector_id, *, search_query=None, limit=None, kind=None
    ):
        return [_send()] if search_query else [_send(), _list()]

    operation_repository.list_by_connector.side_effect = _list_by_connector
    operation_repository.count_by_connector.return_value = 2

    service = ConnectorOperationService(
        connector_repository=connector_repository,
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    response = await service.discover_operations(
        "gmail",
        query="send an email",
        limit=1,
    )

    assert response.returned_count == 1
    assert response.items[0].name == "messages_send"
    calls = operation_repository.list_by_connector.await_args_list
    assert calls[0].args == ("gmail",)
    assert calls[0].kwargs == {"search_query": "send an email", "limit": 1}
    # Exactly one listing. "Showing 1 of 2" is answered by a count query, not
    # by reading every row a second time and taking its length -- which is what
    # made one agent search across an org up to a hundred full table reads.
    assert len(calls) == 1
    assert response.total_operations == 2
    operation_repository.count_by_connector.assert_awaited_once_with("gmail", kind=None)


def _catalog_double(operations):
    """An `AsyncMock` answering the catalog reads the service actually makes.

    Derived from one list so a test still describes the connector in one place.
    Answering `list_by_connector` alone would let a caller that reads every row
    to pick two of them keep passing -- which is the shape these tests exist to
    hold shut.
    """
    repository = AsyncMock()
    repository.list_by_connector.side_effect = lambda connector_id, **kwargs: list(
        operations
    )[: kwargs.get("limit") or None]
    repository.count_by_connector.return_value = len(operations)

    async def _by_names(connector_id, names, *, kind=None):
        wanted = {name.strip().lower() for name in names}
        return [
            operation
            for operation in operations
            if operation.name.strip().lower() in wanted
            or (operation.provider_operation_name or "").strip().lower() in wanted
        ]

    repository.list_by_connector_and_names.side_effect = _by_names
    return repository


async def test_get_operation_details_batch_returns_all_when_names_omitted():
    operation_repository = _catalog_double(
        [
            ConnectorOperationEntity(
                id="slack:channels_list",
                connector_id="slack",
                name="channels_list",
                provider_operation_name="channels_list",
                description="List channels.",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            ),
            ConnectorOperationEntity(
                id="slack:messages_post",
                connector_id="slack",
                name="messages_post",
                provider_operation_name="messages_post",
                description="Post a message.",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            ),
        ]
    )

    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(
                    id="slack",
                    auth_kind=ConnectorKind.HTTP,
                )
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    response = await service.get_operation_details_batch("slack")

    assert response.connector_id == "slack"
    assert response.returned_count == 2
    assert [item.name for item in response.items] == [
        "channels_list",
        "messages_post",
    ]


async def test_an_unnamed_details_batch_is_capped_and_says_so():
    """Each detail carries the operation's whole input and output schema, so
    "every operation" on a connector the size of Jira is tens of megabytes of
    JSON assembled in memory -- and the request schema documented that as the
    intended usage. `total_operations` is what tells the caller it was capped;
    without it the cap would be a silent truncation."""
    operation_repository = _catalog_double(
        [
            ConnectorOperationEntity(
                id=f"slack:op_{index}",
                connector_id="slack",
                name=f"op_{index}",
                provider_operation_name=f"op_{index}",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
            for index in range(5)
        ]
    )

    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(
                    id="slack",
                    auth_kind=ConnectorKind.HTTP,
                )
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    response = await service.get_operation_details_batch("slack", limit=2)

    assert response.returned_count == 2
    assert response.total_operations == 5


async def test_naming_operations_still_returns_exactly_those():
    """The cap applies only to the unnamed case: a caller who names 300
    operations asked for 300, and the request schema bounds that list itself."""
    operation_repository = _catalog_double(
        [
            ConnectorOperationEntity(
                id=f"slack:op_{index}",
                connector_id="slack",
                name=f"op_{index}",
                provider_operation_name=f"op_{index}",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
            for index in range(5)
        ]
    )

    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(
                    id="slack",
                    auth_kind=ConnectorKind.HTTP,
                )
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    response = await service.get_operation_details_batch(
        "slack", operation_names=["op_0", "op_3", "op_4"], limit=1
    )

    assert [item.name for item in response.items] == ["op_0", "op_3", "op_4"]


async def test_get_operation_details_batch_matches_names_case_insensitively():
    operation_repository = _catalog_double(
        [
            ConnectorOperationEntity(
                id="excel:EXCEL_CREATE_WORKBOOK",
                connector_id="excel",
                name="EXCEL_CREATE_WORKBOOK",
                provider_operation_name="EXCEL_CREATE_WORKBOOK",
                description="Create a workbook.",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            ),
        ]
    )

    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(
                    id="excel",
                    auth_kind=ConnectorKind.COMPOSIO,
                )
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    response = await service.get_operation_details_batch(
        "excel",
        operation_names=["excel_create_workbook"],
    )

    assert response.returned_count == 1
    assert response.items[0].name == "EXCEL_CREATE_WORKBOOK"


async def test_discover_operations_includes_relevance_score_for_queries():
    connector_repository = AsyncMock(
        get=AsyncMock(
            return_value=ConnectorEntity(
                id="excel",
                auth_kind=ConnectorKind.COMPOSIO,
            )
        )
    )
    operation_repository = AsyncMock()
    operation_repository.list_by_connector.side_effect = [
        [
            ConnectorOperationEntity(
                id="excel:EXCEL_CREATE_WORKBOOK",
                connector_id="excel",
                name="EXCEL_CREATE_WORKBOOK",
                provider_operation_name="EXCEL_CREATE_WORKBOOK",
                description="Create a new Excel workbook.",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
        ],
        [
            ConnectorOperationEntity(
                id="excel:EXCEL_CREATE_WORKBOOK",
                connector_id="excel",
                name="EXCEL_CREATE_WORKBOOK",
                provider_operation_name="EXCEL_CREATE_WORKBOOK",
                description="Create a new Excel workbook.",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
        ],
    ]

    service = ConnectorOperationService(
        connector_repository=connector_repository,
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    response = await service.discover_operations(
        "excel",
        query="create workbook",
    )

    assert response.items[0].relevance_score is not None
    assert response.items[0].relevance_score > 0


def _account() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        organization_id=uuid4(),
        auth_config_id=uuid4(),
        external_ref=None,
        credentials={"access_token": "token"},
        status=AccountStatus.CONNECTED,
    )


def _resolver(account: SimpleNamespace) -> SimpleNamespace:
    """A pod connector resolver that has already picked ``account``.

    Which account a pod connector resolves to is `PodConnectorResolver`'s
    business and is covered end to end; these tests are about what happens to
    the call once it has one.
    """
    auth_config = SimpleNamespace(
        id=account.auth_config_id,
        connector_id="connector",
        kind=ConnectorKind.COMPOSIO,
        config=None,
    )
    return SimpleNamespace(
        connector=AsyncMock(return_value=SimpleNamespace()),
        pod_connectors=SimpleNamespace(
            get_by_slug=AsyncMock(
                return_value=SimpleNamespace(
                    slug="connector", pod_id=uuid4(), id=uuid4()
                )
            )
        ),
        resolve_any=AsyncMock(
            return_value=SimpleNamespace(auth_config=auth_config, account=account)
        ),
    )


async def _execute(service, *, operation_name: str, payload: dict):
    # Holds `connector.use`: which operations it may run is not the question.
    ctx = SimpleNamespace(
        delegating_user_id=None, user_id=uuid4(), can=AsyncMock(return_value=True)
    )
    resolved = await service.resolve_pod_connector_execution(
        ctx,
        pod_id=uuid4(),
        slug="connector",
        operation_name=operation_name,
        payload=payload,
    )
    return await service.execute_resolved(resolved)


async def test_execute_operation_uses_provider_operation_name():
    operation_repository = AsyncMock()
    operation_repository.has_operations.return_value = True
    operation_repository.get_by_connector_and_name.return_value = (
        ConnectorOperationEntity(
            id="gmail:gmail_send_email",
            connector_id="gmail",
            name="gmail_send_email",
            provider_operation_name="GMAIL_SEND_EMAIL",
            description="Send email",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
    )
    operation_repository.get_by_connector_kind_and_name.return_value = (
        operation_repository.get_by_connector_and_name.return_value
    )

    account = _account()
    operation_gateway = AsyncMock(
        execute_operation=AsyncMock(return_value={"ok": True})
    )

    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(
                    id="gmail",
                    auth_kind=ConnectorKind.COMPOSIO,
                )
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=operation_gateway,
        pod_connector_resolver=_resolver(account),
        connector_service=_composio_install_service(),
    )

    response = await _execute(
        service,
        operation_name="gmail_send_email",
        payload={"subject": "Hello"},
    )

    assert response.result == {"ok": True}
    operation_gateway.execute_operation.assert_awaited_once()
    assert (
        operation_gateway.execute_operation.await_args.kwargs["operation_name"]
        == "GMAIL_SEND_EMAIL"
    )


async def test_execute_operation_wraps_unexpected_errors_in_domain_error():
    # An error that is not transport-shaped is a fault on our side, so it is
    # not labelled as a provider outage -- that would invite a retry which
    # cannot succeed. It is still bounded: no traceback reaches the caller and
    # the upstream message is not reflected back.
    operation_repository = AsyncMock()
    operation_repository.get_by_connector_and_name.return_value = (
        ConnectorOperationEntity(
            id="slack:send_message",
            connector_id="slack",
            name="send_message",
            provider_operation_name="send_message",
            description="Send a message",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
    )
    operation_repository.get_by_connector_kind_and_name.return_value = (
        operation_repository.get_by_connector_and_name.return_value
    )

    account = _account()
    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(
                    id="slack",
                    auth_kind=ConnectorKind.COMPOSIO,
                )
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(
            execute_operation=AsyncMock(side_effect=RuntimeError("provider exploded"))
        ),
        pod_connector_resolver=_resolver(account),
        connector_service=_composio_install_service(),
    )

    with pytest.raises(OperationExecutionError) as exc_info:
        await _execute(
            service,
            operation_name="send_message",
            payload={"text": "hi"},
        )

    assert exc_info.value.code == "OPERATION_EXECUTION_ERROR"
    assert exc_info.value.details == {"error_type": "RuntimeError"}
    assert "provider exploded" not in str(exc_info.value)


async def test_execute_operation_keeps_the_status_an_executor_reported():
    # The http/sql/mcp executors raise their own exception type carrying the
    # provider's status. Without honouring it, a resource that simply does not
    # exist would read as "our fault, 500" -- and a caller could not tell a repo
    # that was never created from a connector that is broken.
    class _HttpFailure(Exception):
        def __init__(self):
            super().__init__("GitHub said: Not Found for /repos/acme/crm")
            self.status_code = 404

    operation_repository = AsyncMock()
    operation_repository.get_by_connector_and_name.return_value = (
        ConnectorOperationEntity(
            id="github:repos_get",
            connector_id="github",
            name="repos_get",
            provider_operation_name="repos_get",
            input_schema={"type": "object"},
        )
    )
    operation_repository.get_by_connector_kind_and_name.return_value = (
        operation_repository.get_by_connector_and_name.return_value
    )
    account = _account()
    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(
                    id="github",
                    auth_kind=ConnectorKind.COMPOSIO,
                )
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(
            execute_operation=AsyncMock(side_effect=_HttpFailure())
        ),
        pod_connector_resolver=_resolver(account),
        connector_service=_composio_install_service(),
    )

    with pytest.raises(OperationExecutionNotFoundError) as exc_info:
        await _execute(
            service,
            operation_name="repos_get",
            payload={"owner": "acme", "repo": "crm"},
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.details == {
        "error_type": "_HttpFailure",
        "upstream_status": 404,
        # What the provider said. A status alone cannot tell a caller which of
        # the several things a 404 might mean actually happened.
        "upstream_message": "GitHub said: Not Found for /repos/acme/crm",
    }
    # The message opens with our sentence and quotes the provider from the
    # scrubbed details: the agent's connector tool shows the model `str(exc)`
    # and nothing else, so a reason kept only in the details never reached it.
    assert str(exc_info.value) == (
        "Connector operation was not found by the provider. "
        "The provider said: GitHub said: Not Found for /repos/acme/crm"
    )


class _BinaryResult(BaseModel):
    type: str = "binary_content"
    content_base64: str
    media_type: str
    size_bytes: int


async def test_execute_operation_normalizes_pydantic_binary_results():
    operation_repository = AsyncMock()
    operation_repository.get_by_connector_and_name.return_value = (
        ConnectorOperationEntity(
            id="google_drive:files_export",
            connector_id="google_drive",
            name="files_export",
            provider_operation_name="files_export",
            description="Export a file",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
    )
    operation_repository.get_by_connector_kind_and_name.return_value = (
        operation_repository.get_by_connector_and_name.return_value
    )

    account = _account()
    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(
                    id="google_drive",
                    auth_kind=ConnectorKind.COMPOSIO,
                )
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(
            execute_operation=AsyncMock(
                return_value=_BinaryResult(
                    content_base64="aGVsbG8=",
                    media_type="text/plain",
                    size_bytes=5,
                )
            )
        ),
        pod_connector_resolver=_resolver(account),
        connector_service=_composio_install_service(),
    )

    response = await _execute(
        service,
        operation_name="files_export",
        payload={"file_id": "123", "mime_type": "text/plain"},
    )

    assert response.result == {
        "type": "binary_content",
        "content_base64": "aGVsbG8=",
        "media_type": "text/plain",
        "size_bytes": 5,
    }


async def test_naming_one_operation_does_not_read_the_connector_catalog():
    """Asking for one schema cost the whole connector's schemas.

    `get_operation_details_batch` read every operation with its input and output
    schema, built two dictionaries out of them, and then picked the one asked
    for. On a connector the size of Jira that is tens of megabytes of JSON
    assembled in memory to answer a question about a single name -- the exact
    cost this endpoint's own docstring warns about, paid on the named path too.

    Asserted on the calls rather than the result, because the result was always
    right. That is what made it invisible.
    """
    operation_repository = _catalog_double(
        [
            ConnectorOperationEntity(
                id=f"jira:op_{index}",
                connector_id="jira",
                name=f"op_{index}",
                provider_operation_name=f"op_{index}",
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
            for index in range(200)
        ]
    )
    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(id="jira", auth_kind=ConnectorKind.HTTP)
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    response = await service.get_operation_details_batch(
        "jira", operation_names=["op_7"]
    )

    assert [item.name for item in response.items] == ["op_7"]
    assert response.total_operations == 200
    operation_repository.list_by_connector.assert_not_awaited()
    operation_repository.list_by_connector_and_names.assert_awaited_once()


def _install_double(operations, *, catalog=()):
    """The install side of the same read, narrowed the way production narrows it.

    Answering every name asked for regardless of what the install holds would
    let a precedence bug pass by making the install look like it owns
    everything; answering by name is what the repository does.

    `count_with_catalog_overlap` is derived from the same two lists rather than
    stubbed with a number, because the count it returns is `discovered` minus
    the names the catalog already has -- a double that answered any pair would
    certify arithmetic the database cannot produce.
    """
    repository = AsyncMock()
    catalog_names = {operation.name.strip().lower() for operation in catalog}

    async def _by_names(auth_config_id, names):
        wanted = {name.strip().lower() for name in names}
        return [
            operation
            for operation in operations
            if operation.name.strip().lower() in wanted
            or (operation.provider_operation_name or "").strip().lower() in wanted
        ]

    async def _overlap(auth_config_id, *, connector_id=None, kind=None):
        shadowed = sum(
            1
            for operation in operations
            if operation.name.strip().lower() in catalog_names
        )
        return len(operations), shadowed

    repository.list_by_auth_config_and_names.side_effect = _by_names
    repository.count_with_catalog_overlap.side_effect = _overlap
    return repository


async def test_an_install_operation_wins_by_its_provider_alias_too():
    """Install precedence has to hold whichever name the caller addressed.

    Where an install and the catalog both describe an operation, the install
    describes the server actually being called, so it wins. That rule was
    applied to the operation's own name and inverted for its provider alias:
    both were merged into one map, the name with an assignment and the alias
    with `setdefault`, so the catalog's alias landed first and the install's
    could not replace it. Asking by name got the install's schema and asking by
    alias got the catalog's -- two different answers about one operation,
    decided by which spelling the caller happened to use.
    """
    catalog_operations = [
        ConnectorOperationEntity(
            id="slack:send_message",
            connector_id="slack",
            name="send_message",
            provider_operation_name="chat.postMessage",
            description="Catalog copy.",
            input_schema={"type": "object", "title": "catalog"},
            output_schema={"type": "object"},
        )
    ]
    catalog = _catalog_double(catalog_operations)
    installs = _install_double(
        [
            ConnectorOperationEntity(
                id="install:send_message",
                connector_id="slack",
                name="send_message",
                provider_operation_name="chat.postMessage",
                description="Install copy.",
                input_schema={"type": "object", "title": "install"},
                output_schema={"type": "object"},
            )
        ],
        catalog=catalog_operations,
    )

    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(id="slack", auth_kind=ConnectorKind.HTTP)
            )
        ),
        operation_repository=catalog,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
        auth_config_operation_repository=installs,
    )
    auth_config_id = uuid4()

    by_name = await service.get_operation_details_batch(
        "slack", operation_names=["send_message"], auth_config_id=auth_config_id
    )
    by_alias = await service.get_operation_details_batch(
        "slack", operation_names=["chat.postMessage"], auth_config_id=auth_config_id
    )

    assert by_name.items[0].input_schema["title"] == "install"
    assert by_alias.items[0].input_schema["title"] == "install", (
        "the provider alias resolved to the catalog's schema while the "
        "operation's own name resolved to the install's"
    )


async def test_a_marked_account_whose_grant_is_confirmed_gone_asks_for_a_reconnect():
    """Resolution let a marked account through to be verified, and the refresh
    confirmed the grant is gone: the answer is the pod's reconnect, with its
    link, exactly as if resolution had refused it outright."""
    account = _account()
    account.status = AccountStatus.REAUTH_REQUIRED
    account.credentials = {"access_token": "old", "refresh_token": "r"}
    pod_id = uuid4()
    resolver = _resolver(account)
    resolver.pod_connectors.get_by_slug = AsyncMock(
        return_value=SimpleNamespace(slug="bigquery", pod_id=pod_id, id=uuid4())
    )
    resolver.resolve_any.return_value.pod_account = SimpleNamespace(
        owner_user_id=account.user_id
    )
    # An install whose token Lemma refreshes itself. A Composio call skips the
    # refresh -- Composio holds the token -- and is verified by the call.
    resolver.resolve_any.return_value.auth_config.kind = ConnectorKind.HTTP
    operation_repository = AsyncMock()
    operation_repository.get_by_connector_kind_and_name.return_value = (
        ConnectorOperationEntity(
            id="googlebigquery:query",
            connector_id="googlebigquery",
            name="query",
            provider_operation_name="GOOGLEBIGQUERY_QUERY",
            description="Query",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
    )
    connector_service = _composio_install_service()
    connector_service.get_account_credentials = AsyncMock(
        side_effect=ConnectorReauthRequiredError(reason="refresh_revoked")
    )
    service = ConnectorOperationService(
        connector_repository=AsyncMock(),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=resolver,
        connector_service=connector_service,
    )
    ctx = SimpleNamespace(
        actor=Person(user_id=account.user_id),
        delegating_user_id=None,
        user_id=account.user_id,
        can=AsyncMock(return_value=True),
    )

    with pytest.raises(ReauthRequiredError) as raised:
        await service.resolve_pod_connector_execution(
            ctx, pod_id=pod_id, slug="bigquery", operation_name="query", payload={}
        )

    assert raised.value.code == "REAUTH_REQUIRED"
    assert str(pod_id) in str(raised.value.details)
    connector_service.get_account_credentials.assert_awaited_once_with(
        account.id, account.user_id, account.organization_id, force_refresh=True
    )


async def test_a_detail_keeps_the_whole_description_a_summary_shortens():
    """The rules a server writes into a tool description -- here, that
    ``arguments`` is a JSON string -- sit past where a summary cuts. The
    detail is what is read before running, so it must keep them."""
    description = (
        "Call an agent discoverable tool that you have previously unlocked. "
        "Use this after unlocking a tool with unlock_discoverable_agent_tool. "
        "Pass `arguments` as a JSON-encoded string, not an object."
    )
    operation_repository = _catalog_double(
        [
            ConnectorOperationEntity(
                id="bank:call_discoverable_agent_tool",
                connector_id="bank",
                name="call_discoverable_agent_tool",
                provider_operation_name="call_discoverable_agent_tool",
                description=description,
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
        ]
    )
    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(id="bank", auth_kind=ConnectorKind.HTTP)
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    batch = await service.get_operation_details_batch("bank")
    summary = service.operation_summary(batch.items[0])

    assert batch.items[0].description == description
    assert summary.description.endswith("...")


async def test_an_agent_search_hit_names_the_inputs_and_the_api_one_does_not():
    """The agent's search says what an operation takes, so it need not guess
    ``name`` for ``customer_name``; the REST listing keeps its shape."""
    operation_repository = _catalog_double(
        [
            ConnectorOperationEntity(
                id="bank:get_user_information_by_name",
                connector_id="bank",
                name="get_user_information_by_name",
                provider_operation_name="get_user_information_by_name",
                description="Look up a customer by name.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "customer_name": {"type": "string"},
                        "include_closed": {"type": "boolean"},
                    },
                    "required": ["customer_name"],
                },
                output_schema={"type": "object"},
            )
        ]
    )
    service = ConnectorOperationService(
        connector_repository=AsyncMock(
            get=AsyncMock(
                return_value=ConnectorEntity(id="bank", auth_kind=ConnectorKind.HTTP)
            )
        ),
        operation_repository=operation_repository,
        operation_gateway=AsyncMock(),
        pod_connector_resolver=AsyncMock(),
    )

    for_agent = await service.discover_operations("bank", with_parameters=True)
    for_api = await service.discover_operations("bank")

    assert for_agent.items[0].model_dump()["parameters"] == {
        "required": ["customer_name: string"],
        "optional": ["include_closed: boolean"],
    }
    assert "parameters" not in for_api.items[0].model_dump()
