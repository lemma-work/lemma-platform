from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from dateutil.parser import isoparse

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.json_object import JsonObject


T = TypeVar("T", bound="ExecuteFunctionRequest")


@_attrs_define
class ExecuteFunctionRequest:
    """Request to execute a function.

    Attributes:
        input_data (JsonObject | Unset):
        revision (None | str | Unset): Run a specific revision instead of the live one -- a revision number ('r12') or a
            hash prefix. Requires function.update: running a superseded build is an authoring action, not an execution one.
        run_at (datetime.datetime | None | Unset): Start the run later, once, at this time (with a timezone): it is
            queued now, PENDING until then, and the call answers 202 at once whatever `wait` says. Its start window counts
            from `run_at`. It must be at least a few seconds away (RUN_AT_TOO_SOON) and within the pod's horizon, 7 days by
            default (RUN_AT_TOO_FAR); a pod has at most so many delayed runs waiting (TOO_MANY_DELAYED_RUNS). Cancel it
            before then with the run's cancel endpoint. Needs function.execute, like any run.
        wait (bool | Unset): Wait for the run to finish and answer with it (200). False queues the run and answers at
            once with it still pending (202): read it back with the run endpoint until its status is final. A JOB function
            is always queued, whatever this says. Default: True.
    """

    input_data: JsonObject | Unset = UNSET
    revision: None | str | Unset = UNSET
    run_at: datetime.datetime | None | Unset = UNSET
    wait: bool | Unset = True

    def to_dict(self) -> dict[str, Any]:
        input_data: dict[str, Any] | Unset = UNSET
        if not isinstance(self.input_data, Unset):
            input_data = self.input_data.to_dict()

        revision: None | str | Unset
        if isinstance(self.revision, Unset):
            revision = UNSET
        else:
            revision = self.revision

        run_at: None | str | Unset
        if isinstance(self.run_at, Unset):
            run_at = UNSET
        elif isinstance(self.run_at, datetime.datetime):
            run_at = self.run_at.isoformat()
        else:
            run_at = self.run_at

        wait = self.wait

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if input_data is not UNSET:
            field_dict["input_data"] = input_data
        if revision is not UNSET:
            field_dict["revision"] = revision
        if run_at is not UNSET:
            field_dict["run_at"] = run_at
        if wait is not UNSET:
            field_dict["wait"] = wait

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.json_object import JsonObject

        d = dict(src_dict)
        _input_data = d.pop("input_data", UNSET)
        input_data: JsonObject | Unset
        if isinstance(_input_data, Unset):
            input_data = UNSET
        else:
            input_data = JsonObject.from_dict(_input_data)

        def _parse_revision(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        revision = _parse_revision(d.pop("revision", UNSET))

        def _parse_run_at(data: object) -> datetime.datetime | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                run_at_type_0 = isoparse(data)

                return run_at_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(datetime.datetime | None | Unset, data)

        run_at = _parse_run_at(d.pop("run_at", UNSET))

        wait = d.pop("wait", UNSET)

        execute_function_request = cls(
            input_data=input_data,
            revision=revision,
            run_at=run_at,
            wait=wait,
        )

        return execute_function_request
