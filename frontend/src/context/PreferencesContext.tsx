import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { readStorage, writeStorage } from '../utils/storage';
import type { Language, TextSize } from '../types';

interface PreferencesContextValue {
  language: Language;
  textSize: TextSize;
  highContrast: boolean;
  setLanguage: (language: Language) => void;
  setTextSize: (textSize: TextSize) => void;
  setHighContrast: (highContrast: boolean) => void;
}

const LANGUAGE_KEY = 'connecthub.language';
const TEXT_SIZE_KEY = 'connecthub.textSize';
const HIGH_CONTRAST_KEY = 'connecthub.highContrast';

const TEXT_SIZE_STYLES: Record<TextSize, string> = {
  small: '90%',
  normal: '100%',
  large: '125%',
};

const isLanguage = (value: unknown): value is Language =>
  value === 'en' || value === 'fil' || value === 'ceb';

const isTextSize = (value: unknown): value is TextSize =>
  value === 'small' || value === 'normal' || value === 'large';

const isBoolean = (value: unknown): value is boolean => typeof value === 'boolean';

const PreferencesContext = createContext<PreferencesContextValue | null>(null);

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(() =>
    readStorage(LANGUAGE_KEY, 'en', isLanguage),
  );
  const [textSize, setTextSize] = useState<TextSize>(() =>
    readStorage(TEXT_SIZE_KEY, 'normal', isTextSize),
  );
  const [highContrast, setHighContrast] = useState<boolean>(() =>
    readStorage(HIGH_CONTRAST_KEY, false, isBoolean),
  );

  useEffect(() => {
    document.documentElement.lang = language;
    writeStorage(LANGUAGE_KEY, language);
  }, [language]);

  useEffect(() => {
    document.documentElement.style.fontSize = TEXT_SIZE_STYLES[textSize];
    writeStorage(TEXT_SIZE_KEY, textSize);
  }, [textSize]);

  useEffect(() => {
    document.documentElement.classList.toggle('high-contrast', highContrast);
    writeStorage(HIGH_CONTRAST_KEY, highContrast);
  }, [highContrast]);

  const value = useMemo<PreferencesContextValue>(
    () => ({ language, textSize, highContrast, setLanguage, setTextSize, setHighContrast }),
    [language, textSize, highContrast],
  );

  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>;
}

export function usePreferences(): PreferencesContextValue {
  const context = useContext(PreferencesContext);
  if (!context) {
    throw new Error('usePreferences must be used within PreferencesProvider');
  }
  return context;
}
