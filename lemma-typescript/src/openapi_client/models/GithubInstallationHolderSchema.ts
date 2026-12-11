/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * One Lemma organization holding a GitHub App installation.
 */
export type GithubInstallationHolderSchema = {
    /**
     * When it was last checked that one of the organization's installation managers is still an admin of it on GitHub.
     */
    backing_checked_at?: (string | null);
    bound_at: string;
    is_this_organization: boolean;
    organization_id: string;
    organization_name?: (string | null);
    /**
     * Whether somebody proved control of it for this organization. False only for a binding derived before proof existed.
     */
    proven: boolean;
};
