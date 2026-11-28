/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { FunctionPermissionsReplaceRequest } from './FunctionPermissionsReplaceRequest.js';
import type { FunctionType } from './FunctionType.js';
import type { JsonObject } from './JsonObject.js';
import type { ResourceVisibility } from './ResourceVisibility.js';
/**
 * Request to update a function.
 */
export type UpdateFunctionRequest = {
    /**
     * Offer this function to the Lemma's assistant, or stop. Omit to leave it as it is.
     */
    assistant_invoke?: (boolean | null);
    /**
     * Updated Python source for the function. When provided, the platform re-analyzes the code and refreshes input_schema, output_schema, and config_schema on the returned function.
     */
    code?: (string | null);
    config?: (JsonObject | null);
    description?: (string | null);
    /**
     * The revision_hash this edit was made against. When given and the function's live revision is different -- someone else saved in the meantime -- the update is refused with 409 and nothing changes. Omit to save unconditionally.
     */
    expected_revision_hash?: (string | null);
    icon_url?: (string | null);
    /**
     * Optional resource grants to REPLACE on this function, in the same request. Equivalent to calling the permissions-replace endpoint right after this call — grants are keyed by resource_name. Omit the key to leave existing grants alone; an empty grant list revokes them.
     */
    permissions?: (FunctionPermissionsReplaceRequest | null);
    type?: (FunctionType | null);
    visibility?: (ResourceVisibility | null);
};
