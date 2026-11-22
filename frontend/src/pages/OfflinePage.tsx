import { useEffect, useRef } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import NoticePill from '../components/NoticePill';
import OfflineCard from '../components/OfflineCard';
import QuestionEchoCard from '../components/QuestionEchoCard';
import { useI18n } from '../i18n/I18nProvider';
import { useRetryConnection } from '../hooks/useRetryConnection';
import type { OfflineNavigationState } from '../types';
import {
  clearClientRequestId,
  clearLastQuestion,
  readClientRequestId,
  readLastQuestion,
  saveClientRequestId,
  saveLastQuestion,
} from '../utils/storage';

export default function OfflinePage() {
  const location = useLocation();
  const navigate = useNavigate();
  const { t, language } = useI18n();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const state = location.state as OfflineNavigationState | null;
  const question = state?.question ?? readLastQuestion();
  const clientRequestId = state?.clientRequestId ?? readClientRequestId();

  const {
    announcement,
    isBusy,
    isOnline,
    retry,
    retryButtonRef,
    statusMessage,
  } = useRetryConnection({
    question,
    jobId: state?.jobId,
    returnTo: state?.returnTo,
    language,
  });
  const kind = isOnline ? 'server_unreachable' : 'offline';

  useEffect(() => {
    if (clientRequestId) {
      saveClientRequestId(clientRequestId);
    }
  }, [clientRequestId]);

  useEffect(() => {
    document.title = kind === 'offline' ? t('offlineDocTitle') : t('serverDocTitle');
    return () => {
      document.title = 'ConnectHub';
    };
  }, [kind, t]);

  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  const backToAsk = () => {
    saveLastQuestion(question);
    clearClientRequestId();
    navigate('/', {
      replace: true,
      state: { question, prefill: question, focusInput: true },
    });
  };

  const askAnother = () => {
    clearLastQuestion();
    clearClientRequestId();
    navigate('/', {
      replace: true,
      state: { question: '', prefill: '', focusInput: true },
    });
  };

  return (
    <div className="offline-page space-y-6 md:space-y-8">
      <p className="sr-only" aria-live="polite">
        {announcement}
      </p>

      <button type="button" className="control-outline inline-flex items-center px-5 font-semibold" onClick={backToAsk}>
        {t('backToAsk')}
      </button>

      <div className="space-y-3">
        <NoticePill
          tone="amber"
          label={kind === 'offline' ? t('offlinePill') : t('serverPill')}
        />
        <h1
          ref={headingRef}
          tabIndex={-1}
          className="max-w-3xl text-4xl font-bold leading-tight tracking-tight text-navy focus:outline-none md:text-5xl"
        >
          {kind === 'offline' ? t('offlineH1') : t('serverH1')}
        </h1>
      </div>

      <OfflineCard
        kind={kind}
        isBusy={isBusy}
        statusMessage={statusMessage}
        retryButtonRef={retryButtonRef}
        onRetry={() => void retry()}
        onAskAnother={askAnother}
      />

      {question && <QuestionEchoCard question={question} />}
    </div>
  );
}
