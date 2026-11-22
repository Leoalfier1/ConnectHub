import { useI18n } from '../i18n/I18nProvider';
import { usePreferences } from '../context/PreferencesContext';
import type { TextSize } from '../types';

const SIZES: TextSize[] = ['small', 'normal', 'large'];

export default function TextSizeControl() {
  const { textSize, setTextSize } = usePreferences();
  const { t } = useI18n();

  const labels: Record<TextSize, string> = {
    small: t('textSizeDecrease'),
    normal: t('textSizeDefault'),
    large: t('textSizeIncrease'),
  };

  return (
    <div role="group" aria-label={t('textSizeLabel')} className="inline-flex">
      {SIZES.map((size) => (
        <button
          key={size}
          type="button"
          aria-pressed={textSize === size}
          onClick={() => setTextSize(size)}
          className={`control-outline -ml-px min-h-[48px] min-w-[48px] px-3 text-body font-semibold first:ml-0 first:rounded-l-md last:rounded-r-md ${
            textSize === size ? 'control-active relative z-10' : ''
          } ${size === 'small' ? 'control-disabled' : ''}`}
        >
          {labels[size]}
        </button>
      ))}
    </div>
  );
}
