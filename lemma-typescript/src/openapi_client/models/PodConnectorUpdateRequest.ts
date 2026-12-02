/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { PodConnectorMode } from './PodConnectorMode.js';
import type { PodConnectorVisibility } from './PodConnectorVisibility.js';
/**
 * Fields left out are unchanged; `shared_pod_account_id: null` clears it.
 *
 * Its slug and connector are fixed: a different one is a different
 * connector, which apps, agents and bundles already address. Its
 * installation can move to another installation of the same connector in
 * the pod's organization (`auth_config_id`), keeping every grant on it; a
 * shared account from the old installation is let go, and the move is
 * refused while a schedule listens for events through the connector.
 */
export type PodConnectorUpdateRequest = {
    /**
     * Another installation of the same connector, in the pod's organization, for this connector to run through.
     */
    auth_config_id?: (string | null);
    mode?: (PodConnectorMode | null);
    purpose?: (string | null);
    required?: (boolean | null);
    shared_pod_account_id?: (string | null);
    visibility?: (PodConnectorVisibility | null);
};
