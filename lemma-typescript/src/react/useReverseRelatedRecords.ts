import { useCallback, useEffect, useMemo, useState } from "react";
import type { LemmaClient } from "../client.js";
import { parseForeignKeyReference } from "../datastore-query.js";
import type { RecordSort, Table } from "../types.js";
import { useAutoLoad } from "./request-pace.js";
import { useSameClient } from "./same-client.js";
import { normalizeError, resolvePodClient, stringifyComparable } from "./utils.js";

/**
 * React hook for finding records in *other* tables that reference a given
 * record. Starts from the parent table, discovers all tables with FK
 * columns pointing back to it, and fetches the referencing rows.
 *
 * For the simpler case where you already know the referencing table and
 * FK column, prefer `useReferencingRecords` — it has a more intuitive API.
 *
 * @example All comments and history entries for an issue
 * ```tsx
 * const { relations, records, isLoading } = useReverseRelatedRecords({
 *   client,
 *   tableName: "issues",
 *   recordId: "issue_123",
 *   relation: { tableName: "comments", foreignKey: "issue_id" },
 * });
 * ```
 *
 * @see useReferencingRecords — flipped-perspective alias for the common
 *   "show me all rows in table X where FK = Y" pattern.
 */
export interface ReverseRelationSelector {
  tableName: string;
  foreignKey: string;
}

export interface ReverseRelatedRelation {
  tableName: string;
  foreignKey: string;
  referencedColumn: string;
  label: string;
}

export interface ReverseRelatedRecordsColumn {
  key: string;
  field: string;
  label: string;
}

export interface UseReverseRelatedRecordsOptions {
  client: LemmaClient;
  podId?: string;
  tableName: string;
  recordId?: string | null;
  relation?: ReverseRelationSelector | null;
  fields?: string[];
  limit?: number;
  offset?: number;
  sort?: RecordSort[];
  tablesLimit?: number;
  enabled?: boolean;
  autoLoad?: boolean;
}

export interface UseReverseRelatedRecordsResult<TRow extends Record<string, unknown> = Record<string, unknown>> {
  parentTable: Table | null;
  relatedTable: Table | null;
  parentRecord: Record<string, unknown> | null;
  relations: ReverseRelatedRelation[];
  selectedRelation: ReverseRelatedRelation | null;
  columns: ReverseRelatedRecordsColumn[];
  records: TRow[];
  total: number;
  nextPageToken: string | null;
  isLoading: boolean;
  error: Error | null;
  refresh: () => Promise<TRow[]>;
}

function sentenceCase(value: string): string {
  return value
    .replace(/[_\.]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (match) => match.toUpperCase());
}

function pickDefaultFields(table: Table, foreignKey: string): string[] {
  const names = table.columns
    .map((column) => column.name)
    .filter((name) => name !== "created_at" && name !== "updated_at");

  const prioritized = ["id", "name", "title", "label", "status", foreignKey];
  const next: string[] = [];

  prioritized.forEach((name) => {
    if (names.includes(name) && !next.includes(name)) {
      next.push(name);
    }
  });

  names.forEach((name) => {
    if (!next.includes(name)) {
      next.push(name);
    }
  });

  return next.slice(0, 6);
}

/** How long one reading of the tables serves every hook that wants it. */
const TABLES_FRESH_MS = 60_000;
/** Kept against the session, so that nobody is answered with what somebody
 *  signed in before them was allowed to see. */
const tablesRead = new WeakMap<object, Map<string, { at: number; tables: Promise<Table[]> }>>();

/**
 * Every table with its columns, to find the foreign keys that point somewhere.
 *
 * The list is lean, so this is a request for each table, and the answer is the
 * same for every record: a page of rows each asking what refers to it shares
 * one reading. It is a pod's, as the session sees it, whichever client asks,
 * and is made with a client of its own: the one given may be pointed at another
 * pod before the last of the tables is asked for.
 */
