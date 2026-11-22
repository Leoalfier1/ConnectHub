import type { RefObject } from 'react';
import { useI18n } from '../i18n/I18nProvider';
import type { Language, LocalizedLimitationText, ServiceSummary } from '../types';
import { languageLabelKey } from '../utils/answer';
import LimitationBadge from './LimitationBadge';

interface LimitationCardProps {
  question: string;
  detectedLanguage: Language;
  answerLanguage: Language;
  uiLanguage: Language;
  service: ServiceSummary | null;
  text: LocalizedLimitationText;
  uiSummary: string;
  headingRef: RefObject<HTMLHeadingElement>;
}

export default function LimitationCard({
  question,
  detectedLanguage,
  answerLanguage,
  uiLanguage,
  service,
  text,
  uiSummary,
  headingRef,
}: LimitationCardProps) {
  const { t } = useI18n();

  return (
    <section className="limitation-card card-surface p-6 md:p-8" aria-labelledby="limitation-notice-title">
      <LimitationBadge />
      <h1
        id="limitation-notice-title"
        ref={headingRef}
        tabIndex={-1}
        className="mt-4 text-3xl font-bold leading-tight tracking-tight text-navy focus:outline-none md:text-4xl"
      >
        <span className="sr-only">{t('limitationBadge')}: </span>
        {text.headline}
      </h1>
      <p className="main-copy mt-4 text-body">{text.explanation}</p>
      {uiLanguage !== answerLanguage && (
        <p className="limitation-language-summary main-copy mt-3 font-semibold">{uiSummary}</p>
      )}

      <div className="mt-6 space-y-4 border-t border-chip-border pt-5">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-navy">
            {t('limitationQuestionLabel')}
          </p>
          <p className="main-copy mt-2 whitespace-pre-wrap break-words font-semibold text-navy">
            {question}
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-sm text-muted">
            <span className="rounded-full border border-chip-border bg-card px-3 py-1 font-semibold text-navy">
              {t(languageLabelKey(detectedLanguage))}
            </span>
            <span>{t('limitationDetectedLanguage')}</span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
          <span className="rounded-full border border-chip-border bg-card px-3 py-1 font-semibold text-navy">
            {t(languageLabelKey(answerLanguage))}
          </span>
          <span>{t('limitationLanguageNote', { language: t(languageLabelKey(answerLanguage)) })}</span>
        </div>
        {service && (
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.16em] text-navy">
              {t('insufficientService')}
            </p>
            <p className="main-copy mt-1 font-semibold text-navy">{service.title}</p>
          </div>
        )}
      </div>
    </section>
  );
}
