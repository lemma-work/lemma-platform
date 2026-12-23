"""Whose a wait is: the member it names, or whoever holds the role it names.

A role is matched by its holders now, not when the form was asked: somebody
given the role since may answer, and somebody it was taken from may not.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, or_, select

from app.core.authorization.models import RoleAssignmentModel, RoleModel
from app.modules.workflow.infrastructure.models import WorkflowRunWaitModel


def assigned_to(pod_member_ids: Sequence[UUID]) -> ColumnElement[bool]:
    """The waits these memberships were asked to answer. Memberships of
    different pods may be mixed: a role counts only in its own pod."""
    wait = WorkflowRunWaitModel
    holds_its_role = (
        select(RoleModel.id)
        .join(RoleAssignmentModel, RoleAssignmentModel.role_id == RoleModel.id)
        .where(
            RoleModel.pod_id == wait.pod_id,
            RoleModel.name == wait.assigned_role,
            RoleAssignmentModel.principal_type == "POD_MEMBER",
            RoleAssignmentModel.principal_id.in_(pod_member_ids),
        )
        .exists()
    )
    return or_(wait.assigned_pod_member_id.in_(pod_member_ids), holds_its_role)


__all__ = ["assigned_to"]
