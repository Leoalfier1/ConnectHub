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
  headingRef?: RefObject<HTMLHeadingElement>;
  headingLevel?: 'h1' | 'h2';
  idPrefix?: string;
  compact?: boolean;
  shortNotice?: string | null;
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
  headingLevel = 'h1',
  idPrefix,
  compact = false,
  shortNotice = null,
}: LimitationCardProps) {
  const { t } = useI18n();
  const Heading = headingLevel;
  const titleId = idPrefix ? `limitation-notice-title-${idPrefix}` : 'limitation-notice-title';

  return (
    <section
      className={`limitation-card card-surface ${compact ? 'p-5 md:p-6' : 'p-6 md:p-8'}`}
      aria-labelledby={titleId}
    >
      <LimitationBadge />
      <Heading
        id={titleId}
        ref={headingRef}
        tabIndex={-1}
        className={`mt-4 font-bold leading-tight tracking-tight text-navy focus:outline-none ${
          compact ? 'text-xl md:text-2xl' : 'text-3xl md:text-4xl'
        }`}
      >
        {shortNotice ? (
          shortNotice
        ) : (
          <>
            <span className="sr-only">{t('limitationBadge')}: </span>
            {text.headline}
          </>
        )}
      </Heading>
      {!shortNotice && (
        <>
          <p className="main-copy mt-4 text-body">{text.explanation}</p>
          {uiLanguage !== answerLanguage && (
            <p className="limitation-language-summary main-copy mt-3 font-semibold">{uiSummary}</p>
          )}
        </>
      )}

      {!shortNotice && !compact && (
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
      )}
    </section>
  );
}
