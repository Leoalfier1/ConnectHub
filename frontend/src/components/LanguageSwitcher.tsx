import { useI18n } from '../i18n/I18nProvider';
import { usePreferences } from '../context/PreferencesContext';
import type { Language } from '../types';

const LANGUAGES: Language[] = ['ceb', 'fil', 'en'];

export default function LanguageSwitcher() {
  const { language, setLanguage } = usePreferences();
  const { t } = useI18n();

  const labels: Record<Language, string> = {
    ceb: t('languageCebuano'),
    fil: t('languageFilipino'),
    en: t('languageEnglish'),
  };

  return (
    <div role="group" aria-label={t('languageLabel')} className="inline-flex">
      {LANGUAGES.map((item, index) => (
        <button
          key={item}
          type="button"
          aria-pressed={language === item}
          onClick={() => setLanguage(item)}
          className={`control-outline -ml-px px-3 text-sm font-semibold first:ml-0 first:rounded-l-md last:rounded-r-md ${
            language === item ? 'control-active relative z-10' : ''
          } ${index === 0 ? 'ml-0' : ''}`}
        >
          {labels[item]}
        </button>
      ))}
    </div>
  );
}
