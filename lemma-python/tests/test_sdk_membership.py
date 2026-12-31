"""Pod members, roles and join requests; organization members and invitations.

Each facade is checked for what it puts on the wire: the generated endpoint,
the path ids as UUIDs, and the body as the request model reads it.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from lemma_sdk.openapi_client.api.contacts import contact_list, contact_update
from lemma_sdk.openapi_client.api.organizations import (
    org_invitation_invite,
    org_invitation_list,
    org_member_update_role,
)
from lemma_sdk.openapi_client.api.pod_join_requests import (
    pod_join_request_approve,
    pod_join_request_list,
)
from lemma_sdk.openapi_client.api.pod_members import (
    pod_member_add,
    pod_member_hand_over,
    pod_member_lookup_by_email,
    pod_member_remove,
    pod_member_update_roles,
    pod_member_work,
)
from lemma_sdk.openapi_client.api.pod_roles import (
    pod_role_permissions_replace,
    pod_roles_update,
)
from lemma_sdk.openapi_client.models.organization_invitation_status import (
    OrganizationInvitationStatus,
)
from lemma_sdk.openapi_client.models.pod_join_request_status import (
    PodJoinRequestStatus,
)
from lemma_sdk.openapi_client.types import UNSET
from lemma_sdk.resources import (
    Orgs,
    PodContacts,
    PodJoinRequests,
    PodMembers,
    PodRoles,
)

POD = uuid4()
ORG = uuid4()
MEMBER = uuid4()


class RecordingTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, tuple[Any, ...], dict[str, Any]]] = []

    def call(self, endpoint: Any, *path_args: Any, **kwargs: Any) -> Any:
        self.calls.append((endpoint, path_args, kwargs))
        return None


def _body(kwargs: dict[str, Any]) -> dict[str, Any]:
    return kwargs["body_model"].from_dict(kwargs["body"]).to_dict()


def test_pod_member_add_update_remove_and_lookup() -> None:
    transport = RecordingTransport()
    members = PodMembers(transport, pod_id=POD)

    members.add(str(MEMBER), roles=["POD_EDITOR"])
    members.update_roles(MEMBER, roles=["POD_VIEWER", "reviewer"])
    members.remove(str(MEMBER))
    members.lookup_by_email("dana@example.com")

    add, update, remove, lookup = transport.calls
    assert add[0] is pod_member_add and add[1] == (POD,)
    assert _body(add[2]) == {
        "organization_member_id": str(MEMBER),
        "roles": ["POD_EDITOR"],
    }
    assert update[0] is pod_member_update_roles and update[1] == (POD, MEMBER)
    assert _body(update[2]) == {"roles": ["POD_VIEWER", "reviewer"]}
    assert remove[0] is pod_member_remove and remove[1] == (POD, MEMBER)
    assert lookup[0] is pod_member_lookup_by_email
    assert lookup[2]["email"] == "dana@example.com"


def test_pod_role_update_replaces_description_and_permissions() -> None:
    transport = RecordingTransport()
    roles = PodRoles(transport, pod_id=POD)

    roles.update("reviewer", description="Reads and comments")
    roles.replace_permissions(
        "reviewer",
        [
            {
                "resource_type": "datastore_table",
                "resource_name": "tickets",
                "permission_ids": ["table.read"],
            }
        ],
    )

    update, replace = transport.calls
    assert update[0] is pod_roles_update and update[1] == (POD, "reviewer")
    assert _body(update[2]) == {
        "name": "reviewer",
        "description": "Reads and comments",
        "permission_ids": [],
    }
    assert replace[0] is pod_role_permissions_replace
    assert _body(replace[2])["grants"][0]["resource_name"] == "tickets"


def test_join_requests_list_by_status_and_approve_with_a_role() -> None:
    transport = RecordingTransport()
    requests = PodJoinRequests(transport, pod_id=POD)
    request_id = uuid4()

    requests.list(status="approved", limit=10)
    requests.approve(str(request_id), pod_role="POD_EDITOR")

    listed, approved = transport.calls
    assert listed[0] is pod_join_request_list
    assert listed[2]["status_filter"] is PodJoinRequestStatus.APPROVED
    assert listed[2]["limit"] == 10
    assert approved[0] is pod_join_request_approve
    assert approved[1] == (POD, request_id)
    assert approved[2]["body"] == {"pod_role": "POD_EDITOR"}


def test_org_member_role_and_invitations() -> None:
    transport = RecordingTransport()
    orgs = Orgs(transport)

    orgs.update_member_role(str(ORG), str(MEMBER), role="ORG_EDITOR")
    orgs.invite(
        str(ORG),
        email="sam@example.com",
        role="ORG_MEMBER",
        pod_id=str(POD),
        pod_role="POD_USER",
    )
    orgs.invitations(str(ORG))
    orgs.invitations(str(ORG), status="pending")

    role, invite, listed, pending = transport.calls
    assert role[0] is org_member_update_role and role[1] == (ORG, MEMBER)
    assert _body(role[2]) == {"role": "ORG_EDITOR"}
    assert invite[0] is org_invitation_invite and invite[1] == (ORG,)
    assert _body(invite[2]) == {
        "email": "sam@example.com",
        "role": "ORG_MEMBER",
        "pod_id": str(POD),
        "pod_role": "POD_USER",
    }
    assert listed[0] is org_invitation_list and listed[2]["status"] is UNSET
    assert pending[2]["status"] is OrganizationInvitationStatus.PENDING


def test_contacts_search_and_block() -> None:
    transport = RecordingTransport()
    contacts = PodContacts(transport, pod_id=POD)
    contact = uuid4()

    contacts.list(q="dana")
    contacts.set_blocked(contact, True)

    listed, blocked = transport.calls
    assert listed[0] is contact_list and listed[2]["q"] == "dana"
    assert blocked[0] is contact_update
    assert blocked[1] == (POD, UUID(str(contact)))
    assert blocked[2]["body"] == {"blocked": True}


def test_handing_over_names_both_people_by_user_id() -> None:
    transport = RecordingTransport()
    members = PodMembers(transport, pod_id=POD)
    leaver, taker = uuid4(), uuid4()

    members.work(str(leaver))
    members.hand_over(str(leaver), taker, include_personal=True)

    (work, work_ids, _), (hand_over, hand_ids, sent) = transport.calls
    assert (work, work_ids) == (pod_member_work, (POD, leaver))
    assert (hand_over, hand_ids) == (pod_member_hand_over, (POD,))
    assert sent["body"] == {
        "from_user_id": str(leaver),
        "to_user_id": str(taker),
        "include_personal": True,
    }
