import { useCallback, useEffect, useRef, useState } from 'react';
import { adminApi, AdminApiError } from '../api';
import type { IndexState } from '../types';

export type IndexTransport = 'sse' | 'polling';

interface IndexController {
  applyState: (state: IndexState) => void;
  load: () => Promise<IndexState | null>;
  openStream: () => void;
  closeStream: () => void;
  reload: () => Promise<IndexState | null>;
}

const SSE_ERROR_LIMIT = 2;
const SSE_STALE_MS = 30_000;
const HIDDEN_PAUSE_MS = 60_000;
const VISIBLE_POLL_MS = 400;
const HIDDEN_POLL_MS = 1_500;

function debugTransport(transport: IndexTransport): void {
  if (import.meta.env.DEV) {
    console.debug(`[indexing] transport=${transport}`);
  }
}

export function useIndexRun(documentId: string) {
  const [state, setState] = useState<IndexState | null>(null);
  const [loading, setLoading] = useState(true);
  const [networkError, setNetworkError] = useState(false);
  const [transport, setTransport] = useState<IndexTransport>('sse');
  const stateRef = useRef<IndexState | null>(null);
  const controllerRef = useRef<IndexController | null>(null);

  useEffect(() => {
    let active = true;
    let loadId = 0;
    let source: EventSource | null = null;
    let pollTimer: number | undefined;
    let watchdogTimer: number | undefined;
    let hiddenTimer: number | undefined;
    let hiddenSince: number | null = null;
    let sseErrors = 0;
    let currentTransport: IndexTransport = 'sse';

    const clearPoll = () => {
      if (pollTimer !== undefined) {
        window.clearTimeout(pollTimer);
        pollTimer = undefined;
      }
    };

    const closeStream = () => {
      if (watchdogTimer !== undefined) {
        window.clearTimeout(watchdogTimer);
        watchdogTimer = undefined;
      }
      if (source) {
        source.close();
        source = null;
      }
    };

    const setMode = (mode: IndexTransport) => {
      if (currentTransport === mode) {
        return;
      }
      currentTransport = mode;
      setTransport(mode);
      debugTransport(mode);
    };

    const applyState = (next: IndexState) => {
      if (!active) {
        return;
      }
      stateRef.current = next;
      setState(next);
      setNetworkError(false);
      if (next.status !== 'running') {
        closeStream();
        clearPoll();
      }
    };

    const load = async (): Promise<IndexState | null> => {
      const id = ++loadId;
      try {
        const next = await adminApi.getIndex(documentId);
        if (!active || id !== loadId) {
          return null;
        }
        applyState(next);
        return next;
      } catch (error) {
        if (!active || id !== loadId || (error instanceof DOMException && error.name === 'AbortError')) {
          return null;
        }
        setNetworkError(!(error instanceof AdminApiError));
        return null;
      } finally {
        if (active && id === loadId) {
          setLoading(false);
        }
      }
    };

    const schedulePoll = () => {
      if (!active || currentTransport !== 'polling' || stateRef.current?.status !== 'running') {
        return;
      }
      clearPoll();
      const delay = document.hidden ? HIDDEN_POLL_MS : VISIBLE_POLL_MS;
      pollTimer = window.setTimeout(() => {
        void load().then(() => schedulePoll());
      }, delay);
    };

    const switchToPolling = () => {
      closeStream();
      setMode('polling');
      schedulePoll();
    };

    const openStream = () => {
      if (!active || source || stateRef.current?.status !== 'running') {
        return;
      }
      clearPoll();
      setMode('sse');
      debugTransport(currentTransport);
      source = new EventSource(adminApi.indexStreamUrl(documentId), { withCredentials: true });
      sseErrors = 0;

      const armWatchdog = () => {
        if (watchdogTimer !== undefined) {
          window.clearTimeout(watchdogTimer);
        }
        watchdogTimer = window.setTimeout(() => {
          if (currentTransport === 'sse') {
            switchToPolling();
          }
        }, SSE_STALE_MS);
      };

      const markActivity = () => {
        sseErrors = 0;
        armWatchdog();
      };

      source.onopen = markActivity;
      source.addEventListener('keepalive', markActivity);
      source.addEventListener('progress', (event) => {
        try {
          const next = JSON.parse((event as MessageEvent<string>).data) as IndexState;
          applyState(next);
          markActivity();
        } catch {
          switchToPolling();
        }
      });
      source.addEventListener('end', () => {
        markActivity();
        closeStream();
        void load();
      });
      source.onerror = () => {
        sseErrors += 1;
        if (sseErrors >= SSE_ERROR_LIMIT) {
          switchToPolling();
        }
      };
      armWatchdog();
    };

    const reload = async (): Promise<IndexState | null> => {
      const next = await load();
      if (next?.status === 'running') {
        if (currentTransport === 'sse') {
          openStream();
        } else {
          schedulePoll();
        }
      }
      return next;
    };

    const onVisibilityChange = () => {
      if (document.hidden) {
        hiddenSince = Date.now();
        hiddenTimer = window.setTimeout(() => {
          if (document.hidden) {
            switchToPolling();
          }
        }, HIDDEN_PAUSE_MS);
        return;
      }
      if (hiddenTimer !== undefined) {
        window.clearTimeout(hiddenTimer);
        hiddenTimer = undefined;
      }
      const hiddenFor = hiddenSince === null ? 0 : Date.now() - hiddenSince;
      hiddenSince = null;
      void reload().then((next) => {
        if (next?.status === 'running' && hiddenFor > HIDDEN_PAUSE_MS) {
          closeStream();
          openStream();
        }
      });
    };

    controllerRef.current = {
      applyState,
      load,
      openStream,
      closeStream,
      reload,
    };

    void load().then((next) => {
      if (next?.status === 'running') {
        openStream();
      }
    });
    document.addEventListener('visibilitychange', onVisibilityChange);

    return () => {
      active = false;
      controllerRef.current = null;
      document.removeEventListener('visibilitychange', onVisibilityChange);
      closeStream();
      clearPoll();
      if (hiddenTimer !== undefined) {
        window.clearTimeout(hiddenTimer);
      }
    };
  }, [documentId]);

  const start = useCallback(async () => {
    const next = await adminApi.startIndex(documentId);
    controllerRef.current?.applyState(next);
    controllerRef.current?.openStream();
    return next;
  }, [documentId]);

  const cancel = useCallback(async () => {
    const next = await adminApi.cancelIndex(documentId);
    controllerRef.current?.applyState(next);
    return next;
  }, [documentId]);

  const refresh = useCallback(() => {
    void controllerRef.current?.reload();
  }, []);

  return { state, loading, networkError, transport, start, cancel, refresh };
}
