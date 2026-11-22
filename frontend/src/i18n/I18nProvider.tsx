import { createContext, useContext, useMemo, type ReactNode } from 'react';
import type { Language, TranslationMessages } from '../types';
import { translations, type TranslateKey } from './translations';

interface I18nContextValue {
  language: Language;
  messages: TranslationMessages;
  t: (key: TranslateKey, values?: Record<string, string | number>) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export function I18nProvider({ language, children }: { language: Language; children: ReactNode }) {
  const value = useMemo<I18nContextValue>(() => {
    const messages = translations[language];
    return {
      language,
      messages,
      t: (key, values) =>
        messages[key].replace(/\{\{(\w+)\}\}/g, (match, name: string) =>
          values && name in values ? String(values[name]) : match,
        ),
    };
  }, [language]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const context = useContext(I18nContext);
  if (!context) {
    throw new Error('useI18n must be used within I18nProvider');
  }
  return context;
}
