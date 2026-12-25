import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ApiError, api, pingServer } from '../api/client';
import { useI18n } from '../i18n/I18nProvider';
import type { Language, UnsupportedNavigationState } from '../types';
import { getConnectionKind } from '../utils/connection';
import {
  createClientRequestId,
  readClientRequestId,
  saveClientRequestId,
  saveLastQuestion,
  saveThreadId,
  saveThreadJobId,
  saveUnsupportedState,
} from '../utils/storage';
import { useOnlineStatus } from './useOnlineStatus';

type AnnouncementKey =
  | 'offlineAnnouncement'
  | 'serverAnnouncement'
  | 'restoredAnnouncement'
  | 'offlineNowAnnouncement';

type StatusKey =
  | 'offlineRetry'
  | 'serverRetry'
  | 'serverErrorRetry'
  | 'restored'
  | 'offlineNow';

const STATUS_KEYS = {
  offlineRetry: 'offlineStill',
  serverRetry: 'serverStill',
  serverErrorRetry: 'errorServerSide',
  restored: 'connectionRestored',
  offlineNow: 'offlineNow',
} as const;

interface UseRetryConnectionOptions {
  question: string;
  jobId?: string;
  returnTo?: string;
  language: Language;
}

export function useRetryConnection({
  question,
  jobId,
  returnTo,
  language,
}: UseRetryConnectionOptions) {
  const navigate = useNavigate();
  const { t } = useI18n();
  const isOnline = useOnlineStatus();
  const busyRef = useRef(false);
  const retryButtonRef = useRef<HTMLButtonElement>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [announcementKey, setAnnouncementKey] = useState<AnnouncementKey>(() =>
    getConnectionKind() === 'offline' ? 'offlineAnnouncement' : 'serverAnnouncement',
  );
  const [statusKey, setStatusKey] = useState<StatusKey | null>(null);

  useEffect(() => {
    const handleOnline = () => {
      if (getConnectionKind() === 'offline') {
        return;
      }
      setAnnouncementKey('restoredAnnouncement');
      setStatusKey('restored');
    };
    const handleOffline = () => {
      setAnnouncementKey('offlineNowAnnouncement');
      setStatusKey('offlineNow');
    };
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, []);

  const retry = useCallback(async () => {
    if (busyRef.current) {
      return;
    }
    busyRef.current = true;
    setIsBusy(true);
    setStatusKey(null);

    if (navigator.onLine === false) {
      setStatusKey('offlineRetry');
      busyRef.current = false;
      setIsBusy(false);
      retryButtonRef.current?.focus();
      return;
    }

    const connected = await pingServer();
    if (!connected) {
      setStatusKey('offlineRetry');
      busyRef.current = false;
      setIsBusy(false);
      return;
    }

    try {
      if (jobId) {
        try {
          const job = await api.getJobStatus(jobId);
          if (job.status === 'running' || job.status === 'completed') {
            if (job.thread_id) {
              saveThreadId(job.thread_id);
              saveThreadJobId(jobId);
            }
            navigate(`/checking/${jobId}`, {
              replace: true,
              state: { question: job.question || question, clientRequestId: readClientRequestId() },
            });
            return;
          }
        } catch (reason) {
          if (!(reason instanceof ApiError && reason.status === 404)) {
            throw reason;
          }
        }
        if (!readClientRequestId()) {
          saveClientRequestId(createClientRequestId());
        }
      } else if (!readClientRequestId()) {
        saveClientRequestId(createClientRequestId());
      }

      if (returnTo) {
        navigate(returnTo, { replace: true });
        return;
      }

      if (question) {
        saveLastQuestion(question);
        const clientRequestId = readClientRequestId() || createClientRequestId();
        saveClientRequestId(clientRequestId);
        const response = await api.createJob({
          question,
          ui_language: language,
          client_request_id: clientRequestId,
        });
        if (response.status === 'unsupported') {
          const unsupportedState: UnsupportedNavigationState = {
            question: response.question,
            reason_code: response.reason_code,
            detected_language: response.detected_language,
          };
          saveUnsupportedState(unsupportedState);
          navigate('/unsupported', { replace: true, state: unsupportedState });
          return;
        }
        if (response.thread_id) {
          saveThreadId(response.thread_id);
          saveThreadJobId(response.job_id);
        }
        navigate(`/checking/${response.job_id}`, {
          replace: true,
          state: { question, clientRequestId },
        });
        return;
      }

      navigate('/', { replace: true });
    } catch (reason) {
      if (reason instanceof ApiError) {
        if (reason.status >= 500) {
          setStatusKey('serverErrorRetry');
          return;
        }
        navigate('/', {
          replace: true,
          state: { prefill: question, focusInput: true, notice: reason.message },
        });
        return;
      }
      setStatusKey('offlineRetry');
    } finally {
      busyRef.current = false;
      setIsBusy(false);
    }
  }, [jobId, language, navigate, question, returnTo]);

  const statusMessage = statusKey ? t(STATUS_KEYS[statusKey]) : '';
  const announcement = announcementKey ? t(announcementKey) : '';

  return {
    announcement,
    isBusy,
    isOnline,
    retry,
    retryButtonRef,
    statusMessage,
  };
}
