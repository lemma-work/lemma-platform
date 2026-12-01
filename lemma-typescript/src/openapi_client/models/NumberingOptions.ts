/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * How a numbered column formats and scopes the numbers it hands out.
 */
export type NumberingOptions = {
    /**
     * Zero-pad the number to at least this many digits: 5 gives '00042'. Zero pads nothing. TEXT columns only.
     */
    pad?: number;
    /**
     * Text put before every number, e.g. 'INV-'. TEXT columns only.
     */
    prefix?: string;
    /**
     * Number each value of this other column separately (tickets per project). Rows with no value in it share one sequence of their own. A TEXT, ENUM, FILE_PATH, INTEGER, BOOLEAN, UUID or USER column.
     */
    scope_column?: (string | null);
};
