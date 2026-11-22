import type { TranslateKey } from '../i18n/translations';
import type { Language } from '../types';

const LOCALES: Record<Language, string> = {
  en: 'en-PH',
  fil: 'fil-PH',
  ceb: 'ceb-PH',
};

export function languageLabelKey(language: Language): TranslateKey {
  if (language === 'fil') {
    return 'languageFilipino';
  }
  if (language === 'ceb') {
    return 'languageCebuano';
  }
  return 'languageEnglish';
}

export function formatAnswerDate(language: Language, value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(LOCALES[language], { dateStyle: 'medium' }).format(date);
}
