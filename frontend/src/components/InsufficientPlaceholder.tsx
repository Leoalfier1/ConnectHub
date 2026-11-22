import { Link } from 'react-router-dom';
import { useI18n } from '../i18n/I18nProvider';
import type { TranslateKey } from '../i18n/translations';
import type { InsufficientResult } from '../types';
import { languageLabelKey } from '../utils/answer';
import HowCheckedPanel from './HowCheckedPanel';

interface InsufficientPlaceholderProps {
  result: InsufficientResult;
}

function reasonLabelKey(code: string): TranslateKey {
  if (code === 'no_service_match') {
    return 'insufficientReasonNoServiceMatch';
  }
  if (code === 'no_approved_documents') {
    return 'insufficientReasonNoApprovedDocuments';
  }
  if (code === 'expired_source') {
    return 'insufficientReasonExpiredSource';
  }
  return 'insufficientReasonMissingFields';
}

export default function InsufficientPlaceholder({ result }: InsufficientPlaceholderProps) {
  const { t } = useI18n();

  return (
    <div className="space-y-6">
      <section className="card-surface p-6 md:p-8" aria-labelledby="insufficient-title">
        <span className="inline-flex rounded-full bg-page px-3 py-1 text-sm font-bold text-navy">
          {t('statusInsufficient')}
        </span>
        <h2 id="insufficient-title" className="mt-4 text-2xl font-bold text-navy">
          {t('insufficientTitle')}
        </h2>
        <p className="main-copy mt-3 text-body">{t(reasonLabelKey(result.reason_code))}</p>
        <p className="main-copy mt-3 text-body">{t('insufficientBody')}</p>

        <div className="mt-6 space-y-4 border-t border-chip-border pt-5">
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.16em] text-navy">{t('answerQuestionLabel')}</p>
            <p className="main-copy mt-1 whitespace-pre-wrap break-words font-semibold text-navy">
              {result.question}
            </p>
            <p className="mt-2 text-sm text-muted">
              {t(languageLabelKey(result.detected_language))}
            </p>
          </div>
          {result.service && (
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.16em] text-navy">{t('insufficientService')}</p>
              <p className="main-copy mt-1 font-semibold text-navy">{result.service.title}</p>
            </div>
          )}
          {result.missing_fields.length > 0 && (
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.16em] text-navy">{t('insufficientMissing')}</p>
              <p className="main-copy mt-1 text-body">{result.missing_fields.join(' · ')}</p>
            </div>
          )}
        </div>

        <Link
          to="/"
          state={{ question: result.question }}
          className="control-outline mt-6 inline-flex items-center px-5 font-semibold no-underline"
        >
          {t('askAnother')}
        </Link>
        <p className="mt-2 text-sm text-muted">{t('insufficientFallback')}</p>
      </section>

      <HowCheckedPanel summary={result.checking_summary} />
    </div>
  );
}
