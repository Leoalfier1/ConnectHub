import { useI18n } from '../i18n/I18nProvider';
import NoticePill from './NoticePill';

interface QuestionErrorBlockProps {
  message: string;
  helper?: string;
  id?: string;
}

export default function QuestionErrorBlock({ message, helper, id = 'question-error' }: QuestionErrorBlockProps) {
  const { t } = useI18n();

  return (
    <div id={id} role="alert" className="mt-2">
      <NoticePill tone="red" label={message} prefix={t('questionErrorPrefix')} />
      {helper && (
        <p className="main-copy mt-2 text-sm font-semibold text-[var(--color-error-text)]">
          {helper}
        </p>
      )}
    </div>
  );
}
