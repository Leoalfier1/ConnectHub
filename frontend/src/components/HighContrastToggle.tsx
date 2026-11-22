import { useI18n } from '../i18n/I18nProvider';
import { usePreferences } from '../context/PreferencesContext';

export default function HighContrastToggle() {
  const { highContrast, setHighContrast } = usePreferences();
  const { t } = useI18n();

  return (
    <button
      type="button"
      aria-pressed={highContrast}
      onClick={() => setHighContrast(!highContrast)}
      className={`control-outline whitespace-nowrap px-4 text-sm font-semibold ${
        highContrast ? 'control-active' : ''
      }`}
    >
      {t('highContrast')}
    </button>
  );
}
