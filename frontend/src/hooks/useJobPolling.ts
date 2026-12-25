import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ApiError, api } from '../api/client';
import type { JobStatus } from '../types';
import { saveThreadId, saveThreadJobId } from '../utils/storage';

const POLL_INTERVAL_MS = 800;
const LONG_RUNNING_MS = 60_000;
const MAX_FAILURES = 3;
const COMPLETION_DELAY_MS = 350;

export type PollingError = 'not_found' | 'failed' | 'polling' | null;

export type PollingAnnouncement =
  | { type: 'step'; step: number }
  | { type: 'completion' }
  | { type: 'error'; key: 'notFoundMessage' | 'errorMessage' }
  | null;

interface UseJobPollingResult {
  status: JobStatus | null;
  error: PollingError;
  announcement: PollingAnnouncement;
  isLongRunning: boolean;
}

export function useJobPolling(queryId: string): UseJobPollingResult {
  const navigate = useNavigate();

  const [status, setStatus] = useState<JobStatus | null>(null);
  const [error, setError] = useState<PollingError>(null);
  const [announcement, setAnnouncement] = useState<PollingAnnouncement>(null);
  const [isLongRunning, setIsLongRunning] = useState(false);

  const timerRef = useRef<number | null>(null);
  const completionTimerRef = useRef<number | null>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const failuresRef = useRef(0);
  const lastStepRef = useRef<number | null>(null);
  const startedRef = useRef(Date.now());

  useEffect(() => {
    let active = true;
    startedRef.current = Date.now();
    failuresRef.current = 0;
    lastStepRef.current = null;

    const updateLongRunning = () => {
      if (Date.now() - startedRef.current >= LONG_RUNNING_MS) {
        setIsLongRunning(true);
      }
    };

    const poll = async () => {
      if (!active) {
        return;
      }

      controllerRef.current = new AbortController();

      try {
        const result = await api.getJobStatus(queryId, controllerRef.current.signal);
        if (!active) {
          return;
        }

        failuresRef.current = 0;
        setStatus(result);
        updateLongRunning();

        if (result.status === 'completed') {
          setAnnouncement({ type: 'completion' });
          completionTimerRef.current = window.setTimeout(() => {
            if (!active) {
              return;
            }
            if (result.thread_id) {
              saveThreadId(result.thread_id);
              saveThreadJobId(queryId);
              navigate(`/chat/${encodeURIComponent(result.thread_id)}`, { replace: true });
              return;
            }
            navigate(`/answer/${queryId}`, { replace: true });
          }, COMPLETION_DELAY_MS);
          return;
        }

        if (result.status === 'failed' || result.status === 'cancelled') {
          setError('failed');
          setAnnouncement({ type: 'error', key: 'errorMessage' });
          return;
        }

        if (lastStepRef.current !== result.current_step) {
          lastStepRef.current = result.current_step;
          setAnnouncement({ type: 'step', step: result.current_step });
        }

        timerRef.current = window.setTimeout(poll, POLL_INTERVAL_MS);
      } catch (reason) {
        if (!active) {
          return;
        }
        if (reason instanceof DOMException && reason.name === 'AbortError') {
          return;
        }

        if (reason instanceof ApiError && reason.status === 404) {
          setError('not_found');
          setAnnouncement({ type: 'error', key: 'notFoundMessage' });
          return;
        }

        failuresRef.current += 1;
        updateLongRunning();

        if (failuresRef.current >= MAX_FAILURES) {
          setError('polling');
          setAnnouncement({ type: 'error', key: 'errorMessage' });
          return;
        }

        timerRef.current = window.setTimeout(poll, POLL_INTERVAL_MS);
      }
    };

    void poll();

    return () => {
      active = false;
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
      if (completionTimerRef.current !== null) {
        window.clearTimeout(completionTimerRef.current);
      }
      controllerRef.current?.abort();
    };
  }, [queryId, navigate]);

  return { status, error, announcement, isLongRunning };
}
