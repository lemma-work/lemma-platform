from uuid import UUID
from app.core.infrastructure.work import WorkWriter
from app.modules.workflow.execution.wait_work import write_admission
from typing import List

from app.core.authorization.context import (
    Context,
    ResourceRef,
    ResourceType,
    ResourceVisibility,
)
from app.core.authorization.permissions import Permissions
from app.core.helpers.slug import normalize_resource_name
from app.modules.icon.contracts import IconCleanupPort
from app.modules.pod.contracts.grantees import pod_role_names
from app.modules.workflow.domain.workflow import (
    WorkflowEntity,
    WorkflowSummaryEntity,
    WorkflowUpdateEntity,
    WorkflowMode,
)
from app.modules.workflow.domain.graph import WorkflowEdge
from app.modules.workflow.domain.nodes import FormNode, WorkflowNode
from app.modules.workflow.domain.errors import (
    GraphValidationError,
    WorkflowConflictError,
    WorkflowValidationError,
)
from app.modules.workflow.domain.run_title import validate_run_title
from app.modules.workflow.domain.start import WorkflowStart
from app.modules.workflow.infrastructure.repositories import (
    SqlAlchemyWorkflowRepository,
)
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork


class WorkflowService:
    def __init__(
        self,
        uow: SqlAlchemyUnitOfWork,
        _schedule_adapter: object | None = None,
        authorization_service: object | None = None,
        icon_service: IconCleanupPort | None = None,
    ):
        self.uow = uow
        self.flow_repo = SqlAlchemyWorkflowRepository(uow)
        self.authorization_service = authorization_service
        self.icon_service = icon_service

    async def _require_action(
        self,
        *,
        requester_user_id: UUID | None,
        action: str,
        pod_id: UUID,
        flow_id: UUID | None = None,
        ctx: Context | None = None,
    ) -> None:
        if ctx is not None:
            await ctx.require(
                action,
                ResourceRef(
                    resource_type=ResourceType.WORKFLOW
                    if flow_id
                    else ResourceType.POD,
                    resource_id=flow_id or pod_id,
                    pod_id=pod_id,
                ),
            )
            return

        if requester_user_id is not None:
            raise RuntimeError("Context is required for workflow authorization")

    async def create_workflow(
        self,
        pod_id: UUID,
        name: str,
        description: str | None = None,
        icon_url: str | None = None,
        start: WorkflowStart | None = None,
        mode: WorkflowMode = WorkflowMode.GLOBAL,
        visibility: ResourceVisibility | str | None = None,
        nodes: List[WorkflowNode] | None = None,
        edges: List[WorkflowEdge] | None = None,
        requester_user_id: UUID | None = None,
        ctx: Context | None = None,
        run_title: List[str] | None = None,
        max_concurrent_runs: int | None = None,
    ) -> WorkflowEntity:
        await self._require_action(
            requester_user_id=requester_user_id,
            action=Permissions.WORKFLOW_CREATE,
            pod_id=pod_id,
            ctx=ctx,
        )
        normalized_name = normalize_resource_name(name)
        existing = await self.flow_repo.get_by_name(pod_id, normalized_name)
        if existing:
            raise WorkflowConflictError(
                f"Workflow with name '{normalized_name}' already exists in pod {pod_id}"
            )
        normalized_visibility = self._normalize_workflow_visibility(visibility)
        flow = WorkflowEntity(
            pod_id=pod_id,
            user_id=requester_user_id,
            name=normalized_name,
            description=description,
            icon_url=icon_url,
            start=start,
            mode=mode,
            visibility=normalized_visibility,
            nodes=nodes or [],
            edges=edges or [],
            run_title=validate_run_title(run_title),
            max_concurrent_runs=max_concurrent_runs,
        )
        # Validation raises GraphValidationError (422) listing every issue and
        # stamps entry_node_id. Empty shells skip validation until a graph is
        # uploaded via update_workflow_graph.
        flow.validate_graph()
        return await self.flow_repo.create(flow)

    async def get_workflow_by_name(
        self,
        pod_id: UUID,
        name: str,
        requester_user_id: UUID | None = None,
        ctx: Context | None = None,
    ) -> WorkflowEntity | None:
        flow = await self.flow_repo.get_by_name(pod_id, name, ctx=ctx)
        if flow and requester_user_id is not None:
            await self._require_action(
                requester_user_id=requester_user_id,
                action=Permissions.WORKFLOW_READ,
                pod_id=flow.pod_id,
                flow_id=flow.id,
                ctx=ctx,
            )
        return flow

    async def get_workflow(
        self,
        flow_id: UUID,
        requester_user_id: UUID | None = None,
        ctx: Context | None = None,
    ) -> WorkflowEntity | None:
        flow = await self.flow_repo.get(flow_id, ctx=ctx)
        if flow and requester_user_id is not None:
            await self._require_action(
                requester_user_id=requester_user_id,
                action=Permissions.WORKFLOW_READ,
                pod_id=flow.pod_id,
                flow_id=flow.id,
                ctx=ctx,
            )
        return flow

    async def update_workflow(
        self,
        flow_id: UUID,
        update_data: WorkflowUpdateEntity,
        requester_user_id: UUID | None = None,
        ctx: Context | None = None,
    ) -> WorkflowEntity:
        flow = await self.flow_repo.get(flow_id, ctx=ctx)
        if not flow:
            raise ValueError("Workflow not found")
        await self._require_action(
            requester_user_id=requester_user_id,
            action=Permissions.WORKFLOW_UPDATE,
            pod_id=flow.pod_id,
            flow_id=flow.id,
            ctx=ctx,
        )
        old_icon_url = flow.icon_url

        if "description" in update_data.model_fields_set:
            flow.description = update_data.description
        if "icon_url" in update_data.model_fields_set:
            flow.icon_url = update_data.icon_url
        if "mode" in update_data.model_fields_set:
            flow.mode = update_data.mode
        if "start" in update_data.model_fields_set:
            flow.start = update_data.start
        if "run_title" in update_data.model_fields_set:
            flow.run_title = validate_run_title(update_data.run_title)
        if "visibility" in update_data.model_fields_set:
            flow.visibility = self._normalize_workflow_visibility(
                update_data.visibility
            )
        if "max_concurrent_runs" in update_data.model_fields_set:
            flow.max_concurrent_runs = update_data.max_concurrent_runs
            # A raised or removed limit makes room no finishing run will hand
            # on; parked runs are admitted into it by a work item in this
            # transaction.
            await write_admission(
                WorkWriter(self.uow.session), pod_id=flow.pod_id, flow_id=flow.id
            )

        updated = await self.flow_repo.update(flow)
        if self.icon_service and old_icon_url != updated.icon_url:
            await self.icon_service.delete_by_url(old_icon_url)
        return updated

    @staticmethod
    def _normalize_workflow_visibility(value: ResourceVisibility | str | None) -> str:
        if value is None:
            return ResourceVisibility.POD.value
        raw = value.value if isinstance(value, ResourceVisibility) else str(value)
        try:
            visibility = ResourceVisibility(raw.upper())
        except ValueError as exc:
            raise WorkflowValidationError(f"Invalid visibility: {value}") from exc
        return visibility.value

    async def update_workflow_graph(
        self,
        flow_id: UUID,
        nodes: List[WorkflowNode],
        edges: List[WorkflowEdge],
        start: WorkflowStart | None = None,
        requester_user_id: UUID | None = None,
        ctx: Context | None = None,
    ) -> WorkflowEntity:
        flow = await self.flow_repo.get(flow_id, ctx=ctx)
        if not flow:
            raise ValueError("Workflow not found")
        await self._require_action(
            requester_user_id=requester_user_id,
            action=Permissions.WORKFLOW_UPDATE,
            pod_id=flow.pod_id,
            flow_id=flow.id,
            ctx=ctx,
        )

        flow.nodes = nodes
        flow.edges = edges
        if start:
            flow.start = start

        # Raises GraphValidationError and stamps entry_node_id.
        flow.validate_graph()
        await self._require_known_roles(flow)

        return await self.flow_repo.update(flow)

    async def _require_known_roles(self, flow: WorkflowEntity) -> None:
        """A form for a role the pod does not have would ask nobody and wait."""
        asked = {
            node.id: node.config.assignee_role
            for node in flow.nodes
            if isinstance(node, FormNode) and node.config.assignee_role
        }
        if not asked:
            return
        known = await pod_role_names(self.uow.session, pod_id=flow.pod_id)
        issues = [
            f"form '{node_id}' is for the role '{role}', which this pod does not "
            f"have; its roles are {', '.join(sorted(known))}"
            for node_id, role in asked.items()
            if role not in known
        ]
        if issues:
            raise GraphValidationError(issues)

    async def list_workflows(
        self,
        pod_id: UUID,
        *,
        limit: int = 100,
        cursor: UUID | None = None,
        requester_user_id: UUID | None = None,
        ctx: Context | None = None,
    ) -> tuple[List[WorkflowEntity], UUID | None]:
        if ctx is None:
            raise RuntimeError("Context is required for workflow listing")
        await self._require_action(
            requester_user_id=requester_user_id,
            action=Permissions.WORKFLOW_READ,
            pod_id=pod_id,
            ctx=ctx,
        )
        return await self.flow_repo.list_visible_by_pod(
            pod_id,
            ctx=ctx,
            limit=limit,
            cursor=cursor,
        )

    async def list_workflow_summaries(
        self,
        pod_id: UUID,
        *,
        limit: int = 100,
        cursor: UUID | None = None,
        requester_user_id: UUID | None = None,
        ctx: Context | None = None,
    ) -> tuple[List["WorkflowSummaryEntity"], UUID | None]:
        if ctx is None:
            raise RuntimeError("Context is required for workflow listing")
        await self._require_action(
            requester_user_id=requester_user_id,
            action=Permissions.WORKFLOW_READ,
            pod_id=pod_id,
            ctx=ctx,
        )
        return await self.flow_repo.list_summaries_visible_by_pod(
            pod_id,
            ctx=ctx,
            limit=limit,
            cursor=cursor,
        )

    async def delete_workflow(
        self,
        flow_id: UUID,
        requester_user_id: UUID | None = None,
        ctx: Context | None = None,
    ) -> None:
        flow = await self.flow_repo.get(flow_id, ctx=ctx)
        old_icon_url = flow.icon_url if flow else None
        # Always through the authorizer: its owner rule lets a creator delete
        # their workflow while they are still in the pod, and gates a workload.
        if flow and requester_user_id is not None:
            await self._require_action(
                requester_user_id=requester_user_id,
                action=Permissions.WORKFLOW_DELETE,
                pod_id=flow.pod_id,
                flow_id=flow.id,
                ctx=ctx,
            )
        await self.flow_repo.delete(flow_id)
        if self.icon_service:
            await self.icon_service.delete_by_url(old_icon_url)
