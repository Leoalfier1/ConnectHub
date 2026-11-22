import { useEffect, useRef } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import BackButton from '../components/BackButton';
import ProgressBar from '../components/ProgressBar';
import ProgressSteps from '../components/ProgressSteps';
import QuestionSummaryCard from '../components/QuestionSummaryCard';
import { useI18n } from '../i18n/I18nProvider';
import type { JobStep } from '../types';
import { STEP_KEYS } from '../utils/jobSteps';

const DEFAULT_QUESTION = 'Pila ang bayad sa pag-renew sa PWD ID?';

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

export default function DevCheckingPreview() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { t } = useI18n();
  const headingRef = useRef<HTMLHeadingElement>(null);

  const step = clamp(Number(searchParams.get('step')) || 3, 1, 4);
  const progress = clamp(Number(searchParams.get('progress')) || 64, 0, 100);
  const question = searchParams.get('q') || DEFAULT_QUESTION;
  const steps: JobStep[] = STEP_KEYS.map((key, index) => ({
    key,
    status: index + 1 < step ? 'done' : index + 1 === step ? 'in_progress' : 'pending',
  }));

  useEffect(() => {
    document.title = 'Checking official sources | ConnectHub';
    headingRef.current?.focus();
    return () => {
      document.title = 'ConnectHub';
    };
  }, []);

  return (
    <div className="space-y-8 md:space-y-10">
      <BackButton onClick={() => navigate('/')} />

      <section className="max-w-3xl">
        <h1
          ref={headingRef}
          tabIndex={-1}
          className="text-4xl font-bold leading-tight tracking-tight text-navy focus:outline-none md:text-5xl"
        >
          {t('checkingTitle')}
        </h1>
        <p className="main-copy mt-4 text-lg text-muted md:text-xl">{t('checkingSubtitle')}</p>
      </section>

      <QuestionSummaryCard question={question} />

      <section className="card-surface p-6 md:p-8">
        <ProgressSteps steps={steps} currentStep={step} />
        <ProgressBar progress={progress} label={t('progressLabel')} />
      </section>

      <p className="main-copy text-sm text-muted">{t('reassurance')}</p>
    </div>
  );
}
