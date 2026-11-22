import { useCallback, useEffect, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import AnswerCard from '../components/AnswerCard';
import AnswerTopBar from '../components/AnswerTopBar';
import HowCheckedPanel from '../components/HowCheckedPanel';
import LimitationNoticeView from '../components/LimitationNoticeView';
import QuestionHeading from '../components/QuestionHeading';
import SourcePreviewDialog from '../components/SourcePreviewDialog';
import SourcesSidebar from '../components/SourcesSidebar';
import { useAnswerResult } from '../hooks/useAnswerResult';
import { useI18n } from '../i18n/I18nProvider';
import type { OfflineNavigationState } from '../types';
import { getConnectionKind } from '../utils/connection';

export default function AnswerPage() {
  const { jobId = '' } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { t, language } = useI18n();
  const { result, error, isLoading } = useAnswerResult(jobId);
  const [previewId, setPreviewId] = useState<string | null>(null);
  const closePreview = useCallback(() => setPreviewId(null), []);

  useEffect(() => {
    document.title =
      result?.status === 'insufficient'
        ? "We couldn't verify this information | ConnectHub"
        : 'Verified answer | ConnectHub';
    return () => {
      document.title = 'ConnectHub';
    };
  }, [result?.status]);

  useEffect(() => {
    if (error === 'not_ready') {
      navigate('/', { replace: true });
    }
  }, [error, navigate]);

  useEffect(() => {
    if (error !== 'network') {
      return;
    }
    const offlineState: OfflineNavigationState = {
      returnTo: location.pathname,
      kind: getConnectionKind(),
    };
    navigate('/offline', { replace: true, state: offlineState });
  }, [error, location.pathname, navigate]);

  if (isLoading) {
    return (
      <div className="space-y-6">
        <AnswerTopBar question="" />
        <p className="main-copy text-muted" aria-live="polite">
          {t('answerLoading')}
        </p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="space-y-6">
        <AnswerTopBar question="" />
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

  if (!result) {
    return null;
  }

  if (result.status === 'insufficient') {
    return <LimitationNoticeView result={result} />;
  }

  return (
    <div className="verified-answer-page space-y-6 md:space-y-8">
      <AnswerTopBar question={result.question} />
      <QuestionHeading result={result} />
      <div className="verified-answer-layout grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start lg:gap-8">
        <div className="space-y-6">
          <AnswerCard result={result} />
          <HowCheckedPanel summary={result.checking_summary} />
        </div>
        <SourcesSidebar
          sources={result.sources}
          portal={result.official_portal}
          language={result.answer_language}
          onSelect={setPreviewId}
        />
      </div>
      {previewId && (
        <SourcePreviewDialog
          documentId={previewId}
          language={language}
          onClose={closePreview}
        />
      )}
    </div>
  );
}

