/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { ConnectorPlan } from './ConnectorPlan.js';
import type { ImportPlanOutcome } from './ImportPlanOutcome.js';
import type { PlanStepResponse } from './PlanStepResponse.js';
import type { VariableSpecResponse } from './VariableSpecResponse.js';
export type ImportPlanResponse = {
    /**
     * What this bundle is installed as (its pod.json name as a slug); null when it has no name, and the install is not recorded.
     */
    bundle_key?: (string | null);
    bundle_name?: (string | null);
    /**
     * The bundle's pod connectors, each with the importing org's installations of its catalog connector, whether one can be created, and (SHARED) your own accounts you could share. NEEDS_INSTALLATION and CONFLICT block the apply until resolved; NEEDS_ACCOUNT imports, waiting for an account.
     */
    connectors?: Array<ConnectorPlan>;
    format_version: number;
    has_destructive_steps?: boolean;
    /**
     * KIND:name of every part the plan keeps exactly as the pod has it: already here, and not this bundle's to rewrite.
     */
    not_updated?: Array<string>;
    /**
     * What the bundle's pod owned (`pod.json -> outcome`) and whether the import sets it on this pod, which it does only when the pod owns nothing yet. Null when the bundle's pod owned nothing, when its block is invalid (said in `warnings`), or for a template import, whose start sets it.
     */
    outcome?: (ImportPlanOutcome | null);
    steps?: Array<PlanStepResponse>;
    /**
     * The pod already has this bundle installed. Functions and agents it made that nobody has changed since are planned UPDATE (code included), and parts the new version dropped are planned DELETE; a dropped table is deleted only when applied with confirm_destructive=true, and otherwise kept and detached.
     */
    upgrade?: boolean;
    variables?: Array<VariableSpecResponse>;
    warnings?: Array<string>;
};
