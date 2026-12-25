import { useI18n } from '../i18n/I18nProvider';
import type { AnswerContent } from '../types';

interface InfoGridProps {
  answer: AnswerContent;
  focusField?: string | null;
  focusLabel?: string;
}

export default function InfoGrid({ answer, focusField, focusLabel }: InfoGridProps) {
  const { t } = useI18n();
  const focus = focusField?.toLowerCase() ?? '';
  const isFocused = (key: string) => {
    if (!focus) {
      return false;
    }
    if (key === 'office') {
      return focus.includes('office') || focus.includes('location') || focus.includes('where');
    }
    if (key === 'fees') {
      return focus.includes('fee') || focus.includes('cost') || focus.includes('amount');
    }
    if (key === 'processing_time') {
      return focus.includes('time') || focus.includes('processing') || focus.includes('long');
    }
    return focus.includes(key);
  };

  const items = [
    {
      key: 'office',
      label: t('officeLabel'),
      value: [answer.office.name, answer.office.location].filter(Boolean).join(' — '),
    },
    {
      key: 'fees',
      label: t('feesLabel'),
      value: [answer.fees.amount, answer.fees.note].filter(Boolean).join(' — '),
    },
    { key: 'processing_time', label: t('processingTimeLabel'), value: answer.processing_time },
    { key: 'conditions', label: t('conditionsLabel'), value: answer.conditions },
  ];

  return (
    <dl className="verified-answer-info-grid mt-6 grid gap-4 sm:grid-cols-2">
      {items.filter((item) => item.value).map((item) => (
        <div
          key={item.label}
          className={`rounded-lg border border-chip-border p-4 ${
            isFocused(item.key) ? 'conversation-focus-block' : ''
          }`}
        >
          <dt className="text-sm font-bold text-navy">{item.label}</dt>
          <dd className="main-copy mt-1 whitespace-pre-wrap break-words text-body">
            {isFocused(item.key) && focusLabel && (
              <span className="conversation-focus-tag mb-1 block text-xs font-bold uppercase tracking-[0.14em] text-navy">
                {focusLabel}
              </span>
            )}
            {item.value}
          </dd>
        </div>
      ))}
    </dl>
  );
}
