import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api/client';
import BackButton from '../components/BackButton';
import CheckingErrorCard from '../components/CheckingErrorCard';
import ProgressBar from '../components/ProgressBar';
import ProgressSteps from '../components/ProgressSteps';
import QuestionSummaryCard from '../components/QuestionSummaryCard';
import { useI18n } from '../i18n/I18nProvider';
import { useJobStatus } from '../hooks/useJobStatus';
import type {
  CheckingNavigationState,
  JobStep,
  StepKey,
  OfflineNavigationState,
  UnsupportedNavigationState,
} from '../types';
import { getConnectionKind } from '../utils/connection';
import {
  clearPendingQuestion,
  readClientRequestId,
  readPendingQuestion,
  savePendingQuestion,
  saveThreadId,
  saveThreadJobId,
  saveUnsupportedState,
} from '../utils/storage';
import { STEP_KEYS, STEP_LABEL_KEYS } from '../utils/jobSteps';

const NAVIGATION_DELAY_MS = 350;

export default function CheckingPage() {
  const { jobId = '' } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { t, language } = useI18n();
  const headingRef = useRef<HTMLHeadingElement>(null);

  const state = location.state as CheckingNavigationState | null;
  const [fallbackQuestion] = useState(state?.question || readPendingQuestion(jobId));
  const [isRetrying, setIsRetrying] = useState(false);
  const [retryError, setRetryError] = useState<string | null>(null);

  const { status, error, announcement, isReconnecting } = useJobStatus(jobId);
  const question = status?.question || fallbackQuestion;

  useEffect(() => {
    document.title = 'Checking official sources | ConnectHub';
    headingRef.current?.focus();
    return () => {
      document.title = 'ConnectHub';
    };
  }, []);

  useEffect(() => {
    if (status?.question) {
      savePendingQuestion(jobId, status.question);
    }
  }, [jobId, status?.question]);

  useEffect(() => {
    if (error !== 'network') {
      return;
    }
    const offlineState: OfflineNavigationState = {
      question,
      jobId,
      kind: getConnectionKind(),
      clientRequestId: state?.clientRequestId ?? readClientRequestId(),
    };
    navigate('/offline', { replace: true, state: offlineState });
  }, [error, jobId, navigate, question, state?.clientRequestId]);

  useEffect(() => {
    if (status?.status !== 'completed') {
      return;
    }
    const timer = window.setTimeout(() => {
      const threadId = status?.thread_id;
      if (threadId) {
        saveThreadId(threadId);
        saveThreadJobId(jobId);
        navigate(`/chat/${encodeURIComponent(threadId)}`, { replace: true });
        return;
      }
      navigate(`/answer/${jobId}`, { replace: true });
    }, NAVIGATION_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [jobId, navigate, status?.status, status?.thread_id]);

  const goBack = async () => {
    try {
      await api.cancelJob(jobId);
    } catch {
      return;
    } finally {
      clearPendingQuestion(jobId);
      navigate('/', { state: { question } });
    }
  };

  const tryAgain = async () => {
    setIsRetrying(true);
    setRetryError(null);
    try {
      const response = await api.createJob({ question, ui_language: language });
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
      savePendingQuestion(response.job_id, question);
      navigate(`/checking/${response.job_id}`, { replace: true, state: { question } });
    } catch {
      setRetryError(t('errorGeneric'));
    } finally {
      setIsRetrying(false);
    }
  };

  const announcementText = isReconnecting
    ? t('reconnecting')
    : announcement?.type === 'step'
      ? t('progressAnnouncement', {
          step: announcement.step,
          label: t(STEP_LABEL_KEYS[STEP_KEYS[announcement.step - 1] as StepKey]),
        })
      : announcement?.type === 'completion'
        ? t('completionAnnouncement')
        : '';

  const steps: JobStep[] =
    status?.steps ?? STEP_KEYS.map((key) => ({ key, status: 'pending' }));
  const currentStep = status?.current_step ?? 1;
  const progress = status?.progress ?? 0;

  return (
    <div className="space-y-8 md:space-y-10">
      <p className="sr-only" aria-live="polite" aria-atomic="true">
        {announcementText}
      </p>

      <BackButton onClick={goBack} />

      <section className="max-w-3xl">
        <h1
          ref={headingRef}
          tabIndex={-1}
          className="text-4xl font-bold leading-tight tracking-tight text-navy focus:outline-none md:text-5xl"
        >
          {t('checkingTitle')}
        </h1>
        <p className="main-copy mt-4 text-lg text-muted md:text-xl">{t('checkingSubtitle')}</p>
      </section>

      <QuestionSummaryCard question={question} />

      {error ? (
        <CheckingErrorCard onTryAgain={tryAgain} onBack={goBack} isRetrying={isRetrying} />
      ) : (
        <section className="card-surface p-6 md:p-8">
          <ProgressSteps steps={steps} currentStep={currentStep} />
          <ProgressBar progress={progress} label={t('progressLabel')} />
        </section>
      )}

      {retryError && (
        <p className="main-copy font-semibold text-navy" role="alert">
          {retryError}
        </p>
      )}

      <p className="main-copy text-sm text-muted">{t('reassurance')}</p>
    </div>
  );
}
