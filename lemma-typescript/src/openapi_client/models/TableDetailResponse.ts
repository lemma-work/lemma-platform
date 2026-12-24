/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { ColumnSchema } from './ColumnSchema.js';
import type { TableAccessSchema } from './TableAccessSchema.js';
/**
 * Schema for table detail response.
 */
export type TableDetailResponse = {
    /**
     * Which rows each role sees and changes: the stored rules, or the defaults the table has always had.
     */
    access?: (TableAccessSchema | null);
    allowed_actions?: Array<string>;
    columns: Array<ColumnSchema>;
    config: (Record<string, any> | null);
    contact_columns?: Array<string>;
    contact_owned?: boolean;
    created_at: string;
    enable_rls: boolean;
    id: string;
    name: string;
    pod_id: string;
    primary_key_column: string;
    updated_at: string;
    visibility?: string;
};
