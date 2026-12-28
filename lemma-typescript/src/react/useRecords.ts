import { useCallback, useEffect, useMemo, useState } from "react";
import type { LemmaClient } from "../client.js";
import type { ListRecordsOptions } from "../types.js";
import { useAutoLoad, useNextPage } from "./request-pace.js";
import { useSameClient } from "./same-client.js";
import { normalizeError, resolvePodClient, stringifyComparable } from "./utils.js";

export interface UseRecordsOptions extends ListRecordsOptions {
  client: LemmaClient;
  podId?: string;
  tableName: string;
  enabled?: boolean;
  autoLoad?: boolean;
}

export interface UseRecordsResult<TRecord extends Record<string, unknown> = Record<string, unknown>> {
  records: TRecord[];
  total: number;
  nextPageToken: string | null;
  isLoading: boolean;
  isLoadingMore: boolean;
  error: Error | null;
  refresh: (overrides?: Partial<ListRecordsOptions>) => Promise<TRecord[]>;
  loadMore: (overrides?: Partial<ListRecordsOptions>) => Promise<TRecord[]>;
}




export function useRecords<TRecord extends Record<string, unknown> = Record<string, unknown>>({
  client,
  podId,
  tableName,
  filters,
  sort,
  limit = 20,
  pageToken,
  offset,
  enabled = true,
  autoLoad = true,
}: UseRecordsOptions): UseRecordsResult<TRecord> {
  const clientRef = useSameClient(client);
  const [records, setRecords] = useState<TRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [nextPageToken, setNextPageToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const trimmedTableName = tableName.trim();
  const isEnabled = enabled && trimmedTableName.length > 0;
  const filtersKey = stringifyComparable(filters);
  const sortKey = stringifyComparable(sort);
  const stableFilters = useMemo(() => filters, [filtersKey]);
  const stableSort = useMemo(() => sort, [sortKey]);

  const { load: autoLoader, waiting } = useAutoLoad("useRecords", isLoading);

  const refresh = useCallback(async (overrides: Partial<ListRecordsOptions> = {}, signal?: AbortSignal): Promise<TRecord[]> => {
    if (!isEnabled) {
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
      const response = await scopedClient.records.list(trimmedTableName, {
        filters: overrides.filters ?? stableFilters,
        sort: overrides.sort ?? stableSort,
        limit: overrides.limit ?? limit,
        pageToken: overrides.pageToken ?? pageToken,
        offset: overrides.offset ?? offset,
      });

      if (signal?.aborted) return [];
      const nextRecords = (response.items ?? []) as TRecord[];
      setRecords(nextRecords);
      setTotal(response.total ?? nextRecords.length);
      setNextPageToken(response.next_page_token ?? null);
      return nextRecords;
    } catch (refreshError) {
      if (signal?.aborted) return [];
      const normalized = normalizeError(refreshError, "Failed to load records.");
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
    pageToken,
    podId,
    stableFilters,
    stableSort,
    trimmedTableName,
  ]);

  const nextPage = useNextPage({ clientRef, podId, enabled: isEnabled }, trimmedTableName, filtersKey, sortKey, offset, nextPageToken, records.length);
  const loadMore = useCallback(async (overrides: Partial<ListRecordsOptions> = {}): Promise<TRecord[]> => {
    const loadedCount = records.length;
    const canLoadWithCursor = Boolean(nextPageToken);
    const canLoadWithOffset = loadedCount < total;

    if (!isEnabled || isLoading || isLoadingMore || (!canLoadWithCursor && !canLoadWithOffset)) {
      return [];
    }

    setIsLoadingMore(true);

    try {
      if (!(await nextPage())) return [];
      setError(null);
      const scopedClient = resolvePodClient(clientRef.current, podId);
      const response = await scopedClient.records.list(trimmedTableName, {
        filters: stableFilters,
        sort: stableSort,
        limit: overrides.limit ?? limit,
        pageToken: overrides.pageToken ?? nextPageToken ?? undefined,
        offset: overrides.offset ?? (nextPageToken ? undefined : (offset ?? 0) + loadedCount),
      });
      const moreRecords = (response.items ?? []) as TRecord[];
      setRecords((previous) => [...previous, ...moreRecords]);
      setTotal((response as { total?: number }).total ?? loadedCount + moreRecords.length);
      setNextPageToken(response.next_page_token ?? null);
      return moreRecords;
    } catch (loadError) {
      const normalized = normalizeError(loadError, "Failed to load more records.");
      setError(normalized);
      return [];
    } finally {
      setIsLoadingMore(false);
    }
  }, [clientRef, isEnabled, isLoading, isLoadingMore, limit, nextPage, nextPageToken, offset, podId, records.length, stableFilters, stableSort, total, trimmedTableName]);

  useEffect(() => {
    if (!isEnabled) {
      setRecords([]);
      setTotal(0);
      setNextPageToken(null);
      setError(null);
      setIsLoading(false);
      setIsLoadingMore(false);
      return;
    }

    if (!autoLoad) return;
    return autoLoader((signal) => { void refresh({}, signal); });
  }, [autoLoad, autoLoader, isEnabled, refresh]);

  return useMemo(() => ({
    records,
    total,
    nextPageToken,
    isLoading: isLoading || waiting,
    isLoadingMore,
    error,
    refresh,
    loadMore,
  }), [error, isLoading, isLoadingMore, loadMore, nextPageToken, records, refresh, total, waiting]);
}
