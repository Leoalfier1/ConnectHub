import { useEffect, useState } from 'react';
import { ApiError, api } from '../api/client';
import PublicDialog from './PublicDialog';
import { useI18n } from '../i18n/I18nProvider';
import { languageLabelKey } from '../utils/answer';
import { formatSourceDate, inlineList, lowerFirst } from '../utils/sourcePreview';
import type { Language, SourcePreview } from '../types';

interface SourcePreviewDialogProps {
  documentId: string;
  language: Language;
  onClose: () => void;
  previewData?: SourcePreview;
  previewState?: 'default' | 'loading' | 'error' | 'not_found';
}

type PreviewError = 'load' | 'not_found' | null;

const previewCache = new Map<string, SourcePreview>();

export default function SourcePreviewDialog({
  documentId,
  language,
  onClose,
  previewData,
  previewState = 'default',
}: SourcePreviewDialogProps) {
  const { t } = useI18n();
  const [preview, setPreview] = useState<SourcePreview | null>(null);
  const [error, setError] = useState<PreviewError>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (previewData) {
      setPreview(previewData);
      setError(null);
      setIsLoading(false);
      return;
    }
    if (previewState === 'loading') {
      setPreview(null);
      setError(null);
      setIsLoading(true);
      return;
    }
    if (previewState === 'error' || previewState === 'not_found') {
      setPreview(null);
      setError(previewState === 'error' ? 'load' : 'not_found');
      setIsLoading(false);
      return;
    }

    let active = true;
    const controller = new AbortController();
    const cacheKey = `${documentId}:${language}`;
    const cached = previewCache.get(cacheKey);

    if (cached) {
      setPreview(cached);
      setError(null);
      setIsLoading(false);
      return () => {
        active = false;
      };
    }

    setIsLoading(true);
    setError(null);
    api
      .getSourcePreview(documentId, language, controller.signal)
      .then((response) => {
        if (!active) {
          return;
        }
        previewCache.set(cacheKey, response);
        setPreview(response);
      })
      .catch((caught: unknown) => {
        if (!active || (caught instanceof DOMException && caught.name === 'AbortError')) {
          return;
        }
        setError(caught instanceof ApiError && caught.status === 404 ? 'not_found' : 'load');
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [attempt, documentId, language, previewData, previewState]);

  const heading = preview?.is_sample ? t('sourcePreviewHeadingSample') : t('sourcePreviewHeading');
  const subtitleKey = preview?.is_sample ? 'sourcePreviewSubtitleSample' : 'sourcePreviewSubtitle';
  const detailId = 'source-preview-detail-title';

  return (
    <PublicDialog
      title={heading}
      describedBy={isLoading || error || !preview ? undefined : detailId}
      onClose={onClose}
    >
      <div aria-busy={isLoading}>
        {isLoading ? (
          <div className="space-y-4" role="status">
            <span className="sr-only">{t('previewLoading')}</span>
            <div className="h-4 w-2/3 animate-pulse rounded bg-[var(--color-progress-track)] motion-reduce:animate-none" />
            <div className="h-16 animate-pulse rounded-xl border border-border motion-reduce:animate-none" />
            <div className="h-4 w-full animate-pulse rounded bg-[var(--color-progress-track)] motion-reduce:animate-none" />
            <div className="h-4 w-4/5 animate-pulse rounded bg-[var(--color-progress-track)] motion-reduce:animate-none" />
          </div>
        ) : error || !preview ? (
          <div role="alert">
            <p className="main-copy font-semibold text-navy">
              {t(error === 'not_found' ? 'sourcePreviewNotFound' : 'sourcePreviewLoadError')}
            </p>
            <div className="mt-5 flex flex-wrap gap-3">
              <button
                type="button"
                className="control-outline px-4 py-2 text-sm font-semibold"
                onClick={() => setAttempt((value) => value + 1)}
              >
                {t('sourcePreviewTryAgain')}
              </button>
              <button
                type="button"
                className="control-outline px-4 py-2 text-sm font-semibold"
                onClick={onClose}
              >
                {t('sourcePreviewClose')}
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            <h3 id={detailId} className="text-lg font-bold text-navy">
              {preview.title}
            </h3>
            {preview.office && (
              <p className="text-sm text-muted">
                {t(subtitleKey, { office: preview.office.name })}
              </p>
            )}
            {preview.is_sample && (
              <p className="text-sm font-bold text-[#B42318]">{t('sourcePreviewNotice')}</p>
            )}

            {(preview.service_title || preview.requirements) && (
              <section className="rounded-xl border border-border p-4">
                {preview.service_title && (
                  <p className="font-bold text-navy">{preview.service_title}</p>
                )}
                {preview.requirements && (
                  <p className="mt-1 text-body">
                    {t('sourcePreviewRequirements', { items: inlineList(preview.requirements) })}
                  </p>
                )}
              </section>
            )}

            <div className="space-y-1 text-sm text-navy">
              {preview.office && (
                <p>
                  {t('sourcePreviewOfficeLine', {
                    value: preview.office.location
                      ? `${preview.office.name}, ${preview.office.location}`
                      : preview.office.name,
                  })}
                </p>
              )}
              {preview.fees && (
                <p>
                  {preview.is_sample
                    ? t('sourcePreviewFeeSample', { amount: preview.fees.amount })
                    : preview.fees.note
                      ? t('sourcePreviewFeeWithNote', {
                          amount: preview.fees.amount,
                          note: preview.fees.note,
                        })
                      : t('sourcePreviewFee', { amount: preview.fees.amount })}
                </p>
              )}
              {preview.processing_time && (
                <p>
                  {t(
                    preview.is_sample ? 'sourcePreviewProcessingSample' : 'sourcePreviewProcessing',
                    { value: lowerFirst(preview.processing_time) },
                  )}
                </p>
              )}
              {preview.conditions && (
                <p>{t('sourcePreviewConditions', { value: lowerFirst(preview.conditions) })}</p>
              )}
            </div>

            <div className="space-y-1 text-sm text-muted">
              {preview.issue_date && (
                <p>
                  {t(preview.is_sample ? 'sourcePreviewIssueSample' : 'sourcePreviewIssue', {
                    date: formatSourceDate(language, preview.issue_date),
                  })}
                </p>
              )}
              {preview.valid_until && (
                <p>
                  {t(preview.is_sample ? 'sourcePreviewValiditySample' : 'sourcePreviewValidity', {
                    date: formatSourceDate(language, preview.valid_until),
                  })}
                </p>
              )}
            </div>

            {preview.language_fallback && language !== 'en' && (
              <p className="text-sm text-muted">
                {t('sourcePreviewFallbackNote', { language: t(languageLabelKey(language)) })}
              </p>
            )}

            <button
              type="button"
              className="control-outline px-4 py-2 text-sm font-semibold"
              onClick={onClose}
            >
              {t('sourcePreviewClose')}
            </button>
          </div>
        )}
      </div>
    </PublicDialog>
  );
}