function readTables(client: LemmaClient, limit: number, fresh: boolean): Promise<Table[]> {
  const session = client.auth?.session ?? client;
  const read = tablesRead.get(session) ?? new Map<string, { at: number; tables: Promise<Table[]> }>();
  tablesRead.set(session, read);
  const key = stringifyComparable([client.podId, limit]);
  const known = read.get(key);
  if (known && !fresh && Date.now() - known.at < TABLES_FRESH_MS) return known.tables;
  const reader = client.podId ? client.withPod(client.podId) : client;
  const tables = reader.tables.list({ limit }).then((response) => (
    Promise.all((response.items ?? []).map((entry) => reader.tables.get(entry.name)))
  ));
  const reading = { at: Date.now(), tables };
  read.set(key, reading);
  tables.catch(() => {
    if (read.get(key) === reading) read.delete(key);
  });
  return tables;
}

export function useReverseRelatedRecords<TRow extends Record<string, unknown> = Record<string, unknown>>({
  client,
  podId,
  tableName,
  recordId = null,
  relation = null,
  fields,
  limit = 20,
  offset,
  sort,
  tablesLimit = 100,
  enabled = true,
  autoLoad = true,
}: UseReverseRelatedRecordsOptions): UseReverseRelatedRecordsResult<TRow> {
  const clientRef = useSameClient(client);
  const [parentTable, setParentTable] = useState<Table | null>(null);
  const [relatedTable, setRelatedTable] = useState<Table | null>(null);
  const [parentRecord, setParentRecord] = useState<Record<string, unknown> | null>(null);
  const [relations, setRelations] = useState<ReverseRelatedRelation[]>([]);
  const [selectedRelation, setSelectedRelation] = useState<ReverseRelatedRelation | null>(null);
  const [columns, setColumns] = useState<ReverseRelatedRecordsColumn[]>([]);
  const [records, setRecords] = useState<TRow[]>([]);
  const [total, setTotal] = useState(0);
  const [nextPageToken, setNextPageToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const trimmedTableName = tableName.trim();
  const trimmedRecordId = typeof recordId === "string" ? recordId.trim() : "";
  const relationKey = stringifyComparable(relation);
  const fieldsKey = stringifyComparable(fields);
  const sortKey = stringifyComparable(sort);
  const stableRelation = useMemo(() => relation, [relationKey]);
  const stableFields = useMemo(() => fields, [fieldsKey]);
  const stableSort = useMemo(() => sort, [sortKey]);
  const isEnabled = enabled && trimmedTableName.length > 0 && trimmedRecordId.length > 0;

  const { load: autoLoader, waiting } = useAutoLoad("useReverseRelatedRecords", isLoading);

  const load = useCallback(async (signal?: AbortSignal, fresh = false): Promise<TRow[]> => {
    if (!isEnabled) {
      setParentTable(null);
      setRelatedTable(null);
      setParentRecord(null);
      setRelations([]);
      setSelectedRelation(null);
      setColumns([]);
      setRecords([]);
      setTotal(0);
      setNextPageToken(null);
      setError(null);
      setIsLoading(false);
      return [];
    }

    setIsLoading(true);
    setError(null);

    try {
      const scopedClient = resolvePodClient(clientRef.current, podId);
      const [listedTables, parentRecordResponse] = await Promise.all([
        readTables(scopedClient, tablesLimit, fresh),
        scopedClient.records.get(trimmedTableName, trimmedRecordId),
      ]);

      if (signal?.aborted) return [];

      const nextParentTable = listedTables.find((tableEntry) => tableEntry.name === trimmedTableName)
        ?? await scopedClient.tables.get(trimmedTableName);
      const nextParentRecord = parentRecordResponse ?? null;

      if (signal?.aborted) return [];

      setParentTable(nextParentTable);
      setParentRecord(nextParentRecord);

      const nextRelations = listedTables.flatMap((candidateTable) => candidateTable.columns.flatMap((column) => {
        const reference = column.foreign_key?.references
          ? parseForeignKeyReference(column.foreign_key.references)
          : null;

        if (!reference || reference.table !== trimmedTableName) {
          return [];
        }

        return [{
          tableName: candidateTable.name,
          foreignKey: column.name,
          referencedColumn: reference.column,
          label: `${candidateTable.name}.${column.name} -> ${trimmedTableName}.${reference.column}`,
        }];
      }));

      setRelations(nextRelations);

      const nextSelectedRelation = stableRelation
        ? nextRelations.find((entry) => (
          entry.tableName === stableRelation.tableName
          && entry.foreignKey === stableRelation.foreignKey
        )) ?? null
        : (nextRelations[0] ?? null);

      setSelectedRelation(nextSelectedRelation);

      if (!nextSelectedRelation) {
        setRelatedTable(null);
        setColumns([]);
        setRecords([]);
        setTotal(0);
        setNextPageToken(null);
        return [];
      }

      const nextRelatedTable = listedTables.find((tableEntry) => tableEntry.name === nextSelectedRelation.tableName)
        ?? await scopedClient.tables.get(nextSelectedRelation.tableName);
      const referenceValue = nextParentRecord?.[nextSelectedRelation.referencedColumn]
        ?? (nextSelectedRelation.referencedColumn === "id" ? trimmedRecordId : undefined);

      if (signal?.aborted) return [];

      setRelatedTable(nextRelatedTable);

      if (typeof referenceValue === "undefined" || referenceValue === null) {
        setColumns([]);
        setRecords([]);
        setTotal(0);
        setNextPageToken(null);
        return [];
      }

      const resolvedFields = (stableFields?.length ? stableFields : pickDefaultFields(nextRelatedTable, nextSelectedRelation.foreignKey))
        .filter((field, index, allFields) => field.trim().length > 0 && allFields.indexOf(field) === index);

      const response = await scopedClient.records.list(nextSelectedRelation.tableName, {
        filters: [{
          field: nextSelectedRelation.foreignKey,
          op: "eq",
          value: referenceValue,
        }],
        limit,
        offset,
        sort: stableSort,
      });

      if (signal?.aborted) return [];
      const nextRecords = (response.items ?? []) as TRow[];
      setColumns(resolvedFields.map((field) => ({
        key: field,
        field,
        label: sentenceCase(field),
      })));
      setRecords(nextRecords);
      setTotal(response.total ?? nextRecords.length);
      setNextPageToken(response.next_page_token ?? null);
      return nextRecords;
    } catch (refreshError) {
      if (signal?.aborted) return [];
      const normalized = normalizeError(refreshError, "Failed to load reverse-related records.");
      setError(normalized);
      return [];
    } finally {
      if (!signal?.aborted) setIsLoading(false);
    }
  }, [
    clientRef,
    isEnabled,
    limit,
    offset,
    podId,
    stableFields,
    stableRelation,
    stableSort,
    tablesLimit,
    trimmedRecordId,
    trimmedTableName,
  ]);

  useEffect(() => {
    if (!isEnabled) {
      setParentTable(null);
      setRelatedTable(null);
      setParentRecord(null);
      setRelations([]);
      setSelectedRelation(null);
      setColumns([]);
      setRecords([]);
      setTotal(0);
      setNextPageToken(null);
      setError(null);
      setIsLoading(false);
      return;
    }

    if (!autoLoad) return;
    return autoLoader((signal) => { void load(signal); });
  }, [autoLoad, autoLoader, isEnabled, load]);

  const refresh = useCallback(() => load(undefined, true), [load]);

  return useMemo(() => ({
    parentTable,
    relatedTable,
    parentRecord,
    relations,
    selectedRelation,
    columns,
    records,
    total,
    nextPageToken,
    isLoading: isLoading || waiting,
    error,
    refresh,
  }), [
    columns,
    error,
    isLoading,
    nextPageToken,
    parentRecord,
    parentTable,
    records,
    refresh,
    relatedTable,
    relations,
    selectedRelation,
    total,
    waiting,
  ]);
}
