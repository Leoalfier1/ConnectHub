import { useI18n } from '../i18n/I18nProvider';
import type { PortalInfo, SourceSummary } from '../types';
import PortalCard from './PortalCard';
import SourceLinkButton from './SourceLinkButton';

interface SourcesRowProps {
  sources: SourceSummary[];
  portal: PortalInfo | null;
  onSelect: (documentId: string) => void;
  idPrefix?: string;
}

export default function SourcesRow({ sources, portal, onSelect, idPrefix }: SourcesRowProps) {
  const { t } = useI18n();
  if (sources.length === 0 && !portal) {
    return null;
  }
  const headingId = idPrefix ? `sources-row-title-${idPrefix}` : 'sources-row-title';

  return (
    <section className="conversation-sources-row mt-4" aria-labelledby={headingId}>
      <h3 id={headingId} className="text-sm font-bold text-navy">
        {t('sourcesLabel')}
      </h3>
      {sources.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
          {sources.map((source) => (
            <SourceLinkButton
              key={source.id}
              documentId={source.id}
              title={source.title}
              onSelect={onSelect}
            />
          ))}
        </div>
      )}
      {portal && (
        <div className="mt-3">
          <PortalCard portal={portal} compact />
        </div>
      )}
    </section>
  );
}
