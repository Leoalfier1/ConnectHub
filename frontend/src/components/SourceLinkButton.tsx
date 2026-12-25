import { useI18n } from '../i18n/I18nProvider';

interface SourceLinkButtonProps {
  documentId: string;
  title: string;
  onSelect: (documentId: string) => void;
}

export default function SourceLinkButton({ documentId, title, onSelect }: SourceLinkButtonProps) {
  const { t } = useI18n();

  return (
    <button
      type="button"
      className="source-link-button text-left font-semibold text-navy underline"
      aria-haspopup="dialog"
      onClick={() => onSelect(documentId)}
      title={title}
    >
      {t('conversationSourceLine', { title })}
    </button>
  );
}
