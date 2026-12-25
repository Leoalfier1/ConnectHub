import { useI18n } from '../i18n/I18nProvider';
import type { Language } from '../types';
import { languageLabelKey } from '../utils/answer';

interface UserBubbleProps {
  question: string;
  language: Language;
}

export default function UserBubble({ question, language }: UserBubbleProps) {
  const { t } = useI18n();
  const languageName = t(languageLabelKey(language));

  return (
    <div className="conversation-user">
      <p className="conversation-user-meta">
        <span>{t('conversationYouLabel', { language: languageName })}</span>
        <span className="conversation-detected">
          {t('conversationDetectedLabel', { language: languageName })}
        </span>
      </p>
      <p className="conversation-user-question">{question}</p>
    </div>
  );
}
