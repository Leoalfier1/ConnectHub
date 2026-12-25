import { useI18n } from '../i18n/I18nProvider';
import type { PortalInfo } from '../types';

interface PortalCardProps {
  portal: PortalInfo;
  compact?: boolean;
}

export default function PortalCard({ portal, compact = false }: PortalCardProps) {
  const { t } = useI18n();

  if (compact) {
    return (
      <div className="conversation-portal-compact">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-navy">
          {t('officialPortalLabel')}
        </p>
        <a
          href={portal.url}
          target="_blank"
          rel="noopener noreferrer"
          className="control-outline mt-2 inline-flex min-h-[48px] items-center px-4 font-semibold no-underline"
          title={portal.url}
        >
          {t('conversationOpenOfficial')}
          <span className="sr-only"> {t('opensInNewTab')}</span>
        </a>
        <p className="mt-1 text-xs text-muted">
          {portal.display_url || portal.url} · {t('officialPortalNote')}
        </p>
      </div>
    );
  }

  return (
    <div className="card-surface p-4">
      <p className="text-xs font-bold uppercase tracking-[0.16em] text-navy">{t('officialPortalLabel')}</p>
      <p className="main-copy mt-2 font-semibold text-navy">{portal.name}</p>
      {portal.description && <p className="main-copy mt-1 text-sm text-body">{portal.description}</p>}
      <a
        href={portal.url}
        target="_blank"
        rel="noopener noreferrer"
        className="control-outline mt-3 inline-flex min-h-[44px] items-center break-all px-4 font-semibold no-underline"
        title={portal.url}
      >
        {t('conversationOpenOfficial')}
      </a>
      <p className="mt-2 text-xs text-muted">
        {portal.display_url || portal.url} · {t('officialPortalNote')}
      </p>
    </div>
  );
}
