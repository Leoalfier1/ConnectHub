import { useI18n } from '../i18n/I18nProvider';
import type { Language } from '../types';
import { formatAnswerDate } from '../utils/answer';

interface LimitationFootnoteProps {
  language: Language;
  generatedAt?: string;
}

export default function LimitationFootnote({ language, generatedAt }: LimitationFootnoteProps) {
  const { t } = useI18n();

  return (
    <div className="space-y-1 text-sm text-muted">
      {generatedAt && <p>{t('limitationGeneratedAt', { date: formatAnswerDate(language, generatedAt) })}</p>}
      <p>{t('limitationDisclaimer')}</p>
    </div>
  );
}
