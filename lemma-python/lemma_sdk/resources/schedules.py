from __future__ import annotations

from uuid import UUID

from ..errors import LemmaNotFoundError
from ..openapi_client.api.schedules import (
    schedule_create,
    schedule_delete,
    schedule_enrolment_list,
    schedule_enrolment_turn_off,
    schedule_enrolment_turn_on,
    schedule_event_list,
    schedule_get,
    schedule_list,
    schedule_run_create,
    schedule_run_list,
    schedule_run_retry,
    schedule_skip_list,
    schedule_update,
)
from ..openapi_client.models.create_schedule_request import CreateScheduleRequest
from ..openapi_client.models.enrolment_list_response import EnrolmentListResponse
from ..openapi_client.models.enrolment_response import EnrolmentResponse
from ..openapi_client.models.event_catalog_response import EventCatalogResponse
from ..openapi_client.models.schedule_detail_response import ScheduleDetailResponse
from ..openapi_client.models.schedule_list_response import ScheduleListResponse
from ..openapi_client.models.schedule_run_list_response import ScheduleRunListResponse
from ..openapi_client.models.schedule_run_response import ScheduleRunResponse
from ..openapi_client.models.schedule_run_status import ScheduleRunStatus
from ..openapi_client.models.schedule_type import ScheduleType
from ..openapi_client.models.trigger_skip_list_response import (
    TriggerSkipListResponse,
)
from ..openapi_client.models.update_schedule_request import UpdateScheduleRequest
from ..openapi_client.types import UNSET
from .base import BoundResource, as_uuid


class PodSchedules(BoundResource):
    def _schedule_id(self, schedule: str) -> UUID:
        """Resolve a schedule id or name to an id.

        The name goes to the server's exact-match filter rather than being
        matched client-side over a listing: a listing is capped, so a pod with
        more schedules than the cap reported "not found" for a schedule that
        exists -- and every name-addressed call paid for a full page first.
        """
        try:
            return as_uuid(schedule)
        except ValueError:
            pass

        page = self.list(name=schedule, limit=2)
        for item in getattr(page, "items", []) or []:
            if getattr(item, "name", None) == schedule:
                return item.id
        raise LemmaNotFoundError(
            status_code=404,
            message=(
                f"No schedule named {schedule!r} in this pod. "
                "Pass a schedule id, or list schedules to see the names."
            ),
        )

    def list(
        self,
        *,
        schedule_type: ScheduleType | str | None = None,
        is_active: bool | None = None,
        agent_name: str | None = None,
        workflow_name: str | None = None,
        name: str | None = None,
        limit: int = 100,
        page_token: str | None = None,
    ) -> ScheduleListResponse:
        if isinstance(schedule_type, str):
            schedule_type = ScheduleType(schedule_type)
        return self._call(
            schedule_list,
            self._pod_uuid(),
            schedule_type=schedule_type if schedule_type is not None else UNSET,
            is_active=is_active if is_active is not None else UNSET,
            agent_name=agent_name if agent_name is not None else UNSET,
            workflow_name=workflow_name if workflow_name is not None else UNSET,
            name=name if name is not None else UNSET,
            limit=limit,
            page_token=page_token if page_token is not None else UNSET,
        )

    def events(self) -> EventCatalogResponse:
        """What a schedule here can start on: the platform's own events, then
        those of every MCP server you connected in this organization."""
        return self._call(schedule_event_list, self._pod_uuid())

    def create(self, request: CreateScheduleRequest) -> ScheduleDetailResponse:
        return self._call(schedule_create, self._pod_uuid(), body=request)

    def get(self, schedule_id: str) -> ScheduleDetailResponse:
        return self._call(
            schedule_get, self._pod_uuid(), self._schedule_id(schedule_id)
        )

    def update(
        self, schedule_id: str, request: UpdateScheduleRequest
    ) -> ScheduleDetailResponse:
        return self._call(
            schedule_update,
            self._pod_uuid(),
            self._schedule_id(schedule_id),
            body=request,
        )

    def delete(self, schedule_id: str) -> None:
        self._call(schedule_delete, self._pod_uuid(), self._schedule_id(schedule_id))

    def runs(
        self,
        schedule_id: str,
        *,
        limit: int = 100,
        status: ScheduleRunStatus | str | None = None,
        skipped: bool | None = None,
    ) -> ScheduleRunListResponse:
        """A schedule's runs, newest first.

        `status` keeps runs reporting that status (a target's outcome once it
        has one). `skipped=True` keeps only events the schedule's filter
        skipped, `skipped=False` leaves them out -- what a busy webhook
        schedule's history usually needs.
        """
        if isinstance(status, str):
            status = ScheduleRunStatus(status.upper())
        return self._call(
            schedule_run_list,
            self._pod_uuid(),
            self._schedule_id(schedule_id),
            limit=limit,
            status=status if status is not None else UNSET,
            skipped=skipped if skipped is not None else UNSET,
        )

    def skips(
        self,
        schedule_id: str,
        *,
        limit: int = 50,
        page_token: str | None = None,
    ) -> TriggerSkipListResponse:
        """What a trigger let pass without firing, newest first, aggregated.

        One item stands for every change of a delivered page skipped for one
        reason (`bulk_write`, `import_write`, `fire_cap`), with its `count`:
        what a run history shows as "skipped N changes from a bulk write".
        Pass the response's `next_page_token` back for the next page.
        """
        return self._call(
            schedule_skip_list,
            self._pod_uuid(),
            self._schedule_id(schedule_id),
            limit=limit,
            page_token=page_token if page_token is not None else UNSET,
        )

    def run_now(self, schedule_id: str) -> ScheduleRunResponse:
        """Start one run of a TIME schedule now, outside its timing, as you.

        Answers the run, ``PROCESSING`` until its target is handed over. Held
        to the schedule's daily ceiling and ``max_concurrent_runs`` like any
        firing. A WEBHOOK or DATASTORE schedule is refused (422), as is a
        paused one (409).
        """
        return self._call(
            schedule_run_create, self._pod_uuid(), self._schedule_id(schedule_id)
        )

    def retry_run(self, schedule_id: str, run_id: str) -> ScheduleRunResponse:
        return self._call(
            schedule_run_retry,
            self._pod_uuid(),
            self._schedule_id(schedule_id),
            as_uuid(run_id),
        )

    def enrolments(self, schedule_id: str) -> EnrolmentListResponse:
        """Who has a PER_MEMBER schedule on: everyone, if you may change it;
        otherwise only you."""
        return self._call(
            schedule_enrolment_list, self._pod_uuid(), self._schedule_id(schedule_id)
        )

    def turn_on_for_me(
        self, schedule_id: str, *, pod_account_id: str | None = None
    ) -> EnrolmentResponse:
        """Turn a PER_MEMBER schedule on for yourself: it runs as you, with your
        accounts, from now on. One that listens for an event listens on your own
        account: ``pod_account_id`` says which, when you have several."""
        return self._call(
            schedule_enrolment_turn_on,
            self._pod_uuid(),
            self._schedule_id(schedule_id),
            pod_account_id=as_uuid(pod_account_id) if pod_account_id else UNSET,
        )

    def turn_off_for_me(self, schedule_id: str) -> None:
        """Turn a PER_MEMBER schedule off for yourself. Others' stay on."""
        self._call(
            schedule_enrolment_turn_off,
            self._pod_uuid(),
            self._schedule_id(schedule_id),
        )
