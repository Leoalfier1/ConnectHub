import { useEffect, useRef, type ReactNode } from 'react';
import { formatTemplate } from '../format';
import { adminStrings } from '../strings';
import type { SourceSummary } from '../types';
import { useAdminHead } from '../useAdminHead';
import WizardStepper from './WizardStepper';

const S = adminStrings.wizard;

interface UploadWizardLayoutProps {
  currentStep: number;
  draftId?: string;
  source: SourceSummary | null;
  children: ReactNode;
}

export default function UploadWizardLayout({ currentStep, draftId, source, children }: UploadWizardLayoutProps) {
  useAdminHead(S.title);
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    headingRef.current?.focus();
  }, [currentStep]);

  return (
    <div>
      <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{S.breadcrumb}</p>
      <h1 ref={headingRef} tabIndex={-1} className="mt-2 text-3xl font-bold text-navy focus:outline-none">
        {S.heading}
      </h1>
      <p className="main-copy mt-2 text-body">{S.subtitle}</p>
      <p className="sr-only" aria-live="polite">
        {formatTemplate(S.stepAria, { current: currentStep, name: S.steps[currentStep - 1] })}
      </p>
      <WizardStepper
        current={currentStep}
        draftId={draftId}
        maxStep={source ? (source.wizard_step >= 4 ? 5 : source.wizard_step) : 1}
      />
      <section className="card-surface mt-6 rounded-xl p-6">{children}</section>
    </div>
  );
}
