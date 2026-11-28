from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.connector_plan import ConnectorPlan
    from ..models.import_plan_outcome import ImportPlanOutcome
    from ..models.plan_step_response import PlanStepResponse
    from ..models.variable_spec_response import VariableSpecResponse


T = TypeVar("T", bound="ImportPlanResponse")


@_attrs_define
class ImportPlanResponse:
    """
    Attributes:
        format_version (int):
        bundle_key (None | str | Unset): What this bundle is installed as (its pod.json name as a slug); null when it
            has no name, and the install is not recorded.
        bundle_name (None | str | Unset):
        connectors (list[ConnectorPlan] | Unset): The bundle's pod connectors, each with the importing org's
            installations of its catalog connector, whether one can be created, and (SHARED) your own accounts you could
            share. NEEDS_INSTALLATION and CONFLICT block the apply until resolved; NEEDS_ACCOUNT imports, waiting for an
            account.
        has_destructive_steps (bool | Unset):  Default: False.
        not_updated (list[str] | Unset): KIND:name of every part the plan keeps exactly as the pod has it: already here,
            and not this bundle's to rewrite.
        outcome (ImportPlanOutcome | None | Unset): What the bundle's pod owned (`pod.json -> outcome`) and whether the
            import sets it on this pod, which it does only when the pod owns nothing yet. Null when the bundle's pod owned
            nothing, when its block is invalid (said in `warnings`), or for a template import, whose start sets it.
        steps (list[PlanStepResponse] | Unset):
        upgrade (bool | Unset): The pod already has this bundle installed. Functions and agents it made that nobody has
            changed since are planned UPDATE (code included), and parts the new version dropped are planned DELETE; a
            dropped table is deleted only when applied with confirm_destructive=true, and otherwise kept and detached.
            Default: False.
        variables (list[VariableSpecResponse] | Unset):
        warnings (list[str] | Unset):
    """

    format_version: int
    bundle_key: None | str | Unset = UNSET
    bundle_name: None | str | Unset = UNSET
    connectors: list[ConnectorPlan] | Unset = UNSET
    has_destructive_steps: bool | Unset = False
    not_updated: list[str] | Unset = UNSET
    outcome: ImportPlanOutcome | None | Unset = UNSET
    steps: list[PlanStepResponse] | Unset = UNSET
    upgrade: bool | Unset = False
    variables: list[VariableSpecResponse] | Unset = UNSET
    warnings: list[str] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.import_plan_outcome import ImportPlanOutcome

        format_version = self.format_version

        bundle_key: None | str | Unset
        if isinstance(self.bundle_key, Unset):
            bundle_key = UNSET
        else:
            bundle_key = self.bundle_key

        bundle_name: None | str | Unset
        if isinstance(self.bundle_name, Unset):
            bundle_name = UNSET
        else:
            bundle_name = self.bundle_name

        connectors: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.connectors, Unset):
            connectors = []
            for connectors_item_data in self.connectors:
                connectors_item = connectors_item_data.to_dict()
                connectors.append(connectors_item)

        has_destructive_steps = self.has_destructive_steps

        not_updated: list[str] | Unset = UNSET
        if not isinstance(self.not_updated, Unset):
            not_updated = self.not_updated

        outcome: dict[str, Any] | None | Unset
        if isinstance(self.outcome, Unset):
            outcome = UNSET
        elif isinstance(self.outcome, ImportPlanOutcome):
            outcome = self.outcome.to_dict()
        else:
            outcome = self.outcome

        steps: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.steps, Unset):
            steps = []
            for steps_item_data in self.steps:
                steps_item = steps_item_data.to_dict()
                steps.append(steps_item)

        upgrade = self.upgrade

        variables: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.variables, Unset):
            variables = []
            for variables_item_data in self.variables:
                variables_item = variables_item_data.to_dict()
                variables.append(variables_item)

        warnings: list[str] | Unset = UNSET
        if not isinstance(self.warnings, Unset):
            warnings = self.warnings

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "format_version": format_version,
            }
        )
        if bundle_key is not UNSET:
            field_dict["bundle_key"] = bundle_key
        if bundle_name is not UNSET:
            field_dict["bundle_name"] = bundle_name
        if connectors is not UNSET:
            field_dict["connectors"] = connectors
        if has_destructive_steps is not UNSET:
            field_dict["has_destructive_steps"] = has_destructive_steps
        if not_updated is not UNSET:
            field_dict["not_updated"] = not_updated
        if outcome is not UNSET:
            field_dict["outcome"] = outcome
        if steps is not UNSET:
            field_dict["steps"] = steps
        if upgrade is not UNSET:
            field_dict["upgrade"] = upgrade
        if variables is not UNSET:
            field_dict["variables"] = variables
        if warnings is not UNSET:
            field_dict["warnings"] = warnings

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.connector_plan import ConnectorPlan
        from ..models.import_plan_outcome import ImportPlanOutcome
        from ..models.plan_step_response import PlanStepResponse
        from ..models.variable_spec_response import VariableSpecResponse

        d = dict(src_dict)
        format_version = d.pop("format_version")

        def _parse_bundle_key(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        bundle_key = _parse_bundle_key(d.pop("bundle_key", UNSET))

        def _parse_bundle_name(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        bundle_name = _parse_bundle_name(d.pop("bundle_name", UNSET))

        _connectors = d.pop("connectors", UNSET)
        connectors: list[ConnectorPlan] | Unset = UNSET
        if _connectors is not UNSET:
            connectors = []
            for connectors_item_data in _connectors:
                connectors_item = ConnectorPlan.from_dict(connectors_item_data)

                connectors.append(connectors_item)

        has_destructive_steps = d.pop("has_destructive_steps", UNSET)

        not_updated = cast(list[str], d.pop("not_updated", UNSET))

        def _parse_outcome(data: object) -> ImportPlanOutcome | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                outcome_type_0 = ImportPlanOutcome.from_dict(data)

                return outcome_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(ImportPlanOutcome | None | Unset, data)

        outcome = _parse_outcome(d.pop("outcome", UNSET))

        _steps = d.pop("steps", UNSET)
        steps: list[PlanStepResponse] | Unset = UNSET
        if _steps is not UNSET:
            steps = []
            for steps_item_data in _steps:
                steps_item = PlanStepResponse.from_dict(steps_item_data)

                steps.append(steps_item)

        upgrade = d.pop("upgrade", UNSET)

        _variables = d.pop("variables", UNSET)
        variables: list[VariableSpecResponse] | Unset = UNSET
        if _variables is not UNSET:
            variables = []
            for variables_item_data in _variables:
                variables_item = VariableSpecResponse.from_dict(variables_item_data)

                variables.append(variables_item)

        warnings = cast(list[str], d.pop("warnings", UNSET))

        import_plan_response = cls(
            format_version=format_version,
            bundle_key=bundle_key,
            bundle_name=bundle_name,
            connectors=connectors,
            has_destructive_steps=has_destructive_steps,
            not_updated=not_updated,
            outcome=outcome,
            steps=steps,
            upgrade=upgrade,
            variables=variables,
            warnings=warnings,
        )

        import_plan_response.additional_properties = d
        return import_plan_response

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
