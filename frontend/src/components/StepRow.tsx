import { useI18n } from '../i18n/I18nProvider';
import type { JobStep } from '../types';
import { STEP_LABEL_KEYS } from '../utils/jobSteps';

interface StepRowProps {
  step: JobStep;
  index: number;
}

export default function StepRow({ step, index }: StepRowProps) {
  const { t } = useI18n();
  const isDone = step.status === 'done';
  const isActive = step.status === 'in_progress';
  const stateKey = isDone ? 'stepCompleted' : isActive ? 'stepInProgress' : 'stepPending';

  return (
    <li
      aria-current={isActive ? 'step' : undefined}
      className={`step-row flex min-h-[44px] flex-wrap items-center gap-3 rounded-md border-[length:var(--border-width)] bg-active px-4 py-3 ${
        isActive
          ? 'border-navy border-l-4 font-bold text-navy'
          : isDone
            ? 'border-transparent font-bold text-navy'
            : 'border-transparent text-muted'
      }`}
    >
      <span aria-hidden="true" className="w-5 shrink-0 text-center font-bold text-navy">
        {isDone ? '✓' : index + 1}
      </span>
      {isActive && <span aria-hidden="true" className="step-spinner" />}
      <span>{t(STEP_LABEL_KEYS[step.key])}</span>
      <span className="sr-only">{t(stateKey)}</span>
    </li>
  );
}
