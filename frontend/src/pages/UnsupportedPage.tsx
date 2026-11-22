import { useEffect, useRef } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import NoticePill from '../components/NoticePill';
import UnsupportedCard from '../components/UnsupportedCard';
import { useI18n } from '../i18n/I18nProvider';
import type { UnsupportedNavigationState } from '../types';
import { clearUnsupportedState, readUnsupportedState } from '../utils/storage';

export default function UnsupportedPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const { t } = useI18n();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const routeState = location.state as UnsupportedNavigationState | null;
  const state = routeState?.question ? routeState : readUnsupportedState();

  useEffect(() => {
    if (!state?.question) {
      navigate('/', { replace: true });
    }
  }, [navigate, state?.question]);

  useEffect(() => {
    document.title = t('unsupportedDocTitle');
    headingRef.current?.focus();
    return () => {
      document.title = 'ConnectHub';
    };
  }, [t]);

  if (!state?.question) {
    return null;
  }

  const tryExample = () => {
    clearUnsupportedState();
    navigate('/', {
      replace: true,
      state: { question: t('unsupportedExample'), prefill: t('unsupportedExample'), focusInput: true },
    });
  };

  return (
    <div className="space-y-6 md:space-y-8">
      <p className="sr-only" aria-live="polite">
        {t('unsupportedAnnouncement')}
      </p>

      <div className="space-y-3">
        <NoticePill tone="amber" label={t('unsupportedPill')} />
        <h1
          ref={headingRef}
          tabIndex={-1}
          className="max-w-3xl text-4xl font-bold leading-tight tracking-tight text-navy focus:outline-none md:text-5xl"
        >
          {t('unsupportedH1')}
        </h1>
      </div>

      <UnsupportedCard onTryExample={tryExample} />
    </div>
  );
}
