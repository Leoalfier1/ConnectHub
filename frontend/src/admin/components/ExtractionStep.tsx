import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { adminApi, sourceOriginalUrl } from '../api';
import ExtractionPreview from '../components/ExtractionPreview';
import NetworkErrorCard from '../components/NetworkErrorCard';
import WizardFooterButtons from '../components/WizardFooterButtons';
import { formatTemplate } from '../format';
import { setDraftSavedFlash, sourceErrorMessage } from '../sourceErrors';
import { adminStrings } from '../strings';
import type { SourceExtraction, SourceSummary } from '../types';

const S = adminStrings.wizard;
const E = S.extraction;

interface ExtractionStepProps {
  draft: SourceSummary;
}

export default function ExtractionStep({ draft }: ExtractionStepProps) {
  const navigate = useNavigate();
  const [extraction, setExtraction] = useState<SourceExtraction | null>(null);
  const [loading, setLoading] = useState(true);
  const [networkError, setNetworkError] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [reloadToken, setReloadToken] = useState(0);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setNetworkError(false);
      setError('');
      try {
        const response = await adminApi.getExtraction(draft.id, signal);
        setExtraction(response);
      } catch (caught) {
        if (caught instanceof DOMException && caught.name === 'AbortError') {
          return;
        }
        const message = sourceErrorMessage(caught, S.loadError);
        if (message === S.networkError) {
          setNetworkError(true);
        } else {
          setError(message);
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [draft.id],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, reloadToken]);

  const handleContinue = async () => {
    setBusy(true);
    setError('');
    try {
      await adminApi.advanceSource(draft.id, 2);
      navigate(`/admin/upload/${draft.id}/metadata`);
    } catch (caught) {
      setError(sourceErrorMessage(caught, S.loadError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h2 className="text-xl font-bold text-navy">{E.title}</h2>
      <p className="main-copy mt-1 text-body">{E.help}</p>

      {networkError ? (
        <div className="mt-5">
          <NetworkErrorCard onRetry={() => setReloadToken((token) => token + 1)} />
        </div>
      ) : loading ? (
        <p className="main-copy mt-5 text-body" aria-live="polite">{S.loadError}</p>
      ) : error || !extraction ? (
        <div className="mt-5 rounded-lg border border-[#F5C6C6] bg-[#FDECEC] p-4 text-body font-semibold text-[#B42318]" role="alert">
          {error || S.loadError}
        </div>
      ) : (
        <div className="mt-5">
          <div className="flex flex-wrap items-center gap-3">
            <span className="notice-pill notice-pill--blue inline-block px-3 py-1 text-xs font-bold">
              {draft.source_kind === 'pdf'
                ? formatTemplate(E.pageCount, { count: extraction.page_count })
                : E.webpageCount}
            </span>
            {draft.source_kind === 'pdf' ? (
              <a
                href={sourceOriginalUrl(draft.id)}
                target="_blank"
                rel="noopener noreferrer"
                className="text-body font-semibold text-navy underline"
              >
                {E.openOriginal}
              </a>
            ) : (
              <span className="text-body text-slate-500">{E.noOriginal}</span>
            )}
          </div>

          {extraction.warnings.length > 0 && (
            <div className="mt-4 rounded-lg border border-[#E3C77A] bg-[#FFF8E6] p-4">
              <p className="text-body font-bold text-navy">{E.warningsTitle}</p>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                {extraction.warnings.map((warning) => (
                  <li key={`${warning.code}-${warning.page ?? 0}`}>{warning.message}</li>
                ))}
              </ul>
            </div>
          )}

          <h3 className="mt-6 text-body font-bold uppercase tracking-wide text-slate-500">{E.previewTitle}</h3>
          <div className="mt-2">
            <ExtractionPreview blocks={extraction.blocks} />
          </div>
          {extraction.truncated && <p className="mt-3 text-body text-slate-500">{E.truncated}</p>}
        </div>
      )}

      <WizardFooterButtons
        backLabel={S.back}
        nextLabel={S.continue}
        saveLabel={S.saveExit}
        busyLabel={S.continueBusy}
        busy={busy}
        onBack={() => navigate(`/admin/upload/${draft.id}/source`)}
        onNext={() => void handleContinue()}
        onSave={() => {
          setDraftSavedFlash();
          navigate('/admin/documents');
        }}
      />
    </div>
  );
}
