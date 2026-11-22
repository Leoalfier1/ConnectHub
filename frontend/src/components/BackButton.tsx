import { useI18n } from '../i18n/I18nProvider';

interface BackButtonProps {
  onClick: () => void;
}

export default function BackButton({ onClick }: BackButtonProps) {
  const { t } = useI18n();

  return (
    <button type="button" onClick={onClick} className="control-outline px-4 text-sm font-semibold">
      {t('backToQuestion')}
    </button>
  );
}
