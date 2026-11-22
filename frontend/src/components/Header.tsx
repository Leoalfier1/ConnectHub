import { useI18n } from '../i18n/I18nProvider';
import HighContrastToggle from './HighContrastToggle';
import LanguageSwitcher from './LanguageSwitcher';
import TextSizeControl from './TextSizeControl';

export default function Header() {
  const { t } = useI18n();

  return (
    <header className="border-b-[length:var(--border-width)] border-border bg-card">
      <div className="mx-auto flex w-full max-w-content flex-col gap-4 px-6 py-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-center gap-3">
          <div
            aria-hidden="true"
            className="flex h-10 w-10 items-center justify-center rounded-full bg-navy text-lg font-extrabold text-white"
          >
            C
          </div>
          <div className="leading-tight">
            <div className="text-lg font-bold text-navy">{t('brand')}</div>
            <div className="text-sm text-muted">{t('pilot')}</div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <LanguageSwitcher />
          <TextSizeControl />
          <HighContrastToggle />
        </div>
      </div>
    </header>
  );
}
