import { useI18n } from '../i18n/I18nProvider';

interface QuestionEchoCardProps {
  question: string;
}

export default function QuestionEchoCard({ question }: QuestionEchoCardProps) {
  const { t } = useI18n();

  return (
    <section className="card-surface p-5" aria-labelledby="offline-question-label">
      <p id="offline-question-label" className="text-xs font-bold uppercase tracking-[0.16em] text-navy">
        {t('yourQuestion')}
      </p>
      <p className="main-copy mt-2 whitespace-pre-wrap break-words text-navy">{question}</p>
    </section>
  );
}
