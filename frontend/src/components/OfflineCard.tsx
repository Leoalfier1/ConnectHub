import type { RefObject } from 'react';
import { useI18n } from '../i18n/I18nProvider';
import type { ConnectionKind } from '../types';
import RetryStatus from './RetryStatus';

interface OfflineCardProps {
  kind: ConnectionKind;
  isBusy: boolean;
  statusMessage: string;
  retryButtonRef: RefObject<HTMLButtonElement>;
  onRetry: () => void;
  onAskAnother: () => void;
}

export default function OfflineCard({
  kind,
  isBusy,
  statusMessage,
  retryButtonRef,
  onRetry,
  onAskAnother,
}: OfflineCardProps) {
  const { t } = useI18n();
  const isOffline = kind === 'offline';

  return (
    <section className="card-surface p-6 md:p-8" aria-labelledby="offline-card-title">
      <h2 id="offline-card-title" className="text-2xl font-bold text-navy">
        {isOffline ? t('offlineH2') : t('serverH2')}
      </h2>
      <p className="main-copy mt-3 text-body">
        {isOffline ? t('offlineParagraph') : t('serverParagraph')}
      </p>
      <p className="main-copy mt-2 text-sm text-muted">
        {isOffline ? t('offlineHelper') : t('serverHelper')}
      </p>

      <div className="mt-6 flex flex-wrap gap-3">
        <button
          ref={retryButtonRef}
          type="button"
          className="primary-button px-5 font-semibold"
          onClick={onRetry}
          disabled={isBusy}
          aria-busy={isBusy}
        >
          {isBusy ? t('checkingConnection') : t('tryAgain')}
        </button>
        <button type="button" className="control-outline px-5 font-semibold" onClick={onAskAnother}>
          {t('askAnotherQuestion')}
        </button>
      </div>

      <RetryStatus message={statusMessage} />
    </section>
  );
}
