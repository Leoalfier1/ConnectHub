import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import ConversationTurnView from '../components/ConversationTurnView';
import SourcePreviewDialog from '../components/SourcePreviewDialog';
import { useAnswerResult } from '../hooks/useAnswerResult';
import { useI18n } from '../i18n/I18nProvider';
import type { OfflineNavigationState, ThreadTurn } from '../types';
import { getConnectionKind } from '../utils/connection';
import {
  clearLastQuestion,
  clearThreadId,
  clearThreadJobIds,
  saveThreadId,
  saveThreadJobId,
} from '../utils/storage';

export default function AnswerPage() {
  const { jobId = '' } = useParams();
  const navigate = useNavigate();
  const { t, language } = useI18n();
  const { result, error, isLoading } = useAnswerResult(jobId);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [previewId, setPreviewId] = useState<string | null>(null);

  const legacyTurn = useMemo<ThreadTurn | null>(() => {
    if (!result) {
      return null;
    }
    return {
      turn_id: `legacy-${jobId}`,
      job_id: jobId,
      question: result.question,
      standalone_question: result.standalone_question ?? result.question,
      service_id: null,
      service_title: result.service?.title ?? null,
      language: result.detected_language,
      decision: result.status,
      created_at: result.generated_at ?? '',
    };
  }, [jobId, result]);

  useEffect(() => {
    document.title = `${t('conversationTitle')} | ConnectHub`;
    headingRef.current?.focus();
    return () => {
      document.title = 'ConnectHub';
    };
  }, [t]);

  useEffect(() => {
    const threadId = result?.thread_id;
    if (!threadId) {
      return;
    }
    saveThreadId(threadId);
    saveThreadJobId(jobId);
    navigate(`/chat/${encodeURIComponent(threadId)}`, { replace: true });
  }, [jobId, navigate, result?.thread_id]);

  useEffect(() => {
    if (error !== 'network') {
      return;
    }
    const offlineState: OfflineNavigationState = {
      kind: getConnectionKind(),
    };
    navigate('/offline', { replace: true, state: offlineState });
  }, [error, navigate]);

  if (isLoading || (result?.thread_id && !legacyTurn)) {
    return (
      <div className="conversation-shell">
        <p className="main-copy text-muted" aria-live="polite">
          {t('answerLoading')}
        </p>
      </div>
    );
  }

  if (error || !result || !legacyTurn) {
    return (
      <div className="conversation-shell">
        <section className="card-surface p-6" aria-labelledby="answer-error-title">
          <h2 id="answer-error-title" className="text-2xl font-bold text-navy">
            {t('errorTitle')}
          </h2>
          <p className="main-copy mt-2 text-body" role="alert">
            {t(error === 'not_found' ? 'notFoundBody' : 'errorMessage')}
          </p>
        </section>
      </div>
    );
  }

  return (
    <div className="conversation-shell">
      <div className="conversation-top-bar">
        <Link
          to="/"
          state={{ prefill: '', focusInput: true }}
          onClick={() => {
            clearThreadId();
            clearThreadJobIds();
            clearLastQuestion();
          }}
          className="control-outline inline-flex min-h-[48px] items-center px-5 font-semibold no-underline"
        >
          {t('conversationBack')}
        </Link>
      </div>

      <header className="mt-6">
        <h1
          ref={headingRef}
          tabIndex={-1}
          className="text-4xl font-bold leading-tight tracking-tight text-navy focus:outline-none md:text-5xl"
        >
          {t('conversationTitle')}
        </h1>
        <p className="main-copy mt-3 text-lg text-muted">{t('conversationSubtitle')}</p>
      </header>

      <div className="conversation-layout mt-8">
        <div>
          <div className="conversation-log" role="log" aria-live="polite" aria-label={t('conversationLogLabel')}>
            <ConversationTurnView
              turn={legacyTurn}
              result={result}
              expanded
              onPreviewSource={setPreviewId}
            />
          </div>
        </div>
      </div>

      {previewId && (
        <SourcePreviewDialog
          documentId={previewId}
          language={language}
          onClose={() => setPreviewId(null)}
        />
      )}
    </div>
  );
}
