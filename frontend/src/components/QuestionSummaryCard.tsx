import { useI18n } from '../i18n/I18nProvider';

interface QuestionSummaryCardProps {
  question: string;
}

export default function QuestionSummaryCard({ question }: QuestionSummaryCardProps) {
  const { t } = useI18n();

  return (
    <section className="card-surface p-6 md:p-8" aria-labelledby="checking-question-label">
      <h2
        id="checking-question-label"
        className="text-xs font-bold uppercase tracking-[0.18em] text-muted"
      >
        {t('yourQuestionLabel')}
      </h2>
      <p className="main-copy mt-3 whitespace-pre-wrap break-words text-xl font-bold text-navy md:text-2xl">
        {question}
      </p>
    </section>
  );
}
