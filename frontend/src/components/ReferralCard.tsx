import { useI18n } from '../i18n/I18nProvider';
import type { Language, Referral } from '../types';
import { languageLabelKey } from '../utils/answer';
import ExternalLinkButton from './ExternalLinkButton';

interface ReferralCardProps {
  referral: Referral;
  language: Language;
  fallbackGuidance: string;
}

export default function ReferralCard({ referral, language, fallbackGuidance }: ReferralCardProps) {
  const { t } = useI18n();
  const guidance = referral.guidance[language] ?? fallbackGuidance;

  return (
    <section className="limitation-referral card-surface p-5 md:p-6" aria-labelledby="limitation-referral-title">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="limitation-referral-title" className="text-xl font-bold text-navy">
          {t('limitationReferralTitle')}
        </h2>
        {referral.is_default && (
          <span className="rounded-full border border-chip-border bg-page px-3 py-1 text-xs font-bold uppercase tracking-[0.12em] text-navy">
            {t('limitationDefaultReferral')}
          </span>
        )}
      </div>

      <dl className="mt-5 space-y-4">
        <div>
          <dt className="text-xs font-bold uppercase tracking-[0.16em] text-navy">
            {t('limitationOfficeLabel')}
          </dt>
          <dd className="main-copy mt-1 font-semibold text-navy">{referral.office_name}</dd>
        </div>
        {referral.location && (
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.16em] text-navy">
              {t('limitationLocationLabel')}
            </dt>
            <dd className="main-copy mt-1 text-body">{referral.location}</dd>
          </div>
        )}
        <div>
          <dt className="text-xs font-bold uppercase tracking-[0.16em] text-navy">
            {t('limitationGuidanceLabel')}
          </dt>
          <dd className="main-copy mt-1 text-body">{guidance}</dd>
          <p className="mt-1 text-sm text-muted">
            {t(languageLabelKey(language))}
          </p>
        </div>
      </dl>

      {referral.links.length > 0 && (
        <div className="mt-5 flex flex-wrap gap-3">
          {referral.links.map((link) => (
            <ExternalLinkButton
              key={link.key}
              href={link.url}
              label={
                link.key === 'directory'
                  ? t('limitationDirectoryLink')
                  : t('limitationContactLink')
              }
            />
          ))}
        </div>
      )}
    </section>
  );
}
