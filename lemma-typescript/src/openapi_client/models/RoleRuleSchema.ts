/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * What one role sees and changes of a table's rows.
 */
export type RoleRuleSchema = {
    /**
     * Which rows they may add, edit and delete.
     */
    change?: RoleRuleSchema.change;
    /**
     * Columns this role never reads, filters, sorts on or writes. Someone with several roles reads a column any of them reads.
     */
    hidden_columns?: Array<string>;
    /**
     * Columns this role reads but never writes.
     */
    read_only_columns?: Array<string>;
    /**
     * Hand a row they may change to another member.
     */
    reassign?: boolean;
    /**
     * NONE: no rows. OWN: rows they own or are named in by a people column. ALL: every row.
     */
    see?: RoleRuleSchema.see;
    /**
     * Also see rows nobody owns, and claim them.
     */
    unassigned?: boolean;
};
export namespace RoleRuleSchema {
    /**
     * Which rows they may add, edit and delete.
     */
    export enum change {
        NONE = 'NONE',
        OWN = 'OWN',
        ALL = 'ALL',
    }
    /**
     * NONE: no rows. OWN: rows they own or are named in by a people column. ALL: every row.
     */
    export enum see {
        NONE = 'NONE',
        OWN = 'OWN',
        ALL = 'ALL',
    }
}
