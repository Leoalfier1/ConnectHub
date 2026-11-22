import { useI18n } from '../i18n/I18nProvider';
import type { SufficientResult } from '../types';
import { languageLabelKey } from '../utils/answer';

interface QuestionHeadingProps {
  result: SufficientResult;
}

export default function QuestionHeading({ result }: QuestionHeadingProps) {
  const { t } = useI18n();

  return (
    <section className="notice-surface p-5 md:p-6" aria-labelledby="answer-question-heading">
      <p id="answer-question-heading" className="text-xs font-bold uppercase tracking-[0.16em] text-navy">
        {t('answerQuestionLabel')}
      </p>
      <p className="main-copy mt-2 whitespace-pre-wrap break-words font-semibold text-navy">
        {result.question}
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-2 text-sm text-muted">
        <span className="rounded-full border border-chip-border bg-card px-3 py-1 font-semibold text-navy">
          {t(languageLabelKey(result.detected_language))}
        </span>
        <span>
          {t('answerLanguageNote', { language: t(languageLabelKey(result.answer_language)) })}
        </span>
        {result.language_fallback && <span>{t('languageFallbackNote')}</span>}
      </div>
    </section>
  );
}
