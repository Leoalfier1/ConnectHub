import { useEffect, useRef, useState } from 'react';
import { ApiError, api, classifyRequestError } from '../api/client';
import type { JobStatus } from '../types';

const POLL_INTERVAL_MS = 700;
const RETRY_DELAY_MS = 700;
const MAX_FAILURES = 5;

export type JobStatusError =
  | 'not_found'
  | 'failed'
  | 'retries'
  | 'network'
  | 'server_unreachable'
  | 'server_error'
  | null;

export type JobStatusAnnouncement =
  | { type: 'step'; step: number }
  | { type: 'completion' }
  | null;

interface UseJobStatusResult {
  status: JobStatus | null;
  error: JobStatusError;
  announcement: JobStatusAnnouncement;
  isReconnecting: boolean;
}

export function useJobStatus(jobId: string): UseJobStatusResult {
  const [status, setStatus] = useState<JobStatus | null>(null);
  const [error, setError] = useState<JobStatusError>(null);
  const [announcement, setAnnouncement] = useState<JobStatusAnnouncement>(null);
  const [isReconnecting, setIsReconnecting] = useState(false);

  const timerRef = useRef<number | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    let active = true;
    let stopped = false;
    let failures = 0;
    let lastStep: number | null = null;
    let hidden = document.visibilityState === 'hidden';

    setStatus(null);
    setError(null);
    setAnnouncement(null);
    setIsReconnecting(false);

    const clearTimer = () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };

    const schedule = (delay: number) => {
      if (!active || stopped || hidden) {
        return;
      }
      timerRef.current = window.setTimeout(poll, delay);
    };

    const stop = () => {
      stopped = true;
      clearTimer();
    };

    const poll = async () => {
      if (!active || stopped || hidden) {
        return;
      }

      clearTimer();
      controllerRef.current = new AbortController();

      try {
        const response = await api.getJobStatus(jobId, controllerRef.current.signal);
        if (!active || stopped) {
          return;
        }

        failures = 0;
        setIsReconnecting(false);
        setStatus(response);

        if (response.status === 'completed') {
          setAnnouncement({ type: 'completion' });
          stop();
          return;
        }

        if (response.status === 'failed' || response.status === 'cancelled') {
          setError('failed');
          stop();
          return;
        }

        if (lastStep !== response.current_step) {
          lastStep = response.current_step;
          setAnnouncement({ type: 'step', step: response.current_step });
        }

        schedule(POLL_INTERVAL_MS);
      } catch (reason) {
        if (!active || stopped) {
          return;
        }
        if (reason instanceof DOMException && reason.name === 'AbortError') {
          return;
        }
        if (reason instanceof ApiError && reason.status === 404) {
          setError('not_found');
          setIsReconnecting(false);
          stop();
          return;
        }

        if (reason instanceof ApiError) {
          const failure = await classifyRequestError(reason);
          setError(failure === 'server_error' ? 'server_error' : 'retries');
          setIsReconnecting(false);
          stop();
          return;
        }

        failures += 1;
        if (failures >= MAX_FAILURES) {
          const failure = await classifyRequestError(reason);
          setError(
            failure === 'server_unreachable'
              ? 'server_unreachable'
              : failure === 'server_error'
                ? 'server_error'
                : 'network',
          );
          setIsReconnecting(false);
          stop();
          return;
        }
        setIsReconnecting(true);
        schedule(RETRY_DELAY_MS);
      }
    };

    const handleVisibilityChange = () => {
      hidden = document.visibilityState === 'hidden';
      if (hidden) {
        clearTimer();
        controllerRef.current?.abort();
        return;
      }
      if (active && !stopped) {
        void poll();
      }
    };

    document.addEventListener('visibilitychange', handleVisibilityChange);
    void poll();

    return () => {
      active = false;
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      clearTimer();
      controllerRef.current?.abort();
    };
  }, [jobId]);

  return { status, error, announcement, isReconnecting };
}
