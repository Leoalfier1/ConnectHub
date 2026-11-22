import { useI18n } from '../i18n/I18nProvider';
import type { Language, PortalInfo, SourceSummary } from '../types';
import PortalCard from './PortalCard';
import SourceCard from './SourceCard';

interface SourcesSidebarProps {
  sources: SourceSummary[];
  portal: PortalInfo | null;
  language: Language;
  onSelect: (documentId: string) => void;
}

export default function SourcesSidebar({ sources, portal, language, onSelect }: SourcesSidebarProps) {
  const { t } = useI18n();

  return (
    <aside className="space-y-4" aria-labelledby="sources-heading">
      <div>
        <h2 id="sources-heading" className="text-xl font-bold text-navy">
          {t('sourcesLabel')}
        </h2>
        <p className="mt-1 text-sm text-muted">{t('sourceCount', { count: sources.length })}</p>
      </div>
      {portal && <PortalCard portal={portal} />}
      <div className="space-y-3">
        {sources.map((source) => (
          <SourceCard key={source.id} source={source} language={language} onSelect={onSelect} />
        ))}
      </div>
    </aside>
  );
}
