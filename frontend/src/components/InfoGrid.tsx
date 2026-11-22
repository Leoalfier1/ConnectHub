import { useI18n } from '../i18n/I18nProvider';
import type { AnswerContent } from '../types';

interface InfoGridProps {
  answer: AnswerContent;
}

export default function InfoGrid({ answer }: InfoGridProps) {
  const { t } = useI18n();

  const items = [
    { label: t('officeLabel'), value: [answer.office.name, answer.office.location].filter(Boolean).join(' — ') },
    { label: t('feesLabel'), value: [answer.fees.amount, answer.fees.note].filter(Boolean).join(' — ') },
    { label: t('processingTimeLabel'), value: answer.processing_time },
    { label: t('conditionsLabel'), value: answer.conditions },
  ];

  return (
    <dl className="verified-answer-info-grid mt-6 grid gap-4 sm:grid-cols-2">
      {items.filter((item) => item.value).map((item) => (
        <div key={item.label} className="rounded-lg border border-chip-border p-4">
          <dt className="text-sm font-bold text-navy">{item.label}</dt>
          <dd className="main-copy mt-1 whitespace-pre-wrap break-words text-body">{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}
