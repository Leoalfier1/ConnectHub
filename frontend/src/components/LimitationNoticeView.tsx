import { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import { useI18n } from '../i18n/I18nProvider';
import type { InsufficientResult } from '../types';
import { resolveAnswerLanguage, resolveLimitationText, resolveReferral } from '../utils/limitation';
import { clearLastQuestion } from '../utils/storage';
import LimitationActions from './LimitationActions';
import LimitationCard from './LimitationCard';
import LimitationFootnote from './LimitationFootnote';
import ReferralCard from './ReferralCard';

interface LimitationNoticeViewProps {
  result: InsufficientResult;
}

export default function LimitationNoticeView({ result }: LimitationNoticeViewProps) {
  const { t, language: uiLanguage } = useI18n();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const answerLanguage = resolveAnswerLanguage(result.answer_language, result.detected_language);
  const fallbackText = {
    headline: t('limitationFallbackHeadline'),
    explanation: t('limitationFallbackExplanation'),
    summary: t('limitationFallbackSummary'),
  };
  const text = resolveLimitationText(result, answerLanguage, fallbackText);
  const uiSummary = resolveLimitationText(result, uiLanguage, fallbackText).summary;
  const referral = resolveReferral(result, answerLanguage, {
    officeName: t('limitationDefaultOffice'),
    location: t('limitationDefaultLocation'),
    guidance: t('limitationDefaultGuidance'),
  });

  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  return (
    <div className="limitation-notice-page space-y-6 md:space-y-8">
      <p className="sr-only" aria-live="polite">
        {t('limitationAnnouncement')}
      </p>
      <div className="limitation-top-bar flex flex-wrap items-center justify-between gap-4">
        <p className="text-sm font-bold uppercase tracking-[0.18em] text-navy">
          {t('limitationBadge')}
        </p>
        <Link
          to="/"
          state={{ question: '', prefill: '', focusInput: true }}
          onClick={clearLastQuestion}
          className="control-outline limitation-top-action inline-flex items-center px-5 font-semibold no-underline"
        >
          {t('backToHome')}
        </Link>
      </div>
      <LimitationCard
        question={result.question}
        detectedLanguage={result.detected_language}
        answerLanguage={answerLanguage}
        uiLanguage={uiLanguage}
        service={result.service}
        text={text}
        uiSummary={uiSummary}
        headingRef={headingRef}
      />
      <ReferralCard
        referral={referral}
        language={answerLanguage}
        fallbackGuidance={t('limitationDefaultGuidance')}
      />
      <LimitationActions />
      <LimitationFootnote language={uiLanguage} generatedAt={result.generated_at} />
    </div>
  );
}
