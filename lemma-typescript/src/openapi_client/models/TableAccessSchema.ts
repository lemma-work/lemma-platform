/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { RoleRuleSchema } from './RoleRuleSchema.js';
/**
 * Which rows and columns of a table each role sees and changes.
 *
 * Read with `mode=OWN` (the default) a call returns only the caller's own
 * and people-column rows, whatever these rules allow; `mode=VISIBLE` returns
 * everything they allow.
 */
export type TableAccessSchema = {
    /**
     * For anyone whose roles are not named above.
     */
    everyone?: RoleRuleSchema;
    /**
     * The table's owner sees and changes every row.
     */
    owner_sees_all?: boolean;
    /**
     * USER columns whose person counts as owning the row, e.g. `assignee`.
     */
    people_columns?: Array<string>;
    /**
     * Per role, by name (POD_ADMIN, POD_EDITOR, or a custom role's name). Someone with several roles gets the union.
     */
    roles?: Record<string, RoleRuleSchema>;
};
