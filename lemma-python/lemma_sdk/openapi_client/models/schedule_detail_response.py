from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field
from dateutil.parser import isoparse

from ..models.schedule_detail_response_kind import ScheduleDetailResponseKind
from ..models.schedule_fire_status import ScheduleFireStatus
from ..models.schedule_type import ScheduleType
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.enrolment_response import EnrolmentResponse
    from ..models.listening_response import ListeningResponse
    from ..models.schedule_detail_response_config import ScheduleDetailResponseConfig
    from ..models.schedule_detail_response_filter_output_schema_type_0 import (
        ScheduleDetailResponseFilterOutputSchemaType0,
    )


T = TypeVar("T", bound="ScheduleDetailResponse")


@_attrs_define
class ScheduleDetailResponse:
    """Schedule detail response.

    Attributes:
        agent_id (None | UUID):
        config (ScheduleDetailResponseConfig):
        connector_trigger_id (None | str):
        created_at (datetime.datetime):
        filter_instruction (None | str):
        filter_output_schema (None | ScheduleDetailResponseFilterOutputSchemaType0):
        id (UUID):
        is_active (bool):
        is_internal (bool):
        name (None | str):
        paused_by_failures (bool): True when the failure breaker paused this schedule, as opposed to a person pausing
            it. Reactivating resets the failure count.
        pod_id (None | UUID):
        schedule_type (ScheduleType): Type of schedule source.
        updated_at (datetime.datetime):
        user_id (UUID):
        visibility (str):
        workflow_id (None | UUID):
        account_id (None | Unset | UUID): Deprecated and always null; see `pod_connector`.
        agent_name (None | str | Unset):
        allowed_actions (list[str] | Unset): What the caller may do with this schedule. `schedule.update` covers pausing
            and resuming it as well as changing it. On somebody else's `PERSONAL` schedule (`user_id` is not the caller) it
            covers only the former: changing what the schedule does is its owner's alone, and is refused with
            `SCHEDULE_PERSONAL_EDIT_REFUSED`.
        consecutive_failures (int | Unset):  Default: 0.
        enrolled_count (int | None | Unset): PER_MEMBER: how many members have it on.
        include_outside_rows (bool | Unset):  Default: False.
        instruction (None | str | Unset):
        kind (ScheduleDetailResponseKind | Unset):  Default: ScheduleDetailResponseKind.PERSONAL.
        last_error (None | str | Unset):
        last_fire_status (None | ScheduleFireStatus | Unset):
        last_fired_at (datetime.datetime | None | Unset):
        last_run_id (None | str | Unset):
        last_skipped_because (None | str | Unset): Why the last event started nothing, when `last_fire_status` is
            `FILTERED`: `filter` (the schedule's filter said no, or could not tell), `condition_not_met`,
            `max_concurrent_runs`, `fire_cap`, `run_person_account_inactive`, or another of the reasons a run's
            `metadata.skipped_because` and a skip's `reason` give. Absent when the event started something, or no reason was
            kept.
        listening (ListeningResponse | None | Unset): For a schedule on an MCP server's event: whether it is still
            hearing from the server. Absent for every other schedule.
        my_enrolment (EnrolmentResponse | None | Unset): PER_MEMBER: whether it runs for you, and why not if paused.
        next_fire_at (datetime.datetime | None | Unset): TIME schedules: the next instant it fires, in UTC. Absent while
            paused, after a one-time schedule has fired, and for other types.
        next_fire_at_local (None | str | Unset): `next_fire_at` read in the schedule's `config.timezone` (UTC when it
            sets none), as an ISO 8601 time with its offset.
        paused_by_user_id (None | Unset | UUID): Who paused it, when a person did. Absent for a platform pause.
        paused_reason (None | str | Unset): Why the platform paused this schedule: `fire_cap` (it fired more than its
            daily ceiling), `consecutive_failures`, `fire_failed` (a scheduled run could not be started),
            `SCHEDULE_OWNER_LEFT_POD`, `SCHEDULE_OWNER_INACTIVE` (that person's account is closed), `STEWARD_LEFT` (a team
            schedule's runner left), `MCP_AUTHOR_LEFT_POD`, `MCP_SUBSCRIPTION_LAPSED`, `MCP_CONNECTOR_UNRESOLVED`,
            `SOURCE_GONE`, `ORG_STOOD_DOWN`, or another system reason. Absent while it runs, or when a person paused it (see
            `paused_by_user_id`). Reactivating clears it.
        pod_connector (None | str | Unset): The pod connector it listens through, by slug.
        workflow_name (None | str | Unset):
    """

    agent_id: None | UUID
    config: ScheduleDetailResponseConfig
    connector_trigger_id: None | str
    created_at: datetime.datetime
    filter_instruction: None | str
    filter_output_schema: None | ScheduleDetailResponseFilterOutputSchemaType0
    id: UUID
    is_active: bool
    is_internal: bool
    name: None | str
    paused_by_failures: bool
    pod_id: None | UUID
    schedule_type: ScheduleType
    updated_at: datetime.datetime
    user_id: UUID
    visibility: str
    workflow_id: None | UUID
    account_id: None | Unset | UUID = UNSET
    agent_name: None | str | Unset = UNSET
    allowed_actions: list[str] | Unset = UNSET
    consecutive_failures: int | Unset = 0
    enrolled_count: int | None | Unset = UNSET
    include_outside_rows: bool | Unset = False
    instruction: None | str | Unset = UNSET
    kind: ScheduleDetailResponseKind | Unset = ScheduleDetailResponseKind.PERSONAL
    last_error: None | str | Unset = UNSET
    last_fire_status: None | ScheduleFireStatus | Unset = UNSET
    last_fired_at: datetime.datetime | None | Unset = UNSET
    last_run_id: None | str | Unset = UNSET
    last_skipped_because: None | str | Unset = UNSET
    listening: ListeningResponse | None | Unset = UNSET
    my_enrolment: EnrolmentResponse | None | Unset = UNSET
    next_fire_at: datetime.datetime | None | Unset = UNSET
    next_fire_at_local: None | str | Unset = UNSET
    paused_by_user_id: None | Unset | UUID = UNSET
    paused_reason: None | str | Unset = UNSET
    pod_connector: None | str | Unset = UNSET
    workflow_name: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.enrolment_response import EnrolmentResponse
        from ..models.listening_response import ListeningResponse
        from ..models.schedule_detail_response_filter_output_schema_type_0 import (
            ScheduleDetailResponseFilterOutputSchemaType0,
        )

        agent_id: None | str
        if isinstance(self.agent_id, UUID):
            agent_id = str(self.agent_id)
        else:
            agent_id = self.agent_id

        config = self.config.to_dict()

        connector_trigger_id: None | str
        connector_trigger_id = self.connector_trigger_id

        created_at = self.created_at.isoformat()

        filter_instruction: None | str
        filter_instruction = self.filter_instruction

        filter_output_schema: dict[str, Any] | None
        if isinstance(
            self.filter_output_schema, ScheduleDetailResponseFilterOutputSchemaType0
        ):
            filter_output_schema = self.filter_output_schema.to_dict()
        else:
            filter_output_schema = self.filter_output_schema

        id = str(self.id)

        is_active = self.is_active

        is_internal = self.is_internal

        name: None | str
        name = self.name

        paused_by_failures = self.paused_by_failures

        pod_id: None | str
        if isinstance(self.pod_id, UUID):
            pod_id = str(self.pod_id)
        else:
            pod_id = self.pod_id

        schedule_type = self.schedule_type.value

        updated_at = self.updated_at.isoformat()

        user_id = str(self.user_id)

        visibility = self.visibility

        workflow_id: None | str
        if isinstance(self.workflow_id, UUID):
            workflow_id = str(self.workflow_id)
        else:
            workflow_id = self.workflow_id

        account_id: None | str | Unset
        if isinstance(self.account_id, Unset):
            account_id = UNSET
        elif isinstance(self.account_id, UUID):
            account_id = str(self.account_id)
        else:
            account_id = self.account_id

        agent_name: None | str | Unset
        if isinstance(self.agent_name, Unset):
            agent_name = UNSET
        else:
            agent_name = self.agent_name

        allowed_actions: list[str] | Unset = UNSET
        if not isinstance(self.allowed_actions, Unset):
            allowed_actions = self.allowed_actions

        consecutive_failures = self.consecutive_failures

        enrolled_count: int | None | Unset
        if isinstance(self.enrolled_count, Unset):
            enrolled_count = UNSET
        else:
            enrolled_count = self.enrolled_count

        include_outside_rows = self.include_outside_rows

        instruction: None | str | Unset
        if isinstance(self.instruction, Unset):
            instruction = UNSET
        else:
            instruction = self.instruction

        kind: str | Unset = UNSET
        if not isinstance(self.kind, Unset):
            kind = self.kind.value

        last_error: None | str | Unset
        if isinstance(self.last_error, Unset):
            last_error = UNSET
        else:
            last_error = self.last_error

        last_fire_status: None | str | Unset
        if isinstance(self.last_fire_status, Unset):
            last_fire_status = UNSET
        elif isinstance(self.last_fire_status, ScheduleFireStatus):
            last_fire_status = self.last_fire_status.value
        else:
            last_fire_status = self.last_fire_status

        last_fired_at: None | str | Unset
        if isinstance(self.last_fired_at, Unset):
            last_fired_at = UNSET
        elif isinstance(self.last_fired_at, datetime.datetime):
            last_fired_at = self.last_fired_at.isoformat()
        else:
            last_fired_at = self.last_fired_at

        last_run_id: None | str | Unset
        if isinstance(self.last_run_id, Unset):
            last_run_id = UNSET
        else:
            last_run_id = self.last_run_id

        last_skipped_because: None | str | Unset
        if isinstance(self.last_skipped_because, Unset):
            last_skipped_because = UNSET
        else:
            last_skipped_because = self.last_skipped_because

        listening: dict[str, Any] | None | Unset
        if isinstance(self.listening, Unset):
            listening = UNSET
        elif isinstance(self.listening, ListeningResponse):
            listening = self.listening.to_dict()
        else:
            listening = self.listening

        my_enrolment: dict[str, Any] | None | Unset
        if isinstance(self.my_enrolment, Unset):
            my_enrolment = UNSET
        elif isinstance(self.my_enrolment, EnrolmentResponse):
            my_enrolment = self.my_enrolment.to_dict()
        else:
            my_enrolment = self.my_enrolment

        next_fire_at: None | str | Unset
        if isinstance(self.next_fire_at, Unset):
            next_fire_at = UNSET
        elif isinstance(self.next_fire_at, datetime.datetime):
            next_fire_at = self.next_fire_at.isoformat()
        else:
            next_fire_at = self.next_fire_at

        next_fire_at_local: None | str | Unset
        if isinstance(self.next_fire_at_local, Unset):
            next_fire_at_local = UNSET
        else:
            next_fire_at_local = self.next_fire_at_local

        paused_by_user_id: None | str | Unset
        if isinstance(self.paused_by_user_id, Unset):
            paused_by_user_id = UNSET
        elif isinstance(self.paused_by_user_id, UUID):
            paused_by_user_id = str(self.paused_by_user_id)
        else:
            paused_by_user_id = self.paused_by_user_id

        paused_reason: None | str | Unset
        if isinstance(self.paused_reason, Unset):
            paused_reason = UNSET
        else:
            paused_reason = self.paused_reason

        pod_connector: None | str | Unset
        if isinstance(self.pod_connector, Unset):
            pod_connector = UNSET
        else:
            pod_connector = self.pod_connector

        workflow_name: None | str | Unset
        if isinstance(self.workflow_name, Unset):
            workflow_name = UNSET
        else:
            workflow_name = self.workflow_name

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "agent_id": agent_id,
                "config": config,
                "connector_trigger_id": connector_trigger_id,
                "created_at": created_at,
                "filter_instruction": filter_instruction,
                "filter_output_schema": filter_output_schema,
                "id": id,
                "is_active": is_active,
                "is_internal": is_internal,
                "name": name,
                "paused_by_failures": paused_by_failures,
                "pod_id": pod_id,
                "schedule_type": schedule_type,
                "updated_at": updated_at,
                "user_id": user_id,
                "visibility": visibility,
                "workflow_id": workflow_id,
            }
        )
        if account_id is not UNSET:
            field_dict["account_id"] = account_id
        if agent_name is not UNSET:
            field_dict["agent_name"] = agent_name
        if allowed_actions is not UNSET:
            field_dict["allowed_actions"] = allowed_actions
        if consecutive_failures is not UNSET:
            field_dict["consecutive_failures"] = consecutive_failures
        if enrolled_count is not UNSET:
            field_dict["enrolled_count"] = enrolled_count
        if include_outside_rows is not UNSET:
            field_dict["include_outside_rows"] = include_outside_rows
        if instruction is not UNSET:
            field_dict["instruction"] = instruction
        if kind is not UNSET:
            field_dict["kind"] = kind
        if last_error is not UNSET:
            field_dict["last_error"] = last_error
        if last_fire_status is not UNSET:
            field_dict["last_fire_status"] = last_fire_status
        if last_fired_at is not UNSET:
            field_dict["last_fired_at"] = last_fired_at
        if last_run_id is not UNSET:
            field_dict["last_run_id"] = last_run_id
        if last_skipped_because is not UNSET:
            field_dict["last_skipped_because"] = last_skipped_because
        if listening is not UNSET:
            field_dict["listening"] = listening
        if my_enrolment is not UNSET:
            field_dict["my_enrolment"] = my_enrolment
        if next_fire_at is not UNSET:
            field_dict["next_fire_at"] = next_fire_at
        if next_fire_at_local is not UNSET:
            field_dict["next_fire_at_local"] = next_fire_at_local
        if paused_by_user_id is not UNSET:
            field_dict["paused_by_user_id"] = paused_by_user_id
        if paused_reason is not UNSET:
            field_dict["paused_reason"] = paused_reason
        if pod_connector is not UNSET:
            field_dict["pod_connector"] = pod_connector
        if workflow_name is not UNSET:
            field_dict["workflow_name"] = workflow_name

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.enrolment_response import EnrolmentResponse
        from ..models.listening_response import ListeningResponse
        from ..models.schedule_detail_response_config import (
            ScheduleDetailResponseConfig,
        )
        from ..models.schedule_detail_response_filter_output_schema_type_0 import (
            ScheduleDetailResponseFilterOutputSchemaType0,
        )

        d = dict(src_dict)

        def _parse_agent_id(data: object) -> None | UUID:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                agent_id_type_0 = UUID(data)

                return agent_id_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | UUID, data)

        agent_id = _parse_agent_id(d.pop("agent_id"))

        config = ScheduleDetailResponseConfig.from_dict(d.pop("config"))

        def _parse_connector_trigger_id(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        connector_trigger_id = _parse_connector_trigger_id(
            d.pop("connector_trigger_id")
        )

        created_at = isoparse(d.pop("created_at"))

        def _parse_filter_instruction(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        filter_instruction = _parse_filter_instruction(d.pop("filter_instruction"))

        def _parse_filter_output_schema(
            data: object,
        ) -> None | ScheduleDetailResponseFilterOutputSchemaType0:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                filter_output_schema_type_0 = (
                    ScheduleDetailResponseFilterOutputSchemaType0.from_dict(data)
                )

                return filter_output_schema_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | ScheduleDetailResponseFilterOutputSchemaType0, data)

        filter_output_schema = _parse_filter_output_schema(
            d.pop("filter_output_schema")
        )

        id = UUID(d.pop("id"))

        is_active = d.pop("is_active")

        is_internal = d.pop("is_internal")

        def _parse_name(data: object) -> None | str:
            if data is None:
                return data
            return cast(None | str, data)

        name = _parse_name(d.pop("name"))

        paused_by_failures = d.pop("paused_by_failures")

        def _parse_pod_id(data: object) -> None | UUID:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                pod_id_type_0 = UUID(data)

                return pod_id_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | UUID, data)

        pod_id = _parse_pod_id(d.pop("pod_id"))

        schedule_type = ScheduleType(d.pop("schedule_type"))

        updated_at = isoparse(d.pop("updated_at"))

        user_id = UUID(d.pop("user_id"))

        visibility = d.pop("visibility")

        def _parse_workflow_id(data: object) -> None | UUID:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                workflow_id_type_0 = UUID(data)

                return workflow_id_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | UUID, data)

        workflow_id = _parse_workflow_id(d.pop("workflow_id"))

        def _parse_account_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                account_id_type_0 = UUID(data)

                return account_id_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | Unset | UUID, data)

        account_id = _parse_account_id(d.pop("account_id", UNSET))

        def _parse_agent_name(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        agent_name = _parse_agent_name(d.pop("agent_name", UNSET))

        allowed_actions = cast(list[str], d.pop("allowed_actions", UNSET))

        consecutive_failures = d.pop("consecutive_failures", UNSET)

        def _parse_enrolled_count(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        enrolled_count = _parse_enrolled_count(d.pop("enrolled_count", UNSET))

        include_outside_rows = d.pop("include_outside_rows", UNSET)

        def _parse_instruction(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        instruction = _parse_instruction(d.pop("instruction", UNSET))

        _kind = d.pop("kind", UNSET)
        kind: ScheduleDetailResponseKind | Unset
        if isinstance(_kind, Unset):
            kind = UNSET
        else:
            kind = ScheduleDetailResponseKind(_kind)

        def _parse_last_error(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        last_error = _parse_last_error(d.pop("last_error", UNSET))

        def _parse_last_fire_status(data: object) -> None | ScheduleFireStatus | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                last_fire_status_type_0 = ScheduleFireStatus(data)

                return last_fire_status_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | ScheduleFireStatus | Unset, data)

        last_fire_status = _parse_last_fire_status(d.pop("last_fire_status", UNSET))

        def _parse_last_fired_at(data: object) -> datetime.datetime | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                last_fired_at_type_0 = isoparse(data)

                return last_fired_at_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(datetime.datetime | None | Unset, data)

        last_fired_at = _parse_last_fired_at(d.pop("last_fired_at", UNSET))

        def _parse_last_run_id(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        last_run_id = _parse_last_run_id(d.pop("last_run_id", UNSET))

        def _parse_last_skipped_because(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        last_skipped_because = _parse_last_skipped_because(
            d.pop("last_skipped_because", UNSET)
        )

        def _parse_listening(data: object) -> ListeningResponse | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                listening_type_0 = ListeningResponse.from_dict(data)

                return listening_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(ListeningResponse | None | Unset, data)

        listening = _parse_listening(d.pop("listening", UNSET))

        def _parse_my_enrolment(data: object) -> EnrolmentResponse | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                my_enrolment_type_0 = EnrolmentResponse.from_dict(data)

                return my_enrolment_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(EnrolmentResponse | None | Unset, data)

        my_enrolment = _parse_my_enrolment(d.pop("my_enrolment", UNSET))

        def _parse_next_fire_at(data: object) -> datetime.datetime | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                next_fire_at_type_0 = isoparse(data)

                return next_fire_at_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(datetime.datetime | None | Unset, data)

        next_fire_at = _parse_next_fire_at(d.pop("next_fire_at", UNSET))

        def _parse_next_fire_at_local(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        next_fire_at_local = _parse_next_fire_at_local(
            d.pop("next_fire_at_local", UNSET)
        )

        def _parse_paused_by_user_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                paused_by_user_id_type_0 = UUID(data)

                return paused_by_user_id_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | Unset | UUID, data)

        paused_by_user_id = _parse_paused_by_user_id(d.pop("paused_by_user_id", UNSET))

        def _parse_paused_reason(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        paused_reason = _parse_paused_reason(d.pop("paused_reason", UNSET))

        def _parse_pod_connector(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        pod_connector = _parse_pod_connector(d.pop("pod_connector", UNSET))

        def _parse_workflow_name(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        workflow_name = _parse_workflow_name(d.pop("workflow_name", UNSET))

        schedule_detail_response = cls(
            agent_id=agent_id,
            config=config,
            connector_trigger_id=connector_trigger_id,
            created_at=created_at,
            filter_instruction=filter_instruction,
            filter_output_schema=filter_output_schema,
            id=id,
            is_active=is_active,
            is_internal=is_internal,
            name=name,
            paused_by_failures=paused_by_failures,
            pod_id=pod_id,
            schedule_type=schedule_type,
            updated_at=updated_at,
            user_id=user_id,
            visibility=visibility,
            workflow_id=workflow_id,
            account_id=account_id,
            agent_name=agent_name,
            allowed_actions=allowed_actions,
            consecutive_failures=consecutive_failures,
            enrolled_count=enrolled_count,
            include_outside_rows=include_outside_rows,
            instruction=instruction,
            kind=kind,
            last_error=last_error,
            last_fire_status=last_fire_status,
            last_fired_at=last_fired_at,
            last_run_id=last_run_id,
            last_skipped_because=last_skipped_because,
            listening=listening,
            my_enrolment=my_enrolment,
            next_fire_at=next_fire_at,
            next_fire_at_local=next_fire_at_local,
            paused_by_user_id=paused_by_user_id,
            paused_reason=paused_reason,
            pod_connector=pod_connector,
            workflow_name=workflow_name,
        )

        schedule_detail_response.additional_properties = d
        return schedule_detail_response

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
