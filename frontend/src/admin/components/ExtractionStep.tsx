import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { adminApi, sourceOriginalUrl, sourcePageUrl } from '../api';
import ExtractionReviewPanel from '../components/ExtractionReviewPanel';
import NetworkErrorCard from '../components/NetworkErrorCard';
import WizardFooterButtons from '../components/WizardFooterButtons';
import { formatTemplate } from '../format';
import { setDraftSavedFlash, sourceErrorMessage } from '../sourceErrors';
import { adminStrings } from '../strings';
import type { SourceExtraction, SourceExtractionStatus, SourceSummary } from '../types';

const S = adminStrings.wizard;
const E = S.extraction;

interface ExtractionStepProps {
  draft: SourceSummary;
}

export default function ExtractionStep({ draft }: ExtractionStepProps) {
  const navigate = useNavigate();
  const [extraction, setExtraction] = useState<SourceExtraction | null>(null);
  const [status, setStatus] = useState<SourceExtractionStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [networkError, setNetworkError] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [retryBusy, setRetryBusy] = useState(false);
  const [verifyBusy, setVerifyBusy] = useState(false);
  const [ocrVerified, setOcrVerified] = useState(false);
  const [reloadToken, setReloadToken] = useState(0);

  const applyStatus = useCallback((next: SourceExtractionStatus) => {
    setStatus(next);
    if (next.status === 'failed' || next.status === 'interrupted') {
      setExtraction(null);
      setError(next.message || E.failed);
    }
  }, []);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setNetworkError(false);
      setError('');
      try {
        const response = await adminApi.getExtractionStatus(draft.id, signal);
        applyStatus(response.extraction_status);
        if (response.extraction_status.status === 'done') {
          const result = await adminApi.getExtraction(draft.id, signal);
          setExtraction(result);
          setOcrVerified(Boolean(result.ocr?.verified));
        }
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
    [applyStatus, draft.id],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, reloadToken]);

  useEffect(() => {
    if (status?.status !== 'processing') {
      return;
    }
    const timer = window.setInterval(() => {
      adminApi
        .getExtractionStatus(draft.id)
        .then((response) => {
          applyStatus(response.extraction_status);
          if (response.extraction_status.status !== 'processing') {
            setReloadToken((token) => token + 1);
          }
        })
        .catch(() => undefined);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [applyStatus, draft.id, status?.status]);

  const handleRetry = async () => {
    setRetryBusy(true);
    setError('');
    try {
      const response = await adminApi.retryExtraction(draft.id);
      applyStatus(response.extraction_status);
      setReloadToken((token) => token + 1);
    } catch (caught) {
      setError(sourceErrorMessage(caught, E.failed));
    } finally {
      setRetryBusy(false);
    }
  };

  const handleVerify = async () => {
    setVerifyBusy(true);
    setError('');
    try {
      await adminApi.verifyOcr(draft.id);
      setOcrVerified(true);
    } catch (caught) {
      setError(sourceErrorMessage(caught, E.ocrVerifyError));
    } finally {
      setVerifyBusy(false);
    }
  };

  const handleCancel = async () => {
    try {
      await adminApi.discardSource(draft.id);
      navigate('/admin/documents');
    } catch (caught) {
      setError(sourceErrorMessage(caught, S.loadError));
    }
  };

  const handleContinue = async () => {
    if (extraction?.ocr?.used && !ocrVerified) {
      setError(E.ocrNotVerified);
      return;
    }
    if ((extraction?.needs_confirmation || quality.needs_confirmation) && !extraction?.confirmed_at) {
      setError(E.needsConfirmation);
      return;
    }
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

  const processing = status?.status === 'processing';
  const failed = status?.status === 'failed' || status?.status === 'interrupted';
  const lowConfidencePages = extraction?.ocr?.low_confidence_pages ?? [];
  const quality = (extraction?.quality ?? {}) as Record<string, unknown>;
  const needsConfirmation = Boolean(
    (extraction?.needs_confirmation || quality.needs_confirmation) && !extraction?.confirmed_at,
  );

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
      ) : processing ? (
        <div className="mt-5 rounded-lg border border-[#B7D9C4] bg-[#EEF8F2] p-4" aria-live="polite">
          <p className="text-body font-bold text-[#17653C]">{E.processing}</p>
          <p className="mt-1 text-sm">
            {formatTemplate(E.processingDetail, {
              done: status?.done ?? 0,
              total: status?.total ?? 1,
              phase: status?.phase ?? 'queued',
            })}
          </p>
        </div>
      ) : error || !extraction ? (
        <div className="mt-5 rounded-lg border border-[#F5C6C6] bg-[#FDECEC] p-4 text-body font-semibold text-[#B42318]" role="alert">
          <p>{error || (failed ? E.failed : S.loadError)}</p>
          {failed && (
            <div className="mt-3 flex flex-wrap gap-3">
              <button
                type="button"
                className="primary-button px-4 font-semibold"
                disabled={retryBusy}
                onClick={() => void handleRetry()}
              >
                {retryBusy ? E.retrying : E.retry}
              </button>
              <button type="button" className="control-outline px-4 font-semibold" onClick={() => void handleCancel()}>
                {E.cancel}
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="mt-5">
          <div className="flex flex-wrap items-center gap-3">
            <span className="notice-pill notice-pill--blue inline-block px-3 py-1 text-xs font-bold">
              {draft.source_kind === 'webpage'
                ? E.webpageCount
                : formatTemplate(E.pageCount, { count: extraction.page_count })}
            </span>
            {extraction.source_format && (
              <span className="notice-pill notice-pill--green inline-block px-3 py-1 text-xs font-bold">
                {formatTemplate(E.sourceFormat, { format: extraction.source_format })}
              </span>
            )}
            {draft.source_kind !== 'webpage' && (
              <a
                href={sourceOriginalUrl(draft.id)}
                target="_blank"
                rel="noopener noreferrer"
                className="text-body font-semibold text-navy underline"
              >
                {E.openOriginal}
              </a>
            )}
          </div>

          {extraction.ocr?.used && (
            <div className="mt-4 rounded-lg border border-[#E3C77A] bg-[#FFF8E6] p-4">
              <p className="text-body font-bold text-navy">{E.ocrUsed}</p>
              {extraction.ocr.confidence !== null && (
                <p className="mt-1 text-sm">
                  {formatTemplate(E.ocrConfidence, { confidence: Math.round(extraction.ocr.confidence) })}
                </p>
              )}
              {lowConfidencePages.length > 0 && (
                <p className="mt-1 text-sm">
                  {formatTemplate(E.ocrLowConfidence, { pages: lowConfidencePages.join(', ') })}
                  {' '}
                  <a
                    href={sourcePageUrl(draft.id, lowConfidencePages[0])}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="font-semibold text-navy underline"
                  >
                    {E.pageImage}
                  </a>
                </p>
              )}
              <label className="mt-3 flex items-start gap-2 text-sm font-semibold text-navy">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={ocrVerified}
                  disabled={verifyBusy}
                  onChange={(event) => {
                    if (event.target.checked) {
                      void handleVerify();
                    } else {
                      setOcrVerified(false);
                    }
                  }}
                />
                <span>{E.ocrVerifyLabel}</span>
              </label>
              <p className="mt-1 text-xs text-slate-600">{E.ocrVerifyHelp}</p>
            </div>
          )}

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

          <ExtractionReviewPanel
            draft={draft}
            extraction={extraction}
            onExtractionChange={(next) => {
              setExtraction(next);
              setOcrVerified(Boolean(next.ocr?.verified || next.confirmed_at));
            }}
            onConfirmed={() => setOcrVerified(true)}
          />
          {extraction.truncated && <p className="mt-3 text-body text-slate-500">{E.truncated}</p>}
        </div>
      )}

      <WizardFooterButtons
        backLabel={S.back}
        nextLabel={S.continue}
        saveLabel={S.saveExit}
        busyLabel={S.continueBusy}
        busy={busy}
        nextDisabled={Boolean((extraction?.ocr?.used && !ocrVerified) || needsConfirmation)}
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
