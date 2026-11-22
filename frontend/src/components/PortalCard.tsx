import { useI18n } from '../i18n/I18nProvider';
import type { PortalInfo } from '../types';

interface PortalCardProps {
  portal: PortalInfo;
}

export default function PortalCard({ portal }: PortalCardProps) {
  const { t } = useI18n();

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
        {portal.display_url || portal.url} ↗
      </a>
      <p className="mt-2 text-xs text-muted">{t('officialPortalNote')}</p>
    </div>
  );
}
