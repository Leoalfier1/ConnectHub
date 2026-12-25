import { useEffect, useState } from 'react';
import { ApiError, api, classifyRequestError } from '../api/client';
import type { AskResultResponse } from '../types';
import { readResult, saveResult } from '../utils/storage';

export type AnswerResultError =
  | 'not_found'
  | 'not_ready'
  | 'network'
  | 'server_unreachable'
  | 'server_error'
  | 'error'
  | null;

interface UseAnswerResultResult {
  result: AskResultResponse | null;
  error: AnswerResultError;
  isLoading: boolean;
}

const RETRY_DELAY_MS = 350;
const MAX_RETRIES = 8;

export function useAnswerResult(jobId: string): UseAnswerResultResult {
  const [result, setResult] = useState<AskResultResponse | null>(null);
  const [error, setError] = useState<AnswerResultError>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let active = true;
    let retries = 0;
    let timer: number | null = null;
    let controller: AbortController | null = null;

    setResult(null);
    setError(null);
    setIsLoading(true);

    const clearTimer = () => {
      if (timer !== null) {
        window.clearTimeout(timer);
        timer = null;
      }
    };

    const schedule = () => {
      timer = window.setTimeout(() => {
        timer = null;
        void load();
      }, RETRY_DELAY_MS);
    };

    const load = async () => {
      if (!active) {
        return;
      }
      controller?.abort();
      controller = new AbortController();

      try {
        const response = await api.getJobResult(jobId, controller.signal);
        if (!active) {
          return;
        }
        setResult(response);
        saveResult(jobId, response);
        setError(null);
        setIsLoading(false);
      } catch (reason) {
        if (!active || (reason instanceof DOMException && reason.name === 'AbortError')) {
          return;
        }
        if (reason instanceof ApiError && reason.status === 409 && retries < MAX_RETRIES) {
          retries += 1;
          schedule();
          return;
        }
        if (reason instanceof ApiError && reason.status === 409) {
          setError('not_ready');
        } else if (reason instanceof ApiError && reason.status === 404) {
          setError('not_found');
        } else {
          const failure = await classifyRequestError(reason);
          if (failure === 'server_error') {
            setError('server_error');
          } else if (failure === 'server_unreachable') {
            setError('server_unreachable');
          } else if (failure === 'offline') {
            const cached = readResult<AskResultResponse>(jobId);
            if (cached) {
              setResult(cached);
              setError(null);
            } else {
              setError('network');
            }
          } else {
            setError('error');
          }
        }
        setIsLoading(false);
      }
    };

    void load();

    return () => {
      active = false;
      clearTimer();
      controller?.abort();
    };
  }, [jobId]);

  return { result, error, isLoading };
}
