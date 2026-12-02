/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
export type UninstallBundleRequest = {
    /**
     * Delete the bundle's tables and their rows. Without it a table is kept with its rows and detached from the bundle.
     */
    drop_data?: boolean;
    /**
     * Plan only: say what would happen, change nothing.
     */
    dry_run?: boolean;
};
