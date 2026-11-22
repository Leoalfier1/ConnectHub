import { useI18n } from '../i18n/I18nProvider';
import type { JobStep } from '../types';
import { descriptionKeyForStep } from '../utils/jobSteps';
import StepRow from './StepRow';

interface ProgressStepsProps {
  steps: JobStep[];
  currentStep: number;
}

export default function ProgressSteps({ steps, currentStep }: ProgressStepsProps) {
  const { t } = useI18n();

  return (
    <div>
      <ol className="space-y-3">
        {steps.map((step, index) => (
          <StepRow key={step.key} step={step} index={index} />
        ))}
      </ol>
      <p className="main-copy mt-4 text-sm text-muted">
        {t('stepOfFour', { step: currentStep })} · {t(descriptionKeyForStep(currentStep))}
      </p>
    </div>
  );
}
