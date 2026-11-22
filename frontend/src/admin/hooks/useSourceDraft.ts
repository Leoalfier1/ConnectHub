import { useCallback, useEffect, useState } from 'react';
import { adminApi, AdminApiError, NetworkError } from '../api';
import type { SourceSummary } from '../types';

export function useSourceDraft(documentId: string | undefined, enabled = true) {
  const [source, setSource] = useState<SourceSummary | null>(null);
  const [loading, setLoading] = useState(enabled && Boolean(documentId));
  const [notAvailable, setNotAvailable] = useState(false);
  const [networkError, setNetworkError] = useState(false);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      if (!documentId || !enabled) {
        setSource(null);
        setLoading(false);
        return null;
      }
      setLoading(true);
      setNotAvailable(false);
      setNetworkError(false);
      try {
        const response = await adminApi.getSource(documentId, signal);
        setSource(response);
        return response;
      } catch (error) {
        if (error instanceof NetworkError) {
          setNetworkError(true);
        } else if (!(error instanceof DOMException && error.name === 'AbortError')) {
          setNotAvailable(true);
        }
        return null;
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [documentId, enabled],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  return { source, loading, notAvailable, networkError, reload: load, setSource };
}

export function isAdminApiError(error: unknown): error is AdminApiError {
  return error instanceof AdminApiError;
}
